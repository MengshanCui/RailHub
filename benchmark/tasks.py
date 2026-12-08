"""Load the three audited snapshots without importing the live application."""
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from functools import lru_cache

TASK_IDS = ("chunk-budget", "embedding-batch", "rerank-duplicate")
TASK_ROOT = Path(__file__).with_name("tasks")


@dataclass(frozen=True)
class Task:
    task_id: str
    task_version: str
    description: str
    repository_commit: str
    snapshot_sha256: str
    allowed_files: list[str]
    environment: str
    max_steps: int
    max_tokens: int
    timeout_seconds: int
    origin: str
    source: str

    @property
    def version(self):
        return f"{self.task_version}:{self.snapshot_sha256[:12]}"

    @property
    def originals(self):
        return {"target.py": self.source}


@lru_cache(maxsize=3)
def load_task(task_id):
    if task_id not in TASK_IDS:
        raise ValueError(f"Unknown benchmark task: {task_id}")
    folder = TASK_ROOT / task_id
    spec = json.loads((folder / "task.json").read_text(encoding="utf-8"))
    source = (folder / "target.py").read_text(encoding="utf-8")
    if (
        spec["task_id"] != task_id or spec["allowed_files"] != ["target.py"]
        or hashlib.sha256(source.encode()).hexdigest() != spec["snapshot_sha256"]
    ):
        raise ValueError("Task snapshot does not match its manifest")
    return Task(source=source, **spec)
