"""Saved-output checks, immutable test batches, and honest paired comparisons.

This module never calls a model to grade an answer. Mechanical checks are not
accuracy. Only an explicitly supplied deterministic rubric can produce a score.
"""
from __future__ import annotations

import asyncio
import hashlib
import inspect
import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .contracts import HarnessError, TERMINAL_STATES

GRADER_VERSION = "railhub-deterministic-v1"


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def encoded(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(value: Any) -> str:
    return hashlib.sha256(encoded(value).encode()).hexdigest()


DIAGNOSTIC_SUITE = {
    "suite_id": "diagnostic-smoke", "name": "RailHub diagnostics (no accuracy labels)",
    "dataset_version": "1", "execution_mode": "live",
    "description": "Runs actual requests and checks recorded execution. No gold facts or accuracy scores.",
    "cases": [
        {"case_id": "greeting", "input": "Hello", "rubric": {"type": "mechanical"}},
        {"case_id": "xiang-liu", "input": "Who is Professor Xiang Liu?", "rubric": {"type": "mechanical"}},
        {"case_id": "rail-research", "input": "What are the main research areas of the Rutgers Rail Program? Cite the knowledge base.",
         "rubric": {"type": "mechanical"}},
    ],
}


def validate_suite(suite: dict) -> dict:
    if not isinstance(suite, dict) or not isinstance(suite.get("cases"), list):
        raise HarnessError("INVALID_DATASET", "A test suite needs a cases array.")
    if not isinstance(suite.get("suite_id"), str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", suite["suite_id"]) or not isinstance(suite.get("dataset_version"), (str, int)) or not str(suite["dataset_version"]):
        raise HarnessError("INVALID_DATASET", "suite_id and dataset_version are required.")
    if not 1 <= len(suite["cases"]) <= 100:
        raise HarnessError("INVALID_DATASET", "A suite must contain between 1 and 100 fixed cases.")
    seen = set()
    clean = json.loads(encoded(suite))
    for case in clean["cases"]:
        if not isinstance(case, dict) or not isinstance(case.get("case_id"), str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", case["case_id"]):
            raise HarnessError("INVALID_DATASET", "Every case needs a stable, safe case_id.")
        if case["case_id"] in seen or not isinstance(case.get("input"), str) or not case["input"].strip():
            raise HarnessError("INVALID_DATASET", "Case identifiers must be unique and inputs nonempty.")
        if len(case["input"]) > 16000:
            raise HarnessError("INVALID_DATASET", "Case input exceeds the allowed length.")
        seen.add(case["case_id"])
        rubric = case.setdefault("rubric", {"type": "mechanical"})
        if not isinstance(rubric, dict):
            raise HarnessError("INVALID_DATASET", "Each rubric must be an object.")
        if rubric.get("type") not in {"mechanical", "deterministic"}:
            raise HarnessError("INVALID_DATASET", "Only mechanical and explicit deterministic rubrics are enabled.")
        if rubric["type"] == "deterministic":
            for key in ("required_phrases", "forbidden_phrases", "expected_source_ids"):
                if key in rubric and (not isinstance(rubric[key], list) or not all(isinstance(x, str) and x.strip() for x in rubric[key])):
                    raise HarnessError("INVALID_DATASET", f"{key} must be a list of nonempty strings.")
            if "require_citations" in rubric and type(rubric["require_citations"]) is not bool:
                raise HarnessError("INVALID_DATASET", "require_citations must be a boolean.")
            for key in ("expected_outcome", "expected_error_code", "annotation_note"):
                if key in rubric and (not isinstance(rubric[key], str) or not rubric[key].strip()):
                    raise HarnessError("INVALID_DATASET", f"{key} must be a nonempty string.")
            checks = {"expected_outcome", "required_phrases", "forbidden_phrases", "expected_source_ids", "require_citations", "expected_error_code"}
            if not any(key in rubric for key in checks):
                raise HarnessError("INVALID_DATASET", "A deterministic rubric must include actual assertions.")
            if not rubric.get("annotation_note"):
                raise HarnessError("INVALID_DATASET", "Explain the provenance and limits of deterministic assertions.")
            if not isinstance(case.get("gold_evidence", []), list):
                raise HarnessError("INVALID_DATASET", "gold_evidence must be a list.")
            for evidence in case.get("gold_evidence", []):
                if not isinstance(evidence, dict) or not isinstance(evidence.get("text"), str) or not evidence["text"] or not isinstance(evidence.get("source_id"), str) or not evidence["source_id"]:
                    raise HarnessError("INVALID_DATASET", "Gold evidence requires source_id and frozen text.")
                actual = hashlib.sha256(evidence["text"].encode()).hexdigest()
                if evidence.get("content_hash") != actual:
                    raise HarnessError("INVALID_DATASET", "Gold evidence content_hash does not match its text.")
            if rubric.get("expected_source_ids") and not case.get("gold_evidence"):
                raise HarnessError("INVALID_DATASET", "Source assertions require frozen annotated evidence.")
        case.pop("case_hash", None)
        case["case_hash"] = digest(case)
    clean.pop("content_hash", None)
    clean["content_hash"] = digest(clean)
    clean["available"] = True
    return clean


def mechanical_checks(run: dict, events: list[dict], evidence: list[dict]) -> list[dict]:
    terminal = run.get("terminal_seq")
    terminal_event = next((e for e in events if e["seq"] == terminal), None)
    requests = {e.get("tool_call_id") for e in events if e["type"] == "tool.requested" and e.get("tool_call_id")}
    results = {e.get("tool_call_id") for e in events if e["type"] in {"tool.completed", "tool.failed"} and e.get("tool_call_id")}
    refs = set()
    for e in evidence:
        refs.update(str(e.get(key)) for key in ("ref", "citation_id", "evidence_id", "id") if e.get(key))
    citations = set(re.findall(r"\[(S\d+)\]", run.get("answer") or ""))
    factual = run.get("knowledge_required", bool(evidence))
    return [
        {"name": "terminal_event_matches_state", "passed": bool(terminal_event and terminal_event["type"] == f"run.{run['status']}"),
         "detail": {"terminal_seq": terminal, "status": run["status"]}},
        {"name": "contiguous_event_sequence", "passed": [e["seq"] for e in events] == list(range(1, len(events) + 1)), "detail": {"events": len(events)}},
        {"name": "tool_requests_have_results", "passed": requests <= results, "detail": {"unresolved": sorted(requests - results)}},
        {"name": "citation_ids_exist", "passed": citations <= refs, "detail": {"invalid": sorted(citations - refs)}},
        {"name": "factual_answer_has_citations", "passed": bool(citations) if factual and run.get("outcome") in {"answered", "partial"} else None,
         "detail": "Not applicable without a factual answered/partial outcome. Existence does not establish support."},
        {"name": "execution_completed", "passed": run["status"] == "completed", "detail": run.get("error")},
    ]


def grade_saved(run: dict, events: list[dict], evidence: list[dict], case: dict | None = None) -> dict:
    checks = mechanical_checks(run, events, evidence)
    rubric = (case or {}).get("rubric", {"type": "mechanical"})
    score = passed = None
    assertions = []
    # A runtime failure has no answer accuracy score, even if diagnostic checks run.
    if rubric.get("type") == "deterministic" and run["status"] == "completed":
        answer = (run.get("answer") or "").casefold()
        if "expected_outcome" in rubric:
            assertions.append({"name": "expected_outcome", "passed": run.get("outcome") == rubric["expected_outcome"]})
        for phrase in rubric.get("required_phrases", []):
            assertions.append({"name": f"required phrase: {phrase}", "passed": phrase.casefold() in answer})
        for phrase in rubric.get("forbidden_phrases", []):
            assertions.append({"name": f"forbidden phrase: {phrase}", "passed": phrase.casefold() not in answer})
        if rubric.get("require_citations"):
            assertions.append({"name": "requires_valid_citations", "passed": bool(re.findall(r"\[S\d+\]", run.get("answer") or "")) and next(c["passed"] for c in checks if c["name"] == "citation_ids_exist")})
        if "expected_source_ids" in rubric:
            expected = set(rubric["expected_source_ids"])
            retrieved = {e.get("source_id") for e in evidence}
            assertions.append({"name": "labelled_source_retrieval", "passed": expected <= retrieved})
        if assertions:
            passed = all(a["passed"] for a in assertions)
            score = sum(a["passed"] for a in assertions) / len(assertions)
    if "expected_error_code" in rubric:
        checks.append({"name": "expected_error_code", "passed": (run.get("error") or {}).get("code") == rubric["expected_error_code"],
                       "detail": "Diagnostic behavior check; no answer accuracy score."})
    # Runtime marks usage incomplete if any attempted call lacks provider counts.
    # A successful retry cannot account for tokens spent by a failed stream.
    usage = run.get("usage")
    def seconds(end, start):
        return max(0, (datetime.fromisoformat(end.replace("Z", "+00:00")) - datetime.fromisoformat(start.replace("Z", "+00:00"))).total_seconds()) if end and start else None
    return {"checks": checks, "assertions": assertions, "score": score, "passed": passed,
            "grading_kind": rubric.get("type", "mechanical"), "semantic_support": None,
            "metrics": {"model_calls": sum(e["type"] == "model.started" for e in events),
                        "tool_calls": sum(e["type"] == "tool.started" for e in events),
                        "queue_seconds": seconds(run.get("started_at"), run.get("created_at")),
                        "execution_seconds": seconds(run.get("finished_at"), run.get("started_at")),
                        "usage": usage, "cost": None},
            "limitations": ["Mechanical checks do not establish answer correctness.", "Deterministic phrase/source assertions are limited to the annotated rubric; semantic entailment is not graded."]}


GRADER_VERSION += ":" + hashlib.sha256((inspect.getsource(grade_saved) + inspect.getsource(mechanical_checks)).encode()).hexdigest()[:16]


class EvaluationService:
    def __init__(self, store, settings, create_run: Callable[..., dict], scorer=grade_saved):
        self.store, self.settings, self.create_run, self.scorer = store, settings, create_run, scorer
        self.task: asyncio.Task | None = None
        with store.connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS eval_evaluations (
                  evaluation_id TEXT PRIMARY KEY, run_id TEXT NOT NULL, owner TEXT NOT NULL,
                  status TEXT NOT NULL, grader_version TEXT NOT NULL, case_json TEXT,
                  result_json TEXT, error_json TEXT, created_at TEXT NOT NULL, started_at TEXT, finished_at TEXT,
                  saved_output_json TEXT);
                CREATE INDEX IF NOT EXISTS eval_by_run ON eval_evaluations(run_id,created_at);
                CREATE TABLE IF NOT EXISTS eval_datasets (
                  content_hash TEXT PRIMARY KEY, suite_id TEXT NOT NULL, version TEXT NOT NULL, manifest_json TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS eval_test_runs (
                  test_run_id TEXT PRIMARY KEY, owner TEXT NOT NULL, suite_id TEXT NOT NULL,
                  dataset_hash TEXT NOT NULL, config_json TEXT NOT NULL, execution_mode TEXT NOT NULL,
                  status TEXT NOT NULL, created_at TEXT NOT NULL, finished_at TEXT,
                  idempotency_key TEXT, body_hash TEXT NOT NULL, grader_version TEXT NOT NULL,
                  UNIQUE(owner,idempotency_key));
                CREATE TABLE IF NOT EXISTS eval_test_results (
                  test_run_id TEXT NOT NULL, case_id TEXT NOT NULL, ordinal INTEGER NOT NULL,
                  case_json TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'not_run',
                  run_id TEXT, evaluation_id TEXT,
                  PRIMARY KEY(test_run_id,case_id));
            """)
            columns = {row[1] for row in db.execute("PRAGMA table_info(eval_test_runs)")}
            if "grader_version" not in columns:
                db.execute("ALTER TABLE eval_test_runs ADD COLUMN grader_version TEXT NOT NULL DEFAULT 'legacy-unverified'")
            columns = {row[1] for row in db.execute("PRAGMA table_info(eval_evaluations)")}
            if "saved_output_json" not in columns:
                db.execute("ALTER TABLE eval_evaluations ADD COLUMN saved_output_json TEXT")

    def suites(self) -> list[dict]:
        result = [validate_suite({**DIAGNOSTIC_SUITE, "execution_mode": self.settings.execution_mode})]
        directory = Path(getattr(self.settings, "test_suites_dir", self.settings.repo_root / "local_state" / "test_suites"))
        seen = {"diagnostic-smoke", "railpaper-acceptance"}
        for path in sorted(directory.glob("*.json")) if directory.exists() else []:
            try:
                suite = validate_suite(json.loads(path.read_text(encoding="utf-8")))
                if suite["suite_id"] in seen:
                    raise HarnessError("INVALID_DATASET", "Duplicate or reserved suite_id.")
                if suite.get("execution_mode", "live") != self.settings.execution_mode:
                    continue
                seen.add(suite["suite_id"])
                result.append(suite)
            except (ValueError, HarnessError, OSError) as exc:
                result.append({"suite_id": path.stem, "name": path.stem, "available": False, "cases": [],
                               "unavailable_reason": exc.message if isinstance(exc, HarnessError) else "Invalid suite file."})
        result.append({"suite_id": "railpaper-acceptance", "name": "railPaper factual acceptance",
                       "available": False, "cases": [], "dataset_version": None, "content_hash": None,
                       "unavailable_reason": "No authorized railPaper corpus or independently annotated gold evidence is installed. Import a verified suite under local_state/test_suites using a new suite_id."})
        return result

    def create_evaluation(self, run_id: str, owner="local", case=None) -> dict:
        evaluation_id = f"eval_{uuid.uuid4().hex}"
        # Freeze the exact terminal attempt being evaluated. A later resume of
        # the same run must not change queued or completed evaluation inputs.
        with self.store.transaction() as db:
            run = self.store.get_run(run_id, owner=owner)
            if run["status"] not in TERMINAL_STATES:
                raise HarnessError("RUN_NOT_FINISHED", "Wait for the run to finish before checking its saved output.")
            events, cursor = [], 0
            while True:
                page = self.store.events(run_id, after_seq=cursor, limit=1000, owner=owner)
                if not page:
                    break
                events.extend(page)
                cursor = page[-1]["seq"]
            saved = {"run": run, "events": events, "evidence": self.store.list_evidence(run_id, owner=owner)}
            db.execute("INSERT INTO eval_evaluations(evaluation_id,run_id,owner,status,grader_version,case_json,created_at,saved_output_json) VALUES(?,?,?,?,?,?,?,?)",
                       (evaluation_id, run_id, owner, "queued", GRADER_VERSION, encoded(case) if case else None, now(), encoded(saved)))
        return self.get_evaluation(evaluation_id, owner)

    def get_evaluation(self, evaluation_id, owner="local") -> dict:
        with self.store.connection() as db:
            row = db.execute("SELECT * FROM eval_evaluations WHERE evaluation_id=? AND owner=?", (evaluation_id, owner)).fetchone()
        if not row:
            raise HarnessError("NOT_FOUND", "Evaluation not found.")
        result = dict(row)
        result.pop("owner", None)
        result.pop("case_json", None)
        saved = json.loads(result.pop("saved_output_json") or "null")
        result["evaluated_terminal_seq"] = saved["run"]["terminal_seq"] if saved else None
        result["evaluated_run_status"] = saved["run"]["status"] if saved else None
        result.update(json.loads(result.pop("result_json") or "{}"))
        result["error"] = json.loads(result.pop("error_json") or "null")
        result.setdefault("score", None)
        result.setdefault("passed", None)
        result.setdefault("checks", [])
        return result

    def latest(self, run_id, owner="local"):
        with self.store.connection() as db:
            row = db.execute("SELECT evaluation_id FROM eval_evaluations WHERE run_id=? AND owner=? ORDER BY created_at DESC LIMIT 1", (run_id, owner)).fetchone()
        return self.get_evaluation(row["evaluation_id"], owner) if row else None

    def create_batch(self, suite_id, owner="local", idempotency_key=None) -> dict:
        suite = next((s for s in self.suites() if s["suite_id"] == suite_id), None)
        if not suite or not suite.get("available"):
            raise HarnessError("DATASET_UNAVAILABLE", (suite or {}).get("unavailable_reason", "Test suite not found."))
        snapshot = self.settings.public_snapshot()
        body_hash = digest({"suite_id": suite_id})
        batch_id = f"batch_{uuid.uuid4().hex}"
        with self.store.transaction() as db:
            existing = db.execute("SELECT * FROM eval_test_runs WHERE owner=? AND idempotency_key=?", (owner, idempotency_key)).fetchone() if idempotency_key else None
            if existing:
                if existing["body_hash"] != body_hash:
                    raise HarnessError("IDEMPOTENCY_CONFLICT", "This batch key already describes a different request or version.")
                batch_id = existing["test_run_id"]
            else:
                db.execute("INSERT OR IGNORE INTO eval_datasets VALUES(?,?,?,?)", (suite["content_hash"], suite_id, str(suite["dataset_version"]), encoded(suite)))
                db.execute("INSERT INTO eval_test_runs VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                           (batch_id, owner, suite_id, suite["content_hash"], encoded(snapshot), self.settings.execution_mode, "queued", now(), None, idempotency_key, body_hash, GRADER_VERSION))
                for i, case in enumerate(suite["cases"]):
                    db.execute("INSERT INTO eval_test_results(test_run_id,case_id,ordinal,case_json) VALUES(?,?,?,?)", (batch_id, case["case_id"], i, encoded(case)))
        return self.get_batch(batch_id, owner)

    def get_batch(self, batch_id, owner="local") -> dict:
        with self.store.connection() as db:
            row = db.execute("SELECT * FROM eval_test_runs WHERE test_run_id=? AND owner=?", (batch_id, owner)).fetchone()
            cases = db.execute("SELECT * FROM eval_test_results WHERE test_run_id=? ORDER BY ordinal", (batch_id,)).fetchall() if row else []
            dataset = db.execute("SELECT manifest_json FROM eval_datasets WHERE content_hash=?", (row["dataset_hash"],)).fetchone() if row else None
        if not row:
            raise HarnessError("NOT_FOUND", "Test batch not found.")
        result = dict(row)
        result.pop("owner", None)
        result.pop("body_hash", None)
        result["config_snapshot"] = json.loads(result.pop("config_json"))
        manifest = json.loads(dataset["manifest_json"])
        result["dataset_version"] = manifest["dataset_version"]
        summary = {key: 0 for key in ["passed", "failed", "execution_failed", "grader_error", "not_run", "not_evaluated", "running", "checked_unscored"]}
        summaries = []
        for item in cases:
            case = json.loads(item["case_json"])
            run = self.store.get_run(item["run_id"], owner=owner) if item["run_id"] else None
            evaluation = self.get_evaluation(item["evaluation_id"], owner) if item["evaluation_id"] else None
            state = "not_run"
            if run:
                if run["status"] not in TERMINAL_STATES:
                    state = "running"
                elif run["status"] != "completed":
                    state = "execution_failed"
                elif not evaluation or evaluation["status"] in {"queued", "running"}:
                    state = "not_evaluated"
                elif evaluation["status"] == "error":
                    state = "grader_error"
                elif evaluation["passed"] is None:
                    state = "checked_unscored"
                else:
                    state = "passed" if evaluation["passed"] else "failed"
            summary[state] += 1
            summaries.append({"case_id": item["case_id"], "case_hash": case["case_hash"], "input": case["input"], "status": state,
                              "run_status": run["status"] if run else None, "run_id": item["run_id"], "evaluation_id": item["evaluation_id"],
                              "evaluation_status": evaluation["status"] if evaluation else "not_evaluated",
                              "score": evaluation["score"] if evaluation else None, "passed": evaluation["passed"] if evaluation else None,
                              "answer": run.get("answer") if run else None,
                              "error": evaluation["error"] if evaluation and evaluation["status"] == "error" else run.get("error") if run else None})
        graded = summary["passed"] + summary["failed"]
        summary.update({"graded_count": graded, "planned_count": len(cases), "graded_case_pass_rate": summary["passed"] / graded if graded else None,
                        "known_passes_of_planned": {"numerator": summary["passed"], "denominator": len(cases)},
                        "executed_count": sum(bool(c["run_id"]) for c in summaries), "grading_coverage": graded / len(cases) if cases else None})
        result.update(planned_count=len(cases), summary=summary, results=summaries)
        return result

    def list_batches(self, owner="local", limit=50):
        with self.store.connection() as db:
            rows = db.execute("SELECT test_run_id FROM eval_test_runs WHERE owner=? ORDER BY created_at DESC LIMIT ?", (owner, limit)).fetchall()
        return [self.get_batch(row["test_run_id"], owner) for row in rows]

    async def start(self):
        if self.task:
            return
        # Called only after the process obtained the execution lock.
        with self.store.connection() as db:
            db.execute("UPDATE eval_evaluations SET status='error',error_json=?,finished_at=? WHERE status='running'",
                       (encoded({"code": "GRADER_INTERRUPTED", "message": "The grader process stopped before publishing a result."}), now()))
        self.task = asyncio.create_task(self._loop(), name="railhub-evaluations")

    async def stop(self):
        if self.task:
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                pass
            self.task = None

    async def _loop(self):
        while True:
            try:
                await self.tick()
            except Exception:
                # Preserve the plan if a scheduler dependency fails. Do not count
                # unstarted cases as failed answers or pretend a full batch ran.
                with self.store.connection() as db:
                    db.execute("UPDATE eval_test_runs SET status='interrupted' WHERE status IN ('queued','running')")
            await asyncio.sleep(0.1)

    async def tick(self):
        # Deterministic grades are short; no provider/network side effects here.
        with self.store.connection() as db:
            rows = db.execute("SELECT * FROM eval_evaluations WHERE status='queued' ORDER BY created_at LIMIT 10").fetchall()
        for row in rows:
            with self.store.connection() as db:
                db.execute("UPDATE eval_evaluations SET status='running',started_at=? WHERE evaluation_id=?", (now(), row["evaluation_id"]))
            try:
                if row["grader_version"] != GRADER_VERSION:
                    raise HarnessError("GRADER_VERSION_CHANGED", "The queued grader version is unavailable. Submit a new evaluation.")
                saved = json.loads(row["saved_output_json"] or "null")
                if not saved:
                    raise HarnessError("EVALUATION_SNAPSHOT_UNAVAILABLE", "The evaluation has no immutable saved output. Submit a new evaluation.")
                result = self.scorer(saved["run"], saved["events"], saved["evidence"], json.loads(row["case_json"] or "null"))
                with self.store.connection() as db:
                    db.execute("UPDATE eval_evaluations SET status='completed',result_json=?,finished_at=? WHERE evaluation_id=?", (encoded(result), now(), row["evaluation_id"]))
            except Exception as exc:
                error = exc.as_dict() if isinstance(exc, HarnessError) else {"code": "GRADER_ERROR", "message": "Saved-output checks failed. No score was assigned."}
                with self.store.connection() as db:
                    db.execute("UPDATE eval_evaluations SET status='error',error_json=?,finished_at=? WHERE evaluation_id=?",
                               (encoded(error), now(), row["evaluation_id"]))
        with self.store.connection() as db:
            batches = db.execute("SELECT * FROM eval_test_runs WHERE status IN ('queued','running') ORDER BY created_at").fetchall()
        for batch in batches:
            if batch["grader_version"] != GRADER_VERSION:
                with self.store.connection() as db:
                    db.execute("UPDATE eval_test_runs SET status='interrupted' WHERE test_run_id=?", (batch["test_run_id"],))
                continue
            with self.store.connection() as db:
                cases = db.execute("SELECT * FROM eval_test_results WHERE test_run_id=? ORDER BY ordinal", (batch["test_run_id"],)).fetchall()
            all_done = True
            for item in cases:
                case = json.loads(item["case_json"])
                if not item["run_id"]:
                    # Refuse to silently execute another code/config version after restart.
                    if encoded(self.settings.public_snapshot()) != batch["config_json"]:
                        with self.store.connection() as db:
                            db.execute("UPDATE eval_test_runs SET status='interrupted' WHERE test_run_id=?", (batch["test_run_id"],))
                        all_done = False
                        break
                    run = self.create_run(input=case["input"], session_id=f"test_{batch['test_run_id']}_{item['ordinal']}",
                                          idempotency_key=f"{batch['test_run_id']}:{case['case_id']}", owner=batch["owner"])
                    with self.store.connection() as db:
                        db.execute("UPDATE eval_test_results SET run_id=?,status='running' WHERE test_run_id=? AND case_id=?", (run["run_id"], batch["test_run_id"], item["case_id"]))
                        db.execute("UPDATE eval_test_runs SET status='running' WHERE test_run_id=?", (batch["test_run_id"],))
                    all_done = False
                    break
                run = self.store.get_run(item["run_id"], owner=batch["owner"])
                if run["status"] not in TERMINAL_STATES:
                    all_done = False
                    break
                if not item["evaluation_id"]:
                    evaluation = self.create_evaluation(run["run_id"], batch["owner"], case)
                    with self.store.connection() as db:
                        db.execute("UPDATE eval_test_results SET evaluation_id=?,status='evaluating' WHERE test_run_id=? AND case_id=?", (evaluation["evaluation_id"], batch["test_run_id"], item["case_id"]))
                    all_done = False
                    break
                evaluation = self.get_evaluation(item["evaluation_id"], batch["owner"])
                if evaluation["status"] in {"queued", "running"}:
                    all_done = False
                    break
                with self.store.connection() as db:
                    db.execute("UPDATE eval_test_results SET status='completed' WHERE test_run_id=? AND case_id=?", (batch["test_run_id"], item["case_id"]))
            if all_done:
                with self.store.connection() as db:
                    db.execute("UPDATE eval_test_runs SET status='completed',finished_at=? WHERE test_run_id=?", (now(), batch["test_run_id"]))

    def compare(self, baseline_id, candidate_id, owner="local"):
        baseline, candidate = self.get_batch(baseline_id, owner), self.get_batch(candidate_id, owner)
        def flatten(value, prefix=""):
            result = {}
            for k, v in value.items():
                key = f"{prefix}.{k}" if prefix else k
                if isinstance(v, dict):
                    result.update(flatten(v, key))
                else:
                    result[key] = v
            return result
        left = flatten(baseline["config_snapshot"])
        right = flatten(candidate["config_snapshot"])
        for key in ["dataset_hash", "dataset_version", "grader_version", "execution_mode"]:
            left[key], right[key] = baseline[key], candidate[key]
        differences = [{"field": key, "baseline": left.get(key), "candidate": right.get(key)} for key in sorted(set(left) | set(right)) if left.get(key) != right.get(key)]
        comparable = all(baseline[key] == candidate[key] for key in ["dataset_hash", "grader_version", "execution_mode"])
        lcases = {c["case_id"]: c for c in baseline["results"]}
        rcases = {c["case_id"]: c for c in candidate["results"]}
        summary = {key: 0 for key in ["fail_to_pass", "pass_to_fail", "both_pass", "both_fail", "unmatched", "grading_unavailable", "incomplete", "execution_failed"]}
        items = []
        for case_id in sorted(set(lcases) | set(rcases)):
            a, b = lcases.get(case_id), rcases.get(case_id)
            if not a or not b or not comparable or a["case_hash"] != b["case_hash"]:
                transition = "unmatched"
            elif not a["run_id"] or not b["run_id"] or "running" in {a["status"], b["status"]}:
                transition = "incomplete"
            elif "execution_failed" in {a["status"], b["status"]}:
                transition = "execution_failed"
            elif a["passed"] is None or b["passed"] is None:
                transition = "grading_unavailable"
            else:
                transition = {(False, True): "fail_to_pass", (True, False): "pass_to_fail", (True, True): "both_pass", (False, False): "both_fail"}[(a["passed"], b["passed"])]
            summary[transition] += 1
            items.append({"case_id": case_id, "transition": transition, "baseline": a, "candidate": b})
        pairs = sum(summary[k] for k in ["fail_to_pass", "pass_to_fail", "both_pass", "both_fail"])
        summary.update(valid_pairs=pairs, total_planned_cases=len(items), pairing_coverage=pairs / len(items) if items else None)
        notes = ["Only matched, completed, validly graded cases enter the four outcome cells.",
                 "A single comparison does not establish a stable improvement."]
        if not differences:
            notes.append("Execution conditions are unchanged; this verifies comparison behavior, not an optimization.")
        if baseline["status"] != "completed" or candidate["status"] != "completed":
            notes.append("At least one batch is incomplete; unstarted cases are retained.")
        if any("corpus" in d["field"] or "manifest" in d["field"] for d in differences):
            notes.append("Corpus/index conditions changed. Treat this as a data-change experiment.")
        if len(differences) > 1:
            notes.append("Multiple conditions changed; effects cannot be attributed to a single factor.")
        return {"baseline_id": baseline_id, "candidate_id": candidate_id, "baseline": baseline, "candidate": candidate,
                "comparable": comparable, "condition_differences": differences, "summary": summary, "items": items, "notes": notes}
