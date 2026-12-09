"""Durable local execution state; readers never execute work.

SQLite is the queue and the event log.  Every method opens its own connection so
the API, worker and synchronous retrieval threads can safely share a Store.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from .contracts import HarnessError, TERMINAL_STATES


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def json_dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def sanitize(value: Any) -> Any:
    """Remove credential fields before snapshots/errors enter persistent logs."""
    if isinstance(value, dict):
        return {str(key): ("[REDACTED]" if re.search(
            r"(^|_)(api_key|access_token|refresh_token|password|secret|authorization|credential)s?$",
            str(key), re.I) else sanitize(item)) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [sanitize(item) for item in value]
    if isinstance(value, str):
        value = re.sub(r"\bsk-[A-Za-z0-9_-]{16,}", "[REDACTED]", value)
        return re.sub(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]{12,}", "Bearer [REDACTED]", value)
    return value


def fingerprint(value: Any) -> str:
    return hashlib.sha256(json_dump(value).encode()).hexdigest()


class Store:
    def __init__(self, path: str | Path):
        self.path = str(path)
        self._anchor = None
        self._uri = self.path == ":memory:"
        if self._uri:
            self._database = f"file:railhub_{uuid.uuid4().hex}?mode=memory&cache=shared"
            self._anchor = sqlite3.connect(self._database, uri=True)
        else:
            self.path = str(Path(path).expanduser().resolve())
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
            self._database = self.path
        self._initialize()

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        """Commit on success and roll back on exception; use transaction for a write lock."""
        db = sqlite3.connect(self._database, timeout=30, uri=self._uri)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=30000")
        try:
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            yield db

    def _initialize(self) -> None:
        with self.connection() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
            CREATE TABLE IF NOT EXISTS config_snapshots (
                snapshot_id TEXT PRIMARY KEY, payload TEXT NOT NULL, created_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS sessions (
                owner TEXT NOT NULL, session_id TEXT NOT NULL, created_at TEXT NOT NULL,
                PRIMARY KEY(owner, session_id));
            CREATE TABLE IF NOT EXISTS runs (
                run_id TEXT PRIMARY KEY, owner TEXT NOT NULL, session_id TEXT NOT NULL,
                input TEXT NOT NULL, mode TEXT NOT NULL, execution_mode TEXT NOT NULL,
                status TEXT NOT NULL, outcome TEXT, answer TEXT, citations TEXT NOT NULL DEFAULT '[]',
                error TEXT, config_snapshot_id TEXT NOT NULL REFERENCES config_snapshots(snapshot_id),
                parent_run_id TEXT, idempotency_key TEXT, request_hash TEXT NOT NULL,
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL, started_at TEXT, finished_at TEXT,
                terminal_seq INTEGER, last_seq INTEGER NOT NULL DEFAULT 0, attempt INTEGER NOT NULL DEFAULT 0,
                cancel_requested INTEGER NOT NULL DEFAULT 0, worker_id TEXT, usage TEXT,
                UNIQUE(owner, idempotency_key));
            CREATE INDEX IF NOT EXISTS runs_queue ON runs(status, created_at);
            CREATE INDEX IF NOT EXISTS runs_owner_session ON runs(owner, session_id, created_at);
            CREATE TABLE IF NOT EXISTS run_events (
                run_id TEXT NOT NULL REFERENCES runs(run_id), seq INTEGER NOT NULL,
                type TEXT NOT NULL, timestamp TEXT NOT NULL, step_id TEXT, parent_step_id TEXT,
                tool_call_id TEXT, attempt INTEGER NOT NULL DEFAULT 1, payload TEXT NOT NULL,
                PRIMARY KEY(run_id, seq));
            CREATE TABLE IF NOT EXISTS artifacts (
                artifact_id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(run_id),
                kind TEXT NOT NULL, payload TEXT NOT NULL, content_hash TEXT NOT NULL, created_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS evidence (
                evidence_id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(run_id),
                identity_hash TEXT NOT NULL, citation_id TEXT NOT NULL, payload TEXT NOT NULL,
                created_at TEXT NOT NULL, UNIQUE(run_id, identity_hash), UNIQUE(run_id, citation_id));
            CREATE TABLE IF NOT EXISTS tool_invocations (
                run_id TEXT NOT NULL REFERENCES runs(run_id), tool_call_id TEXT NOT NULL,
                attempt INTEGER NOT NULL, step_id TEXT, name TEXT NOT NULL, arguments TEXT NOT NULL,
                status TEXT NOT NULL, output_ref TEXT, error TEXT, started_at TEXT, finished_at TEXT,
                PRIMARY KEY(run_id, tool_call_id, attempt));
            CREATE TABLE IF NOT EXISTS checkpoints (
                run_id TEXT PRIMARY KEY REFERENCES runs(run_id), payload TEXT NOT NULL,
                event_seq INTEGER NOT NULL, updated_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT, owner TEXT NOT NULL, session_id TEXT NOT NULL,
                run_id TEXT NOT NULL REFERENCES runs(run_id), role TEXT NOT NULL, content TEXT NOT NULL,
                created_at TEXT NOT NULL, UNIQUE(run_id, role));
            """)

    @staticmethod
    def _require(db: sqlite3.Connection, run_id: str, owner: str | None = None) -> sqlite3.Row:
        row = db.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
        if row is None or (owner is not None and row["owner"] != owner):
            raise HarnessError("RUN_NOT_FOUND", "Run not found in the current account.")
        return row

    def _run_dict(self, db: sqlite3.Connection, row: sqlite3.Row) -> dict:
        run = dict(row)
        for key in ("error", "usage", "citations"):
            run[key] = json.loads(run[key]) if run.get(key) else ([] if key == "citations" else None)
        snap = db.execute("SELECT payload FROM config_snapshots WHERE snapshot_id=?", (run["config_snapshot_id"],)).fetchone()
        run["config_snapshot"] = json.loads(snap[0]) if snap else {}
        run["cancel_requested"] = bool(run["cancel_requested"])
        run["evaluation_status"] = "not_evaluated"
        preflight = db.execute("SELECT payload FROM run_events WHERE run_id=? AND type='preflight.started' ORDER BY seq LIMIT 1", (run["run_id"],)).fetchone()
        run["knowledge_required"] = json.loads(preflight[0]).get("knowledge_required") if preflight else None
        return run

    def create_run(self, input: str, session_id: str | None = None, settings_snapshot: dict | None = None,
                   owner: str = "local", idempotency_key: str | None = None,
                   parent_run_id: str | None = None, mode: str = "agent", execution_mode: str = "live") -> dict:
        if not isinstance(input, str) or not input.strip() or len(input) > 50000:
            raise HarnessError("INVALID_INPUT", "Input must contain 1 to 50,000 characters.")
        if mode not in {"agent", "rag"}:
            raise HarnessError("INVALID_MODE", "Supported execution modes are agent and rag.")
        snapshot = sanitize(settings_snapshot or {})
        snapshot_id = "config_" + fingerprint(snapshot)
        request_hash = fingerprint({"input": input.strip(), "session_id": session_id, "mode": mode,
                                    "parent_run_id": parent_run_id,
                                    "execution_mode": execution_mode})
        now = utcnow()
        with self.transaction() as db:
            if idempotency_key:
                existing = db.execute("SELECT * FROM runs WHERE owner=? AND idempotency_key=?", (owner, idempotency_key)).fetchone()
                if existing:
                    if existing["request_hash"] != request_hash:
                        raise HarnessError("IDEMPOTENCY_CONFLICT", "This idempotency key was already used for a different request.")
                    return self._run_dict(db, existing)
            if parent_run_id:
                self._require(db, parent_run_id, owner)
            run_id = "run_" + uuid.uuid4().hex
            session_id = session_id or "session_" + uuid.uuid4().hex
            db.execute("INSERT OR IGNORE INTO config_snapshots VALUES (?,?,?)", (snapshot_id, json_dump(snapshot), now))
            db.execute("INSERT OR IGNORE INTO sessions VALUES (?,?,?)", (owner, session_id, now))
            db.execute("""INSERT INTO runs(run_id,owner,session_id,input,mode,execution_mode,status,
                config_snapshot_id,parent_run_id,idempotency_key,request_hash,created_at,updated_at)
                VALUES(?,?,?,?,?,?,'queued',?,?,?,?,?,?)""", (run_id, owner, session_id, input.strip(), mode,
                execution_mode, snapshot_id, parent_run_id, idempotency_key, request_hash, now, now))
            self._append(db, run_id, "run.created", {"mode": mode, "execution_mode": execution_mode})
            return self._run_dict(db, self._require(db, run_id))

    def get_run(self, run_id: str, owner: str | None = None) -> dict:
        with self.connection() as db:
            return self._run_dict(db, self._require(db, run_id, owner))

    def list_runs(self, owner: str = "local", session_id: str | None = None, limit: int = 50,
                  offset: int = 0, status: str | None = None) -> list[dict]:
        clauses, args = ["owner=?"], [owner]
        if session_id is not None:
            clauses.append("session_id=?"); args.append(session_id)
        if status is not None:
            clauses.append("status=?"); args.append(status)
        with self.connection() as db:
            rows = db.execute("SELECT * FROM runs WHERE " + " AND ".join(clauses) +
                              " ORDER BY created_at DESC, rowid DESC LIMIT ? OFFSET ?",
                              (*args, max(1, min(limit, 500)), max(0, offset))).fetchall()
            return [self._run_dict(db, row) for row in rows]

    @staticmethod
    def _event(row: sqlite3.Row) -> dict:
        event = dict(row)
        event.update(schema_version=1, event_id=f"{event['run_id']}:{event['seq']}")
        event["payload"] = json.loads(event["payload"])
        return event

    def _append(self, db: sqlite3.Connection, run_id: str, event_type: str, payload: dict | None = None,
                step_id: str | None = None, parent_step_id: str | None = None,
                tool_call_id: str | None = None, attempt: int | None = None) -> dict:
        row = self._require(db, run_id)
        seq = row["last_seq"] + 1
        now = utcnow()
        db.execute("UPDATE runs SET last_seq=?, updated_at=? WHERE run_id=?", (seq, now, run_id))
        db.execute("INSERT INTO run_events VALUES (?,?,?,?,?,?,?,?,?)", (run_id, seq, event_type, now,
            step_id, parent_step_id, tool_call_id, attempt or max(row["attempt"], 1), json_dump(sanitize(payload or {}))))
        return self._event(db.execute("SELECT * FROM run_events WHERE run_id=? AND seq=?", (run_id, seq)).fetchone())

    def append_event(self, run_id: str, event_type: str, payload: dict | None = None, **fields) -> dict:
        with self.transaction() as db:
            row = self._require(db, run_id)
            if row["status"] in TERMINAL_STATES:
                raise HarnessError("RUN_TERMINAL", "Cannot append execution events after this run ended.")
            return self._append(db, run_id, event_type, payload, **fields)

    append = append_event

    def events(self, run_id: str, after_seq: int = 0, limit: int = 500, owner: str | None = None) -> list[dict]:
        with self.connection() as db:
            self._require(db, run_id, owner)
            return [self._event(row) for row in db.execute(
                "SELECT * FROM run_events WHERE run_id=? AND seq>? ORDER BY seq LIMIT ?",
                (run_id, max(after_seq, 0), max(1, min(limit, 5000))))]

    def claim_next(self, worker_id: str = "local-worker") -> dict | None:
        with self.transaction() as db:
            row = db.execute("SELECT * FROM runs WHERE status='queued' ORDER BY created_at,rowid LIMIT 1").fetchone()
            if row is None:
                return None
            return self._claim(db, row, worker_id)

    def claim_run(self, run_id: str, worker_id: str = "direct") -> dict:
        with self.transaction() as db:
            row = self._require(db, run_id)
            if row["status"] != "queued":
                raise HarnessError("RUN_NOT_QUEUED", "Only a queued run can be claimed.")
            return self._claim(db, row, worker_id)

    def _claim(self, db, row, worker_id) -> dict:
        now, run_id = utcnow(), row["run_id"]
        db.execute("UPDATE runs SET status='running', started_at=COALESCE(started_at,?), updated_at=?,"
                   "attempt=attempt+1,worker_id=? WHERE run_id=?", (now, now, worker_id, run_id))
        db.execute("INSERT OR IGNORE INTO messages(owner,session_id,run_id,role,content,created_at) VALUES(?,?,?,'user',?,?)",
                   (row["owner"], row["session_id"], run_id, row["input"], now))
        self._append(db, run_id, "run.resumed" if row["attempt"] else "run.started", {"worker_id": worker_id})
        return self._run_dict(db, self._require(db, run_id))

    def finish_run(self, run_id: str, status: str, outcome: str | None = None,
                   answer: str | None = None, error: dict | None = None,
                   citations: list | None = None, usage: dict | None = None) -> dict:
        if status not in TERMINAL_STATES:
            raise ValueError("finish_run requires a terminal status")
        with self.transaction() as db:
            row = self._require(db, run_id)
            if row["status"] in TERMINAL_STATES:
                return self._run_dict(db, row)
            if row["cancel_requested"] and status == "completed":
                status, outcome, answer, citations = "cancelled", None, None, []
            if status == "interrupted":
                self._interrupt_tools(db, run_id)
            if status == "completed":
                self._append(db, run_id, "answer.final", {"answer": answer or "", "outcome": outcome,
                                                           "citations": citations or []})
                db.execute("INSERT OR IGNORE INTO messages(owner,session_id,run_id,role,content,created_at) VALUES(?,?,?,'assistant',?,?)",
                           (row["owner"], row["session_id"], run_id, answer or "", utcnow()))
            event = self._append(db, run_id, "run." + status, {"status": status, "outcome": outcome,
                                                              "error": sanitize(error), "usage": usage})
            now = utcnow()
            db.execute("""UPDATE runs SET status=?, outcome=?, answer=?, error=?, citations=?, usage=?,
                finished_at=?,updated_at=?,terminal_seq=? WHERE run_id=?""", (status, outcome, answer,
                json_dump(sanitize(error)) if error else None, json_dump(citations or []),
                json_dump(usage) if usage is not None else None, now, now, event["seq"], run_id))
            return self._run_dict(db, self._require(db, run_id))

    def request_cancel(self, run_id: str, owner: str | None = None) -> dict:
        with self.transaction() as db:
            row = self._require(db, run_id, owner)
            if row["status"] in TERMINAL_STATES:
                return self._run_dict(db, row)
            db.execute("UPDATE runs SET cancel_requested=1,status='cancelling' WHERE run_id=?", (run_id,))
            self._append(db, run_id, "run.cancel_requested", {})
            if row["status"] == "queued":
                event = self._append(db, run_id, "run.cancelled", {"status": "cancelled"})
                db.execute("UPDATE runs SET status='cancelled',finished_at=?,terminal_seq=? WHERE run_id=?",
                           (utcnow(), event["seq"], run_id))
            return self._run_dict(db, self._require(db, run_id))

    def mark_interrupted(self, reason: str = "The exclusive worker restarted before this run finished.") -> list[str]:
        """Only call after acquiring the exclusive worker lock."""
        with self.transaction() as db:
            rows = db.execute("SELECT * FROM runs WHERE status IN ('running','cancelling')").fetchall()
            for row in rows:
                self._interrupt_tools(db, row["run_id"])
                event = self._append(db, row["run_id"], "run.interrupted", {"reason": reason})
                db.execute("UPDATE runs SET status='interrupted',finished_at=?,terminal_seq=?,worker_id=NULL WHERE run_id=?",
                           (utcnow(), event["seq"], row["run_id"]))
            return [row["run_id"] for row in rows]

    def _interrupt_tools(self, db, run_id):
        error = {"code": "WORKER_INTERRUPTED", "message": "The executor stopped before confirming this read-only tool result."}
        for tool in db.execute("SELECT * FROM tool_invocations WHERE run_id=? AND status='running'", (run_id,)).fetchall():
            db.execute("UPDATE tool_invocations SET status='interrupted',error=?,finished_at=? "
                       "WHERE run_id=? AND tool_call_id=? AND attempt=?", (json_dump(error), utcnow(),
                       run_id, tool["tool_call_id"], tool["attempt"]))
            self._append(db, run_id, "tool.failed", {"tool_name": tool["name"], "interrupted": True, "error": error},
                         step_id=tool["step_id"], tool_call_id=tool["tool_call_id"], attempt=tool["attempt"])
        pending_models = db.execute("""SELECT s.* FROM run_events s WHERE s.run_id=? AND s.type='model.started'
            AND NOT EXISTS (SELECT 1 FROM run_events e WHERE e.run_id=s.run_id AND e.step_id=s.step_id
                AND e.attempt=s.attempt AND e.seq>s.seq AND e.type IN ('model.completed','model.failed'))""", (run_id,)).fetchall()
        for step in pending_models:
            self._append(db, run_id, "model.failed", {"interrupted": True, "error": {
                "code": "WORKER_INTERRUPTED", "message": "The executor stopped before confirming this model result."},
                "generation_id": json.loads(step["payload"]).get("generation_id")},
                step_id=step["step_id"], attempt=step["attempt"])

    def _resume_error(self, db, row, current_snapshot):
        if row["status"] != "interrupted":
            return HarnessError("RESUME_NOT_ALLOWED", "Only an interrupted run can resume.")
        if row["cancel_requested"]:
            return HarnessError("RESUME_NOT_ALLOWED", "This run was cancelled; create a new run instead.")
        if "config_" + fingerprint(sanitize(current_snapshot)) != row["config_snapshot_id"]:
            return HarnessError("RESUME_CONFIG_CHANGED", "Code, settings or data snapshot changed; rerun as a new task.")
        if not db.execute("SELECT 1 FROM checkpoints WHERE run_id=?", (row["run_id"],)).fetchone():
            return HarnessError("CHECKPOINT_UNAVAILABLE", "No durable checkpoint is available; create a new run instead.")
        own_message = db.execute("SELECT id FROM messages WHERE run_id=? AND role='user'", (row["run_id"],)).fetchone()
        if own_message and db.execute("SELECT 1 FROM messages WHERE owner=? AND session_id=? AND id>? AND run_id<>? LIMIT 1",
                (row["owner"], row["session_id"], own_message[0], row["run_id"])).fetchone():
            return HarnessError("RESUME_SESSION_ADVANCED", "This conversation has advanced since the interrupted run; create a new run instead.")
        return None

    def resume_status(self, run_id: str, current_snapshot: dict, owner: str | None = None) -> dict:
        with self.connection() as db:
            row = self._require(db, run_id, owner)
            error = self._resume_error(db, row, current_snapshot)
            return {"can_resume": error is None, "code": error.code if error else None,
                    "reason": error.message if error else None}

    def resume_run(self, run_id: str, current_snapshot: dict, owner: str | None = None) -> dict:
        with self.transaction() as db:
            row = self._require(db, run_id, owner)
            error = self._resume_error(db, row, current_snapshot)
            if error:
                raise error
            db.execute("UPDATE runs SET status='queued',finished_at=NULL,terminal_seq=NULL,error=NULL,worker_id=NULL WHERE run_id=?", (run_id,))
            self._append(db, run_id, "run.resume_requested", {"checkpoint_available": True})
            return self._run_dict(db, self._require(db, run_id))

    def rerun(self, run_id: str, current_snapshot: dict, owner: str = "local", idempotency_key: str | None = None) -> dict:
        old = self.get_run(run_id, owner)
        return self.create_run(old["input"], old["session_id"], current_snapshot, owner,
                               idempotency_key, run_id, old["mode"], old["execution_mode"])

    def save_checkpoint(self, run_id: str, payload: dict) -> None:
        with self.transaction() as db:
            row = self._require(db, run_id)
            db.execute("INSERT INTO checkpoints VALUES (?,?,?,?) ON CONFLICT(run_id) DO UPDATE SET "
                       "payload=excluded.payload,event_seq=excluded.event_seq,updated_at=excluded.updated_at",
                       (run_id, json_dump(sanitize(payload)), row["last_seq"], utcnow()))

    def get_checkpoint(self, run_id: str) -> dict | None:
        with self.connection() as db:
            row = db.execute("SELECT payload,event_seq,updated_at FROM checkpoints WHERE run_id=?", (run_id,)).fetchone()
            if row is None:
                return None
            return {**json.loads(row["payload"]), "event_seq": row["event_seq"], "checkpoint_updated_at": row["updated_at"]}

    def save_artifact(self, run_id: str, kind: str, payload: Any) -> str:
        artifact_id, content = "artifact_" + uuid.uuid4().hex, json_dump(sanitize(payload))
        with self.transaction() as db:
            self._require(db, run_id)
            db.execute("INSERT INTO artifacts VALUES (?,?,?,?,?,?)", (artifact_id, run_id, kind, content,
                hashlib.sha256(content.encode()).hexdigest(), utcnow()))
        return artifact_id

    def get_artifact(self, artifact_id: str, owner: str | None = None) -> dict:
        with self.connection() as db:
            row = db.execute("SELECT * FROM artifacts WHERE artifact_id=?", (artifact_id,)).fetchone()
            if row is None:
                raise HarnessError("ARTIFACT_NOT_FOUND", "Artifact not found.")
            self._require(db, row["run_id"], owner)
            result = dict(row); result["payload"] = json.loads(result["payload"])
            return result

    def save_evidence(self, run_id: str, item: dict) -> dict:
        item = sanitize(dict(item))
        text = item.get("text", item.get("page_content", ""))
        item["text"] = text
        item.setdefault("content_hash", hashlib.sha256(text.encode()).hexdigest())
        identity = fingerprint({k: item.get(k) for k in ("source_id", "chunk_id", "corpus_snapshot_id", "content_hash")})
        with self.transaction() as db:
            existing = db.execute("SELECT * FROM evidence WHERE run_id=? AND identity_hash=?", (run_id, identity)).fetchone()
            if existing:
                # Evidence identity is reusable; query-specific ranking/scores
                # belong to this particular observation, not the first search.
                stored = json.loads(existing["payload"])
                return {**stored, **item, "evidence_id": stored["evidence_id"],
                        "citation_id": stored["citation_id"], "run_id": run_id}
            count = db.execute("SELECT COUNT(*) FROM evidence WHERE run_id=?", (run_id,)).fetchone()[0]
            item.update(evidence_id="evidence_" + uuid.uuid4().hex, citation_id=f"S{count+1}", run_id=run_id)
            db.execute("INSERT INTO evidence VALUES (?,?,?,?,?,?)", (item["evidence_id"], run_id, identity,
                       item["citation_id"], json_dump(item), utcnow()))
            return item

    def list_evidence(self, run_id: str, owner: str | None = None) -> list[dict]:
        with self.connection() as db:
            self._require(db, run_id, owner)
            return [json.loads(row[0]) for row in db.execute("SELECT payload FROM evidence WHERE run_id=? ORDER BY rowid", (run_id,))]

    def save_tool_invocation(self, run_id: str, tool_call_id: str, attempt: int, name: str, arguments: dict,
                             status: str, step_id: str | None = None, output_ref: str | None = None,
                             error: dict | None = None) -> None:
        now = utcnow()
        with self.transaction() as db:
            db.execute("""INSERT INTO tool_invocations VALUES (?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(run_id,tool_call_id,attempt) DO UPDATE SET status=excluded.status,
                output_ref=excluded.output_ref,error=excluded.error,finished_at=excluded.finished_at""",
                (run_id, tool_call_id, attempt, step_id, name, json_dump(sanitize(arguments)), status,
                 output_ref, json_dump(sanitize(error)) if error else None, now,
                 now if status in {"completed", "failed", "cancelled"} else None))

    def tool_invocations(self, run_id: str) -> list[dict]:
        with self.connection() as db:
            rows = db.execute("SELECT * FROM tool_invocations WHERE run_id=? ORDER BY rowid", (run_id,)).fetchall()
            result = []
            for row in rows:
                item = dict(row)
                item["arguments"] = json.loads(item["arguments"])
                item["error"] = json.loads(item["error"]) if item["error"] else None
                result.append(item)
            return result

    def history(self, session_id: str, owner: str = "local", limit: int = 20,
                exclude_run_id: str | None = None) -> list[dict]:
        sql, args = "SELECT * FROM messages WHERE owner=? AND session_id=?", [owner, session_id]
        if exclude_run_id:
            sql += " AND run_id<>?"; args.append(exclude_run_id)
        with self.connection() as db:
            rows = db.execute(sql + " ORDER BY id DESC LIMIT ?", (*args, max(0, min(limit, 200)))).fetchall()
            return [dict(row) for row in reversed(rows)]

    def append_message(self, run_id: str, role: str, content: str) -> None:
        with self.transaction() as db:
            row = self._require(db, run_id)
            db.execute("INSERT OR IGNORE INTO messages(owner,session_id,run_id,role,content,created_at) VALUES(?,?,?,?,?,?)",
                       (row["owner"], row["session_id"], run_id, role, content, utcnow()))
