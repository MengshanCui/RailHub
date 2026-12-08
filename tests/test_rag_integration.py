"""Opt-in regression for the live application's local, synthetic data path."""
import importlib
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from unittest import TestCase, mock, skipUnless

FIXTURE_TEXT = "The synthetic Cedar platform has four tracks."


@skipUnless(os.environ.get("RAIL_RAG_REGRESSION") == "1",
            "Requires the RAG dependencies and a locally cached BGE model")
class RAGApplicationTests(TestCase):
    def test_original_chroma_rerank_json_and_stream_endpoints(self):
        import httpx
        from fastapi.testclient import TestClient
        from openai import OpenAI

        with TemporaryDirectory(prefix="rail-regression-") as scratch, mock.patch.dict(os.environ, {
            "OPENAI_API_KEY": "test-key",
            "OPENAI_API_BASE": "https://mock-provider.invalid/v1",
            "OPENAI_EMBEDDING_API_BASE": "https://mock-provider.invalid/v1",
            "OPENAI_EMBEDDING_API_KEY": "test-key",
            "CHROMADB_DIRECTORY": f"{scratch}/index",
            "CHROMADB_COLLECTION_NAME": "railhub_regression",
            "HF_HUB_OFFLINE": "1",
            "ANONYMIZED_TELEMETRY": "False",
        }):
            app = importlib.import_module("main")
            app.vectorstore._collection.add(
                ids=["cedar", "maple", "elm"],
                documents=[FIXTURE_TEXT, "A Maple station has a ticket hall.", "An Elm station has one siding."],
                embeddings=[[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]],
            )
            session_dir = Path(scratch) / "sessions"
            session_dir.mkdir()
            requests = []

            def provider(request):
                body = json.loads(request.content)
                requests.append(request.url.path)
                if request.url.path.endswith("/embeddings"):
                    return httpx.Response(200, json={"object": "list", "model": body["model"], "data": [
                        {"object": "embedding", "index": 0, "embedding": [1.0, 0.0, 0.0]},
                    ]})
                self.assertTrue(request.url.path.endswith("/chat/completions"))
                self.assertIn(FIXTURE_TEXT, json.dumps(body["messages"]))
                return httpx.Response(200, json={
                    "id": "rail-regression", "object": "chat.completion", "created": 0, "model": body["model"],
                    "choices": [{"index": 0, "message": {"role": "assistant", "content": FIXTURE_TEXT},
                                 "finish_reason": "stop"}],
                })

            with httpx.Client(transport=httpx.MockTransport(provider)) as transport:
                client = OpenAI(api_key="test-key", http_client=transport, max_retries=0)
                with (mock.patch.object(app.model, "client", client.chat.completions),
                      mock.patch.object(app.embeddings, "client", client.embeddings),
                      mock.patch.object(app, "SESSION_MEMORY_DIR", str(session_dir)),
                      TestClient(app.app) as test_client):
                    params = {"input": "How many tracks does the Cedar platform have?",
                              "session_id": "regression-fixture"}
                    answer = test_client.post("/v1/chat/completions", json=params)
                    self.assertEqual(answer.status_code, 200, answer.text)
                    self.assertEqual(answer.json()["message"], FIXTURE_TEXT)
                    stream = test_client.post("/v1/chat/completions", json={**params, "stream": True})
                    self.assertEqual(stream.status_code, 200, stream.text)
                    self.assertTrue(stream.headers["content-type"].startswith("text/event-stream"))
                    lines = [json.loads(line) for line in stream.text.splitlines()]
                    self.assertIn(FIXTURE_TEXT, lines[0]["choices"][0]["delta"]["content"])
                    self.assertEqual(lines[-1]["choices"][0]["finish_reason"], "stop")
                    self.assertTrue((session_dir / "regression-fixture.json").is_file())
                    self.assertEqual(requests.count("/v1/embeddings"), 2)
                    self.assertEqual(requests.count("/v1/chat/completions"), 2)

                    if app.frontend_index.is_file():
                        for path in ("/", "/news", "/research", "/members", "/teaching", "/publications",
                                     "/resources", "/chat"):
                            response = test_client.get(path)
                            self.assertEqual(response.status_code, 200, path)
                            self.assertIn("RailHub | Rutgers Rail Program", response.text)
                        assets = re.findall(r'(?:src|href)="(/assets/[^"]+)"', response.text)
                        self.assertGreaterEqual(len(assets), 2)
                        for asset in assets:
                            self.assertEqual(test_client.get(asset).status_code, 200)
                    self.assertEqual(test_client.get("/unmatched").status_code, 404)
                    self.assertEqual(test_client.get("/v1/chat/completions").status_code, 405)
