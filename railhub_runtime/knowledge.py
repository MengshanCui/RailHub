"""Read-only index gates and evidence-preserving retrieval adapters.

Opening Chroma can create or migrate storage. We inspect the existing SQLite
metadata first, and only open a nonempty, manifest-bound compatible index.
"""
from __future__ import annotations

import hashlib
import importlib.metadata
import json
import math
from pathlib import Path
import sqlite3
import threading

from .contracts import HarnessError
from .settings import canonical_hash


MANIFEST_METADATA_KEY = "railhub_manifest_sha256"


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _metadata_value(row):
    for key in ("string_value", "str_value", "int_value", "float_value", "bool_value"):
        if key in row.keys() and row[key] is not None:
            return row[key]
    return None


def inspect_index(settings):
    """Read metadata without importing Chroma or mutating an existing file."""
    database = settings.chroma_directory / "chroma.sqlite3"
    if not settings.chroma_directory.is_dir() or not database.is_file():
        raise HarnessError("KNOWLEDGE_SOURCE_UNAVAILABLE", "The configured knowledge index does not exist.")
    try:
        with sqlite3.connect(database.as_uri() + "?mode=ro", uri=True, timeout=5) as con:
            con.row_factory = sqlite3.Row
            con.execute("BEGIN")
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            required = {"collections", "segments", "embeddings", "embedding_metadata"}
            if not required <= tables:
                raise HarnessError("INDEX_SCHEMA_UNSUPPORTED", "The index schema is not supported by this reader.")
            collections = con.execute("SELECT * FROM collections WHERE name=?", (settings.collection_name,)).fetchall()
            if not collections:
                raise HarnessError("COLLECTION_NOT_FOUND", "The configured collection does not exist.")
            if len(collections) != 1:
                raise HarnessError("COLLECTION_AMBIGUOUS", "More than one database contains this collection name.")
            collection = dict(collections[0])
            cid = collection["id"]
            items = con.execute(
                "SELECT e.id, e.embedding_id FROM embeddings e JOIN segments s ON s.id=e.segment_id "
                "WHERE s.collection=? AND s.scope='METADATA' ORDER BY e.embedding_id", (cid,)
            ).fetchall()
            records = {r["id"]: {"chunk_id": r["embedding_id"], "text": "", "metadata": {}} for r in items}
            for row in con.execute(
                "SELECT m.* FROM embedding_metadata m JOIN embeddings e ON e.id=m.id "
                "JOIN segments s ON s.id=e.segment_id WHERE s.collection=? AND s.scope='METADATA'",
                (cid,),
            ):
                record = records.get(row["id"])
                if record is None:
                    continue
                value = _metadata_value(row)
                if row["key"] == "chroma:document":
                    record["text"] = value if isinstance(value, str) else ""
                elif not row["key"].startswith("chroma:"):
                    record["metadata"][row["key"]] = value
            metadata = ({row["key"]: _metadata_value(row) for row in con.execute(
                "SELECT * FROM collection_metadata WHERE collection_id=?", (cid,))}
                if "collection_metadata" in tables else {})
            documents = sorted(records.values(), key=lambda row: row["chunk_id"])
            binding = {"collection_id": cid, "collection_name": settings.collection_name,
                       "record_count": len(documents), "corpus_hash": canonical_hash(documents)}
            return {"collection": collection, "metadata": metadata, "documents": documents,
                    "binding": binding, "database": str(database)}
    except HarnessError:
        raise
    except (sqlite3.DatabaseError, OSError, KeyError, TypeError, ValueError):
        raise HarnessError("INDEX_READ_FAILED", "The existing index metadata could not be read safely.") from None


def load_bound_manifest(settings, inspected):
    """Verify provenance recorded by ingestion, never manufacture it from query settings."""
    path = settings.manifest_path
    if not path or not path.is_file():
        raise HarnessError("EMBEDDING_IDENTITY_UNVERIFIED", "This index has no verified ingestion manifest; verify its origin or rebuild a separate index.")
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(manifest, dict) or manifest.get("schema_version") != 1:
            raise ValueError("Manifest schema")
        if manifest.get("execution_mode") not in {"live", "fixture", "mock"}:
            raise ValueError("Unknown ingestion execution mode")
        digest = canonical_hash(manifest)
        if inspected["metadata"].get(MANIFEST_METADATA_KEY) != digest:
            raise ValueError("Manifest not bound to the collection")
        if manifest.get("index") != inspected["binding"]:
            raise ValueError("Manifest corpus mismatch")
        embedding = manifest["embedding"]
        required = {"provider", "model", "revision", "dimension", "api_base", "query_prefix", "document_prefix", "normalize"}
        if not isinstance(embedding, dict) or not required <= embedding.keys():
            raise ValueError("Incomplete embedding identity")
        if type(embedding["dimension"]) is not int or embedding["dimension"] <= 0:
            raise ValueError("Unknown embedding dimension")
        if (any(not isinstance(embedding[key], str) or not embedding[key]
                for key in ("provider", "model", "api_base"))
                or any(not isinstance(embedding[key], str) for key in ("query_prefix", "document_prefix"))
                or type(embedding["normalize"]) is not bool
                or (embedding["revision"] is not None and not isinstance(embedding["revision"], str))):
            raise ValueError("Invalid embedding identity")
        actual_dimension = inspected["collection"].get("dimension")
        if actual_dimension is not None and embedding["dimension"] != actual_dimension:
            raise ValueError("Dimension does not match the index")
    except (OSError, ValueError, KeyError, TypeError):
        raise HarnessError("EMBEDDING_IDENTITY_UNVERIFIED", "The ingestion manifest is missing, incomplete, or does not match this index.") from None
    expected = settings.embedding_identity()
    if manifest["execution_mode"] != settings.execution_mode:
        raise HarnessError("EXECUTION_MODE_MISMATCH", "The index was ingested in a different execution mode; fixture data cannot attest a live knowledge source.")
    # An omitted dimensions parameter uses the existing model's recorded default;
    # the actual API result is checked against the manifest before querying.
    compare = {key: value for key, value in expected.items() if key != "dimension" or value is not None}
    differing = [key for key, value in compare.items() if embedding.get(key) != value]
    if differing:
        raise HarnessError("EMBEDDING_MISMATCH", "Query embedding settings do not match the index's ingestion identity.",
                           details={"different_fields": differing})
    return manifest, digest


def embed_texts(settings, texts, *, query=False):
    """The shared ingestion/query embedding path, including prefixes and normalization."""
    if not settings.embedding_api_key:
        raise HarnessError("EMBEDDING_NOT_CONFIGURED", "Configure the embedding provider credentials before retrieval.")
    try:
        import httpx
    except ImportError:
        raise HarnessError("EMBEDDING_DEPENDENCY_UNAVAILABLE", "Install the project's HTTP client dependency.") from None
    prefix = settings.embedding_query_prefix if query else settings.embedding_document_prefix
    payload = {"model": settings.embedding_model, "input": [prefix + text for text in texts]}
    if settings.embedding_dimension is not None:
        payload["dimensions"] = settings.embedding_dimension
    try:
        with httpx.Client(timeout=settings.tool_timeout_seconds, follow_redirects=False) as client:
            response = client.post(settings.embedding_api_base.rstrip("/") + "/embeddings",
                                   headers={"Authorization": f"Bearer {settings.embedding_api_key}"}, json=payload)
        if not 200 <= response.status_code < 300:
            raise HarnessError(f"EMBEDDING_HTTP_{response.status_code}",
                               f"The embedding provider returned HTTP {response.status_code}.",
                               retryable=response.status_code == 429 or response.status_code >= 500)
        raw = response.json()["data"]
        if not isinstance(raw, list) or len(raw) != len(texts):
            raise ValueError("Wrong embedding count")
        raw = sorted(raw, key=lambda row: row["index"])
        if [row["index"] for row in raw] != list(range(len(texts))):
            raise ValueError("Invalid embedding indexes")
        vectors = [row["embedding"] for row in raw]
        dimension = len(vectors[0]) if vectors else 0
        for vector in vectors:
            if not isinstance(vector, list) or len(vector) != dimension or not dimension:
                raise ValueError("Invalid embedding")
            if any(type(value) not in (int, float) or not math.isfinite(value) for value in vector):
                raise ValueError("Invalid embedding number")
            if settings.embedding_dimension is not None and dimension != settings.embedding_dimension:
                raise ValueError("Unexpected embedding dimension")
            if settings.embedding_normalize:
                norm = math.sqrt(sum(value * value for value in vector))
                if norm == 0:
                    raise ValueError("Zero embedding")
                vector[:] = [value / norm for value in vector]
        return vectors
    except httpx.TimeoutException:
        raise HarnessError("EMBEDDING_TIMEOUT", "The embedding request timed out.", retryable=True) from None
    except httpx.RequestError:
        raise HarnessError("EMBEDDING_CONNECTION_FAILED", "The embedding provider could not be reached.", retryable=True) from None
    except (ValueError, KeyError, TypeError, IndexError, AttributeError):
        raise HarnessError("EMBEDDING_INVALID_RESPONSE", "The provider returned invalid embeddings.") from None


class KnowledgeService:
    def __init__(self, settings):
        self.settings = settings
        self._client = None
        self._lock = threading.Lock()

    def status(self):
        result = {"ready": False, "status": "unavailable", "error": None,
                  "index_ready": False,
                  "capabilities": {"metadata_read": False, "vector_search": False, "rerank": "not_checked"},
                  "provider_probe": "not_performed",
                  "collection_name": self.settings.collection_name,
                  "collection_count": None, "corpus_snapshot_id": None,
                  "index_manifest_id": None, "embedding_identity": "unverified",
                  "resolved_persist_path": str(self.settings.chroma_directory),
                  "execution_mode": self.settings.execution_mode}
        try:
            inspected = inspect_index(self.settings)
            result["capabilities"]["metadata_read"] = True
            result["collection_count"] = inspected["binding"]["record_count"]
            result["collection_id"] = inspected["binding"]["collection_id"]
            if result["collection_count"] == 0:
                raise HarnessError("KNOWLEDGE_BASE_EMPTY", "The configured collection contains zero documents.")
            manifest, digest = load_bound_manifest(self.settings, inspected)
            if not any(row["text"] for row in inspected["documents"]):
                raise HarnessError("KNOWLEDGE_DOCUMENTS_UNAVAILABLE", "The index has records but no accessible document text.")
            result.update(corpus_snapshot_id="sha256:" + inspected["binding"]["corpus_hash"],
                          index_manifest_id=digest, embedding_identity="verified",
                          embedding=manifest["embedding"], chroma_version=manifest.get("chroma_version"), index_ready=True)
            if not self.settings.embedding_api_key:
                raise HarnessError("EMBEDDING_NOT_CONFIGURED", "Configure the embedding provider credentials before retrieval.")
            self._check_chroma_version(result)
            result["capabilities"]["vector_search"] = True
            if self.settings.reranker_enabled:
                from mainReranker import reranker_readiness
                reranker = reranker_readiness(self.settings.reranker_model)
                result["reranker"] = reranker
                result["capabilities"]["rerank"] = reranker["ready"]
                if not reranker["ready"]:
                    raise HarnessError(reranker["status"], "The enabled reranker is missing local dependencies or model files. Install them, or explicitly set RAG_RERANKER_ENABLED=false.")
            else:
                result["capabilities"]["rerank"] = "disabled"
            result.update(ready=True, status="ready")
        except HarnessError as exc:
            result["error"] = exc.as_dict()
            result["status"] = exc.code
        return result

    def preflight(self):
        status = self.status()
        if not status["ready"]:
            error = status["error"]
            raise HarnessError(error["code"], error["message"], error["retryable"], error.get("details"))
        return status

    @staticmethod
    def _check_chroma_version(status):
        try:
            installed = importlib.metadata.version("chromadb")
        except importlib.metadata.PackageNotFoundError:
            raise HarnessError("CHROMA_DEPENDENCY_UNAVAILABLE", "Install the project's pinned Chroma version.") from None
        recorded = status.get("chroma_version")
        if not recorded or installed != recorded:
            raise HarnessError("CHROMA_VERSION_MISMATCH", "Use the exact Chroma version recorded by ingestion, or migrate a copy explicitly.",
                               details={"index_version": recorded, "installed_version": installed})

    def _collection(self, status):
        self._check_chroma_version(status)
        with self._lock:
            if self._client is None:
                try:
                    import chromadb
                    from chromadb.config import Settings as ChromaSettings
                    self._client = chromadb.PersistentClient(path=str(self.settings.chroma_directory),
                                                            settings=ChromaSettings(anonymized_telemetry=False))
                except Exception:
                    raise HarnessError("INDEX_OPEN_FAILED", "The verified index could not be opened with its compatible Chroma version.") from None
            try:
                return self._client.get_collection(name=self.settings.collection_name, embedding_function=None)
            except Exception:
                raise HarnessError("COLLECTION_OPEN_FAILED", "The verified collection could not be opened.") from None

    @staticmethod
    def _emit(emit, kind, payload):
        if emit is not None:
            emit(kind, payload)

    @staticmethod
    def _evidence(record, corpus_id, *, max_chars=None):
        metadata = record["metadata"]
        original = record["text"]
        text = original[:max_chars] if max_chars is not None else original
        source = metadata.get("source_id") or metadata.get("source") or "index-entry:" + record["chunk_id"]
        return {"chunk_id": record["chunk_id"], "source_id": str(source), "text": text,
                "title": str(metadata.get("title") or metadata.get("filename") or source),
                "page": metadata.get("page"), "url": metadata.get("url"),
                "corpus_snapshot_id": corpus_id, "content_hash": _sha(text),
                "document_content_hash": _sha(original), "truncated": len(text) < len(original),
                "rank": None, "retrieval_rank": None, "raw_score": None,
                "score_kind": None, "score_direction": None, "rerank_score": None}

    @staticmethod
    def _result(data, status):
        return {"status": "ok" if data else "empty", "data": data,
                "evidence_refs": [row["chunk_id"] for row in data],
                "provenance": {key: status.get(key) for key in
                               ("collection_name", "collection_id", "corpus_snapshot_id", "index_manifest_id", "execution_mode")},
                "truncated": any(row.get("truncated") for row in data), "error": None}

    def search(self, query, top_k=5, filters=None, emit=None):
        if not isinstance(query, str) or not query.strip() or len(query) > 4000:
            raise HarnessError("INVALID_TOOL_ARGUMENTS", "A query of 1–4000 characters is required.")
        if type(top_k) is not int or not 1 <= top_k <= 20:
            raise HarnessError("INVALID_TOOL_ARGUMENTS", "top_k must be between 1 and 20.")
        if filters is not None and (not isinstance(filters, dict) or set(filters) - {"source_id", "title"}
                                    or any(not isinstance(v, str) or not 0 < len(v) <= 1000 for v in filters.values())):
            raise HarnessError("INVALID_TOOL_ARGUMENTS", "Only bounded source_id and title filters are supported.")
        status = self.preflight()
        self._emit(emit, "retrieval.started", {"query": query, "top_k": top_k, "filters": filters or {},
                                               "corpus_snapshot_id": status["corpus_snapshot_id"]})
        vector = embed_texts(self.settings, [query], query=True)[0]
        if len(vector) != status["embedding"]["dimension"]:
            raise HarnessError("EMBEDDING_MISMATCH", "The query vector dimension differs from the index manifest.")
        collection = self._collection(status)
        request = {"query_embeddings": [vector], "n_results": min(max(top_k * 3, top_k), status["collection_count"]),
                   "include": ["documents", "metadatas", "distances"]}
        if filters:
            request["where"] = filters if len(filters) == 1 else {"$and": [{k: v} for k, v in filters.items()]}
        try:
            raw = collection.query(**request)
            inspected = inspect_index(self.settings)
            manifest, digest = load_bound_manifest(self.settings, inspected)
            if digest != status["index_manifest_id"]:
                raise HarnessError("KNOWLEDGE_SOURCE_CHANGED", "The knowledge index changed while this tool was running.")
            records = {row["chunk_id"]: row for row in inspected["documents"]}
            space = inspected["metadata"].get("hnsw:space", "l2")
            data = []
            for rank, chunk_id in enumerate(raw["ids"][0], 1):
                if chunk_id not in records or not records[chunk_id]["text"]:
                    continue
                evidence = self._evidence(records[chunk_id], status["corpus_snapshot_id"])
                score = raw["distances"][0][rank - 1]
                evidence.update(retrieval_rank=rank, rank=rank, raw_score=score,
                                score_kind=f"distance:{space}", score_direction="lower_is_closer")
                data.append(evidence)
        except HarnessError:
            raise
        except Exception:
            raise HarnessError("RETRIEVAL_FAILED", "The vector search could not be completed.") from None
        self._emit(emit, "retrieval.completed", {"query": query, "count": len(data),
                                                 "evidence": data, "provenance": self._result([], status)["provenance"]})
        if self.settings.reranker_enabled and data:
            self._emit(emit, "rerank.started", {"model": self.settings.reranker_model, "count": len(data)})
            try:
                from mainReranker import rerank_documents
                data = rerank_documents(data, query, top_k=top_k, model_name=self.settings.reranker_model)
            except HarnessError:
                raise
            except Exception:
                raise HarnessError("RERANKER_UNAVAILABLE", "The configured reranker could not run. Install its model or explicitly disable reranking.") from None
            self._emit(emit, "rerank.completed", {"model": self.settings.reranker_model, "count": len(data), "evidence": data})
        else:
            data = data[:top_k]
        for rank, row in enumerate(data, 1):
            row["rank"] = rank
        return self._result(data, status)

    def read_document(self, source_id, chunk_ids=None, max_chars=8000, emit=None, *, chunk_id=None):
        if not isinstance(source_id, str) or not 0 < len(source_id) <= 2000:
            raise HarnessError("INVALID_TOOL_ARGUMENTS", "A valid source_id is required.")
        if chunk_id is not None:
            if chunk_ids is not None:
                raise HarnessError("INVALID_TOOL_ARGUMENTS", "Specify chunk_id or chunk_ids, not both.")
            chunk_ids = [chunk_id]
        if chunk_ids is not None and (not isinstance(chunk_ids, list) or len(chunk_ids) > 20
                                      or any(not isinstance(cid, str) or not 0 < len(cid) <= 2000 for cid in chunk_ids)):
            raise HarnessError("INVALID_TOOL_ARGUMENTS", "chunk_ids must contain at most 20 IDs.")
        if type(max_chars) is not int or not 1 <= max_chars <= 12000:
            raise HarnessError("INVALID_TOOL_ARGUMENTS", "max_chars must be between 1 and 12000.")
        status = self.preflight()
        inspected = inspect_index(self.settings)
        _, digest = load_bound_manifest(self.settings, inspected)
        if digest != status["index_manifest_id"]:
            raise HarnessError("KNOWLEDGE_SOURCE_CHANGED", "The knowledge index changed while this tool was running.")
        data = []
        remaining = max_chars
        omitted = False
        for record in inspected["documents"]:
            row = self._evidence(record, status["corpus_snapshot_id"])
            if row["source_id"] != source_id or (chunk_ids is not None and row["chunk_id"] not in chunk_ids):
                continue
            if remaining <= 0:
                omitted = True
                continue
            evidence = self._evidence(record, status["corpus_snapshot_id"], max_chars=remaining)
            remaining -= len(evidence["text"])
            evidence["rank"] = len(data) + 1
            data.append(evidence)
        if not data:
            raise HarnessError("DOCUMENT_NOT_FOUND", "The requested source or chunks are not in the configured knowledge corpus.")
        result = self._result(data, status)
        result["truncated"] |= omitted
        self._emit(emit, "document.read", {"source_id": source_id, "evidence_refs": result["evidence_refs"],
                                          "truncated": result["truncated"]})
        return result
