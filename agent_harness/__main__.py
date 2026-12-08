"""Command-line entry point for local Rail maintenance experiments."""
import argparse
import json
from pathlib import Path

from benchmark.evaluator import diagnose
from benchmark.runner import failed_matrix, make_agent, run_batch
from benchmark.tasks import TASK_IDS
from data_pipeline.pipeline import build_dataset
from .trajectory import read_events


def common(parser):
    parser.add_argument("--source", choices=("mock", "provider"), default="mock")
    parser.add_argument("--model", action="append", help="Official provider model ID, repeat for multiple models")
    parser.add_argument("--authorize-provider", action="store_true", help="Allow requests using your own API budget")
    parser.add_argument("--max-steps", type=int, default=8)
    parser.add_argument("--max-tokens", type=int, default=8192)
    parser.add_argument("--timeout", type=float, default=120)
    parser.add_argument("--input-price", type=float, help="USD per million input tokens, if known")
    parser.add_argument("--output-price", type=float, help="USD per million output tokens, if known")
    parser.add_argument("--docker-image", help="Locally installed Docker image. The run records the resolved image ID.")


def parser():
    root = argparse.ArgumentParser(prog="python -m agent_harness", description=__doc__)
    sub = root.add_subparsers(required=True, dest="command")
    run = sub.add_parser("run", help="Run or resume one task")
    common(run)
    run.add_argument("task", choices=TASK_IDS)
    run.add_argument("--output", type=Path, required=True)
    run.add_argument("--feedback", choices=("generic", "actionable"), default="actionable")
    run.add_argument("--resume", metavar="RUN_ID")
    run.add_argument("--pause-after", type=int, metavar="STEP")
    batch = sub.add_parser("batch", help="Run a local experiment matrix")
    common(batch)
    batch.add_argument("--output", type=Path, required=True)
    batch.add_argument("--task", choices=TASK_IDS, action="append")
    batch.add_argument("--feedback", choices=("generic", "actionable"), action="append")
    batch.add_argument("--repeats", type=int, default=1)
    batch.add_argument("--workers", type=int, default=1)
    batch.add_argument("--retry-failed", type=Path, metavar="EVALUATION_JSON")
    batch.add_argument("--config", type=Path, help="Load a reproducible offline experiment preset")
    data = sub.add_parser("dataset", help="Build versioned datasets from raw run directories")
    data.add_argument("runs", type=Path)
    data.add_argument("--output", type=Path, required=True)
    data.add_argument("--include-mock", action="store_true", help="Export demo samples with Mock provenance")
    inspect = sub.add_parser("inspect", help="Search journals and show observed failure onset")
    inspect.add_argument("runs", type=Path)
    inspect.add_argument("--task")
    inspect.add_argument("--model")
    inspect.add_argument("--feedback", choices=("generic", "actionable"))
    inspect.add_argument("--source", choices=("mock", "provider"))
    inspect.add_argument("--reason")
    inspect.add_argument("--experiment", help="Substring of the experiment directory name")
    return root


def inspect_runs(args):
    records = []
    for journal in sorted(args.runs.glob("*/trajectory.jsonl")):
        try:
            events = read_events(journal)
            if not events:
                continue
            start, last = events[0], events[-1]
            diagnosis = diagnose(events)
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if args.task and start["task_id"] != args.task:
            continue
        if args.model and start["model_name"] != args.model:
            continue
        if args.feedback and start["experiment_config"]["feedback"] != args.feedback:
            continue
        if args.source and start["source"] != args.source:
            continue
        if args.experiment and args.experiment not in str(journal.parent.parent):
            continue
        reason = last.get("termination_reason", last["event"])
        onset = diagnosis["first_observed_issue"] or {}
        if args.reason and args.reason not in {reason, onset.get("category"), onset.get("error_code")}:
            continue
        records.append({"run_id": start["run_id"], "task_id": start["task_id"],
                        "model": start["model_name"], "source": start["source"],
                        "reason": reason, "passed": last.get("verifier_passed"), **diagnosis})
    return records


def main(argv=None):
    root = parser()
    args = root.parse_args(argv)
    try:
        if args.command == "dataset":
            result = build_dataset(args.runs, args.output, include_mock=args.include_mock)
        elif args.command == "inspect":
            result = inspect_runs(args)
        else:
            if args.command == "batch" and args.config:
                preset = json.loads(args.config.read_text(encoding="utf-8"))
                if args.source != "mock" or preset.get("source") != "mock" or args.retry_failed:
                    root.error("Use --config for a new offline Mock experiment")
                args.task = preset["task_ids"]
                args.feedback = preset["feedback_modes"]
                args.repeats = preset["repeats"]
                args.workers = preset["workers"]
                args.max_steps = preset["max_steps"]
                args.max_tokens = preset["max_tokens"]
                args.timeout = preset["timeout_seconds"]
            if args.source == "provider" and (not args.authorize_provider or not args.model):
                root.error("Provider runs require --model and --authorize-provider")
            names = args.model if args.source == "provider" else ["scripted-rail-fixture"]
            limits = {
                "max_steps": args.max_steps, "max_tokens": args.max_tokens,
                "timeout_seconds": args.timeout, "input_per_million": args.input_price,
                "output_per_million": args.output_price,
            }
            if args.command == "run":
                if len(names) != 1:
                    root.error("A single run accepts one model")
                runner = make_agent(args.task, args.source, names[0], args.feedback,
                                    docker_image=args.docker_image, limits=limits)
                result = runner.run(args.output, run_id=args.resume, resume=bool(args.resume),
                                    pause_after=args.pause_after)
            else:
                if args.retry_failed:
                    previous = json.loads(args.retry_failed.read_text(encoding="utf-8"))
                    matrix = failed_matrix(previous)
                    if any(source != args.source or model not in names for _, source, model, _ in matrix):
                        root.error("Retry must explicitly select the source and model identities of the failed runs")
                else:
                    matrix = [
                        (task, args.source, name, feedback)
                        for name in names
                        for task in (args.task or TASK_IDS)
                        for feedback in (args.feedback or ["generic", "actionable"])
                    ]
                result = run_batch(args.output, matrix, workers=args.workers, repeats=args.repeats,
                                   limits=limits, docker_image=args.docker_image)
    except (KeyError, TypeError, ValueError, OSError, ImportError) as exc:
        root.exit(2, f"error: {exc}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
