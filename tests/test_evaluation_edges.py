"""Focused regressions for immutable grading inputs and honest partial reports.

All runs and labelled cases in this module are explicit local fixtures.  No
model, network, or production knowledge corpus is used by these checks.
"""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from railhub_runtime.evaluation import EvaluationService
from railhub_runtime.settings import Settings
from railhub_runtime.store import Store


class EvaluationEdges(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.settings = Settings(repo_root=self.root, database_path=self.root / "runtime.sqlite3",
                                 chroma_directory=self.root / "unused-index", execution_mode="fixture")
        self.store = Store(self.settings.database_path)
        self.service = EvaluationService(self.store, self.settings, self.create_run)
        self.suites_dir = self.root / "local_state" / "test_suites"
        self.suites_dir.mkdir(parents=True)

    async def asyncTearDown(self):
        await self.service.stop()
        self.temp.cleanup()

    def create_run(self, input="Fixture question", **kwargs):
        return self.store.create_run(input, settings_snapshot=self.settings.public_snapshot(),
                                     execution_mode="fixture", **kwargs)

    def finish(self, run_id, *, failed=False):
        self.store.claim_run(run_id)
        return self.store.finish_run(run_id, "failed" if failed else "completed",
            outcome=None if failed else "answered", answer=None if failed else "Fixture answer",
            error={"code": "FIXTURE_READ_FAILED", "message": "Injected fixture failure"} if failed else None)

    async def test_queued_grade_keeps_original_interrupted_attempt_after_resume(self):
        run = self.create_run(session_id="resume-fixture")
        self.store.claim_run(run["run_id"])
        self.store.save_checkpoint(run["run_id"], {"fixture_checkpoint": True})
        original = self.store.finish_run(run["run_id"], "interrupted")
        evaluation = self.service.create_evaluation(run["run_id"])
        self.assertEqual(evaluation["status"], "queued")
        self.assertEqual(evaluation["evaluated_terminal_seq"], original["terminal_seq"])
        self.store.resume_run(run["run_id"], self.settings.public_snapshot())
        current = self.finish(run["run_id"])
        self.assertGreater(current["terminal_seq"], original["terminal_seq"])

        await self.service.tick()
        result = self.service.get_evaluation(evaluation["evaluation_id"])
        checks = {check["name"]: check for check in result["checks"]}
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["evaluated_run_status"], "interrupted")
        self.assertEqual(result["evaluated_terminal_seq"], original["terminal_seq"])
        self.assertTrue(checks["terminal_event_matches_state"]["passed"])
        self.assertEqual(checks["terminal_event_matches_state"]["detail"]["status"], "interrupted")
        self.assertFalse(checks["execution_completed"]["passed"])
        self.assertIsNone(result["score"])
        self.assertIsNone(result["passed"])
        self.assertEqual(self.store.get_run(run["run_id"])["status"], "completed")

    async def test_stale_grader_errors_without_scoring_and_keeps_batch_cases_unstarted(self):
        run = self.create_run()
        self.finish(run["run_id"])
        evaluation = self.service.create_evaluation(run["run_id"])
        batch = self.service.create_batch("diagnostic-smoke")
        scorer = Mock(side_effect=AssertionError("A stale grader must never execute"))
        self.service.scorer = scorer
        with self.store.connection() as db:
            db.execute("UPDATE eval_evaluations SET grader_version='obsolete-fixture-grader' WHERE evaluation_id=?",
                       (evaluation["evaluation_id"],))
            db.execute("UPDATE eval_test_runs SET grader_version='obsolete-fixture-grader' WHERE test_run_id=?",
                       (batch["test_run_id"],))
        await self.service.tick()
        result = self.service.get_evaluation(evaluation["evaluation_id"])
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["error"]["code"], "GRADER_VERSION_CHANGED")
        self.assertIsNone(result["score"])
        self.assertIsNone(result["passed"])
        scorer.assert_not_called()
        unchanged = self.service.get_batch(batch["test_run_id"])
        self.assertEqual(unchanged["status"], "interrupted")
        self.assertEqual(unchanged["summary"]["not_run"], unchanged["planned_count"])
        self.assertTrue(all(item["run_id"] is None and item["evaluation_id"] is None for item in unchanged["results"]))

    async def test_malformed_local_suites_are_unavailable_instead_of_breaking_listing(self):
        cases = {
            "bad-rubric": {"case_id": "one", "input": "Fixture", "rubric": None},
            "bad-case-id": {"case_id": 42, "input": "Fixture", "rubric": {"type": "mechanical"}},
            "bad-phrases": {"case_id": "one", "input": "Fixture", "rubric": {
                "type": "deterministic", "required_phrases": "not-an-array", "annotation_note": "Fixture only"}},
        }
        for suite_id, case in cases.items():
            manifest = {"suite_id": suite_id, "dataset_version": "1", "execution_mode": "fixture", "cases": [case]}
            (self.suites_dir / f"{suite_id}.json").write_text(json.dumps(manifest))
        suites = {item["suite_id"]: item for item in self.service.suites()}
        self.assertTrue(suites["diagnostic-smoke"]["available"])
        for suite_id in cases:
            self.assertFalse(suites[suite_id]["available"])
            self.assertTrue(suites[suite_id]["unavailable_reason"])
            self.assertEqual(suites[suite_id]["cases"], [])

    async def test_partial_batch_retains_planned_items_and_labels_conditional_pass_rate(self):
        manifest = {"suite_id": "partial-fixture", "dataset_version": "1", "execution_mode": "fixture",
            "cases": [{"case_id": f"case-{i}", "input": f"Fixture question {i}", "rubric": {
                "type": "deterministic", "expected_outcome": "answered", "annotation_note": "Explicit synthetic fixture"}}
                for i in range(3)]}
        path = self.suites_dir / "partial-fixture.json"
        path.write_text(json.dumps(manifest))
        batch = self.service.create_batch("partial-fixture")
        batch_id = batch["test_run_id"]
        self.assertEqual(batch["summary"]["not_run"], 3)
        self.assertIsNone(batch["summary"]["graded_case_pass_rate"])

        # Editing the source file must not edit a previously accepted batch plan.
        path.write_text(json.dumps({**manifest, "dataset_version": "2", "cases": manifest["cases"][:1]}))
        self.assertEqual(self.service.get_batch(batch_id)["planned_count"], 3)
        self.assertEqual(self.service.get_batch(batch_id)["dataset_version"], "1")

        await self.service.tick()  # Queue case 0.
        current = self.service.get_batch(batch_id)
        self.finish(current["results"][0]["run_id"])
        await self.service.tick()  # Queue grade 0.
        await self.service.tick()  # Grade 0 and queue case 1.
        current = self.service.get_batch(batch_id)
        self.finish(current["results"][1]["run_id"], failed=True)
        await self.service.tick()  # Queue diagnostic grade 1.
        with self.store.connection() as db:
            db.execute("UPDATE eval_test_runs SET status='interrupted' WHERE test_run_id=?", (batch_id,))
        await self.service.tick()  # Grade case 1, retaining unstarted case 2.

        partial = self.service.get_batch(batch_id)
        summary = partial["summary"]
        self.assertEqual(summary["passed"], 1)
        self.assertEqual(summary["execution_failed"], 1)
        self.assertEqual(summary["not_run"], 1)
        self.assertEqual(summary["graded_count"], 1)
        self.assertEqual(summary["planned_count"], 3)
        self.assertEqual(summary["graded_case_pass_rate"], 1)
        self.assertEqual(summary["grading_coverage"], 1 / 3)
        self.assertEqual(summary["known_passes_of_planned"], {"numerator": 1, "denominator": 3})
        self.assertNotIn("task_success_rate", summary, "A conditional rubric rate must not be presented as full task success")
        missing = partial["results"][2]
        self.assertEqual(missing["status"], "not_run")
        self.assertIsNone(missing["run_id"])
        self.assertIsNone(missing["evaluation_id"])
        self.assertIsNone(missing["score"])
        self.assertIsNone(missing["passed"])
        self.assertIsNone(partial["results"][1]["score"], "Execution failure is not an invented answer grade")


if __name__ == "__main__":
    unittest.main()
