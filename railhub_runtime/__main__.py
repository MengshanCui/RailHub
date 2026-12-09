"""RailHub CLI. Execution commands use the same HTTP RunService as /chat."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time

from .contracts import HarnessError, TERMINAL_STATES


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--api", default="http://127.0.0.1:4000", help="Running local RailHub origin")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("status", help="Read-only local index diagnostic; no server/model required")
    probe = sub.add_parser("probe", help="Execute retrieval only through the running server")
    probe.add_argument("query")
    probe.add_argument("--top-k", type=int, default=5)
    run = sub.add_parser("run", help="Create a real run using current server configuration")
    run.add_argument("input")
    run.add_argument("--session")
    run.add_argument("--idempotency-key")
    run.add_argument("--wait", action="store_true")
    for name in ("show", "trace", "check", "cancel", "resume", "rerun"):
        cmd = sub.add_parser(name)
        cmd.add_argument("run_id")
    sub.add_parser("suites")
    batch = sub.add_parser("batch")
    batch.add_argument("suite_id")
    report = sub.add_parser("batch-report")
    report.add_argument("test_run_id")
    compare = sub.add_parser("compare")
    compare.add_argument("baseline_id")
    compare.add_argument("candidate_id")
    imported = sub.add_parser("import-suite", help="Validate and install a curated local suite; does not run it")
    imported.add_argument("file", type=Path)
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    from .settings import Settings
    if args.command == "status":
        from .knowledge import KnowledgeService
        result = KnowledgeService(Settings.from_env()).status()
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result.get("ready") else 2
    if args.command == "import-suite":
        from .evaluation import validate_suite
        try:
            suite = validate_suite(json.loads(args.file.read_text(encoding="utf-8")))
            if suite["suite_id"] in {"diagnostic-smoke", "railpaper-acceptance"}:
                raise HarnessError("INVALID_DATASET", "Choose a new suite_id; built-in IDs are reserved.")
            if suite.get("execution_mode", "live") != "live":
                raise HarnessError("INVALID_DATASET", "CLI imports must be live suites. Fixture suites belong in isolated tests.")
            folder = Settings.from_env().repo_root / "local_state" / "test_suites"
            folder.mkdir(parents=True, exist_ok=True)
            target = folder / (suite["content_hash"] + ".json")
            # Do not allow ambiguous IDs across multiple files.
            for old in folder.glob("*.json"):
                if json.loads(old.read_text(encoding="utf-8")).get("suite_id") == suite["suite_id"]:
                    target = old
                    break
            # Store the source manifest; validate_suite derives the hashes on load.
            target.write_text(args.file.read_text(encoding="utf-8"), encoding="utf-8")
            print(json.dumps({"suite_id": suite["suite_id"], "content_hash": suite["content_hash"], "cases": len(suite["cases"]), "installed": str(target), "executed": False}, indent=2))
            return 0
        except (OSError, ValueError, HarnessError) as exc:
            print(json.dumps({"error": exc.as_dict() if isinstance(exc, HarnessError) else {"code": "INVALID_DATASET", "message": "Unable to read or validate the suite file."}}), file=sys.stderr)
            return 2
    import httpx
    try:
        with httpx.Client(base_url=args.api.rstrip("/"), timeout=30, follow_redirects=False) as client:
            def request(method, path, **kwargs):
                response = client.request(method, path, **kwargs)
                try:
                    value = response.json()
                except ValueError:
                    raise HarnessError("INVALID_API_RESPONSE", "The server returned a non-JSON response.") from None
                if response.is_error:
                    print(json.dumps(value, ensure_ascii=False, indent=2), file=sys.stderr)
                    raise HarnessError("API_REQUEST_FAILED", f"RailHub returned HTTP {response.status_code}.")
                return value
            command = args.command
            if command == "run":
                result = request("POST", "/api/runs", json={"input": args.input, "session_id": args.session, "idempotency_key": args.idempotency_key})
                if args.wait:
                    while result["status"] not in TERMINAL_STATES:
                        time.sleep(0.1)
                        result = request("GET", f"/api/runs/{result['run_id']}")
            elif command == "show":
                result = request("GET", f"/api/runs/{args.run_id}")
            elif command == "trace":
                cursor, events = 0, []
                while True:
                    page = request("GET", f"/api/runs/{args.run_id}/trace", params={"after_seq": cursor, "limit": 1000})
                    events.extend(page["items"])
                    if not page["has_more"]:
                        break
                    cursor = page["next_seq"]
                result = {"run_id": args.run_id, "events": events}
            elif command in {"cancel", "resume", "rerun", "check"}:
                endpoint = "evaluations" if command == "check" else command
                result = request("POST", f"/api/runs/{args.run_id}/{endpoint}")
            elif command == "probe":
                result = request("POST", "/api/knowledge/probe", json={"query": args.query, "top_k": args.top_k})
            elif command == "suites":
                result = request("GET", "/api/test-suites")
            elif command == "batch":
                result = request("POST", "/api/test-runs", json={"suite_id": args.suite_id})
            elif command == "batch-report":
                result = request("GET", f"/api/test-runs/{args.test_run_id}")
            elif command == "compare":
                result = request("GET", "/api/comparisons", params={"baseline_id": args.baseline_id, "candidate_id": args.candidate_id})
            else:
                raise HarnessError("INVALID_COMMAND", "Unsupported command.")
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 2 if result.get("status") in {"failed", "interrupted", "error"} else 0
    except httpx.RequestError:
        print("RailHub is unreachable. Start main:app and check --api.", file=sys.stderr)
        return 2
    except HarnessError as exc:
        print(json.dumps({"error": exc.as_dict()}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
