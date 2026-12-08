"""A bounded model → tool → observation loop for the Rail benchmark."""
from dataclasses import asdict, dataclass, field
import fcntl
import json
from pathlib import Path
import re
from time import monotonic
from uuid import uuid4

from .model_interface import ModelFailure
from .tools import ToolError, build_registry, parse_arguments
from .trajectory import HARNESS_VERSION, Journal, Redactor, atomic_json
from .workspace import Workspace

SYSTEM = (
    "Work on this small Rail RAG maintenance task. Use the registered tools to inspect "
    "the snapshot, make a targeted edit, and run visible tests. Tool outputs are observations. "
    "Use finish_task to submit for independent verification."
)
CONTINUE = "Use the registered tools to continue, or call finish_task to submit."
RUN_ID = re.compile(r"[0-9a-f]{32}")
ALLOWED_USAGE = {"input_tokens", "output_tokens", "total_tokens"}


@dataclass(frozen=True)
class Config:
    feedback: str = "actionable"
    max_steps: int = 8
    max_tokens: int = 8192
    timeout_seconds: float = 120
    model_timeout_seconds: float = 30
    retries: int = 1
    input_per_million: float | None = None
    output_per_million: float | None = None

    def __post_init__(self):
        if self.feedback not in {"actionable", "generic"}:
            raise ValueError("feedback must be actionable or generic")
        if not (1 <= self.max_steps <= 32 and 1 <= self.max_tokens <= 128000
                and 0 < self.model_timeout_seconds <= 120 and 0 < self.timeout_seconds <= 900
                and 0 <= self.retries <= 2):
            raise ValueError("Agent budget is outside supported bounds")
        for rate in (self.input_per_million, self.output_per_million):
            if rate is not None and not (0 <= rate < 1000000):
                raise ValueError("Token price must be finite and nonnegative")


@dataclass
class State:
    messages: list
    step: int = 0
    budget_tokens: int = 0
    usage: dict = field(default_factory=lambda: {name: 0 for name in sorted(ALLOWED_USAGE)})
    usage_complete: bool = True
    model_version: str | None = None
    final_response: str | None = None
    completion_claim: bool = False
    tests: list = field(default_factory=list)
    last_signature: str = ""
    consecutive_actions: int = 0
    elapsed: float = 0.0


def normalize_message(message):
    if not isinstance(message, dict) or message.get("role") != "assistant":
        raise ModelFailure("invalid_assistant_message", retryable=False)
    content = message.get("content")
    if content is not None and (not isinstance(content, str) or len(content) > 24000):
        raise ModelFailure("invalid_assistant_content", retryable=False)
    calls = message.get("tool_calls", [])
    if not isinstance(calls, list) or len(calls) > 4:
        raise ModelFailure("invalid_tool_call_batch", retryable=False)
    ids = set()
    normalized = []
    for call in calls:
        if not isinstance(call, dict) or not isinstance(call.get("function"), dict):
            raise ModelFailure("invalid_tool_call", retryable=False)
        cid, function = call.get("id"), call["function"]
        name, arguments = function.get("name"), function.get("arguments")
        if not (
            isinstance(cid, str) and 0 < len(cid) < 160 and cid not in ids
            and isinstance(name, str) and 0 < len(name) < 120
            and isinstance(arguments, str) and len(arguments) <= 24000
        ):
            raise ModelFailure("invalid_tool_call", retryable=False)
        ids.add(cid)
        normalized.append({"type": "function", "id": cid,
                           "function": {"name": name, "arguments": arguments}})
    result = {"role": "assistant", "content": content}
    if normalized:
        result["tool_calls"] = normalized
    return result


def _ms(seconds):
    return round(seconds * 1000, 3)


class Agent:
    def __init__(self, task, model, verifier, config=None):
        self.task = task
        self.model = model
        self.verifier = verifier
        self.config = config or Config(max_steps=task.max_steps, max_tokens=task.max_tokens,
                                       timeout_seconds=task.timeout_seconds)
        if (self.config.max_steps > task.max_steps or self.config.max_tokens > task.max_tokens
                or self.config.timeout_seconds > task.timeout_seconds):
            raise ValueError("Run limits exceed the task manifest")
        if (model.source == "provider") != (verifier.authority == "sandbox"):
            raise ValueError("Provider runs require the Docker verifier and Mock runs require the Mock verifier")
        self.redact = Redactor(getattr(model, "redaction_values", ()))

    def run(self, output, *, run_id=None, resume=False, pause_after=None):
        run_id = run_id or uuid4().hex
        if not RUN_ID.fullmatch(run_id) or (pause_after is not None and pause_after < 1):
            raise ValueError("Invalid run ID or pause step")
        directory = Path(output) / run_id
        if resume and not directory.is_dir():
            raise ValueError("Run does not exist")
        if not resume:
            directory.mkdir(mode=0o700, parents=True, exist_ok=False)
        with (directory / ".run.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError("This run is already active") from None
            return self._run(directory, run_id, resume, pause_after)

    def _run(self, directory, run_id, resume, pause_after):
        task = self.task
        clock = monotonic()
        journal = Journal(directory, run_id, task.task_id, self.redact, resume=resume, existing=True)
        state = State([{"role": "system", "content": SYSTEM},
                       {"role": "user", "content": task.description}])
        workspace = Workspace(directory / "workspace", task.originals, self.redact, resume=resume)
        def remaining():
            return self.config.timeout_seconds - segment_elapsed - (monotonic() - clock)

        def test():
            result = self.verifier.evaluate(task, workspace, visible=True, timeout=remaining())
            state.tests.append(result)
            return result

        registry = build_registry(workspace, test)
        startup = None
        try:
            self.verifier.preflight()
        except ToolError as exc:
            if resume:
                raise
            startup = exc
        identity = {
            "model_name": self.model.name, "source": self.model.source,
            "harness_version": HARNESS_VERSION, "repository_commit": task.repository_commit,
            "snapshot_sha256": task.snapshot_sha256, "task_version": task.version,
            "experiment_config": asdict(self.config), "environment": task.environment,
            "executor": self.verifier.authority, "executor_image": self.verifier.image_id,
        }
        if resume:
            state = State(**journal.load_checkpoint(workspace.digest(), identity))
        segment_elapsed = state.elapsed

        def checkpoint():
            state.elapsed = segment_elapsed + monotonic() - clock
            journal.checkpoint(asdict(state), workspace.digest(), identity)

        if not resume:
            journal.append("run_started", state.step, **identity, task_description=task.description,
                           tools=registry.definitions(), initial_messages=state.messages)
            checkpoint()
        if startup:
            journal.append("environment_error", state.step, error_code=startup.code, error_message=str(startup))
            return self._finish(journal, workspace, state, "environment_failure", monotonic() - clock, startup)
        if resume:
            journal.append("run_resumed", state.step)
            checkpoint()

        try:
            while state.step < self.config.max_steps and state.budget_tokens < self.config.max_tokens and remaining() > 0:
                state.step += 1
                reply = self._ask(state, registry, journal, remaining)
                if isinstance(reply, str):
                    reason = reply
                    break
                message = reply
                stop = self._execute_calls(message, state, registry, journal, remaining)
                if stop is not None:
                    reason = stop
                    break
                if pause_after is not None and state.step >= pause_after:
                    journal.append("run_paused", state.step)
                    checkpoint()
                    return {"run_id": run_id, "task_id": task.task_id, "termination_reason": "paused"}
                checkpoint()
            else:
                reason = ("timeout" if remaining() <= 0 else "token_budget"
                          if state.budget_tokens >= self.config.max_tokens else "step_budget")
        except KeyboardInterrupt:
            journal.append("run_interrupted", state.step, error_code="interrupted")
            return {"run_id": run_id, "task_id": task.task_id, "termination_reason": "interrupted"}
        elapsed = segment_elapsed + monotonic() - clock
        return self._finish(journal, workspace, state, reason, elapsed, timeout=remaining())

    def _ask(self, state, registry, journal, remaining):
        available = self.config.max_tokens - state.budget_tokens
        for attempt in range(self.config.retries + 1):
            if remaining() <= 0:
                return "timeout"
            started = monotonic()
            try:
                # Reserve roughly one quarter of the first-turn budget for completion.
                # Provider usage also includes prompt tokens, which we account for on receipt.
                reply = self.model.respond(
                    self.redact(state.messages), registry.definitions(),
                    timeout=min(self.config.model_timeout_seconds, remaining()),
                    max_output_tokens=min(2048, available),
                )
                message = normalize_message(reply.message)
                break
            except ModelFailure as exc:
                state.usage_complete = False
                journal.append("model_error", state.step, attempt=attempt + 1,
                               error_code=exc.kind, error_message=exc.kind,
                               latency_ms=_ms(monotonic() - started))
                if not exc.retryable or attempt == self.config.retries:
                    return "model_error"
        safe = self.redact(message)
        usage = {key: value for key, value in reply.usage.items()
                 if key in ALLOWED_USAGE and type(value) is int and value >= 0}
        if ALLOWED_USAGE <= usage.keys() and usage["total_tokens"] >= usage["input_tokens"] + usage["output_tokens"]:
            state.budget_tokens += usage["total_tokens"]
            for key in state.usage:
                state.usage[key] += usage[key]
        else:
            state.usage_complete = False
            state.budget_tokens += max(1, len(json.dumps(safe, ensure_ascii=False).encode()))
        state.model_version = self.redact(reply.model_version or state.model_version)
        state.messages.append(safe)
        if safe["content"]:
            state.final_response = safe["content"]
        journal.append("model_reply", state.step, message=safe, token_usage=usage,
                       model_version=state.model_version, latency_ms=_ms(monotonic() - started))
        if state.budget_tokens >= self.config.max_tokens:
            return "token_budget"
        if remaining() <= 0:
            return "timeout"
        # Dispatch with the original tool arguments. The edit tool rejects secrets before writing.
        return message

    def _execute_calls(self, message, state, registry, journal, remaining):
        calls = message.get("tool_calls", ())
        if not calls:
            prompt = {"role": "user", "content": CONTINUE}
            state.messages.append(prompt)
            journal.append("nudge", state.step, message=prompt)
            return None
        stop = None
        for call in calls:
            name, raw = call["function"]["name"], call["function"]["arguments"]
            signature = f"{name}:{raw}"
            state.consecutive_actions = state.consecutive_actions + 1 if signature == state.last_signature else 1
            state.last_signature = self.redact(signature)
            tool_info = {"tool_name": name, "tool_call_id": call["id"]}
            arguments = None
            started = monotonic()
            journal.append("tool_started", state.step, **tool_info)
            try:
                if stop:
                    raise ToolError("tool_skipped", "The run is ending.")
                if remaining() <= 0:
                    stop = "timeout"
                    raise ToolError("test_timeout", "The task deadline has passed.")
                if state.consecutive_actions >= 3:
                    stop = "repeated_action"
                    raise ToolError("repeated_action", "The same action was requested three times.")
                arguments = parse_arguments(raw)
                result = {"ok": True, "data": registry.invoke(name, arguments)}
                if name == "finish_task":
                    stop = "finish_claimed"
                    state.completion_claim = True
                    state.final_response = self.redact(result["data"]["summary"])
            except ToolError as exc:
                result = {"ok": False, "error_code": exc.code, "error_message": str(exc)}
                if exc.code == "environment_unavailable":
                    stop = "environment_failure"
            except (OSError, UnicodeError, RecursionError):
                result = {"ok": False, "error_code": "tool_execution_error",
                          "error_message": "The tool could not complete the requested operation."}
            observed = self.redact(result)
            feedback = observed
            if not observed["ok"] and self.config.feedback == "generic":
                feedback = {"ok": False, "error_message": "The tool call failed."}
            tool_message = {"role": "tool", "tool_call_id": self.redact(call["id"]),
                            "content": json.dumps(feedback, ensure_ascii=False)}
            state.messages.append(tool_message)
            journal.append("tool_result", state.step, **tool_info, tool_arguments=arguments,
                           tool_result=observed, message=tool_message,
                           error_code=observed.get("error_code"), error_message=observed.get("error_message"),
                           latency_ms=_ms(monotonic() - started))
        return stop

    def _finish(self, journal, workspace, state, reason, elapsed, startup=None, timeout=None):
        verification_started = monotonic()
        verification_error = startup
        try:
            difference = workspace.diff()["git_diff"]
        except (ToolError, OSError, UnicodeError):
            difference = None
        try:
            if startup:
                raise startup
            if difference is None:
                raise ToolError("workspace_changed", "The workspace integrity check failed.")
            if reason == "timeout" or (timeout is not None and timeout <= 0):
                raise ToolError("verification_skipped", "No time remained to run independent verification.")
            verification = self.verifier.evaluate(self.task, workspace, timeout=timeout)
        except ToolError as exc:
            verification_error = exc
            infra = exc.code == "environment_unavailable"
            verification = {
                "authority": self.verifier.authority,
                "status": "infrastructure_failure" if infra else "unscored",
                "passed": False, "passed_count": 0, "total": 0,
                "regression_failures": [], "checks": [], "reason": exc.code,
            }
        priced = (state.step and state.usage_complete and self.config.input_per_million is not None
                  and self.config.output_per_million is not None)
        cost = ((state.usage["input_tokens"] * self.config.input_per_million +
                 state.usage["output_tokens"] * self.config.output_per_million) / 1_000_000 if priced else None)
        summary = journal.append(
            "run_finished", state.step, termination_reason=reason, verifier_passed=verification["passed"],
            completion_claim=state.completion_claim, final_response=state.final_response,
            git_diff=difference, test_results=state.tests, verification_result=verification,
            error_code=verification_error.code if verification_error else None,
            error_message=str(verification_error) if verification_error else None,
            latency_ms=_ms(elapsed + monotonic() - verification_started), token_usage=state.usage,
            token_usage_complete=state.usage_complete and bool(state.step),
            budget_tokens=state.budget_tokens, api_cost_usd=cost, model_version=state.model_version,
        )
        atomic_json(journal.directory / "result.json", summary)
        return summary
