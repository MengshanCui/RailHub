import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from agent_harness.agent import Agent, Config
from agent_harness.trajectory import read_events
from benchmark.evaluator import diagnose, grouped
from benchmark.mock_model import MockModel
from benchmark.reference import reference_source
from benchmark.rollout import RolloutEnvironment, reward
from benchmark.runner import failed_matrix, run_batch
from benchmark.tasks import TASK_IDS, load_task
from benchmark.verifier import MockVerifier, _trusted_mock_results
from data_pipeline.pipeline import build_dataset, canonical_calls, validate


class EvaluationTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_all_benchmark_tasks_falsify_originals_and_keep_regression_cases(self):
        for task_id in TASK_IDS:
            with self.subTest(task=task_id):
                old = _trusted_mock_results(task_id, "baseline", False)
                new = _trusted_mock_results(task_id, "reference", False)
                self.assertFalse(old["passed"])
                self.assertFalse(old["regression_failures"])
                self.assertTrue(new["passed"])
                self.assertGreater(new["total"], 2)
                self.assertLess(_trusted_mock_results(task_id, "reference", True)["total"], new["total"])

    def test_dataset_validation_deduplication_and_provenance(self):
        task = load_task("embedding-batch")
        raw = self.root / "raw"
        for mode in ("generic", "actionable", "actionable"):
            Agent(task, MockModel(task), MockVerifier(), Config(feedback=mode)).run(raw)
        damaged = raw / "damaged"
        damaged.mkdir()
        broken = damaged / "trajectory.jsonl"
        broken.write_text('{"event":"run_started"}\n')
        report = build_dataset(raw, self.root / "demo", include_mock=True)
        self.assertEqual(report["normalized_runs"], 2)
        self.assertEqual(report["candidate_sft_rows"], 1)
        self.assertEqual(report["candidate_dpo_rows"], 1)
        self.assertEqual(report["classes"]["Invalid / Corrupted Data"]["count"], 1)
        self.assertEqual(report["reasons"]["duplicate_observed_trace"], 1)
        self.assertEqual(broken.read_text(), '{"event":"run_started"}\n')
        pair = json.loads((self.root / "demo" / "dpo.jsonl").read_text())
        self.assertEqual(pair["source"], "mock")
        self.assertTrue(pair["failed_check_ids"])
        sample = json.loads((self.root / "demo" / "sft.jsonl").read_text())
        masked = [row for row in sample["messages"] if row.get("weight") == 0]
        self.assertEqual(len(masked), 1)
        self.assertEqual(masked[0]["tool_calls"][0]["function"]["name"], "edit_file")
        default = build_dataset(raw, self.root / "default")
        self.assertEqual(default["candidate_sft_rows"], 0)
        self.assertEqual(default["candidate_dpo_rows"], 0)

    def test_missing_tool_event_or_forged_status_marked_invalid(self):
        task = load_task("rerank-duplicate")
        result = Agent(task,MockModel(task),MockVerifier()).run(self.root)
        trace = read_events(self.root / result["run_id"] / "trajectory.jsonl")
        self.assertIsNone(validate(trace))
        trace.remove(next(row for row in trace if row["event"] == "tool_result"))
        for seq, row in enumerate(trace):
            row["sequence"] = seq
        self.assertIsNotNone(validate(trace))
        trace[-1]["verification_result"]["authority"] = "sandbox"
        self.assertEqual(validate(trace), "verification_authority_mismatch")

    def test_provider_ids_do_not_change_fingerprint_content(self):
        def transcript(tool_id):
            return [
                {"role": "assistant", "tool_calls": [{"id": tool_id, "function": {"name": "list_files"}}]},
                {"role": "tool", "tool_call_id": tool_id, "content": "{}"},
            ]
        self.assertEqual(canonical_calls(transcript("a")), canonical_calls(transcript("b")))

    def test_resume_trace_is_accepted(self):
        task = load_task("embedding-batch")
        engine = Agent(task, MockModel(task), MockVerifier())
        paused = engine.run(self.root, pause_after=4)
        engine.run(self.root, run_id=paused["run_id"], resume=True)
        trace = read_events(self.root / paused["run_id"] / "trajectory.jsonl")
        self.assertIsNone(validate(trace))

    def test_batch_control_first_failure_and_retry(self):
        matrix = [(task, "mock", "scripted-rail-fixture", feedback)
                  for task in TASK_IDS for feedback in ("generic", "actionable")]
        report = run_batch(self.root / "exp", matrix, workers=2)
        self.assertEqual(report["runs_recorded"], 6)
        rates = {group["feedback"]: group["task_success_rate"] for group in report["groups"]}
        self.assertEqual(rates, {"generic": 0, "actionable": 1})
        self.assertEqual(len(failed_matrix(report)), 3)
        traces = [read_events(path) for path in (self.root / "exp" / "runs").glob("*/trajectory.jsonl")]
        self.assertEqual(len(grouped(traces)), 2)
        self.assertTrue(all(diagnose(trace)["first_observed_issue"]["category"] == "invalid_tool_arguments"
                            for trace in traces))

    def test_rollout_uses_verification_for_reward(self):
        task = load_task("embedding-batch")
        interface = RolloutEnvironment(task, MockVerifier(), self.root)
        interface.reset()
        baseline = interface.step("finish_task", {"summary": "Claim"})
        self.assertEqual(baseline["reward"], 0)
        interface.reset()
        edit = interface.step("edit_file", {"path": "target.py", "old": task.source,
                                            "new": reference_source(task.task_id)})
        self.assertFalse(edit["done"])
        self.assertEqual(interface.step("finish_task", {"summary": "Ready"})["reward"], 1)
        self.assertEqual(reward({"status": "valid_failure", "passed": False, "regression_failures": ["a"]}), -1)


if __name__ == "__main__":
    unittest.main()
