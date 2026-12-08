"""Small local batch runner with repeatable experiment configuration."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from agent_harness.agent import Agent, Config
from agent_harness.model_interface import OpenAIModel
from agent_harness.trajectory import atomic_json, read_events
from .evaluator import diagnose, grouped
from .mock_model import MockModel
from .tasks import load_task
from .verifier import DockerVerifier, MockVerifier


def make_agent(task_id, source, model_name, feedback, *, docker_image=None, limits=None):
    task = load_task(task_id)
    config = Config(feedback=feedback, **(limits or {}))
    if source == "mock":
        return Agent(task, MockModel(task), MockVerifier(), config)
    verifier = DockerVerifier(docker_image) if docker_image else DockerVerifier()
    return Agent(task, OpenAIModel(model_name), verifier, config)


def run_batch(output, matrix, *, workers=1, repeats=1, limits=None, docker_image=None):
    if not 1 <= workers <= 4 or not 1 <= repeats <= 20 or not matrix:
        raise ValueError("Use 1–4 workers, 1–20 repetitions, and a nonempty matrix")
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)

    def execute(job):
        task_id, source, name, feedback, repetition = job
        try:
            result = make_agent(task_id, source, name, feedback, docker_image=docker_image,
                                limits=limits).run(output / "runs")
            return {"task_id": task_id, "source": source, "model": name, "feedback": feedback,
                    "repetition": repetition, "run_id": result["run_id"],
                    "termination_reason": result["termination_reason"]}
        except (OSError, ValueError, RuntimeError) as exc:
            return {"task_id": task_id, "source": source, "model": name, "feedback": feedback,
                    "repetition": repetition, "error_type": type(exc).__name__}

    jobs = [(*case, rep) for case in matrix for rep in range(1, repeats + 1)]
    with ThreadPoolExecutor(max_workers=workers) as executor:
        scheduled = list(executor.map(execute, jobs))
    traces = {
        path.parent.name: read_events(path)
        for path in sorted((output / "runs").glob("*/trajectory.jsonl"))
    }
    for row in scheduled:
        events = traces.get(row.get("run_id"))
        if events:
            row["diagnosis"] = diagnose(events)
            row["verifier_passed"] = bool(events[-1].get("verifier_passed"))
    stats = {
        "runs_scheduled": len(jobs), "runs_recorded": len(traces), "limits": limits or {},
        "configuration_reference": "Each run_started event includes budget, source snapshot and executor",
        "groups": grouped(list(traces.values())),
        "runs": scheduled,
    }
    atomic_json(output / "evaluation.json", stats)
    return stats


def failed_matrix(report):
    return [
        (row["task_id"], row["source"], row["model"], row["feedback"])
        for row in report["runs"] if not row.get("verifier_passed")
    ]
