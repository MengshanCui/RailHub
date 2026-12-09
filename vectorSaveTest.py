"""Explicit ingestion for RailHub's local Chroma index.

The chat runtime never creates or repairs an index. This command records the
embedding identity and binds its manifest to the documents actually ingested.
Existing nonempty indexes without that provenance must be rebuilt separately.
"""
from __future__ import annotations

from argparse import ArgumentParser
from dataclasses import replace
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
import logging
import os
from pathlib import Path
import tempfile

from railhub_runtime.contracts import HarnessError
from railhub_runtime.knowledge import MANIFEST_METADATA_KEY, embed_texts, inspect_index, load_bound_manifest
from railhub_runtime.settings import Settings, canonical_hash

logger = logging.getLogger(__name__)


def get_embeddings(texts):
    """Legacy entry point, now using exactly the runtime's document embedder."""
    return embed_texts(Settings.from_env(), texts, query=False)


def generate_vectors(data, max_batch_size=25):
    if type(max_batch_size) is not int or max_batch_size < 1:
        raise ValueError("max_batch_size must be positive")
    results = []
    for offset in range(0, len(data), max_batch_size):
        batch = data[offset:offset + max_batch_size]
        vectors = get_embeddings(batch)
        if len(vectors) != len(batch):
            raise HarnessError("EMBEDDING_INVALID_RESPONSE", "The embedding count does not match its batch.")
        results.extend(vectors)
    return results


def find_text_column(df):
    for col in ("content", "text", "description", "body", "message"):
        if col in df.columns:
            return col
    candidates = [(df[col].astype(str).str.len().mean(), col)
                  for col in df.columns if df[col].dtype == "object"]
    return max(candidates)[1] if candidates else None


def read_csv_data(file):
    import csv
    with open(file, encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        return [" | ".join(f"{key}: {value or ''}" for key, value in row.items()) for row in reader]


def read_pdf_data(file_path):
    from PyPDF2 import PdfReader
    return [page.extract_text() or "" for page in PdfReader(file_path).pages]


def read_txt_data(file_path):
    return [Path(file_path).read_text(encoding="utf-8")]


class MyVectorDBConnector:
    """Keep the historical ingestion interface, with verified append semantics.

    Only the shared configured embedder can create a provenance manifest. An
    arbitrary supplied function cannot establish which model created a vector.
    """
    def __init__(self, collection_name, embedding_fn=get_embeddings, *, settings=None):
        settings = settings or Settings.from_env()
        if collection_name != settings.collection_name:
            settings = replace(settings, collection_name=collection_name,
                               manifest_path=settings.chroma_directory / f"{collection_name}.manifest.json")
        self.settings = settings
        if embedding_fn not in (get_embeddings, generate_vectors):
            raise HarnessError("EMBEDDING_IDENTITY_UNVERIFIED", "Use RailHub's shared configured embedder to record reliable index provenance.")
        self.embedding_fn = embedding_fn  # Preserved public attribute.
        try:
            self.chroma_version = importlib.metadata.version("chromadb")
        except importlib.metadata.PackageNotFoundError:
            raise HarnessError("CHROMA_DEPENDENCY_UNAVAILABLE", "Install the project's pinned Chroma version before ingestion.") from None
        database = settings.chroma_directory / "chroma.sqlite3"
        existing = database.exists()
        if existing:
            try:
                inspected = inspect_index(settings)
            except HarnessError as exc:
                if exc.code == "COLLECTION_NOT_FOUND":
                    raise HarnessError("INDEX_REBUILD_REQUIRED", "Choose a new index directory when the existing database has no configured collection.") from None
                raise
            if inspected["binding"]["record_count"]:
                previous, _ = load_bound_manifest(settings, inspected)
                if previous.get("chroma_version") != self.chroma_version:
                    raise HarnessError("CHROMA_VERSION_MISMATCH", "Append with the ingestion manifest's exact Chroma version, or rebuild a separate index.")
            else:
                # Even an empty foreign database may need migrations. Never
                # silently migrate it while creating a supposedly new index.
                raise HarnessError("INDEX_REBUILD_REQUIRED", "The existing empty database has no verified ingestion provenance; choose a new index directory.")
        try:
            import chromadb
            from chromadb.config import Settings as ChromaSettings
            self._client = chromadb.PersistentClient(path=str(settings.chroma_directory),
                                                     settings=ChromaSettings(anonymized_telemetry=False))
            if existing:
                self.collection = self._client.get_collection(name=collection_name, embedding_function=None)
            else:
                self.collection = self._client.create_collection(
                    name=collection_name, embedding_function=None, metadata={"railhub_schema_version": 1})
        except Exception:
            raise HarnessError("INDEX_OPEN_FAILED", "The ingestion index could not be opened.") from None

    def add_documents(self, documents, metadatas=None, batch_size=5):
        if type(batch_size) is not int or not 1 <= batch_size <= 256:
            raise ValueError("batch_size must be between 1 and 256")
        if not isinstance(documents, (list, tuple)) or any(not isinstance(doc, str) or not doc.strip() for doc in documents):
            raise ValueError("documents must contain nonempty text")
        if metadatas is not None and len(metadatas) != len(documents):
            raise ValueError("metadatas must match documents")
        if not documents:
            return {"ingested_count": 0, "collection_count": self.collection.count(), "index_manifest_id": None}
        # This is an explicit ingestion-only lock. Query/diagnostics never create it.
        import fcntl
        lock_path = self.settings.chroma_directory / ".railhub-ingestion.lock"
        with lock_path.open("a") as lock:
            try:
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise HarnessError("INGESTION_BUSY", "Another ingestion is writing this index.", retryable=True) from None
            return self._add_locked(documents, metadatas, batch_size)

    def _add_locked(self, documents, metadatas, batch_size):
        inspected = inspect_index(self.settings)
        if inspected["binding"]["record_count"]:
            previous, _ = load_bound_manifest(self.settings, inspected)
            expected_dimension = previous["embedding"]["dimension"]
        else:
            expected_dimension = self.settings.embedding_dimension
        metadata, ids = [], []
        for ordinal, text in enumerate(documents):
            item = dict(metadatas[ordinal]) if metadatas else {}
            item.setdefault("source_id", "inline:" + hashlib.sha256(text.encode()).hexdigest())
            item.setdefault("title", item.get("filename") or item["source_id"])
            item.setdefault("chunk_index", ordinal)
            item["content_hash"] = hashlib.sha256(text.encode()).hexdigest()
            chunk_id = "chunk:" + canonical_hash({"source_id": item["source_id"],
                                                   "chunk_index": item["chunk_index"], "content_hash": item["content_hash"]})
            metadata.append(item)
            ids.append(chunk_id)
        # Stable IDs make repeating the same import idempotent. Each batch is
        # embedded once; failed requests cannot fall through to duplicate writes.
        for offset in range(0, len(documents), batch_size):
            batch = documents[offset:offset + batch_size]
            vectors = embed_texts(self.settings, batch, query=False)
            if len(vectors) != len(batch) or not vectors or not vectors[0]:
                raise HarnessError("EMBEDDING_INVALID_RESPONSE", "The embedding count does not match its batch.")
            dimension = len(vectors[0])
            if expected_dimension is not None and dimension != expected_dimension:
                raise HarnessError("EMBEDDING_MISMATCH", "An ingestion vector dimension differs from this index.")
            expected_dimension = dimension
            if any(len(vector) != dimension for vector in vectors):
                raise HarnessError("EMBEDDING_INVALID_RESPONSE", "The batch has inconsistent embedding dimensions.")
            self.collection.upsert(ids=ids[offset:offset + batch_size], documents=batch,
                                   metadatas=metadata[offset:offset + batch_size], embeddings=vectors)
        inspected = inspect_index(self.settings)
        identity = self.settings.embedding_identity()
        identity["dimension"] = expected_dimension
        manifest = {"schema_version": 1, "created_by": "railhub_ingestion",
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "execution_mode": self.settings.execution_mode,
                    "chroma_version": self.chroma_version, "embedding": identity,
                    "index": inspected["binding"]}
        digest = canonical_hash(manifest)
        # A crash between these two writes produces an unverifiable index,
        # never a false ready state. No reader auto-attests or repairs it.
        existing_metadata = dict(self.collection.metadata or {})
        existing_metadata[MANIFEST_METADATA_KEY] = digest
        self.collection.modify(metadata=existing_metadata)
        path = self.settings.manifest_path
        path.parent.mkdir(parents=True, exist_ok=True)
        name = None
        try:
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent,
                                             prefix=path.name + ".", suffix=".tmp", delete=False) as stream:
                name = stream.name
                json.dump(manifest, stream, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, path)
        finally:
            if name and os.path.exists(name):
                os.unlink(name)
        return {"ingested_count": len(documents), "collection_count": inspected["binding"]["record_count"],
                "index_manifest_id": digest, "corpus_snapshot_id": "sha256:" + inspected["binding"]["corpus_hash"]}

    def search(self, query, top_n):
        """Legacy result shape, with the same provenance/dimension gates as chat."""
        from railhub_runtime.knowledge import KnowledgeService
        status = KnowledgeService(self.settings).preflight()
        vector = embed_texts(self.settings, [query], query=True)[0]
        if len(vector) != status["embedding"]["dimension"]:
            raise HarnessError("EMBEDDING_MISMATCH", "Query vector dimension differs from the index.")
        return self.collection.query(query_embeddings=[vector], n_results=min(top_n, status["collection_count"]))


def process_files_and_store(files, *, settings=None):
    settings = settings or Settings.from_env()
    texts, metadata = [], []
    for filename in files:
        path = Path(filename)
        if not path.is_file():
            raise FileNotFoundError(f"Input file does not exist: {path.name}")
        ext = path.suffix.lower()
        readers = {".pdf": read_pdf_data, ".csv": read_csv_data, ".txt": read_txt_data}
        if ext not in readers:
            raise ValueError("Supported document formats: PDF, CSV, TXT")
        source_id = "file:" + canonical_hash({"filename": path.name,
                                             "content_hash": hashlib.sha256(path.read_bytes()).hexdigest()})
        ordinal = 0
        for page, content in enumerate(readers[ext](path), 1):
            content = content.strip() if isinstance(content, str) else ""
            if not content:
                continue
            # Bound long input pages for embedding endpoints; retain real page/row.
            for start in range(0, len(content), 4700):
                chunk = content[start:start + 5000]
                texts.append(chunk)
                item = {"source_id": source_id, "title": path.name, "filename": path.name,
                        "source": ext[1:].upper(), "chunk_index": ordinal}
                if ext == ".pdf":
                    item["page"] = page
                elif ext == ".csv":
                    item["row"] = page
                metadata.append(item)
                ordinal += 1
    if not texts:
        raise HarnessError("NO_EXTRACTABLE_TEXT", "The supplied files contain no extractable text.")
    connector = MyVectorDBConnector(settings.collection_name, get_embeddings, settings=settings)
    return connector.add_documents(texts, metadata, batch_size=5)


if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv()
    parser = ArgumentParser(description="Index local railway documents and record verified embedding provenance")
    parser.add_argument("files", nargs="+", help="Paths to PDF, CSV, or TXT files")
    args = parser.parse_args()
    result = process_files_and_store(args.files)
    print(json.dumps(result, ensure_ascii=False))
