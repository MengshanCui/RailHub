"""Opt-in real local BGE/Chroma regression over explicitly synthetic evidence.

No paid provider or private corpus is used. This validates the configured
application boundary, not production retrieval quality or a real person answer.
"""
import importlib.metadata
import inspect
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from unittest import TestCase, mock, skipUnless

FIXTURE_TEXT = "The synthetic Cedar platform has four tracks."


@skipUnless(os.environ.get("RAIL_RAG_REGRESSION") == "1",
            "Opt in with RAIL_RAG_REGRESSION=1; requires Chroma and a complete local BGE model")
class RAGApplicationTests(TestCase):
    def test_verified_chroma_actual_bge_json_and_stream_endpoints(self):
        from mainReranker import reranker_readiness
        reranker_model = os.environ.get("RAG_RERANKER_MODEL", "BAAI/bge-reranker-large")
        prerequisites = reranker_readiness(reranker_model)
        if not prerequisites["ready"]:
            self.skipTest("Real BGE regression unavailable: " + prerequisites["status"])
        try:
            importlib.metadata.version("chromadb")
        except importlib.metadata.PackageNotFoundError:
            self.skipTest("The pinned Chroma dependency is not installed")

        from fastapi.testclient import TestClient
        from railhub_runtime.api import create_app
        from railhub_runtime.knowledge import KnowledgeService
        from railhub_runtime.settings import Settings
        from vectorSaveTest import MyVectorDBConnector

        class FixtureToolModel:
            """Exercise genuine runtime tool dispatch with an explicit test model."""
            async def respond(inner, messages, tools, on_delta=None):
                last_user = max(i for i, msg in enumerate(messages) if msg["role"] == "user")
                observations = [msg for msg in messages[last_user + 1:] if msg["role"] == "tool"]
                if not observations:
                    self.assertIn("search_rail_docs", [tool["function"]["name"] for tool in tools])
                    return {"content": "", "tool_calls": [{"id": "fixture_search", "name": "search_rail_docs",
                            "arguments": {"query": "How many tracks does the Cedar platform have?", "top_k": 3}}],
                            "usage": {}, "model": "explicit-fixture-tool-model"}
                records = json.loads(observations[-1]["content"])["data"]
                match = next(row for row in records if row["text"] == FIXTURE_TEXT)
                self.assertIsInstance(match["rerank_score"], float)
                content = f"OUTCOME: answered\n{FIXTURE_TEXT} [{match['citation_id']}]"
                if on_delta is not None:
                    for chunk in ("OUTCOME: answered\n", content.split("\n", 1)[1]):
                        emitted = on_delta(chunk)
                        if inspect.isawaitable(emitted):
                            await emitted
                return {"content": content, "tool_calls": [], "usage": {}, "model": "explicit-fixture-tool-model"}

        root = Path(__file__).resolve().parents[1]
        with TemporaryDirectory(prefix="rail-regression-") as scratch, \
             mock.patch.dict(os.environ, {"HF_HUB_OFFLINE": "1"}), \
             mock.patch("socket.socket.connect", side_effect=AssertionError("Offline BGE regression cannot use network")) as network:
            settings = Settings(repo_root=root, database_path=Path(scratch) / "runs.sqlite3",
                                chroma_directory=Path(scratch) / "index", collection_name="railhub_regression",
                                chat_api_key="fixture-only", chat_model="explicit-fixture-tool-model",
                                embedding_api_key="fixture-only", embedding_model="explicit-fixture-embedding",
                                embedding_api_base="https://fixture.invalid/v1", embedding_dimension=3,
                                reranker_enabled=True, reranker_model=reranker_model, execution_mode="fixture",
                                run_timeout_seconds=300, tool_timeout_seconds=180)
            documents = [FIXTURE_TEXT, "A synthetic Maple station has a ticket hall.", "An artificial Elm station has one siding."]
            def embedding(settings, texts, *, query=False):
                return [[1.0, 0.0, 0.0] if "Cedar" in text else
                        [0.0, 1.0, 0.0] if "Maple" in text else [0.0, 0.0, 1.0] for text in texts]
            with mock.patch("vectorSaveTest.embed_texts", side_effect=embedding):
                connector = MyVectorDBConnector(settings.collection_name, settings=settings)
                connector.add_documents(documents, [{"source_id": name, "title": name} for name in ("cedar", "maple", "elm")])
            self.addCleanup(connector._client._system.stop)
            knowledge = KnowledgeService(settings)
            self.assertTrue(knowledge.status()["ready"], knowledge.status())
            application = create_app(settings, model=FixtureToolModel(), knowledge=knowledge)
            with mock.patch("railhub_runtime.knowledge.embed_texts", side_effect=embedding) as embed, \
                 TestClient(application, base_url="http://127.0.0.1:4000", client=("127.0.0.1", 50123)) as client:
                params = {"input": "How many tracks does the Cedar platform have?", "session_id": "regression-fixture"}
                answer = client.post("/v1/chat/completions", json=params)
                self.assertEqual(answer.status_code, 200, answer.text)
                self.assertIn(FIXTURE_TEXT, answer.json()["message"])
                self.assertEqual(answer.json()["outcome"], "answered")
                self.assertTrue(answer.json()["citations"])
                first_id = answer.json()["run_id"]
                stream = client.post("/v1/chat/completions", json={**params, "stream": True})
                self.assertEqual(stream.status_code, 200, stream.text)
                self.assertTrue(stream.headers["content-type"].startswith("text/event-stream"))
                packets = [json.loads(line) for line in stream.text.splitlines() if line]
                streamed_text = "".join(packet.get("choices", [{}])[0].get("delta", {}).get("content", "") for packet in packets)
                self.assertIn(FIXTURE_TEXT, streamed_text)
                self.assertNotIn("OUTCOME:", streamed_text)
                self.assertEqual(packets[-1]["choices"][0]["finish_reason"], "stop")
                second_id = packets[-1]["run_id"]
                self.assertNotEqual(first_id, second_id)
                self.assertEqual(embed.call_count, 2)
                for run_id in (first_id, second_id):
                    detail = client.get(f"/api/runs/{run_id}").json()
                    self.assertEqual(detail["status"], "completed")
                    self.assertEqual(detail["execution_mode"], "fixture")
                    events = client.get(f"/api/runs/{run_id}/trace").json()["items"]
                    kinds = [event["type"] for event in events]
                    self.assertIn("retrieval.completed", kinds)
                    self.assertIn("rerank.started", kinds)
                    self.assertIn("rerank.completed", kinds)
                    self.assertIn("run.completed", kinds)
                self.assertTrue(settings.database_path.is_file())
                if (root / "frontend" / "dist" / "index.html").is_file():
                    for path in ("/", "/news", "/research", "/members", "/teaching", "/publications", "/resources", "/chat", "/harness"):
                        response = client.get(path)
                        self.assertEqual(response.status_code, 200, path)
                        self.assertIn('<div id="root">', response.text)
                    assets = re.findall(r'(?:src|href)="(/assets/[^"]+)"', response.text)
                    self.assertGreaterEqual(len(assets), 2)
                    for asset in assets:
                        self.assertEqual(client.get(asset).status_code, 200)
                self.assertEqual(client.get("/unmatched").status_code, 404)
                self.assertEqual(client.get("/v1/chat/completions").status_code, 405)
            network.assert_not_called()
