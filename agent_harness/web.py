"""Local RailHub API for the built-in harness tasks."""

import json
import os
from pathlib import Path
from threading import Lock
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict

from agent_harness.agent import RUN_ID
from agent_harness.trajectory import read_events
from benchmark.evaluator import diagnose
from benchmark.runner import make_agent
from benchmark.tasks import TASK_IDS, load_task


PROVIDER_MODEL = "gpt-4o-mini"


def require_local_browser(request: Request):
    local = {"127.0.0.1", "::1", "localhost"}
    if not request.client or request.client.host not in local or request.url.hostname not in local:
        raise HTTPException(403, "Harness is available on the local RailHub server.")
    origin = request.headers.get("origin")
    if origin and origin != f"{request.url.scheme}://{request.url.netloc}":
        raise HTTPException(403, "Open Harness directly from RailHub.")


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_id: Literal["chunk-budget", "embedding-batch", "rerank-duplicate"]
    feedback: Literal["actionable", "generic"] = "actionable"
    source: Literal["mock", "provider"] = "mock"


def create_harness_router(runs: Path):
    router = APIRouter(prefix="/api/harness", dependencies=[Depends(require_local_browser)])
    run_lock = Lock()

    def run_info(result):
        return {key: result[key] for key in (
            "run_id", "task_id", "timestamp", "step_id", "verifier_passed",
            "latency_ms", "termination_reason",
        )}

    @router.get("/tasks")
    def tasks():
        return [
            {"id": task.task_id, "origin": task.origin, "max_steps": task.max_steps}
            for task in map(load_task, TASK_IDS)
        ]

    @router.get("/runs")
    def history():
        recent = [run_info(json.loads(path.read_text(encoding="utf-8")))
                  for path in runs.glob("*/result.json") if RUN_ID.fullmatch(path.parent.name)]
        return sorted(recent, key=lambda row: row["timestamp"], reverse=True)[:12]

    @router.get("/provider")
    def provider():
        return {"configured": bool(os.environ.get("HARNESS_OPENAI_API_KEY")), "model": PROVIDER_MODEL}

    @router.get("/runs/{run_id}")
    def detail(run_id: str):
        directory = runs / run_id
        if not RUN_ID.fullmatch(run_id) or not (directory / "result.json").is_file():
            raise HTTPException(404, "Run not found.")
        events = read_events(directory / "trajectory.jsonl")
        return {
            "run": run_info(events[-1]),
            "source": events[0]["source"],
            "model": events[0]["model_name"],
            "feedback": events[0]["experiment_config"]["feedback"],
            "steps": [event for event in events if event["event"] == "tool_result"],
            "diagnosis": diagnose(events),
            "verification": events[-1]["verification_result"],
            "diff": events[-1]["git_diff"],
        }

    @router.post("/runs", status_code=201)
    def start(request: RunRequest):
        if request.source == "provider" and not provider()["configured"]:
            raise HTTPException(503, "Harness 的 OpenAI 密钥尚未配置。")
        if not run_lock.acquire(blocking=False):
            raise HTTPException(409, "A Harness run is already in progress.")
        try:
            model = PROVIDER_MODEL if request.source == "provider" else "scripted-rail-fixture"
            agent = make_agent(request.task_id, request.source, model, request.feedback)
            result = agent.run(runs)
            return detail(result["run_id"])
        finally:
            run_lock.release()

    return router
