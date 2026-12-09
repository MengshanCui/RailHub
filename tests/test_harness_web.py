"""Exercise the local RailHub workbench API with the actual Mock runner."""

import importlib.util
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock, skipUnless


@skipUnless(importlib.util.find_spec("fastapi") and importlib.util.find_spec("httpx"),
            "Requires RailHub web dependencies")
class HarnessWebTests(TestCase):
    def setUp(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from agent_harness.web import create_harness_router

        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.runs = Path(folder.name) / "runs"
        app = FastAPI()
        app.include_router(create_harness_router(self.runs))
        self.client = TestClient(app, base_url="http://127.0.0.1:4000", client=("127.0.0.1", 50100))
        self.addCleanup(self.client.close)

    def test_select_run_and_reopen_the_recorded_result(self):
        tasks = self.client.get("/api/harness/tasks").json()
        self.assertEqual(len(tasks), 3)
        self.assertEqual(self.client.get("/api/harness/runs").json(), [])
        response = self.client.post("/api/harness/runs", json={"task_id": "chunk-budget"})
        self.assertEqual(response.status_code, 201, response.text)
        result = response.json()
        self.assertTrue(result["run"]["verifier_passed"])
        self.assertEqual(result["verification"]["passed_count"], 5)
        self.assertIn("invalid_arguments", [step["error_code"] for step in result["steps"]])
        self.assertIn("--- a/target.py", result["diff"])
        run_id = result["run"]["run_id"]
        self.assertEqual(self.client.get(f"/api/harness/runs/{run_id}").json(), result)
        self.assertEqual(self.client.get("/api/harness/runs").json(), [result["run"]])

    def test_generic_feedback_displays_a_failed_run(self):
        response = self.client.post("/api/harness/runs", json={"task_id": "chunk-budget", "feedback": "generic"})
        self.assertEqual(response.status_code, 201)
        self.assertFalse(response.json()["run"]["verifier_passed"])
        self.assertEqual(response.json()["diff"], "")

    def test_rejects_provider_input_and_cross_origin_runs(self):
        base = {"task_id": "chunk-budget"}
        with mock.patch.dict(os.environ, {"HARNESS_OPENAI_API_KEY": ""}):
            self.assertFalse(self.client.get("/api/harness/provider").json()["configured"])
            self.assertEqual(self.client.post("/api/harness/runs", json={**base, "source": "provider"}).status_code, 503)
        self.assertEqual(self.client.post("/api/harness/runs", json={"task_id": "unknown"}).status_code, 422)
        response = self.client.post("/api/harness/runs", json=base, headers={"Origin": "http://example.com"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.client.get("/api/harness/runs/unknown").status_code, 404)
        self.assertFalse(self.runs.exists())

    @skipUnless(importlib.util.find_spec("openai"), "Requires the OpenAI SDK")
    def test_paid_run_stops_before_model_call_when_docker_is_unavailable(self):
        from agent_harness.tools import ToolError

        unavailable = ToolError("environment_unavailable", "Docker unavailable for the test")
        with (mock.patch.dict(os.environ, {"HARNESS_OPENAI_API_KEY": "synthetic-key"}),
              mock.patch("benchmark.verifier.DockerVerifier.preflight", side_effect=unavailable),
              mock.patch("agent_harness.model_interface.OpenAIModel.respond") as respond):
            self.assertEqual(self.client.get("/api/harness/provider").json(), {
                "configured": True, "model": "gpt-4o-mini",
            })
            response = self.client.post("/api/harness/runs", json={"task_id": "chunk-budget", "source": "provider"})
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.json()["source"], "provider")
        self.assertEqual(response.json()["run"]["termination_reason"], "environment_failure")
        respond.assert_not_called()

    def test_existing_application_mounts_harness_without_model_credentials(self):
        from fastapi.testclient import TestClient

        app_path = Path(__file__).resolve().parents[1] / "main.py"
        spec = importlib.util.spec_from_file_location("railhub_keyless_test", app_path)
        module = importlib.util.module_from_spec(spec)
        with TemporaryDirectory() as isolated, mock.patch.dict(os.environ, {
            "OPENAI_API_KEY": "", "RAILHUB_RUNTIME_DB": str(Path(isolated) / "runs.sqlite3"),
            "CHROMADB_DIRECTORY": str(Path(isolated) / "missing-index"),
        }):
            spec.loader.exec_module(module)
            with TestClient(module.app, base_url="http://127.0.0.1:4000", client=("127.0.0.1", 50100)) as client:
                if module.frontend_index.is_file():
                    response = client.get("/harness")
                    self.assertEqual(response.status_code, 200)
                    self.assertIn("RailHub | Rutgers Rail Program", response.text)
                self.assertEqual(client.get("/api/harness/tasks").status_code, 200)
                answer = client.post("/v1/chat/completions", json={"input": "Test", "session_id": "keyless-test"})
                self.assertEqual(answer.status_code, 503)
