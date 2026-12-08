"""Normalize journal records, retain failures, and export candidate datasets."""
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path

from agent_harness.trajectory import Redactor, SCHEMA_VERSION, atomic_json, read_events

DATASET_VERSION = "rail-trajectory-v1"
CLASS_NAMES = ("Verified Success", "Valid Failure", "Infrastructure Failure", "Invalid / Corrupted Data")
REQUIRED_START = ("task_id", "run_id", "task_version", "model_name", "source", "repository_commit",
                  "snapshot_sha256", "experiment_config", "environment", "executor", "tools", "initial_messages")
REQUIRED_FINISH = ("termination_reason", "verifier_passed", "verification_result", "completion_claim",
                   "git_diff", "test_results", "token_usage", "final_response")
EVENTS = {"run_started", "model_reply", "model_error", "nudge", "tool_started", "tool_result",
          "run_finished", "run_resumed", "run_paused", "run_interrupted", "environment_error"}
PROVIDER_INFRA = {"APITimeoutError", "APIConnectionError", "RateLimitError", "provider_http_401",
                  "provider_http_403", "provider_http_404", "provider_http_429"}

redact = Redactor()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def fingerprint(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def _present(obj, keys):
    return isinstance(obj, dict) and all(key in obj for key in keys)


def _verification_valid(summary):
    verification = summary["verification_result"]
    if not _present(verification, ("authority", "status", "passed", "passed_count", "total",
                                    "regression_failures", "checks")):
        return False
    checks = verification["checks"]
    if not isinstance(checks, list) or any(
        not _present(row, ("case_id", "passed", "regression"))
        or type(row["passed"]) is not bool or type(row["regression"]) is not bool for row in checks
    ):
        return False
    passed = bool(checks) and all(row["passed"] for row in checks)
    known = {"verified_success", "valid_failure", "unscored", "infrastructure_failure"}
    return (
        verification["status"] in known
        and passed is verification["passed"] is summary["verifier_passed"]
        and passed == (verification["status"] == "verified_success")
        and verification["total"] == len(checks)
        and verification["passed_count"] == sum(row["passed"] for row in checks)
        and verification["regression_failures"] == [
            row["case_id"] for row in checks if row["regression"] and not row["passed"]
        ]
    )


def validate(events):
    """Return a machine-readable error, or None for a complete run."""
    if not events or any(not isinstance(item, dict) for item in events):
        return "empty_or_non_object_journal"
    start, last = events[0], events[-1]
    if start.get("event") != "run_started" or not _present(start, REQUIRED_START):
        return "missing_run_metadata"
    if last.get("event") != "run_finished":
        return "incomplete_run"
    if not _present(last, REQUIRED_FINISH) or not _verification_valid(last):
        return "invalid_verification_summary"
    if not isinstance(start["tools"], list) or not isinstance(start["initial_messages"], list):
        return "invalid_tool_definitions"
    if (start["source"], start["executor"]) not in {("provider", "sandbox"), ("mock", "mock")}:
        return "invalid_executor_provenance"
    if last["verification_result"]["authority"] != start["executor"]:
        return "verification_authority_mismatch"
    if any(not isinstance(start[key], str) or not start[key] for key in
           ("task_id", "run_id", "task_version", "model_name", "repository_commit", "snapshot_sha256",
            "environment")) or not isinstance(start["experiment_config"], dict):
        return "invalid_run_metadata"
    try:
        registered = {item["function"]["name"] for item in start["tools"]}
    except (KeyError, TypeError):
        return "invalid_tool_definitions"
    pending, requests, observed = set(), {}, set()
    step = 0
    for sequence, row in enumerate(events):
        kind = row.get("event")
        if (row.get("sequence") != sequence or row.get("run_id") != start["run_id"]
            or row.get("task_id") != start["task_id"] or row.get("schema_version") != SCHEMA_VERSION
            or kind not in EVENTS or type(row.get("step_id")) is not int or row["step_id"] < step
            or not isinstance(row.get("timestamp"), str)):
            return "invalid_event_envelope"
        step = row["step_id"]
        if (kind == "run_started" and sequence != 0) or (kind == "run_finished" and sequence != len(events) - 1):
            return "unexpected_run_boundary"
        if kind in {"model_reply", "nudge", "tool_result"} and not isinstance(row.get("message"), dict):
            return "missing_conversation_message"
        if kind == "model_reply":
            if pending:
                return "model_called_before_pending_tool_finished"
            try:
                for call in row["message"].get("tool_calls", []):
                    uid = (step, call["id"])
                    if uid in requests:
                        return "duplicate_tool_call_id"
                    requests[uid] = call["function"]["name"]
            except (TypeError, KeyError):
                return "invalid_tool_call_shape"
        if kind in {"tool_started", "tool_result"}:
            call = (step, row.get("tool_call_id"))
            tool = row.get("tool_name")
            if not isinstance(tool, str) or call not in requests or requests[call] != tool:
                return "unattributed_tool_event"
            if kind == "tool_started":
                if call in pending or call in observed:
                    return "duplicate_tool_started"
                pending.add(call)
            else:
                result = row.get("tool_result")
                if not _present(result, ("ok",)) or type(result["ok"]) is not bool or call not in pending:
                    return "invalid_or_unpaired_tool_result"
                if result["ok"] and (tool not in registered or not isinstance(row.get("tool_arguments"), dict)):
                    return "invalid_successful_tool_call"
                pending.remove(call)
                observed.add(call)
    if pending:
        return "unfinished_tool_call"
    unserved = requests.keys() - observed
    if unserved and (last["termination_reason"] not in {"token_budget", "timeout"} or
                     any(uid[0] != step for uid in unserved)):
        return "missing_tool_result"
    return None


def classification(events):
    tail = events[-1]
    verification = tail["verification_result"]
    if verification["passed"]:
        return "Verified Success", "all_independent_checks_passed"
    provider_error = (
        tail["termination_reason"] == "model_error" and any(
            row.get("error_code") in PROVIDER_INFRA or str(row.get("error_code", "")).startswith("provider_http_5")
            for row in events if row["event"] == "model_error"
        )
    )
    if verification["status"] == "infrastructure_failure" or provider_error:
        return "Infrastructure Failure", "environment_or_provider_failure"
    if verification["status"] == "unscored":
        return "Valid Failure", verification.get("reason", "unscored_run")
    return "Valid Failure", "independent_checks_failed"


def messages(events):
    start, tail = events[0], events[-1]
    items = list(start["initial_messages"])
    for row in events:
        if row["event"] in {"model_reply", "tool_result", "nudge"}:
            items.append(row["message"])
    final = tail["final_response"]
    if isinstance(final, str) and final and items[-1].get("content") != final:
        items.append({"role": "assistant", "content": final})
    return items


def canonical_calls(conversation):
    """Replace provider-specific IDs before comparing trajectories."""
    normalized = []
    ids = {}
    for message in conversation:
        row = dict(message)
        if "tool_calls" in row:
            calls = []
            for call in row["tool_calls"]:
                new_id = str(len(ids))
                ids[call["id"]] = new_id
                calls.append({**call, "id": new_id})
            row["tool_calls"] = calls
        if "tool_call_id" in row:
            row["tool_call_id"] = ids.get(row["tool_call_id"], row["tool_call_id"])
        normalized.append(row)
    return normalized


def split_for(task_id):
    # Entire task families stay together when the benchmark grows.
    return "holdout" if int(fingerprint(task_id)[:8], 16) % 5 == 0 else "train"


def portable_trace(events, category, reason):
    start, final = events[0], events[-1]
    failed_steps = {row["step_id"] for row in events if row["event"] == "tool_result"
                    and not row["tool_result"]["ok"]}
    conversation_events = [row for row in events if row["event"] in {"model_reply", "tool_result", "nudge"}]
    return {
        "dataset_version": DATASET_VERSION,
        "run_id": start["run_id"], "task_id": start["task_id"],
        "task_version": start["task_version"], "model": start["model_name"],
        "model_version": final.get("model_version"), "repository_commit": start["repository_commit"],
        "source": start["source"], "environment": start["environment"], "executor": start["executor"],
        "experiment_config": start["experiment_config"], "class": category, "reason": reason,
        "verification": final["verification_result"], "termination_reason": final["termination_reason"],
        "split": split_for(start["task_id"]), "tools": start["tools"],
        "prompt": start["initial_messages"], "messages": messages(events),
        "failed_assistant_turns": [
            index for index, row in enumerate(conversation_events, len(start["initial_messages"]))
            if row["event"] == "model_reply" and row["step_id"] in failed_steps
        ],
    }


def sft_example(row):
    masked = set(row["failed_assistant_turns"])
    return {"messages": [
        {**message, "weight": 0} if index in masked else message
        for index, message in enumerate(row["messages"])
    ], "tools": row["tools"]}


def eligible(trace, include_mock):
    return trace["source"] == "provider" or include_mock


def preference_key(trace):
    return fingerprint({
        k: trace[k] for k in ("task_id", "task_version", "model", "model_version", "repository_commit",
                              "source", "environment", "executor", "prompt", "tools")
    })


def write_jsonl(path, rows):
    with path.open("x", encoding="utf-8") as handle:
        for row in rows:
            handle.write(canonical(row) + "\n")


def build_dataset(raw_dir, output_dir, *, include_mock=False):
    root, output = Path(raw_dir), Path(output_dir)
    if not root.is_dir():
        raise ValueError("Raw runs directory does not exist")
    sources = sorted(root.glob("*/trajectory.jsonl"))
    if not sources:
        raise ValueError("No raw trajectory journals were found")
    if output.resolve().is_relative_to(root.resolve()):
        raise ValueError("Write the dataset outside the input runs directory")
    output.mkdir(parents=True, exist_ok=False)
    accepted, removed, seen = [], [], set()
    counts, reasons = Counter(), Counter()
    for file in sources:
        try:
            data = redact(read_events(file))
            canonical(data)
            reason = validate(data)
        except (OSError, ValueError, TypeError, KeyError, RecursionError):
            reason = "malformed_journal"
        if reason:
            category = "Invalid / Corrupted Data"
            removed.append({"run_directory": file.parent.name, "reason": reason, "class": category})
        else:
            category, reason = classification(data)
            normalized = portable_trace(data, category, reason)
            signature = fingerprint({"model": normalized["model"], "source": normalized["source"],
                                     "task_version": normalized["task_version"],
                                     "messages": canonical_calls(normalized["messages"]), "class": category})
            if signature in seen:
                removed.append({"run_directory": file.parent.name, "reason": "duplicate_observed_trace",
                                "class": category})
                reasons["duplicate_observed_trace"] += 1
            else:
                seen.add(signature)
                accepted.append(normalized)
        counts[category] += 1
        reasons[reason] += 1

    verified, candidates = [], defaultdict(dict)
    for row in accepted:
        if not eligible(row, include_mock) or row["split"] == "holdout":
            continue
        if row["class"] == "Verified Success" and row["termination_reason"] == "finish_claimed":
            verified.append(row)
        if row["class"] not in {"Verified Success", "Valid Failure"} or not row["verification"]["total"]:
            continue
        if row["class"] == "Verified Success" and row["termination_reason"] != "finish_claimed":
            continue
        candidates[preference_key(row)].setdefault(row["class"], row)

    dpo = []
    for entries in candidates.values():
        if not {"Verified Success", "Valid Failure"} <= entries.keys():
            continue
        winner, loser = entries["Verified Success"], entries["Valid Failure"]
        if winner["messages"] == loser["messages"]:
            continue
        offset = len(winner["prompt"])
        dpo.append({
            "task_id": winner["task_id"], "task_version": winner["task_version"], "source": winner["source"],
            "split": winner["split"], "prompt": winner["prompt"], "tools": winner["tools"],
            "chosen": winner["messages"][offset:], "rejected": loser["messages"][offset:],
            "chosen_run_id": winner["run_id"], "rejected_run_id": loser["run_id"],
            "preference_reason": "The chosen trace passes all independent checks and the rejected trace fails at least one.",
            "failed_check_ids": [x["case_id"] for x in loser["verification"]["checks"] if not x["passed"]],
        })
    write_jsonl(output / "normalized.jsonl", accepted)
    write_jsonl(output / "rejected.jsonl", removed)
    write_jsonl(output / "sft.jsonl", [sft_example(row) for row in verified])
    write_jsonl(output / "sft_index.jsonl", [
        {"row_index": index, "run_id": row["run_id"], "task_id": row["task_id"], "split": row["split"],
         "source": row["source"], "task_version": row["task_version"]}
        for index, row in enumerate(verified)
    ])
    write_jsonl(output / "dpo.jsonl", dpo)
    report = {
        "dataset_version": DATASET_VERSION, "input_runs": len(sources), "normalized_runs": len(accepted),
        "excluded_rows": len(removed), "mock_exports_enabled": include_mock,
        "classes": {name: {"count": counts[name], "share": round(counts[name] / len(sources), 4)}
                    for name in CLASS_NAMES},
        "reasons": dict(sorted(reasons.items())), "candidate_sft_rows": len(verified), "candidate_dpo_rows": len(dpo),
        "held_out_verified_runs": sum(row["split"] == "holdout" and row["class"] == "Verified Success"
                                      for row in accepted),
    }
    atomic_json(output / "quality_report.json", report)
    return report
