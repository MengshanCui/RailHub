"""Offline fixture tests. Synthetic text/vectors never establish live RAG quality."""
from dataclasses import replace
import importlib.metadata
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from railhub_runtime.contracts import HarnessError
from railhub_runtime.knowledge import KnowledgeService, MANIFEST_METADATA_KEY, inspect_index
from railhub_runtime.model import ModelAdapter
from railhub_runtime.settings import Settings, canonical_hash


class IndexFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.settings = Settings(repo_root=root, database_path=root / "runtime.sqlite3",
                                 chroma_directory=root / "index", collection_name="fixture_corpus",
                                 embedding_model="fixture-embedder", embedding_dimension=3,
                                 embedding_api_key="fixture-not-a-real-key", chat_api_key="fixture-not-a-real-key",
                                 reranker_enabled=False, execution_mode="fixture")
        self.service = KnowledgeService(self.settings)
        version = patch("railhub_runtime.knowledge.importlib.metadata.version", return_value="0.5.5")
        version.start()
        self.addCleanup(version.stop)

    def make_index(self, docs=None, *, manifest=True):
        docs = [("c1", "Fixture text about railway testing.", "fixture-source")] if docs is None else docs
        self.settings.chroma_directory.mkdir()
        path = self.settings.chroma_directory / "chroma.sqlite3"
        with sqlite3.connect(path) as con:
            con.executescript("""
              CREATE TABLE collections(id TEXT PRIMARY KEY, name TEXT, dimension INTEGER);
              CREATE TABLE segments(id TEXT PRIMARY KEY, scope TEXT, collection TEXT);
              CREATE TABLE embeddings(id INTEGER PRIMARY KEY, segment_id TEXT, embedding_id TEXT);
              CREATE TABLE embedding_metadata(id INTEGER, key TEXT, string_value TEXT, int_value INTEGER, float_value REAL, bool_value INTEGER);
              CREATE TABLE collection_metadata(collection_id TEXT, key TEXT, str_value TEXT, int_value INTEGER, float_value REAL, bool_value INTEGER);
              INSERT INTO collections VALUES('collection-fixture','fixture_corpus',3);
              INSERT INTO segments VALUES('metadata-fixture','METADATA','collection-fixture');
            """)
            for num, (cid, text, source) in enumerate(docs, 1):
                con.execute("INSERT INTO embeddings VALUES(?, 'metadata-fixture', ?)", (num, cid))
                con.executemany("INSERT INTO embedding_metadata(id,key,string_value) VALUES(?,?,?)",
                                [(num, "chroma:document", text), (num, "source_id", source), (num, "title", "Fixture source")])
        if manifest and docs:
            self.bind_manifest()
        return path

    def bind_manifest(self):
        inspected = inspect_index(self.settings)
        manifest = {"schema_version": 1, "created_by": "explicit_test_fixture", "chroma_version": "0.5.5", "execution_mode": "fixture",
                    "embedding": self.settings.embedding_identity(), "index": inspected["binding"]}
        self.settings.manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        with sqlite3.connect(self.settings.chroma_directory / "chroma.sqlite3") as con:
            con.execute("DELETE FROM collection_metadata WHERE key=?", (MANIFEST_METADATA_KEY,))
            con.execute("INSERT INTO collection_metadata(collection_id,key,str_value) VALUES(?,?,?)",
                        ("collection-fixture", MANIFEST_METADATA_KEY, canonical_hash(manifest)))
        return manifest

    def test_missing_index_is_not_created(self):
        result = self.service.status()
        self.assertEqual(result["error"]["code"], "KNOWLEDGE_SOURCE_UNAVAILABLE")
        self.assertFalse(self.settings.chroma_directory.exists())

    def test_unknown_collection_does_not_create_one(self):
        self.make_index()
        other = KnowledgeService(replace(self.settings, collection_name="missing"))
        self.assertEqual(other.status()["error"]["code"], "COLLECTION_NOT_FOUND")
        with sqlite3.connect(self.settings.chroma_directory / "chroma.sqlite3") as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM collections").fetchone()[0], 1)

    def test_empty_collection_is_explicit_before_credentials_or_manifest(self):
        self.make_index([])
        service = KnowledgeService(replace(self.settings, embedding_api_key=""))
        result = service.status()
        self.assertEqual(result["collection_count"], 0)
        self.assertEqual(result["error"]["code"], "KNOWLEDGE_BASE_EMPTY")

    def test_nonempty_unknown_origin_cannot_attest_current_settings(self):
        path = self.make_index(manifest=False)
        before = path.read_bytes()
        self.assertEqual(self.service.status()["error"]["code"], "EMBEDDING_IDENTITY_UNVERIFIED")
        self.assertEqual(path.read_bytes(), before)
        self.assertFalse(self.settings.manifest_path.exists())

    def test_same_dimension_different_model_is_mismatch(self):
        self.make_index()
        service = KnowledgeService(replace(self.settings, embedding_model="another-model"))
        self.assertEqual(service.status()["error"]["code"], "EMBEDDING_MISMATCH")

    def test_fixture_index_cannot_become_a_live_success(self):
        self.make_index()
        service = KnowledgeService(replace(self.settings, execution_mode="live"))
        self.assertEqual(service.status()["error"]["code"], "EXECUTION_MODE_MISMATCH")

    def test_unsigned_or_changed_manifest_fails_closed(self):
        self.make_index()
        manifest = json.loads(self.settings.manifest_path.read_text())
        manifest["embedding"]["model"] = "altered"
        self.settings.manifest_path.write_text(json.dumps(manifest))
        self.assertEqual(self.service.status()["error"]["code"], "EMBEDDING_IDENTITY_UNVERIFIED")

    def test_corpus_change_invalidates_manifest(self):
        path = self.make_index()
        with sqlite3.connect(path) as con:
            con.execute("UPDATE embedding_metadata SET string_value='changed' WHERE key='chroma:document'")
        self.assertEqual(self.service.status()["error"]["code"], "EMBEDDING_IDENTITY_UNVERIFIED")

    def test_read_returns_bounded_actual_evidence(self):
        self.make_index()
        result = self.service.read_document("fixture-source", chunk_id="c1", max_chars=12)
        self.assertEqual(result["data"][0]["text"], "Fixture text")
        self.assertEqual(result["data"][0]["chunk_id"], "c1")
        self.assertTrue(result["truncated"])
        self.assertNotEqual(result["data"][0]["content_hash"], result["data"][0]["document_content_hash"])
        with self.assertRaises(HarnessError) as raised:
            self.service.read_document("../../outside-index")
        self.assertEqual(raised.exception.code, "DOCUMENT_NOT_FOUND")

    def test_incompatible_chroma_does_not_open_or_migrate(self):
        path = self.make_index()
        before = path.read_bytes()
        with patch("railhub_runtime.knowledge.importlib.metadata.version", return_value="9.9.9"):
            status = self.service.status()
        self.assertEqual(status["error"]["code"], "CHROMA_VERSION_MISMATCH")
        self.assertEqual(path.read_bytes(), before)

    def test_search_preserves_actual_ids_distances_and_events(self):
        self.make_index([("c1", "First fixture.", "fixture-source"), ("c2", "Second fixture.", "fixture-source")])
        class Collection:
            def query(inner, **kwargs):
                self.assertEqual(kwargs["query_embeddings"], [[1.0, 0.0, 0.0]])
                self.assertEqual(kwargs["where"], {"source_id": "fixture-source"})
                return {"ids": [["c2", "c1"]], "distances": [[0.1, 0.8]]}
        events = []
        with patch.object(self.service, "_collection", return_value=Collection()), \
             patch("railhub_runtime.knowledge.embed_texts", return_value=[[1.0, 0.0, 0.0]]) as embed:
            result = self.service.search("fixture query", top_k=1, filters={"source_id": "fixture-source"},
                                         emit=lambda kind, payload: events.append((kind, payload)))
        self.assertEqual(result["evidence_refs"], ["c2"])
        self.assertEqual(result["data"][0]["raw_score"], 0.1)
        self.assertEqual(result["data"][0]["text"], "Second fixture.")
        self.assertEqual([event[0] for event in events], ["retrieval.started", "retrieval.completed"])
        self.assertTrue(embed.call_args.kwargs["query"])

    def test_query_dimension_is_checked_before_search(self):
        self.make_index()
        with patch("railhub_runtime.knowledge.embed_texts", return_value=[[0.1, 0.2]]), \
             patch.object(self.service, "_collection") as opened:
            with self.assertRaises(HarnessError) as raised:
                self.service.search("fixture")
        self.assertEqual(raised.exception.code, "EMBEDDING_MISMATCH")
        opened.assert_not_called()

    def test_snapshot_tracks_manifest_and_omits_credentials(self):
        self.make_index()
        first = self.settings.public_snapshot()
        self.assertNotIn("fixture-not-a-real-key", json.dumps(first))
        self.assertNotIn("fixture-not-a-real-key", repr(self.settings))
        self.settings.manifest_path.write_text(self.settings.manifest_path.read_text() + "\n")
        second = self.settings.public_snapshot()
        self.assertNotEqual(first["manifest_file_hash"], second["manifest_file_hash"])
        self.assertEqual(first["index_manifest_id"], second["index_manifest_id"])

    def test_missing_enabled_reranker_is_not_full_ready(self):
        self.make_index()
        service = KnowledgeService(replace(self.settings, reranker_enabled=True))
        with patch("mainReranker.reranker_readiness", return_value={
                "ready": False, "status": "RERANKER_DEPENDENCY_UNAVAILABLE"}):
            status = service.status()
        self.assertFalse(status["ready"])
        self.assertTrue(status["index_ready"])
        self.assertTrue(status["capabilities"]["vector_search"])
        self.assertFalse(status["capabilities"]["rerank"])
        self.assertEqual(status["error"]["code"], "RERANKER_DEPENDENCY_UNAVAILABLE")

    def test_dotenv_is_repo_local_and_process_environment_wins_without_mutation(self):
        (self.settings.repo_root / ".env").write_text("OPENAI_API_KEY=fixture-dotenv-key\nOPENAI_CHAT_MODEL=dotenv-model\n")
        with patch.dict(os.environ, {"OPENAI_CHAT_MODEL": "process-model"}, clear=True):
            settings = Settings.from_env(self.settings.repo_root)
            self.assertEqual(settings.chat_model, "process-model")
            self.assertEqual(settings.chat_api_key, "fixture-dotenv-key")
            self.assertNotIn("OPENAI_API_KEY", os.environ)

    def test_reranking_retains_ids_with_distinct_original_rank(self):
        from mainReranker import rerank_documents
        docs = [{"chunk_id": "a", "text": "A", "retrieval_rank": 1, "raw_score": 0.1},
                {"chunk_id": "b", "text": "B", "retrieval_rank": 2, "raw_score": 0.3}]
        result = rerank_documents(docs, "fixture", top_k=2, scorer=lambda query, texts: [1.0, 3.0])
        self.assertEqual([row["chunk_id"] for row in result], ["b", "a"])
        self.assertEqual(result[0]["retrieval_rank"], 2)
        self.assertEqual(result[0]["rank"], 1)
        self.assertEqual(result[0]["rerank_score"], 3.0)
        self.assertEqual(result[0]["raw_score"], 0.3)


class RealChromaFixture(unittest.TestCase):
    def test_ingestion_manifest_reopen_and_actual_vector_search(self):
        try:
            importlib.metadata.version("chromadb")
        except importlib.metadata.PackageNotFoundError:
            self.skipTest("Pinned Chroma dependency is not installed")
        from vectorSaveTest import MyVectorDBConnector
        network = patch("socket.socket.connect", side_effect=AssertionError("Fixture must not make outbound connections"))
        connect = network.start()
        self.addCleanup(network.stop)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            settings = Settings(repo_root=root, database_path=root / "runtime.sqlite3",
                                chroma_directory=root / "chroma", collection_name="fixture_real_chroma",
                                embedding_api_key="fixture", embedding_model="explicit-fixture-model",
                                embedding_dimension=3, reranker_enabled=False, execution_mode="fixture")
            documents = ["Fixture railway safety text.", "Fixture bridge maintenance text."]
            metadata = [{"source_id": "safety", "title": "Safety"}, {"source_id": "bridge", "title": "Bridge"}]
            def embed(settings, texts, *, query=False):
                return [[1.0, 0.0, 0.0] if "safety" in text else [0.0, 1.0, 0.0] for text in texts]
            with patch("vectorSaveTest.embed_texts", side_effect=embed) as embedding_calls:
                connector = MyVectorDBConnector(settings.collection_name, settings=settings)
                first = connector.add_documents(documents, metadata, batch_size=1)
                self.assertEqual(embedding_calls.call_count, 2)
                self.assertEqual(first["collection_count"], 2)
                reopened = MyVectorDBConnector(settings.collection_name, settings=settings)
                repeated = reopened.add_documents(documents, metadata, batch_size=2)
                self.assertEqual(repeated["collection_count"], 2)
                self.assertEqual(first["corpus_snapshot_id"], repeated["corpus_snapshot_id"])
            service = KnowledgeService(settings)
            self.assertTrue(service.status()["ready"], service.status())
            with patch("railhub_runtime.knowledge.embed_texts", side_effect=embed):
                found = service.search("safety", top_k=1)
            self.assertEqual(found["data"][0]["source_id"], "safety")
            self.assertEqual(found["data"][0]["text"], documents[0])
            self.assertAlmostEqual(found["data"][0]["raw_score"], 0.0)
            self.assertEqual(found["data"][0]["score_kind"], "distance:l2")
            # Stop only the Chroma clients created by this fixture before cleanup.
            connector._client._system.stop()
            self.assertFalse(connector._client.get_settings().anonymized_telemetry)
            connect.assert_not_called()


class ModelHTTPFixtures(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.settings = Settings(repo_root=Path(self.tmp.name), database_path=Path("runs.sqlite3"),
                                 chroma_directory=Path("index"), chat_api_key="fixture-key", execution_mode="fixture")

    async def fixture_call(self, events, *, on_delta=None, status=200, verify_payload=None):
        import httpx
        original_client = httpx.AsyncClient
        def handler(request):
            payload = json.loads(request.content)
            self.assertEqual(payload["model"], self.settings.chat_model)
            self.assertEqual(payload["tools"][0]["function"]["name"], "search")
            if verify_payload is not None:
                verify_payload(payload)
            if on_delta is None:
                return httpx.Response(status, json=events)
            body = "".join("data: " + (event if isinstance(event, str) else json.dumps(event)) + "\n\n" for event in events)
            return httpx.Response(status, text=body, headers={"Content-Type": "text/event-stream"})
        def client(**kwargs):
            return original_client(transport=httpx.MockTransport(handler), **kwargs)
        tools = [{"type": "function", "function": {"name": "search", "parameters": {"type": "object"}}}]
        with patch("httpx.AsyncClient", side_effect=client):
            return await ModelAdapter(self.settings).respond([{"role": "user", "content": "fixture"}], tools, on_delta)

    async def test_real_stream_fragments_assemble_tool_arguments_and_usage(self):
        deltas = []
        async def delta(text):
            deltas.append(text)
        events = [
            {"model": "fixture-model", "choices": [{"index": 0, "delta": {"content": "Checking "}}]},
            {"choices": [{"index": 0, "delta": {"content": "sources.", "tool_calls": [
                {"index": 0, "id": "call_1", "function": {"name": "search", "arguments": '{"query":'}}]}}]},
            {"choices": [{"index": 0, "delta": {"tool_calls": [{"index": 0, "function": {"arguments": '"fixture"}'}}]}}]},
            {"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]},
            {"choices": [], "usage": {"prompt_tokens": 8, "completion_tokens": 4, "total_tokens": 12}}, "[DONE]",
        ]
        response = await self.fixture_call(events, on_delta=delta)
        self.assertEqual(deltas, ["Checking ", "sources."])
        self.assertEqual(response["content"], "Checking sources.")
        self.assertEqual(response["tool_calls"], [{"id": "call_1", "name": "search", "arguments": {"query": "fixture"}}])
        self.assertEqual(response["usage"], {"input_tokens": 8, "output_tokens": 4, "total_tokens": 12})
        self.assertEqual(response["model"], "fixture-model")

    async def test_broken_stream_is_retryable_incomplete_not_success(self):
        with self.assertRaises(HarnessError) as raised:
            await self.fixture_call([{"choices": [{"delta": {"content": "partial"}}]}], on_delta=lambda text: None)
        self.assertEqual(raised.exception.code, "MODEL_STREAM_INCOMPLETE")
        self.assertTrue(raised.exception.retryable)

    async def test_duplicate_argument_keys_are_rejected(self):
        event = {"choices": [{"finish_reason": "tool_calls", "message": {"content": None,
                 "tool_calls": [{"id": "call_1", "function": {"name": "search", "arguments": '{"query":"a","query":"b"}'}}]}}]}
        with self.assertRaises(HarnessError) as raised:
            await self.fixture_call(event)
        self.assertEqual(raised.exception.code, "MODEL_INVALID_TOOL_ARGUMENTS")

    async def test_provider_error_is_sanitized_and_retryable(self):
        with self.assertRaises(HarnessError) as raised:
            await self.fixture_call({"error": "fixture-provider-secret"}, status=429)
        self.assertEqual(raised.exception.code, "MODEL_HTTP_429")
        self.assertTrue(raised.exception.retryable)
        self.assertNotIn("fixture-provider-secret", str(raised.exception))

    async def test_explicit_sampling_and_legacy_token_parameter_reach_provider(self):
        self.settings = replace(self.settings, chat_max_output_tokens=321,
                                chat_max_tokens_parameter="max_tokens", chat_temperature=0.3)
        def verify(payload):
            self.assertEqual(payload["max_tokens"], 321)
            self.assertEqual(payload["temperature"], 0.3)
            self.assertNotIn("max_completion_tokens", payload)
        response = await self.fixture_call({"choices": [{"finish_reason": "stop", "message": {"content": "fixture"}}]},
                                           verify_payload=verify)
        self.assertEqual(response["content"], "fixture")
        snapshot = self.settings.public_snapshot()["config"]
        self.assertEqual(snapshot["chat_max_output_tokens"], 321)
        self.assertEqual(snapshot["chat_max_tokens_parameter"], "max_tokens")
        self.assertEqual(snapshot["chat_temperature"], 0.3)


if __name__ == "__main__":
    unittest.main()
