import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from agent_harness.agent import Agent, Config
from agent_harness.model_interface import ModelFailure, Reply
from agent_harness.tools import ToolError, build_registry
from agent_harness.trajectory import Redactor, read_events
from agent_harness.workspace import Workspace
from benchmark.mock_model import MockModel
from benchmark.reference import reference_source
from benchmark.tasks import load_task
from benchmark.verifier import MockVerifier


def call(name, **arguments):
    return Reply({"role": "assistant", "content": None, "tool_calls": [
        {"id": "test-call", "type": "function",
         "function": {"name": name, "arguments": json.dumps(arguments)}},
    ]})


class Sequence:
    name = "fixture-sequence"
    source = "mock"
    redaction_values = ()

    def __init__(self, replies):
        self.replies = iter(replies)

    def respond(self, *args, **kwargs):
        reply = next(self.replies)
        if isinstance(reply, Exception):
            raise reply
        return reply


class TimeoutTool(MockVerifier):
    def evaluate(self, task, workspace, *, visible=False, timeout=None):
        if visible:
            raise ToolError("test_timeout", "test fixture timed out")
        return super().evaluate(task, workspace, timeout=timeout)


class Unavailable(MockVerifier):
    def preflight(self):
        raise ToolError("environment_unavailable", "fixture infrastructure unavailable")


class HarnessTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.task = load_task("chunk-budget")

    def run_agent(self, replies, *, config=None, verifier=None):
        return Agent(self.task, Sequence(replies), verifier or MockVerifier(), config).run(self.root)

    def trace(self, run):
        return read_events(self.root / run["run_id"] / "trajectory.jsonl")

    def test_path_and_schema_validation(self):
        workspace = Workspace(self.root / "source", self.task.originals, Redactor())
        registry = build_registry(workspace, lambda: {})
        self.assertEqual(registry.invoke("list_files", {}), {"files": ["target.py"]})
        for args, error in [
            ({"path": "../private.txt"}, "path_not_allowed"),
            ({"path": "target.py", "start_line": True}, "invalid_arguments"),
            ({"path": "target.py", "run": "bad"}, "invalid_arguments"),
        ]:
            with self.subTest(args=args):
                with self.assertRaises(ToolError) as exc:
                    registry.invoke("read_file", args)
                self.assertEqual(exc.exception.code, error)

    def test_unknown_tool_and_argument_errors_keep_running(self):
        run = self.run_agent([call("unknown"), call("read_file"), call("finish_task", summary="Done")])
        self.assertEqual([e["error_code"] for e in self.trace(run) if e["event"] == "tool_result"],
                         ["unknown_tool", "invalid_arguments", None])
        self.assertTrue(run["completion_claim"])
        self.assertFalse(run["verifier_passed"])

    def test_diff_preserves_final_newline_changes(self):
        workspace = Workspace(self.root / "source", {"target.py": "one\n"}, Redactor())
        workspace.edit("target.py", "one\n", "one")
        diff = workspace.diff()["git_diff"]
        self.assertIn("-one\n+one\n", diff)
        self.assertIn("No newline at end of file", diff)

    def test_timeout_in_a_tool_is_logged_and_finishes_gracefully(self):
        run = self.run_agent([call("run_tests"), call("finish_task", summary="Done")],
                             verifier=TimeoutTool())
        self.assertTrue(any(e.get("error_code") == "test_timeout" for e in self.trace(run)))
        self.assertEqual(run["termination_reason"], "finish_claimed")
        self.assertFalse(run["verifier_passed"])

    def test_step_budget(self):
        run = self.run_agent([call("list_files")], config=Config(max_steps=1))
        self.assertEqual(run["termination_reason"], "step_budget")
        self.assertEqual(run["step_id"], 1)
        self.assertFalse(run["completion_claim"])

    def test_token_budget_prevents_late_edit(self):
        patch = call("edit_file", path="target.py", old=self.task.source, new=reference_source(self.task.task_id))
        reply = Reply(patch.message, {"input_tokens": 10, "output_tokens": 10, "total_tokens": 20})
        run = self.run_agent([reply], config=Config(max_tokens=15))
        self.assertEqual(run["termination_reason"], "token_budget")
        self.assertFalse(any(e["event"] == "tool_started" for e in self.trace(run)))

    def test_transient_provider_error_gets_a_single_retry(self):
        run = self.run_agent([
            ModelFailure("fixture_temporary", retryable=True),
            call("finish_task", summary="Done"),
        ])
        events = self.trace(run)
        self.assertEqual(sum(row["event"] == "model_error" for row in events), 1)
        self.assertEqual(events[-1]["step_id"], 1)

    def test_finish_claim_is_separate_from_acceptance(self):
        run = self.run_agent([call("finish_task", summary="All tests passed.")])
        self.assertTrue(run["completion_claim"])
        self.assertFalse(run["verifier_passed"])
        self.assertEqual(run["verification_result"]["total"], 5)

    def test_resume_does_not_repeat_edits(self):
        engine = Agent(self.task, MockModel(self.task), MockVerifier())
        paused = engine.run(self.root, pause_after=4)
        finished = engine.run(self.root, run_id=paused["run_id"], resume=True)
        events = self.trace(finished)
        self.assertTrue(finished["verifier_passed"])
        self.assertEqual(sum(row["event"] == "run_resumed" for row in events), 1)
        self.assertEqual(sum(row.get("tool_name") == "edit_file" and row["event"] == "tool_result"
                             and row["tool_result"]["ok"] for row in events), 1)
        with self.assertRaisesRegex(ValueError, "already finished"):
            engine.run(self.root, run_id=paused["run_id"], resume=True)

    def test_resume_refuses_uncertain_side_effect(self):
        engine = Agent(self.task, MockModel(self.task), MockVerifier())
        paused = engine.run(self.root, pause_after=3)
        events = self.trace(paused)
        next_row = dict(events[-1], sequence=len(events), event="tool_started", tool_name="edit_file")
        with (self.root / paused["run_id"] / "trajectory.jsonl").open("a") as handle:
            handle.write(json.dumps(next_row) + "\n")
        with self.assertRaisesRegex(ValueError, "Unsafe resume"):
            engine.run(self.root, run_id=paused["run_id"], resume=True)

    def test_environment_failure_is_recorded_without_model_call(self):
        run = self.run_agent([], verifier=Unavailable())
        self.assertEqual(run["termination_reason"], "environment_failure")
        self.assertEqual(run["verification_result"]["status"], "infrastructure_failure")
        self.assertEqual(run["step_id"], 0)

    def test_repeated_wrong_action_is_bounded(self):
        run = self.run_agent([call("bad"), call("bad"), call("bad")])
        self.assertEqual(run["termination_reason"], "repeated_action")

    def test_workspace_never_executes_model_text_in_mock_mode(self):
        marker = self.root / "do-not-create.txt"
        crafted = f'from pathlib import Path\nPath({str(marker)!r}).touch()\n'
        run = self.run_agent([call("edit_file", path="target.py", old=self.task.source, new=crafted),
                              call("run_tests"), call("finish_task", summary="Done")])
        self.assertEqual(run["verification_result"]["reason"], "workspace_not_a_known_fixture")
        self.assertFalse(marker.exists())

    def test_redaction_happens_before_logging_and_write(self):
        secret = "sk-" + "Q" * 32
        run = self.run_agent([call("edit_file", path="target.py", old=self.task.source, new=secret),
                              call("finish_task", summary=secret)])
        serialized = json.dumps(self.trace(run))
        self.assertNotIn(secret, serialized)
        self.assertIn("[REDACTED]", serialized)
        self.assertIn("sensitive_content", serialized)


if __name__ == "__main__":
    unittest.main()
