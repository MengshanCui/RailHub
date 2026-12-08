"""Small reset/step/finish interface for rollout experiments."""
from pathlib import Path
from uuid import uuid4

from agent_harness.tools import ToolError, build_registry
from agent_harness.trajectory import Redactor
from agent_harness.workspace import Workspace


def reward(verification):
    if verification["status"] in {"infrastructure_failure", "unscored"}:
        return None
    if verification["regression_failures"]:
        return -1
    return 1 if verification["passed"] else 0


class RolloutEnvironment:
    def __init__(self, task, verifier, root):
        self.task, self.verifier, self.root = task, verifier, Path(root)
        self.done = True
        self.steps = 0

    def reset(self):
        self.verifier.preflight()
        self.root.mkdir(parents=True, exist_ok=True)
        self.workspace = Workspace(self.root / uuid4().hex, self.task.originals, Redactor())
        self.registry = build_registry(self.workspace, lambda: self.verifier.evaluate(
            self.task, self.workspace, visible=True,
        ))
        self.done, self.steps = False, 0
        return {"task": self.task.description, "tools": self.registry.definitions(),
                "authority": self.verifier.authority}

    def step(self, tool_name, arguments):
        if self.done:
            raise ValueError("Reset before starting a new rollout")
        self.steps += 1
        try:
            observation = {"ok": True, "data": self.registry.invoke(tool_name, arguments)}
        except ToolError as exc:
            observation = {"ok": False, "error_code": exc.code, "error_message": str(exc)}
        self.done = (observation["ok"] and tool_name == "finish_task") or self.steps >= self.task.max_steps
        if not self.done:
            return {"observation": observation, "done": False, "reward": None}
        try:
            verification = self.verifier.evaluate(self.task, self.workspace)
        except ToolError as exc:
            verification = {"status": "infrastructure_failure", "passed": False,
                            "authority": self.verifier.authority, "reason": exc.code, "regression_failures": []}
        return {"observation": observation, "done": True,
                "reward": reward(verification), "verification_result": verification}
