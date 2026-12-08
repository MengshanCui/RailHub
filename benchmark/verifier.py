"""Independent acceptance run with Mock and restricted Docker backends."""
from functools import lru_cache
import json
import os
from pathlib import Path
import re
import selectors
import shutil
import subprocess
from time import monotonic
from uuid import uuid4

from agent_harness.tools import ToolError
from .checks import CASES, verdict

DOCKER_IMAGE = "python:3.11.11-slim-bookworm"
WORKER = Path(__file__).with_name("worker.py")
MAX_OUTPUT = 51200


def exchange(process, payload, budget):
    deadline = monotonic() + budget
    pending = memoryview(payload)
    output = {"stdout": bytearray(), "stderr": bytearray()}
    with selectors.DefaultSelector() as selector:
        os.set_blocking(process.stdin.fileno(), False)
        selector.register(process.stdin, selectors.EVENT_WRITE, "stdin")
        selector.register(process.stdout, selectors.EVENT_READ, "stdout")
        selector.register(process.stderr, selectors.EVENT_READ, "stderr")
        while selector.get_map():
            remaining = deadline - monotonic()
            events = selector.select(max(0, remaining))
            if not events or remaining <= 0:
                raise subprocess.TimeoutExpired(process.args, budget)
            for key, _ in events:
                if key.data == "stdin":
                    try:
                        pending = pending[os.write(key.fd, pending[:8192]):]
                    except BlockingIOError:
                        continue
                    except BrokenPipeError:
                        pending = pending[len(pending):]
                    if not pending:
                        selector.unregister(key.fileobj)
                        process.stdin.close()
                    continue
                data = os.read(key.fd, 8192)
                if not data:
                    selector.unregister(key.fileobj)
                    continue
                output[key.data].extend(data)
                if len(output[key.data]) > MAX_OUTPUT:
                    raise ToolError("test_execution_error", "The worker exceeded its output limit.")
    process.wait(timeout=max(0, deadline - monotonic()))
    return output["stdout"]


class DockerVerifier:
    authority = "sandbox"

    def __init__(self, image=DOCKER_IMAGE, timeout=25):
        self.image = image
        self.timeout = timeout
        self.image_id = None

    def preflight(self):
        executable = shutil.which("docker")
        if not executable:
            raise ToolError("environment_unavailable", "Docker CLI is unavailable.")
        try:
            inspect = subprocess.run(
                [executable, "image", "inspect", "--format", "{{.Id}}", self.image],
                capture_output=True, text=True, timeout=5,
            )
        except (OSError, subprocess.TimeoutExpired):
            raise ToolError("environment_unavailable", "Docker image inspection could not run.") from None
        stamp = inspect.stdout.strip()
        if inspect.returncode or not re.fullmatch(r"sha256:[a-f0-9]{64}", stamp):
            raise ToolError("environment_unavailable", "Docker daemon or the pinned local image is unavailable.")
        self.image_id = stamp

    def evaluate(self, task, workspace, *, visible=False, timeout=None):
        if self.image_id is None:
            self.preflight()
        budget = min(self.timeout, timeout) if timeout is not None else self.timeout
        if budget <= 0:
            raise ToolError("test_timeout", "No time remains in the run.")
        workspace.check()
        cases = [case for case in CASES[task.task_id] if not visible or case.visible]
        payload = json.dumps({"task_id": task.task_id, "source": workspace.content("target.py"),
                              "inputs": [case.inputs for case in cases]}, ensure_ascii=False).encode()
        name = f"rail-bench-{uuid4().hex}"
        command = [
            "docker", "run", "--name", name, "--rm", "--pull=never", "-i",
            "--network", "none", "--read-only", "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges", "--pids-limit", "48",
            "--memory", "160m", "--memory-swap", "160m", "--cpus", "0.5",
            "--ulimit", "fsize=131072:131072", "--ulimit", "core=0:0",
            "--log-driver", "none", "--user", "65534:65534",
            "--workdir", "/tmp", "--tmpfs", "/tmp:size=8m,noexec,nosuid,nodev",
            "--mount", f"type=bind,src={WORKER.resolve()},dst=/worker.py,readonly",
            "--entrypoint", "python", self.image_id, "-I", "-B", "/worker.py",
        ]
        try:
            with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE) as process:
                try:
                    raw = exchange(process, payload, budget)
                except (subprocess.TimeoutExpired, KeyboardInterrupt, ToolError) as exc:
                    process.kill()
                    process.wait()
                    self.cleanup(name)
                    if isinstance(exc, subprocess.TimeoutExpired):
                        raise ToolError("test_timeout", "The Docker test run exceeded its deadline.") from None
                    raise
                if process.returncode in (125, 126, 127):
                    raise ToolError("environment_unavailable", f"Docker failed to start the worker ({process.returncode}).")
                if process.returncode != 0:
                    raise ToolError("test_execution_error", f"The worker exited with code {process.returncode}.")
        except OSError:
            raise ToolError("environment_unavailable", "The Docker worker could not be started.") from None
        try:
            return verdict(cases, json.loads(raw), self.authority, visible=visible)
        except (ValueError, TypeError, RecursionError):
            raise ToolError("test_execution_error", "The worker did not return a valid result.") from None

    @staticmethod
    def cleanup(name):
        try:
            subprocess.run(["docker", "rm", "-f", name], capture_output=True, timeout=3)
        except (OSError, subprocess.TimeoutExpired):
            pass


@lru_cache(maxsize=12)
def _trusted_mock_results(task_id, source_kind, visible):
    from .reference import reference_source
    from .tasks import load_task
    from .worker import run_case

    task = load_task(task_id)
    cases = [case for case in CASES[task_id] if case.visible or not visible]
    trusted = task.source if source_kind == "baseline" else reference_source(task_id)
    outputs = [run_case(trusted, task_id, case.inputs) for case in cases]
    return verdict(cases, outputs, "mock", visible=visible)


class MockVerifier:
    """Recognize known snapshots by equality. Never execute workspace code."""

    authority = "mock"
    image_id = "trusted-fixture-mock"

    def preflight(self):
        return None

    def evaluate(self, task, workspace, *, visible=False, timeout=None):
        import copy
        from .reference import reference_source

        workspace.check()
        source = workspace.content("target.py")
        if source == task.source:
            kind = "baseline"
        elif source == reference_source(task.task_id):
            kind = "reference"
        else:
            return {"authority": self.authority, "status": "unscored", "passed": False,
                    "passed_count": 0, "total": 0, "regression_failures": [], "checks": [],
                    "reason": "workspace_not_a_known_fixture"}
        return copy.deepcopy(_trusted_mock_results(task.task_id, kind, visible))
