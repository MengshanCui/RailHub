"""Configuration without network, model-loading, or database side effects."""
from __future__ import annotations

from dataclasses import dataclass, field, fields
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
from urllib.parse import urlsplit, urlunsplit


def canonical_hash(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def _safe_url(value: str) -> str:
    parsed = urlsplit(value)
    host = parsed.hostname or ""
    if ":" in host:
        host = f"[{host}]"
    if parsed.port:
        host = f"{host}:{parsed.port}"
    return urlunsplit((parsed.scheme, host, parsed.path, "", ""))


def _boolean(value: str, name: str) -> bool:
    value = value.strip().lower()
    if value not in {"1", "0", "true", "false", "yes", "no", "on", "off"}:
        raise ValueError(f"{name} must be a boolean")
    return value in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    repo_root: Path
    database_path: Path
    chroma_directory: Path
    collection_name: str = "demo_cleaned"
    manifest_path: Path | None = None
    chat_api_base: str = "https://api.openai.com/v1"
    chat_api_key: str = field(default="", repr=False)
    chat_model: str = "gpt-4o-mini"
    chat_max_output_tokens: int = 2048
    chat_max_tokens_parameter: str = "max_completion_tokens"
    chat_temperature: float | None = None
    embedding_api_base: str = "https://api.openai.com/v1"
    embedding_api_key: str = field(default="", repr=False)
    embedding_provider: str = "openai-compatible"
    embedding_model: str = "text-embedding-3-small"
    embedding_revision: str | None = None
    embedding_dimension: int | None = None
    embedding_query_prefix: str = ""
    embedding_document_prefix: str = ""
    embedding_normalize: bool = False
    reranker_enabled: bool = True
    reranker_model: str = "BAAI/bge-reranker-large"
    max_model_turns: int = 8
    max_tool_calls: int = 12
    run_timeout_seconds: float = 120
    tool_timeout_seconds: float = 30
    max_attempts: int = 2
    context_char_budget: int = 24000
    execution_mode: str = "live"

    def __post_init__(self):
        root = Path(self.repo_root).expanduser().resolve()
        object.__setattr__(self, "repo_root", root)
        for name in ("database_path", "chroma_directory"):
            path = Path(getattr(self, name)).expanduser()
            object.__setattr__(self, name, (root / path).resolve() if not path.is_absolute() else path.resolve())
        path = self.manifest_path or self.chroma_directory / f"{self.collection_name}.manifest.json"
        path = Path(path).expanduser()
        object.__setattr__(self, "manifest_path", (root / path).resolve() if not path.is_absolute() else path.resolve())
        if not self.collection_name or len(self.collection_name) > 200:
            raise ValueError("A bounded collection name is required")
        if type(self.chat_max_output_tokens) is not int or not 1 <= self.chat_max_output_tokens <= 1_000_000:
            raise ValueError("Invalid chat_max_output_tokens")
        if self.chat_max_tokens_parameter not in {"max_completion_tokens", "max_tokens"}:
            raise ValueError("Invalid chat_max_tokens_parameter")
        if self.chat_temperature is not None:
            if (type(self.chat_temperature) not in (int, float) or not math.isfinite(self.chat_temperature)
                    or not 0 <= self.chat_temperature <= 2):
                raise ValueError("chat_temperature must be between 0 and 2, or omitted")
            object.__setattr__(self, "chat_temperature", float(self.chat_temperature))
        for name, maximum in (("max_model_turns", 64), ("max_tool_calls", 128),
                              ("max_attempts", 5), ("context_char_budget", 1_000_000)):
            if type(getattr(self, name)) is not int or not 1 <= getattr(self, name) <= maximum:
                raise ValueError(f"Invalid {name}")
        for name in ("run_timeout_seconds", "tool_timeout_seconds"):
            if not 0 < getattr(self, name) <= 3600:
                raise ValueError(f"Invalid {name}")
        if self.embedding_dimension is not None and not 0 < self.embedding_dimension <= 65536:
            raise ValueError("Invalid embedding dimension")
        if self.execution_mode not in {"live", "fixture", "mock"}:
            raise ValueError("Invalid execution mode")

    @classmethod
    def from_env(cls, repo_root=None):
        root = Path(repo_root or Path(__file__).resolve().parents[1]).resolve()
        # Read this repository's dotenv file without changing process globals.
        # Explicit process environment always wins, including an empty value.
        try:
            from dotenv import dotenv_values
            env = {**{key: value for key, value in dotenv_values(root / ".env").items()
                      if value is not None}, **os.environ}
        except ImportError:
            env = os.environ
        base = env.get("OPENAI_API_BASE") or "https://api.openai.com/v1"
        key = env.get("OPENAI_API_KEY") or ""
        dimension = env.get("OPENAI_EMBEDDING_DIMENSIONS") or env.get("EMBEDDING_DIMENSION")
        temperature = env.get("OPENAI_TEMPERATURE", "").strip()
        return cls(
            repo_root=root,
            database_path=Path(env.get("RAILHUB_RUNTIME_DB", "experiments/local/railhub-runtime.sqlite3")),
            chroma_directory=Path(env.get("CHROMADB_DIRECTORY", "chromaDB")),
            collection_name=env.get("CHROMADB_COLLECTION_NAME", "demo_cleaned"),
            manifest_path=Path(env["RAILHUB_INDEX_MANIFEST"]) if env.get("RAILHUB_INDEX_MANIFEST") else None,
            chat_api_base=base, chat_api_key=key,
            chat_model=env.get("OPENAI_CHAT_MODEL", "gpt-4o-mini"),
            chat_max_output_tokens=int(env.get("OPENAI_MAX_OUTPUT_TOKENS", "2048")),
            chat_max_tokens_parameter=env.get("OPENAI_MAX_TOKENS_PARAMETER", "max_completion_tokens"),
            chat_temperature=float(temperature) if temperature else None,
            embedding_api_base=env.get("OPENAI_EMBEDDING_API_BASE") or base,
            embedding_api_key=env.get("OPENAI_EMBEDDING_API_KEY") or key,
            embedding_provider=env.get("OPENAI_EMBEDDING_PROVIDER", "openai-compatible"),
            embedding_model=env.get("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small"),
            embedding_revision=env.get("OPENAI_EMBEDDING_REVISION") or None,
            embedding_dimension=int(dimension) if dimension else None,
            embedding_query_prefix=env.get("EMBEDDING_QUERY_PREFIX", ""),
            embedding_document_prefix=env.get("EMBEDDING_DOCUMENT_PREFIX", ""),
            embedding_normalize=_boolean(env.get("EMBEDDING_NORMALIZE", "false"), "EMBEDDING_NORMALIZE"),
            reranker_enabled=_boolean(env.get("RAG_RERANKER_ENABLED", "true"), "RAG_RERANKER_ENABLED"),
            reranker_model=env.get("RAG_RERANKER_MODEL", "BAAI/bge-reranker-large"),
            max_model_turns=int(env.get("RAILHUB_MAX_MODEL_TURNS", "8")),
            max_tool_calls=int(env.get("RAILHUB_MAX_TOOL_CALLS", "12")),
            run_timeout_seconds=float(env.get("RAILHUB_RUN_TIMEOUT_SECONDS", "120")),
            tool_timeout_seconds=float(env.get("RAILHUB_TOOL_TIMEOUT_SECONDS", "30")),
            max_attempts=int(env.get("RAILHUB_MAX_ATTEMPTS", "2")),
            context_char_budget=int(env.get("RAILHUB_CONTEXT_CHAR_BUDGET", "24000")),
            execution_mode=env.get("RAILHUB_EXECUTION_MODE", "live"),
        )

    @property
    def transient_error_max_attempts(self):
        return self.max_attempts

    @property
    def context_max_chars(self):
        return self.context_char_budget

    def embedding_identity(self):
        return {
            "provider": self.embedding_provider, "model": self.embedding_model,
            "revision": self.embedding_revision, "dimension": self.embedding_dimension,
            "api_base": _safe_url(self.embedding_api_base),
            "query_prefix": self.embedding_query_prefix,
            "document_prefix": self.embedding_document_prefix,
            "normalize": self.embedding_normalize,
        }

    def public_snapshot(self):
        config = {}
        for field in fields(self):
            if "api_key" in field.name:
                continue
            value = getattr(self, field.name)
            if isinstance(value, Path):
                value = str(value)
            if field.name.endswith("api_base"):
                value = _safe_url(value)
            config[field.name] = value
        tracked = sorted((self.repo_root / "railhub_runtime").glob("*.py"))
        tracked += [self.repo_root / "main.py", self.repo_root / "mainReranker.py"]
        hashes = {str(p.relative_to(self.repo_root)): hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in tracked if p.is_file()}
        dependency_files = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                            for p in sorted(self.repo_root.glob("requirements*.txt")) if p.is_file()}
        def file_hash(name):
            p = self.repo_root / name
            return hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None
        manifest_file_hash = None
        index_manifest_id = None
        corpus_snapshot_id = None
        manifest_state = "missing"
        if self.manifest_path and self.manifest_path.is_file():
            try:
                raw_manifest = self.manifest_path.read_bytes()
                manifest_file_hash = hashlib.sha256(raw_manifest).hexdigest()
                manifest = json.loads(raw_manifest)
                index_manifest_id = canonical_hash(manifest)
                corpus_hash = manifest.get("index", {}).get("corpus_hash")
                corpus_snapshot_id = "sha256:" + corpus_hash if isinstance(corpus_hash, str) else None
                # KnowledgeService independently validates the collection binding.
                manifest_state = "present_not_yet_verified"
            except (OSError, ValueError, TypeError, AttributeError):
                manifest_state = "unreadable"
        commit = None
        dirty = None
        try:
            result = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.repo_root,
                                    capture_output=True, text=True, timeout=2, check=False)
            commit = result.stdout.strip() if result.returncode == 0 else None
            if commit:
                status = subprocess.run(["git", "status", "--porcelain", "--untracked-files=normal"],
                                        cwd=self.repo_root, capture_output=True, text=True, timeout=2)
                dirty = bool(status.stdout.strip()) if status.returncode == 0 else None
        except (OSError, subprocess.TimeoutExpired):
            pass
        return {"schema_version": 1, "config": config, "embedding": self.embedding_identity(),
                "code_version": commit, "repository_commit": commit, "dirty": dirty,
                "code_hash": canonical_hash(hashes), "code_files": hashes,
                "dependency_hash": canonical_hash(dependency_files),
                "dependency_files": dependency_files,
                "prompt_version": "railhub-chat-agent-v1",
                "prompt_hash": file_hash("railhub_runtime/runtime.py"),
                "legacy_prompt_hash": file_hash("prompt_template.txt"),
                "tool_schema_version": "railhub-read-tools-v1",
                "tool_schema_hash": file_hash("railhub_runtime/tools.py"),
                "index_manifest_id": index_manifest_id,
                "manifest_file_hash": manifest_file_hash,
                "corpus_snapshot_id": corpus_snapshot_id,
                "manifest_state": manifest_state,
                "retrieval_version": "chroma-distance-rerank-v1",
                "execution_mode": self.execution_mode,
                "config_hash": canonical_hash(config)}

    snapshot = public_snapshot
