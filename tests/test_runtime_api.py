"""HTTP, persistence and evaluation acceptance tests; all providers are fixtures."""
import hashlib
import json
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from unittest import TestCase

from fastapi.testclient import TestClient

from railhub_runtime.api import create_app
from railhub_runtime.settings import Settings
from tests.test_runtime_core import FixtureKnowledge, final_response, tool_response


class ApiKnowledge(FixtureKnowledge):
    def status(self):
        return self.preflight()


class DialogModel:
    """Deterministic test double: explicitly injected, never selectable by HTTP."""
    def __init__(self, wrong=False):
        self.calls, self.wrong = 0, wrong
        self.requests = []

    async def respond(self, messages, tools, on_delta=None):
        self.calls += 1
        self.requests.append(messages)
        if any(m["role"] == "tool" for m in messages):
            text = "Ada Rail studies railway systems. [S1]" if not self.wrong else "Ada Rail paints bridges. [S1]"
            response = final_response(text)
        elif messages[-1].get("content") == "Hello":
            response = final_response("Hello. How can I help?")
        else:
            response = tool_response(f"fixture_call_{self.calls}")
        if on_delta and response["content"]:
            for part in [response["content"][:17], response["content"][17:]]:
                await on_delta(part)
        return response


def client_for(settings, **kwargs):
    return TestClient(create_app(settings, **kwargs), base_url="http://127.0.0.1:4000", client=("127.0.0.1", 50123))


def wait_for(client, path, field="status", terminal=("completed", "failed", "cancelled", "interrupted", "error")):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        response = client.get(path)
        if response.status_code != 200:
            raise AssertionError(response.text)
        value = response.json()
        if value[field] in terminal:
            return value
        time.sleep(0.025)
    raise AssertionError(f"Timed out waiting for {path}: {value}")


class RuntimeApiTests(TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.settings = Settings(repo_root=self.root, database_path=self.root / "runs.sqlite3",
                                 chroma_directory=self.root / "index", execution_mode="fixture", chat_model="fixture-good")

    def test_shared_run_id_idempotency_history_sse_cursor_and_rerun(self):
        model, knowledge = DialogModel(), ApiKnowledge()
        with client_for(self.settings, model=model, knowledge=knowledge) as client:
            body = {"input": "Who is Ada Rail?", "session_id": "s1", "idempotency_key": "first"}
            response = client.post("/api/runs", json=body)
            self.assertEqual(response.status_code, 202, response.text)
            rid = response.json()["run_id"]
            run = wait_for(client, f"/api/runs/{rid}")
            self.assertEqual(run["status"], "completed", run)
            self.assertEqual(run["evaluation_status"], "not_evaluated")
            self.assertIsNone(run["latest_evaluation"])
            self.assertTrue(run["evidence"][0]["cited"])
            self.assertTrue(run["evidence"][0]["used_in_context"])
            self.assertEqual(client.post("/api/runs", json=body).json()["run_id"], rid)
            self.assertEqual(client.post("/api/runs", json={**body, "input": "Changed"}).status_code, 409)
            events = client.get(f"/api/runs/{rid}/trace").json()["items"]
            self.assertEqual([e["seq"] for e in events], list(range(1, len(events) + 1)))
            stream = client.get(f"/api/runs/{rid}/events")
            self.assertIn(f"id: {rid}:{run['terminal_seq']}", stream.text)
            self.assertIn("event: run.completed", stream.text)
            resumed = client.get(f"/api/runs/{rid}/events?after_seq=3")
            replay = [json.loads(line[6:]) for line in resumed.text.splitlines() if line.startswith("data: ")]
            self.assertEqual(replay, events[3:])
            self.assertEqual(client.get(f"/api/runs/{rid}/events", headers={"Last-Event-ID": "other:1"}).status_code, 400)
            self.assertEqual(client.get(f"/api/runs/{rid}/events?after_seq=9999").status_code, 400)
            same = client.post("/v1/chat/completions", json=body).json()
            self.assertEqual(same["run_id"], rid)
            self.assertEqual(model.calls, 2, "History, replay and compatibility adapter must not call model again")
            self.assertEqual(knowledge.calls, 1)
            rerun = client.post(f"/api/runs/{rid}/rerun", json={"idempotency_key": "rerun-once"}).json()
            self.assertNotEqual(rerun["run_id"], rid)
            self.assertEqual(rerun["parent_run_id"], rid)
            wait_for(client, f"/api/runs/{rerun['run_id']}")
            self.assertEqual(client.get('/api/runs').json()["total"], 2)

    def test_legacy_stream_keeps_existing_newline_json_protocol(self):
        model = DialogModel()
        with client_for(self.settings, model=model, knowledge=ApiKnowledge()) as client:
            response = client.post("/v1/chat/completions", json={"input": "Who is Ada Rail?", "session_id": "legacy", "stream": True})
            self.assertEqual(response.status_code, 200)
            lines = [json.loads(line) for line in response.text.splitlines()]
            answer = "".join(line["choices"][0]["delta"].get("content", "") for line in lines)
            self.assertEqual(answer, "Ada Rail studies railway systems. [S1]")
            self.assertEqual(lines[-1]["choices"][0]["finish_reason"], "stop")
            self.assertTrue(all(line["run_id"] == lines[0]["run_id"] for line in lines))
            self.assertEqual(model.calls, 2)

    def test_queue_cancellation_and_all_planned_cases_exist_before_execution(self):
        with client_for(self.settings, model=DialogModel(), knowledge=ApiKnowledge(), start_worker=False) as client:
            run = client.post("/api/runs", json={"input": "Hello"}).json()
            self.assertEqual(run["status"], "queued")
            cancelled = client.post(f"/api/runs/{run['run_id']}/cancel").json()
            self.assertEqual(cancelled["status"], "cancelled")
            batch = client.post("/api/test-runs", json={"suite_id": "diagnostic-smoke", "idempotency_key": "plan"})
            self.assertEqual(batch.status_code, 202, batch.text)
            data = batch.json()
            self.assertEqual(data["planned_count"], 3)
            self.assertTrue(all(c["run_id"] is None and c["evaluation_id"] is None and c["score"] is None for c in data["results"]))
            self.assertEqual(data["summary"]["not_run"], 3)
            self.assertIsNone(data["summary"]["graded_case_pass_rate"])
            self.assertEqual(client.post("/api/test-runs", json={"suite_id": "diagnostic-smoke", "idempotency_key": "plan"}).json()["test_run_id"], data["test_run_id"])
            self.assertEqual(client.post("/api/test-runs", json={"suite_id": "railpaper-acceptance"}).status_code, 409)

    def test_real_missing_index_and_unconfigured_model_are_distinct_and_persisted(self):
        # Actual adapters; no model key, no index. This is genuine failure-path execution.
        live = replace(self.settings, execution_mode="live", chat_model="gpt-4o-mini")
        with client_for(live) as client:
            self.assertEqual(client.get("/health/live").status_code, 200)
            self.assertEqual(client.get("/health/ready").status_code, 503)
            self.assertFalse(live.chroma_directory.exists())
            question = client.post("/api/runs", json={"input": "Who is Professor Xiang Liu?"}).json()
            failed = wait_for(client, f"/api/runs/{question['run_id']}")
            self.assertEqual(failed["error"]["code"], "KNOWLEDGE_SOURCE_UNAVAILABLE")
            self.assertFalse(any(e["type"] == "model.started" for e in client.get(f"/api/runs/{question['run_id']}/trace").json()["items"]))
            greeting = client.post("/api/runs", json={"input": "Hello"}).json()
            result = wait_for(client, f"/api/runs/{greeting['run_id']}")
            self.assertEqual(result["error"]["code"], "MODEL_NOT_CONFIGURED")
            self.assertEqual(client.post("/v1/chat/completions", json={"input": "Hello"}).status_code, 503)
        with client_for(live, start_worker=False) as client:
            self.assertEqual(client.get(f"/api/runs/{question['run_id']}").json()["error"]["code"], "KNOWLEDGE_SOURCE_UNAVAILABLE")

    def test_checks_never_invent_accuracy_and_grader_failure_has_no_score(self):
        with client_for(self.settings, model=DialogModel(), knowledge=ApiKnowledge()) as client:
            rid = client.post("/api/runs", json={"input": "Who is Ada Rail?"}).json()["run_id"]
            wait_for(client, f"/api/runs/{rid}")
            eid = client.post(f"/api/runs/{rid}/evaluations").json()["evaluation_id"]
            evaluation = wait_for(client, f"/api/evaluations/{eid}")
            self.assertEqual(evaluation["status"], "completed")
            self.assertIsNone(evaluation["score"])
            self.assertIsNone(evaluation["passed"])
            self.assertTrue(next(c["passed"] for c in evaluation["checks"] if c["name"] == "citation_ids_exist"))
            def broken(*args):
                raise RuntimeError("Injected grader failure")
            client.app.state.service.evaluations.scorer = broken
            broken_id = client.post(f"/api/runs/{rid}/evaluations").json()["evaluation_id"]
            failed = wait_for(client, f"/api/evaluations/{broken_id}")
            self.assertEqual(failed["status"], "error")
            self.assertEqual(failed["error"]["code"], "GRADER_ERROR")
            self.assertIsNone(failed["score"])
            self.assertEqual(client.get(f"/api/runs/{rid}").json()["status"], "completed")

    def test_auth_input_and_upload_boundaries(self):
        with client_for(self.settings, model=DialogModel(), knowledge=ApiKnowledge(), start_worker=False) as client:
            self.assertEqual(client.post('/api/runs', json={"input": "Hello", "user_id": "admin"}).status_code, 422)
            self.assertEqual(client.post('/api/runs', json={"input": "Hello", "session_id": "../../secret"}).status_code, 422)
            self.assertEqual(client.post('/api/runs', json={"input": "Hello"}, headers={"Origin": "https://attacker.invalid"}).status_code, 403)
            self.assertEqual(client.get('/api/runs', headers={"Host": "attacker.invalid"}).status_code, 403)
            self.assertEqual(client.post('/api/files/input', files={"file": ("../../outside.txt", b"test")}).status_code, 400)
            accepted = client.post('/api/files/input', files={"file": ("approved.txt", b"fixture document")})
            self.assertEqual(accepted.status_code, 200)
            self.assertFalse(accepted.json()["indexed"])
            private = client.app.state.store.create_run("Private", owner="someone-else", settings_snapshot={})
            self.assertEqual(client.get('/api/runs/' + private["run_id"]).status_code, 404)

    def _suite(self, changed=False):
        text = "Fixture professor Ada Rail studies railway systems."
        return {"suite_id": "fixture-acceptance", "name": "Explicit fixture assertions", "dataset_version": "1", "execution_mode": "fixture",
                "cases": [{"case_id": "ada", "input": "Who is Ada Rail?" if not changed else "Describe Ada Rail.",
                           "rubric": {"type": "deterministic", "required_phrases": ["railway systems"], "require_citations": True,
                                      "expected_source_ids": ["fixture-source"], "annotation_note": "Synthetic fixture fact, not a railPaper acceptance result."},
                           "gold_evidence": [{"source_id": "fixture-source", "text": text, "content_hash": hashlib.sha256(text.encode()).hexdigest()}]}]}

    def test_batches_freeze_cases_and_compare_only_valid_matching_grades(self):
        folder = self.root / "local_state" / "test_suites"
        folder.mkdir(parents=True)
        path = folder / "fixture.json"
        path.write_text(json.dumps(self._suite()))
        with client_for(self.settings, model=DialogModel(), knowledge=ApiKnowledge()) as client:
            a = client.post('/api/test-runs', json={"suite_id": "fixture-acceptance"}).json()
            baseline = wait_for(client, '/api/test-runs/' + a["test_run_id"])
            self.assertEqual(baseline["summary"]["passed"], 1, baseline)
        candidate_settings = replace(self.settings, chat_model="fixture-bad")
        with client_for(candidate_settings, model=DialogModel(wrong=True), knowledge=ApiKnowledge()) as client:
            b = client.post('/api/test-runs', json={"suite_id": "fixture-acceptance"}).json()
            candidate = wait_for(client, '/api/test-runs/' + b["test_run_id"])
            self.assertEqual(candidate["summary"]["failed"], 1, candidate)
            comparison = client.get(f"/api/comparisons?baseline_id={a['test_run_id']}&candidate_id={b['test_run_id']}").json()
            self.assertEqual(comparison["summary"]["valid_pairs"], 1)
            self.assertEqual(comparison["summary"]["pass_to_fail"], 1)
            self.assertTrue(any(d["field"].endswith("chat_model") for d in comparison["condition_differences"]))
            path.write_text(json.dumps(self._suite(changed=True)))
            c = client.post('/api/test-runs', json={"suite_id": "fixture-acceptance"}).json()
            mismatch = client.get(f"/api/comparisons?baseline_id={a['test_run_id']}&candidate_id={c['test_run_id']}").json()
            self.assertFalse(mismatch["comparable"])
            self.assertEqual(mismatch["summary"]["valid_pairs"], 0)
            self.assertEqual(mismatch["summary"]["unmatched"], 1)
            frozen = client.get('/api/test-runs/' + a["test_run_id"]).json()
            self.assertEqual(frozen["results"][0]["input"], "Who is Ada Rail?")
