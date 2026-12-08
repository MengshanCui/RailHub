"""Deterministic failure onset and metrics over actual journal events."""
from collections import Counter
from statistics import mean

from agent_harness.trajectory import read_events


TOOL_FAILURES = {
    "unknown_tool": "incorrect_tool_selection",
    "invalid_arguments": "invalid_tool_arguments",
    "invalid_range": "invalid_tool_arguments",
    "path_not_allowed": "invalid_tool_arguments",
    "edit_mismatch": "incorrect_code_modification",
    "repeated_action": "repeated_action",
    "environment_unavailable": "environment_failure",
    "test_timeout": "timeout",
    "tool_skipped": None,
}


def load_runs(root):
    return [read_events(path) for path in sorted(root.glob("*/trajectory.jsonl"))]


def diagnose(events):
    last = events[-1]
    first = None
    unresolved = set()
    recovered = set()
    for event in events:
        kind = event["event"]
        code = event.get("error_code")
        if kind == "tool_result":
            name = event["tool_name"]
            if event["tool_result"]["ok"]:
                if name in unresolved:
                    unresolved.remove(name)
                    recovered.add(name)
                if name == "run_tests" and not event["tool_result"]["data"].get("passed", True):
                    cause = "test_failure"
                else:
                    continue
            else:
                cause = TOOL_FAILURES.get(code, "tool_execution_failure")
                if cause and cause not in {"environment_failure", "timeout"}:
                    unresolved.add(name)
        elif kind == "environment_error":
            cause = "environment_failure"
        elif kind == "model_error":
            cause = ("invalid_model_output" if code and code.startswith("invalid_") else "model_call_failure")
        elif kind == "run_finished":
            reason = event["termination_reason"]
            if reason in {"token_budget", "step_budget"}:
                cause = "budget_exhaustion"
            elif reason == "timeout":
                cause = "timeout"
            elif event["verification_result"]["status"] == "infrastructure_failure":
                cause = "environment_failure"
            else:
                cause = None if event["verifier_passed"] else "verification_failure"
        else:
            continue
        if cause and first is None:
            first = {"category": cause, "step_id": event["step_id"], "sequence": event["sequence"],
                     "event": kind, "tool_name": event.get("tool_name"), "error_code": code}
            if kind == "run_finished":
                first["failed_check_ids"] = [
                    case["case_id"] for case in last["verification_result"]["checks"] if not case["passed"]
                ]
    return {
        "first_observed_issue": first,
        "had_recoverable_tool_error": bool(unresolved or recovered),
        "recovered_tool_calls": len(recovered),
        "recovered_and_verified": bool(recovered) and not unresolved and bool(last.get("verifier_passed")),
    }


def rate(numerator, denominator):
    return round(numerator / denominator, 4) if denominator else None


def summarize(runs):
    terminal = [events for events in runs if events and events[-1]["event"] == "run_finished"]
    total = len(terminal)
    finals = [events[-1] for events in terminal]
    diagnosed = [diagnose(events) for events in terminal]
    tools = [event for run in terminal for event in run if event["event"] == "tool_result"]
    called = [event for event in tools if event.get("error_code") != "tool_skipped"]
    tests = [row["verification_result"] for row in finals]
    timeout = [run for run in terminal if run[-1]["termination_reason"] == "timeout"
               or any(event.get("error_code") in {"test_timeout", "APITimeoutError"} for event in run)]
    usage = [row["token_usage"]["total_tokens"] for row in finals if row["token_usage_complete"]]
    costs = [row["api_cost_usd"] for row in finals if row["api_cost_usd"] is not None]
    return {
        "runs": total, "incomplete_runs": len(runs) - total,
        "verified_successes": sum(row["verifier_passed"] for row in finals),
        "task_success_rate": rate(sum(row["verifier_passed"] for row in finals), total),
        "test_pass_rate": rate(sum(test["passed_count"] for test in tests), sum(test["total"] for test in tests)),
        "tool_call_success_rate": rate(sum(event["tool_result"]["ok"] for event in called), len(called)),
        "invalid_tool_calls": sum(event.get("error_code") in TOOL_FAILURES and
                                  TOOL_FAILURES[event["error_code"]] in {
                                      "incorrect_tool_selection", "invalid_tool_arguments"} for event in called),
        "failure_recovery_rate": rate(sum(row["recovered_and_verified"] for row in diagnosed),
                                      sum(row["had_recoverable_tool_error"] for row in diagnosed)),
        "mean_steps": round(mean(row["step_id"] for row in finals), 3) if total else None,
        "mean_seconds": round(mean(row["latency_ms"] / 1000 for row in finals), 3) if total else None,
        "token_usage_total": sum(usage) if usage else None, "runs_with_token_usage": len(usage),
        "api_cost_usd": round(sum(costs), 8) if costs else None, "priced_runs": len(costs),
        "timeout_rate": rate(len(timeout), total),
        "regression_failure_rate": rate(sum(bool(test["regression_failures"]) for test in tests),
                                        sum(bool(test["total"]) for test in tests)),
        "infrastructure_failures": sum(test["status"] == "infrastructure_failure" for test in tests),
        "first_issue_counts": dict(Counter(
            row["first_observed_issue"]["category"] for row in diagnosed if row["first_observed_issue"]
        )),
    }


def grouped(runs):
    by_config = {}
    for events in runs:
        if not events:
            continue
        start = events[0]
        key = (start["source"], start["model_name"], start["experiment_config"]["feedback"])
        by_config.setdefault(key, []).append(events)
    return [{"source": source, "model": model, "feedback": feedback, **summarize(items)}
            for (source, model, feedback), items in sorted(by_config.items())]
