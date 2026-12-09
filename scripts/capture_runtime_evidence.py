"""Capture actual HTTP runs and saved-output reports, never invented answers.

With --launch-local this starts the actual main:app in a child process and
uses a separate ignored runtime DB. --keyless explicitly verifies failure
diagnostics without paid calls. Without it, configured models really run.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
import uuid

import httpx


def capture(client, include_batches=True):
    def get(path):
        response = client.get(path)
        response.raise_for_status()
        return response.json()
    def post(path, body=None):
        response = client.post(path, json=body) if body is not None else client.post(path)
        response.raise_for_status()
        return response.json()
    def wait(path):
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            value = get(path)
            if value["status"] in {"completed", "failed", "interrupted", "cancelled", "error"}:
                return value
            time.sleep(0.05)
        raise RuntimeError(f"Timed out waiting for {path}")
    routes = {}
    for path in ["/", "/chat", "/harness", "/harness/knowledge", "/harness/tests", "/harness/compare", "/harness/code-tasks"]:
        response = client.get(path)
        routes[path] = {"status_code": response.status_code, "content_type": response.headers.get("content-type"),
                        "spa_html_present": "RailHub | Rutgers Rail Program" in response.text}
    ready = client.get("/health/ready")
    result = {"evidence_kind": "actual-http-execution", "browser_click_verification": "not_performed",
              "live_provider_success_claim": False, "factual_accuracy_claim": False,
              "health": {"live": get("/health/live"), "ready_status_code": ready.status_code, "ready": ready.json()},
              "page_routes": routes, "knowledge": get("/api/knowledge/status")}
    request = {"input": "Who is Professor Xiang Liu?", "session_id": "acceptance-" + uuid.uuid4().hex,
               "idempotency_key": "capture-" + uuid.uuid4().hex}
    accepted = post("/api/runs", request)
    run_id = accepted["run_id"]
    run = wait(f"/api/runs/{run_id}")
    events = get(f"/api/runs/{run_id}/trace?limit=2000")["items"]
    repeated = post("/api/runs", request)
    stream = client.get(f"/api/runs/{run_id}/events?after_seq=2")
    stream.raise_for_status()
    replay = [json.loads(line[6:]) for line in stream.text.splitlines() if line.startswith("data: ")]
    # Both reads are persisted log reads. The counts must remain unchanged.
    reopened = get(f"/api/runs/{run_id}")
    events_after = get(f"/api/runs/{run_id}/trace?limit=2000")["items"]
    evaluation = post(f"/api/runs/{run_id}/evaluations")
    evaluated = wait(f"/api/evaluations/{evaluation['evaluation_id']}")
    rerun = post(f"/api/runs/{run_id}/rerun")
    rerun = wait(f"/api/runs/{rerun['run_id']}")
    result.update({"request": request, "run": run, "events": events, "evaluation": evaluated, "rerun": rerun,
                   "assertions": {"same_id_on_idempotent_submit": repeated["run_id"] == run_id,
                                  "same_record_on_history_read": reopened["run_id"] == run_id,
                                  "history_did_not_add_execution_events": events_after == events,
                                  "sse_replayed_exact_saved_suffix": replay == events[2:],
                                  "terminal_seq_drained": bool(replay) and replay[-1]["seq"] == run["terminal_seq"],
                                  "rerun_has_new_id_and_parent": rerun["run_id"] != run_id and rerun["parent_run_id"] == run_id,
                                  "rerun_has_new_session": rerun["session_id"] != run["session_id"],
                                  "ungrounded_accuracy_not_filled": evaluated["score"] is None},
                   "model_calls_observed": sum(e["type"] == "model.started" for e in events),
                   "tool_calls_observed": sum(e["type"] == "tool.started" for e in events)})
    if include_batches:
        baseline = post("/api/test-runs", {"suite_id": "diagnostic-smoke"})
        baseline = wait(f"/api/test-runs/{baseline['test_run_id']}")
        candidate = post("/api/test-runs", {"suite_id": "diagnostic-smoke"})
        candidate = wait(f"/api/test-runs/{candidate['test_run_id']}")
        result.update(baseline=baseline, candidate=candidate,
                      comparison=get(f"/api/comparisons?baseline_id={baseline['test_run_id']}&candidate_id={candidate['test_run_id']}"))
    result["limitations"] = ["These are actual diagnostic executions, not proof of a successful live-model answer.",
                             "The diagnostic suite has no annotated answer accuracy labels.",
                             "Page HTTP responses are not a browser interaction or visual-layout test.",
                             "Repeated identical configurations demonstrate comparison behavior, not improvement."]
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--api", default="http://127.0.0.1:4001")
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--launch-local", action="store_true")
    p.add_argument("--keyless", action="store_true")
    p.add_argument("--empty-index-file", type=Path)
    p.add_argument("--collection", default="debug_collection")
    p.add_argument("--no-batches", action="store_true")
    args = p.parse_args()
    repo = Path(__file__).resolve().parents[1]
    process = log = None
    api = args.api
    try:
        if args.launch_local:
            with socket.socket() as listener:
                listener.bind(("127.0.0.1", 0))
                port = listener.getsockname()[1]
            api = f"http://127.0.0.1:{port}"
            directory = repo / "experiments" / "local" / ("http-evidence-" + uuid.uuid4().hex)
            directory.mkdir(parents=True)
            env = {**os.environ, "RAILHUB_RUNTIME_DB": str(directory / "runtime.sqlite3"), "RAILHUB_EXECUTION_MODE": "live"}
            if args.keyless:
                env.update(OPENAI_API_KEY="", OPENAI_EMBEDDING_API_KEY="")
            if args.empty_index_file:
                index = directory / "provided-empty-index"
                index.mkdir()
                shutil.copyfile(args.empty_index_file, index / "chroma.sqlite3")
                env.update(CHROMADB_DIRECTORY=str(index), CHROMADB_COLLECTION_NAME=args.collection)
            log = (directory / "server.log").open("w")
            process = subprocess.Popen([sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(port), "--no-access-log"],
                                       cwd=repo, env=env, stdout=log, stderr=log)
            with httpx.Client(base_url=api, timeout=2) as client:
                for _ in range(100):
                    if process.poll() is not None:
                        raise RuntimeError("Server exited during startup; inspect the local server log.")
                    try:
                        if client.get("/health/live").status_code == 200:
                            break
                    except httpx.RequestError:
                        pass
                    time.sleep(0.05)
                else:
                    raise RuntimeError("Local server did not become reachable.")
        elif args.keyless or args.empty_index_file:
            p.error("--keyless and --empty-index-file require --launch-local")
        with httpx.Client(base_url=api, timeout=200) as client:
            result = capture(client, not args.no_batches)
        result["launch"] = {"local_child_process": args.launch_local, "credentials_explicitly_disabled": args.keyless,
                            "knowledge_source": "copy_of_supplied_empty_sqlite_file" if args.empty_index_file else "effective_server_configuration"}
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"output": str(args.output), "run_id": result["run"]["run_id"], "status": result["run"]["status"],
                          "error": result["run"]["error"], "assertions": result["assertions"], "model_calls": result["model_calls_observed"]}, indent=2))
        return 0 if all(result["assertions"].values()) else 1
    finally:
        if process:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        if log:
            log.close()


if __name__ == "__main__":
    raise SystemExit(main())
