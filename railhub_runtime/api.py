"""HTTP adapters: chat and monitoring share a single durable RunService."""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
import time
from typing import Literal
import uuid

from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from .contracts import HarnessError, TERMINAL_STATES
from .evaluation import EvaluationService
from .knowledge import KnowledgeService
from .model import ModelAdapter
from .runtime import Runtime
from .settings import Settings
from .store import Store
from .worker import Worker


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    input: str = Field(min_length=1, max_length=16000)
    session_id: str | None = Field(default=None, max_length=160, pattern=r"^[A-Za-z0-9_.:-]+$")
    mode: Literal["agent"] = "agent"
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=160)


class LegacyRequest(RunRequest):
    stream: bool = False


class RerunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=160)


class ProbeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=1, max_length=4000)
    top_k: int = Field(default=5, ge=1, le=10)


class BatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    suite_id: str = Field(min_length=1, max_length=160)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=160)


def local_owner(request: Request) -> str:
    """Root RailHub is explicitly localhost single user; session_id is not auth."""
    local = {"127.0.0.1", "::1", "localhost"}
    if not request.client or request.client.host not in local or request.url.hostname not in local:
        raise HTTPException(403, detail={"code": "LOCAL_DEPLOYMENT_ONLY", "message": "Open this single-user RailHub server on localhost. Remote multi-user access requires an authentication adapter."})
    origin = request.headers.get("origin")
    allowed = {f"{request.url.scheme}://{request.url.netloc}", "http://127.0.0.1:5173", "http://localhost:5173"}
    allowed.update(o.strip() for o in os.environ.get("RAILHUB_ALLOWED_ORIGINS", "").split(",") if o.strip())
    if origin and origin not in allowed:
        raise HTTPException(403, detail={"code": "ORIGIN_REJECTED", "message": "Use the RailHub page from the configured origin."})
    return "local"


def http_status(error: HarnessError) -> int:
    if error.code.endswith("NOT_FOUND") or error.code == "NOT_FOUND":
        return 404
    if error.code in {"IDEMPOTENCY_CONFLICT", "RUN_NOT_FINISHED", "RESUME_NOT_ALLOWED", "RESUME_CONFIG_CHANGED", "RESUME_SESSION_ADVANCED", "CHECKPOINT_UNAVAILABLE", "DATASET_UNAVAILABLE", "RUN_TERMINAL", "RUN_NOT_QUEUED"}:
        return 409
    if error.code.startswith(("INVALID_", "CURSOR_")):
        return 400
    return 503


class RunService:
    def __init__(self, settings, store, model, knowledge):
        self.settings, self.store, self.model, self.knowledge = settings, store, model, knowledge
        self.runtime = Runtime(store, settings, model, knowledge)
        self.worker = Worker(store, self.runtime)
        self.evaluations = EvaluationService(store, settings, self.create_run)

    def create_run(self, input, session_id=None, idempotency_key=None, owner="local", mode="agent", parent_run_id=None):
        return self.store.create_run(input=input, session_id=session_id, settings_snapshot=self.settings.public_snapshot(),
                                     owner=owner, idempotency_key=idempotency_key, parent_run_id=parent_run_id,
                                     mode=mode, execution_mode=self.settings.execution_mode)

    def detail(self, run_id, owner="local"):
        run = self.store.get_run(run_id, owner=owner)
        evidence = self.store.list_evidence(run_id, owner=owner)
        cited = set()
        for ref in run.get("citations", []):
            cited.add(ref.get("evidence_id") if isinstance(ref, dict) else ref)
            if isinstance(ref, dict):
                cited.add(ref.get("citation_id"))
        context_refs = set()
        cursor = 0
        while True:
            events = self.store.events(run_id, after_seq=cursor, limit=1000, owner=owner)
            if not events:
                break
            for event in events:
                if event["type"] in {"context.prepared", "context.compacted"}:
                    for ref in event["payload"].get("evidence_refs", []):
                        if isinstance(ref, str):
                            context_refs.add(ref)
            cursor = events[-1]["seq"]
        for item in evidence:
            item["ref"] = item.get("citation_id", item.get("ref"))
            item["cited"] = item["evidence_id"] in cited or item.get("ref") in cited
            item["used_in_context"] = item["evidence_id"] in context_refs or item.get("ref") in context_refs or item.get("used_in_context", False)
        run["evidence"] = evidence
        latest = self.evaluations.latest(run_id, owner)
        applicable = latest is not None and latest["evaluated_terminal_seq"] == run["terminal_seq"] and run["terminal_seq"] is not None
        run["latest_evaluation"] = latest if applicable else None
        run["previous_evaluation"] = latest if latest and not applicable else None
        run["evaluation_status"] = run["latest_evaluation"]["status"] if run["latest_evaluation"] else "not_evaluated"
        resume = self.store.resume_status(run_id, self.settings.public_snapshot(), owner=owner)
        run["can_resume"], run["resume_reason"] = resume["can_resume"], resume["reason"]
        run.pop("owner", None)
        run.pop("request_hash", None)
        return run


def create_app(settings: Settings | None = None, *, model=None, knowledge=None, start_worker=True) -> FastAPI:
    settings = settings or Settings.from_env()
    store = Store(settings.database_path)
    service = RunService(settings, store, model or ModelAdapter(settings), knowledge or KnowledgeService(settings))

    @asynccontextmanager
    async def lifespan(app):
        acquired = await service.worker.start() if start_worker else False
        if acquired:
            await service.evaluations.start()
        try:
            yield
        finally:
            if acquired:
                await service.evaluations.stop()
                await service.worker.stop()
            close = getattr(service.model, "close", None)
            if close:
                result = close()
                if hasattr(result, "__await__"):
                    await result

    app = FastAPI(title="RailHub", version="1.0.0", lifespan=lifespan)
    app.state.service, app.state.store, app.state.settings = service, store, settings

    @app.exception_handler(HarnessError)
    async def harness_error(request, error):
        return JSONResponse(status_code=http_status(error), content={"error": error.as_dict()})

    from agent_harness.web import create_harness_router
    app.include_router(create_harness_router(settings.repo_root / "experiments/local/web-runs"))

    @app.get("/health/live")
    async def live():
        return {"status": "live", "deployment": "local-single-user"}

    @app.get("/health/ready")
    async def ready(owner=Depends(local_owner)):
        result = await asyncio.to_thread(service.knowledge.status)
        provider_ready = bool(settings.chat_api_key) or model is not None
        is_ready = result.get("ready", False) and provider_ready and service.worker.is_running
        return JSONResponse(status_code=200 if is_ready else 503, content={"ready": is_ready, "knowledge": result,
            "model_configured": provider_ready, "execution_worker_owned_here": service.worker.owns_lock})

    @app.post("/api/runs", status_code=202)
    def create_run(body: RunRequest, owner=Depends(local_owner)):
        run = service.create_run(**body.model_dump(), owner=owner)
        return service.detail(run["run_id"], owner)

    @app.get("/api/runs")
    def runs(session_id: str | None = None, status: str | None = None, mode: str | None = None,
             evaluation_status: str | None = None, created_after: str | None = None, created_before: str | None = None,
             limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), owner=Depends(local_owner)):
        clauses, params = ["owner=?"], [owner]
        for key, value in (("session_id", session_id), ("status", status), ("mode", mode)):
            if value:
                clauses.append(f"{key}=?")
                params.append(value)
        for op, value in ((">=", created_after), ("<=", created_before)):
            if value:
                clauses.append(f"created_at{op}?")
                params.append(value)
        if evaluation_status:
            clauses.append("COALESCE((SELECT status FROM eval_evaluations e WHERE e.run_id=runs.run_id AND e.owner=runs.owner AND json_extract(e.saved_output_json,'$.run.terminal_seq')=runs.terminal_seq ORDER BY created_at DESC LIMIT 1),'not_evaluated')=?")
            params.append(evaluation_status)
        where = " AND ".join(clauses)
        with store.connection() as db:
            total = db.execute(f"SELECT COUNT(*) FROM runs WHERE {where}", params).fetchone()[0]
            rows = db.execute(f"SELECT run_id FROM runs WHERE {where} ORDER BY created_at DESC,rowid DESC LIMIT ? OFFSET ?", (*params, limit, offset)).fetchall()
        items = []
        for row in rows:
            item = store.get_run(row["run_id"], owner=owner)
            evaluation = service.evaluations.latest(item["run_id"], owner)
            item["evaluation_status"] = evaluation["status"] if evaluation and evaluation["evaluated_terminal_seq"] == item["terminal_seq"] and item["terminal_seq"] is not None else "not_evaluated"
            item.pop("owner", None)
            item.pop("request_hash", None)
            items.append(item)
        return {"items": items, "total": total, "limit": limit, "offset": offset}

    @app.get("/api/runs/{run_id}")
    def detail(run_id: str, owner=Depends(local_owner)):
        return service.detail(run_id, owner)

    @app.get("/api/runs/{run_id}/trace")
    def trace(run_id: str, after_seq: int = Query(0, ge=0), limit: int = Query(500, ge=1, le=2000), owner=Depends(local_owner)):
        run = store.get_run(run_id, owner=owner)
        if after_seq > run["last_seq"]:
            raise HarnessError("CURSOR_OUT_OF_RANGE", "The cursor is ahead of this run's event log.")
        items = store.events(run_id, after_seq, limit, owner=owner)
        cursor = items[-1]["seq"] if items else after_seq
        return {"items": items, "next_seq": cursor, "has_more": cursor < run["last_seq"]}

    @app.get("/api/runs/{run_id}/events")
    async def events(run_id: str, request: Request, after_seq: int | None = Query(None, ge=0), owner=Depends(local_owner)):
        run = store.get_run(run_id, owner=owner)
        cursor = 0
        header = request.headers.get("last-event-id")
        if header:
            try:
                header_run, header_seq = header.rsplit(":", 1)
                if header_run != run_id or int(header_seq) < 0:
                    raise ValueError()
                cursor = int(header_seq)
            except ValueError:
                raise HarnessError("CURSOR_INVALID", "Last-Event-ID must identify an event in this run.") from None
        if after_seq is not None:
            cursor = after_seq
        if cursor > run["last_seq"]:
            raise HarnessError("CURSOR_OUT_OF_RANGE", "The cursor is ahead of this run's event log.")

        async def stream():
            current = cursor
            heartbeat = time.monotonic()
            while not await request.is_disconnected():
                batch = store.events(run_id, current, 500, owner=owner)
                for event in batch:
                    current = event["seq"]
                    yield f"id: {event['event_id']}\nevent: {event['type']}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"
                latest = store.get_run(run_id, owner=owner)
                if latest["status"] in TERMINAL_STATES and latest["terminal_seq"] is not None and current >= latest["terminal_seq"]:
                    return
                if time.monotonic() - heartbeat >= 10:
                    yield ": keep-alive\n\n"
                    heartbeat = time.monotonic()
                await asyncio.sleep(0.1)
        return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"})

    @app.post("/api/runs/{run_id}/cancel")
    def cancel(run_id: str, owner=Depends(local_owner)):
        store.request_cancel(run_id, owner)
        return service.detail(run_id, owner)

    @app.post("/api/runs/{run_id}/resume", status_code=202)
    def resume(run_id: str, owner=Depends(local_owner)):
        store.resume_run(run_id, settings.public_snapshot(), owner=owner)
        return service.detail(run_id, owner)

    @app.post("/api/runs/{run_id}/rerun", status_code=202)
    def rerun(run_id: str, body: RerunRequest | None = None, owner=Depends(local_owner)):
        original = store.get_run(run_id, owner=owner)
        run = service.create_run(original["input"], session_id=None, owner=owner,
                                 idempotency_key=body.idempotency_key if body else None,
                                 parent_run_id=run_id, mode=original["mode"])
        return service.detail(run["run_id"], owner)

    @app.get("/api/artifacts/{artifact_id}")
    def artifact(artifact_id: str, owner=Depends(local_owner)):
        return store.get_artifact(artifact_id, owner=owner)

    @app.post("/api/runs/{run_id}/evaluations", status_code=202)
    def evaluate(run_id: str, owner=Depends(local_owner)):
        return service.evaluations.create_evaluation(run_id, owner)

    @app.get("/api/evaluations/{evaluation_id}")
    def evaluation(evaluation_id: str, owner=Depends(local_owner)):
        return service.evaluations.get_evaluation(evaluation_id, owner)

    @app.get("/api/test-suites")
    def suites(owner=Depends(local_owner)):
        return {"items": service.evaluations.suites()}

    @app.post("/api/test-runs", status_code=202)
    def create_batch(body: BatchRequest, owner=Depends(local_owner)):
        return service.evaluations.create_batch(body.suite_id, owner, body.idempotency_key)

    @app.get("/api/test-runs")
    def batches(limit: int = Query(50, ge=1, le=200), owner=Depends(local_owner)):
        return {"items": service.evaluations.list_batches(owner, limit)}

    @app.get("/api/test-runs/{test_run_id}")
    def batch(test_run_id: str, owner=Depends(local_owner)):
        return service.evaluations.get_batch(test_run_id, owner)

    @app.get("/api/comparisons")
    def compare(baseline_id: str, candidate_id: str, owner=Depends(local_owner)):
        return service.evaluations.compare(baseline_id, candidate_id, owner)

    @app.get("/api/knowledge/status")
    async def knowledge_status(owner=Depends(local_owner)):
        return await asyncio.to_thread(service.knowledge.status)

    @app.post("/api/knowledge/probe")
    async def probe(body: ProbeRequest, owner=Depends(local_owner)):
        return await asyncio.to_thread(service.knowledge.search, body.query, top_k=body.top_k)

    @app.post("/api/files/input")
    async def upload(file: UploadFile = File(...), owner=Depends(local_owner)):
        name = file.filename or ""
        if Path(name).name != name or "/" in name or "\\" in name or Path(name).suffix.lower() not in {".pdf", ".txt", ".csv"}:
            raise HarnessError("INVALID_FILENAME", "Upload a PDF, TXT or CSV with a plain filename.")
        directory = settings.repo_root / "input"
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / f"{uuid.uuid4().hex}_{name}"
        total = 0
        try:
            with target.open("xb") as output:
                while chunk := await file.read(1024 * 1024):
                    total += len(chunk)
                    if total > 25 * 1024 * 1024:
                        raise HarnessError("INVALID_FILE_SIZE", "Maximum upload size is 25 MiB.")
                    output.write(chunk)
        except BaseException:
            target.unlink(missing_ok=True)
            raise
        finally:
            await file.close()
        return {"message": "Upload received; indexing is a separate maintenance operation.", "filename": target.name, "indexed": False, "bytes": total}

    @app.post("/v1/chat/completions")
    async def legacy_chat(body: LegacyRequest, owner=Depends(local_owner)):
        run = service.create_run(**body.model_dump(exclude={"stream"}), owner=owner)
        run_id = run["run_id"]
        if not body.stream:
            while True:
                run = store.get_run(run_id, owner=owner)
                if run["status"] in TERMINAL_STATES:
                    break
                await asyncio.sleep(0.05)
            if run["status"] != "completed":
                return JSONResponse(status_code=503, content={"run_id": run_id, "status": run["status"], "error": run.get("error")})
            return {"message": run["answer"], "run_id": run_id, "outcome": run["outcome"], "citations": run["citations"]}

        async def legacy_stream():
            cursor, sent = 0, False
            generation = None
            chunk_id = "chatcmpl-" + run_id
            def packet(delta, finish=None):
                return json.dumps({"id": chunk_id, "object": "chat.completion.chunk", "created": int(time.time()), "run_id": run_id,
                                   "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}, ensure_ascii=False) + "\n"
            while True:
                for event in store.events(run_id, cursor, 500, owner=owner):
                    cursor = event["seq"]
                    if event["type"] == "answer.delta":
                        this_generation = event["payload"].get("generation_id")
                        if generation is not None and generation != this_generation and sent:
                            yield json.dumps({"run_id": run_id, "error": {"code": "GENERATION_RESTARTED", "message": "The draft restarted. Read the final run record for the authoritative answer."}}) + "\n"
                            return
                        generation = this_generation
                        text = event["payload"].get("delta", event["payload"].get("text", ""))
                        if text:
                            sent = True
                            yield packet({"content": text})
                    elif event["type"] == "answer.final" and not sent:
                        sent = True
                        yield packet({"content": event["payload"].get("answer", "")})
                    elif event["type"] == "run.completed":
                        yield packet({}, "stop")
                    elif event["type"] in {"run.failed", "run.cancelled", "run.interrupted"}:
                        yield json.dumps({"run_id": run_id, "status": event["type"].split(".")[1], "error": event["payload"].get("error")}) + "\n"
                latest = store.get_run(run_id, owner=owner)
                if latest["status"] in TERMINAL_STATES and latest["terminal_seq"] is not None and cursor >= latest["terminal_seq"]:
                    return
                await asyncio.sleep(0.05)
        return StreamingResponse(legacy_stream(), media_type="text/event-stream", headers={"X-RailHub-Run-ID": run_id, "Cache-Control": "no-cache"})

    dist = settings.repo_root / "frontend" / "dist"
    index = dist / "index.html"
    if index.is_file():
        if (dist / "assets").is_dir():
            app.mount("/assets", StaticFiles(directory=dist / "assets"), name="frontend-assets")
        async def frontend():
            return FileResponse(index, headers={"Cache-Control": "no-cache"})
        for route in ("/", "/news", "/research", "/members", "/teaching", "/publications", "/resources", "/chat", "/harness", "/harness/{route:path}"):
            app.add_api_route(route, frontend, methods=["GET", "HEAD"], include_in_schema=False)
    return app
