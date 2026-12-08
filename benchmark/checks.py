"""Acceptance cases and expected outputs are owned by the host verifier."""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Case:
    case_id: str
    inputs: dict
    expected: dict
    visible: bool = False
    regression: bool = False


def result(value, calls=(), exception=None):
    return {"value": value, "calls": list(calls), "exception": exception}


CASES = {
    "chunk-budget": [
        Case("spaces_count", {"paragraphs": ["甲。乙。丙。"], "size": 4, "overlap": 0},
             result(["甲。", "乙。", "丙。"]), visible=True),
        Case("no_input", {"paragraphs": [" ", ""], "size": 9, "overlap": 0},
             result([]), visible=True, regression=True),
        Case("overlap_respects_total", {"paragraphs": ["甲。乙丙丁。"], "size": 5, "overlap": 2},
             result(["甲。", "乙丙丁。"])),
        Case("overlap_keeps_whole_sentences", {"paragraphs": ["甲。乙。丙丁。戊己。"], "size": 6, "overlap": 2},
             result(["甲。 乙。", "乙。 丙丁。", "戊己。"])),
        Case("long_sentence_intact", {"paragraphs": ["一个特别长的句子。余。"], "size": 3, "overlap": 0},
             result(["一个特别长的句子。", "余。"]), regression=True),
    ],
    "embedding-batch": [
        Case("dedup_and_expand", {"data": ["A", "A", "B", "A"], "size": 2},
             result(["vec:A", "vec:A", "vec:B", "vec:A"], [["A", "B"]]), visible=True),
        Case("empty", {"data": [], "size": 2}, result([]), visible=True, regression=True),
        Case("first_seen_batches", {"data": ["K", "Q", "Z", "Q", "K", "X"], "size": 2},
             result(["vec:K", "vec:Q", "vec:Z", "vec:Q", "vec:K", "vec:X"], [["K", "Q"], ["Z", "X"]])),
        Case("short_provider_response", {"data": ["F", "G"], "size": 2, "short": True},
             result(None, [["F", "G"]], "ValueError")),
        Case("bad_batch_size", {"data": ["A"], "size": False}, result(None, (), "ValueError")),
        Case("no_duplicate_regression", {"data": ["A", "C", "E"], "size": 1},
             result(["vec:A", "vec:C", "vec:E"], [["A"], ["C"], ["E"]]), regression=True),
    ],
    "rerank-duplicate": [
        Case("top_two_distinct", {"docs": ["track", "track", "signal"], "scores": [5, 4, 3]},
             result("track\n\nsignal", [3]), visible=True),
        Case("empty", {"docs": [], "scores": []}, result(""), visible=True, regression=True),
        Case("best_duplicate_wins", {"docs": ["a", "b", "a", "c"], "scores": [0, 3, 5, 4]},
             result("a\n\nc", [4])),
        Case("stable_ties", {"docs": ["n", "s", "n", "e"], "scores": [1, 1, 1, 1]},
             result("n\n\ns", [4]), regression=True),
        Case("only_one_distinct", {"docs": ["north", "north"], "scores": [1, 3]},
             result("north", [2])),
    ],
}


def verdict(cases, outputs, authority, *, visible):
    if len(outputs) != len(cases) or any(not isinstance(item, dict) for item in outputs):
        raise ValueError("Invalid test results from runner")
    checks = []
    for case, observed in zip(cases, outputs):
        row = {"case_id": case.case_id, "passed": observed == case.expected, "regression": case.regression}
        if visible and not row["passed"]:
            row.update(inputs=case.inputs, expected=case.expected, observed=observed)
        checks.append(row)
    return {
        "authority": authority,
        "status": "verified_success" if all(item["passed"] for item in checks) else "valid_failure",
        "passed": all(item["passed"] for item in checks),
        "passed_count": sum(item["passed"] for item in checks),
        "total": len(checks),
        "regression_failures": [item["case_id"] for item in checks if item["regression"] and not item["passed"]],
        "checks": checks,
    }
