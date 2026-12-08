"""Append-only observations and atomic checkpoints."""
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile

SCHEMA_VERSION = 1
HARNESS_VERSION = "0.1.0"
_SECRET = re.compile(
    r"(?:sk-[A-Za-z0-9_-]{16,}|(?:g[h][pousr]_|github_pat_)[A-Za-z0-9_]{16,}|"
    r"AKIA[A-Z0-9]{16}|(?i:bearer)\s+[A-Za-z0-9_.=-]{12,}|"
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----|"
    r"(?i:(?:[a-z0-9_]*api[_-]?key|[a-z0-9_]*password|[a-z0-9_]*secret)\s*[:=]\s*)"
    r"['\"][^'\"\n]{6,}['\"])",
    re.DOTALL,
)
_LOCAL_PATH = re.compile(r"(?<![A-Za-z0-9])/(?:Users|home)/[^/\s\"']+")


class Redactor:
    def __init__(self, known_secrets=()):
        self.known = tuple(s for s in known_secrets if s and len(s) >= 6)

    def __call__(self, value):
        if isinstance(value, str):
            for secret in self.known:
                value = value.replace(secret, "[REDACTED]")
            return _LOCAL_PATH.sub("/[USER]", _SECRET.sub("[REDACTED]", value))
        if isinstance(value, dict):
            return {k: self(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [self(v) for v in value]
        return value


def atomic_json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        try:
            json.dump(value, handle, ensure_ascii=False, allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


class Journal:
    def __init__(self, directory, run_id, task_id, redactor, *, resume=False, existing=False):
        self.directory = Path(directory)
        if not resume and not existing:
            self.directory.mkdir(parents=True, exist_ok=False)
        self.path = self.directory / "trajectory.jsonl"
        self.checkpoint_path = self.directory / "checkpoint.json"
        self.run_id = run_id
        self.task_id = task_id
        self.redactor = redactor
        self.sequence = 0
        if not resume:
            self.path.touch(exist_ok=False)
        if resume:
            records = read_events(self.path)
            if not records or any(
                row.get("run_id") != run_id or row.get("task_id") != task_id
                or row.get("sequence") != number
                for number, row in enumerate(records)
            ):
                raise ValueError("Checkpoint journal identity or sequence differs")
            if records[-1].get("event") == "run_finished":
                raise ValueError("Run has already finished")
            self.sequence = len(records)

    def append(self, event, step, **payload):
        row = self.redactor({
            "schema_version": SCHEMA_VERSION,
            "run_id": self.run_id,
            "task_id": self.task_id,
            "sequence": self.sequence,
            "step_id": step,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "event": event,
            **payload,
        })
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        self.sequence += 1
        return row

    def checkpoint(self, state, workspace_digest, identity):
        atomic_json(self.checkpoint_path, self.redactor({
            "next_sequence": self.sequence,
            "workspace_digest": workspace_digest,
            "identity": identity,
            "state": state,
        }))

    def load_checkpoint(self, workspace_digest, identity):
        checkpoint = json.loads(self.checkpoint_path.read_text(encoding="utf-8"))
        if (
            checkpoint["next_sequence"] != self.sequence
            or checkpoint["workspace_digest"] != workspace_digest
            or checkpoint["identity"] != identity
        ):
            raise ValueError("Unsafe resume: journal, working files or configuration changed")
        return checkpoint["state"]


def read_events(path):
    with Path(path).open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle]
