"""Fixture-only execution tests. No case below is a live-model performance claim."""
import asyncio
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from railhub_runtime.contracts import HarnessError
from railhub_runtime.runtime import Runtime
from railhub_runtime.store import Store
from railhub_runtime.worker import Worker


class FixtureSettings:
    run_timeout_seconds = 10
    tool_timeout_seconds = 2
    max_model_turns = 8
    max_tool_calls = 12
    transient_error_max_attempts = 2
    context_max_chars = 24000

    def snapshot(self):
        return {"execution_mode": "fixture", "config": {"fixture_version": "v1"}}


class FixtureKnowledge:
    def __init__(self, *, empty=False, transient=False, delay=0):
        self.empty, self.transient, self.delay = empty, transient, delay
        self.calls = 0

    def preflight(self):
        if self.empty:
            raise HarnessError("KNOWLEDGE_BASE_EMPTY", "The fixture collection is empty.")
        return {"ready": True, "collection_count": 1, "corpus_snapshot_id": "fixture-corpus-v1"}

    def search(self, query, top_k=5, filters=None, emit=None):
        self.calls += 1
        if self.delay:
            time.sleep(self.delay)
        if self.transient and self.calls == 1:
            raise HarnessError("FIXTURE_TRANSIENT", "Injected temporary read failure.", retryable=True)
        result = {"status": "ok", "data": [{"source_id": "fixture-source", "chunk_id": "fixture-chunk",
            "text": "Fixture professor Ada Rail studies railway systems.", "corpus_snapshot_id": "fixture-corpus-v1",
            "raw_score": 0.1, "score_kind": "distance", "rank": 1, "rerank_score": None}],
            "evidence_refs": ["fixture-chunk"], "provenance": {"corpus_snapshot_id": "fixture-corpus-v1"},
            "truncated": False, "error": None}
        if emit:
            emit("retrieval.completed", {"query": query, "count": 1, "execution_mode": "fixture"})
        return result

    def read_document(self, source_id, chunk_id=None, max_chars=8000):
        return self.search(source_id)


def tool_response(call_id="call_1", query="Ada Rail"):
    return {"content": "", "tool_calls": [{"id": call_id, "name": "search_rail_docs", "arguments": {"query": query}}],
            "model": "fixture-model", "usage": {"input_tokens": 5, "output_tokens": 3, "total_tokens": 8}}


def final_response(text="Ada Rail studies railway systems. [S1]", outcome="answered"):
    return {"content": f"OUTCOME: {outcome}\n{text}", "tool_calls": [], "model": "fixture-model",
            "usage": {"input_tokens": 8, "output_tokens": 6, "total_tokens": 14}}


class FixtureModel:
    def __init__(self, responses):
        self.responses, self.calls, self.messages = list(responses), 0, []

    async def respond(self, messages, tools, on_delta=None):
        self.calls += 1
        self.messages.append(messages)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        if on_delta:
            content = response.get("content", "")
            for start in range(0, len(content), 7):
                await on_delta(content[start:start+7])
        return response


class CoreTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.temp.name) / "state.sqlite3")
        self.settings = FixtureSettings()

    async def asyncTearDown(self):
        self.temp.cleanup()

    def create(self, input="Who is Ada Rail?", **kwargs):
        return self.store.create_run(input, settings_snapshot=self.settings.snapshot(), execution_mode="fixture", **kwargs)

    async def test_real_loop_contract_with_fixture_sources_and_history_read(self):
        selection = tool_response()
        selection["content"] = "I will search the verified knowledge collection."
        model = FixtureModel([selection, final_response()])
        knowledge = FixtureKnowledge()
        run = self.create(session_id="s1")
        result = await Runtime(self.store, self.settings, model, knowledge).run(run["run_id"])
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["outcome"], "answered")
        self.assertEqual(result["execution_mode"], "fixture")
        self.assertEqual(model.calls, 2)
        self.assertEqual(knowledge.calls, 1)
        self.assertEqual(result["citations"][0]["citation_id"], "S1")
        self.assertNotIn("OUTCOME:", result["answer"])
        self.assertEqual(result["usage"]["total_tokens"], 22)
        events = self.store.events(run["run_id"])
        self.assertEqual([event["seq"] for event in events], list(range(1, len(events)+1)))
        self.assertEqual(events[-1]["type"], "run.completed")
        self.assertEqual(result["terminal_seq"], events[-1]["seq"])
        self.assertEqual("".join(event["payload"]["delta"] for event in events if event["type"] == "answer.delta"), result["answer"])
        self.assertEqual(len(self.store.history("s1")), 2)
        self.store.events(run["run_id"], after_seq=3)
        self.store.get_run(run["run_id"])
        self.store.list_evidence(run["run_id"])
        self.assertEqual((model.calls, knowledge.calls), (2, 1), "Viewing history must not re-execute")

    async def test_empty_collection_fails_before_model_call(self):
        model = FixtureModel([])
        run = self.create()
        result = await Runtime(self.store, self.settings, model, FixtureKnowledge(empty=True)).run(run["run_id"])
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["error"]["code"], "KNOWLEDGE_BASE_EMPTY")
        self.assertEqual(model.calls, 0)
        self.assertTrue(result["knowledge_required"])

    async def test_healthy_collection_with_no_matching_evidence_finishes_normally(self):
        class NoMatchingEvidence(FixtureKnowledge):
            def search(self, query, top_k=5, filters=None, emit=None):
                self.calls += 1
                if emit:
                    emit("retrieval.completed", {"query": query, "count": 0, "execution_mode": "fixture"})
                return {"status": "empty", "data": [], "evidence_refs": [], "truncated": False,
                        "error": None, "provenance": {"corpus_snapshot_id": "fixture-corpus-v1"}}
        model = FixtureModel([tool_response(), final_response(
            "The verified collection has no evidence supporting the requested information.", "insufficient_evidence")])
        run = self.create()
        result = await Runtime(self.store, self.settings, model, NoMatchingEvidence()).run(run["run_id"])
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["outcome"], "insufficient_evidence")
        self.assertIsNone(result["error"])
        self.assertEqual(result["citations"], [])
        self.assertEqual(model.calls, 2)
        events = self.store.events(run["run_id"])
        tool_result = next(event for event in events if event["type"] == "tool.completed")
        self.assertEqual(tool_result["payload"]["status"], "empty")
        self.assertEqual(tool_result["payload"]["evidence_count"], 0)
        self.assertFalse(any(event["type"] == "preflight.failed" for event in events))

    async def test_resume_does_not_reset_exhausted_model_budget(self):
        self.settings.max_model_turns = 2
        entered = asyncio.Event()
        class InterruptedSecondCall(FixtureModel):
            async def respond(inner, messages, tools, on_delta=None):
                if inner.calls == 1:
                    inner.calls += 1
                    entered.set()
                    await asyncio.sleep(10)
                return await super().respond(messages, tools, on_delta)
        model = InterruptedSecondCall([tool_response()])
        run = self.create()
        task = asyncio.create_task(Runtime(self.store, self.settings, model, FixtureKnowledge()).run(run["run_id"]))
        await asyncio.wait_for(entered.wait(), 2)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual(self.store.get_checkpoint(run["run_id"])["model_turns"], 2)
        reopened = Store(self.store.path)
        reopened.resume_run(run["run_id"], self.settings.snapshot())
        replacement_model = FixtureModel([])
        result = await Runtime(reopened, self.settings, replacement_model, FixtureKnowledge()).run(run["run_id"])
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["error"]["code"], "MODEL_BUDGET_EXCEEDED")
        self.assertEqual(replacement_model.calls, 0)
        self.assertEqual(result["usage"]["model_calls"], 2)
        self.assertEqual(sum(event["type"] == "model.started" for event in reopened.events(run["run_id"])), 2)
        self.assertEqual(result["attempt"], 2)

    async def test_resume_does_not_reset_tool_budget_before_retry(self):
        self.settings.max_tool_calls = 1
        run = self.create()
        task = asyncio.create_task(Runtime(self.store, self.settings, FixtureModel([tool_response()]),
                                           FixtureKnowledge(transient=True)).run(run["run_id"]))
        for _ in range(200):
            if any(event["type"] == "retry.scheduled" for event in self.store.events(run["run_id"])):
                break
            await asyncio.sleep(0.005)
        else:
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
            self.fail("The fixture did not reach its pending tool retry")
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual(self.store.get_checkpoint(run["run_id"])["tool_calls"], 1)
        reopened = Store(self.store.path)
        reopened.resume_run(run["run_id"], self.settings.snapshot())
        model, knowledge = FixtureModel([]), FixtureKnowledge()
        result = await Runtime(reopened, self.settings, model, knowledge).run(run["run_id"])
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["error"]["code"], "TOOL_BUDGET_EXCEEDED")
        self.assertEqual((model.calls, knowledge.calls), (0, 0))
        self.assertEqual(result["usage"]["tool_calls"], 1)
        attempts = reopened.tool_invocations(run["run_id"])
        self.assertEqual([(item["attempt"], item["status"]) for item in attempts], [(1, "failed")])

    async def test_model_retry_does_not_invent_usage_for_failed_attempt(self):
        model = FixtureModel([HarnessError("MODEL_TIMEOUT", "Injected fixture timeout", retryable=True),
                              tool_response(), final_response()])
        run = self.create()
        result = await Runtime(self.store, self.settings, model, FixtureKnowledge()).run(run["run_id"])
        self.assertEqual(result["status"], "completed")
        self.assertEqual(model.calls, 3)
        self.assertEqual(result["usage"]["model_calls"], 3)
        self.assertEqual(result["usage"]["calls_with_usage"], 2)
        for field in ("input_tokens", "output_tokens", "total_tokens"):
            self.assertIsNone(result["usage"][field])
        self.assertEqual(result["usage"]["recorded_total_tokens"], 22)
        events = self.store.events(run["run_id"])
        started = [event for event in events if event["type"] == "model.started"]
        self.assertEqual([event["attempt"] for event in started], [1, 2, 1])
        self.assertEqual(started[0]["step_id"], started[1]["step_id"])
        self.assertNotEqual(started[0]["payload"]["generation_id"], started[1]["payload"]["generation_id"])

    async def test_corpus_change_mid_run_cannot_publish_an_answer(self):
        class ChangedCorpus(FixtureKnowledge):
            def search(self, *args, **kwargs):
                result = super().search(*args, **kwargs)
                result["provenance"]["corpus_snapshot_id"] = "fixture-corpus-v2"
                return result
        model = FixtureModel([tool_response(), final_response()])
        run = self.create()
        result = await Runtime(self.store, self.settings, model, ChangedCorpus()).run(run["run_id"])
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["error"]["code"], "KNOWLEDGE_SNAPSHOT_CHANGED")
        self.assertEqual(model.calls, 1)
        self.assertEqual(self.store.list_evidence(run["run_id"]), [])

    async def test_deduplicated_evidence_preserves_each_queries_scores(self):
        run = self.create()
        item = FixtureKnowledge().search("Ada Rail")["data"][0]
        first = self.store.save_evidence(run["run_id"], item)
        second = self.store.save_evidence(run["run_id"], {**item, "raw_score": 0.4, "rank": 3})
        self.assertEqual(first["evidence_id"], second["evidence_id"])
        self.assertEqual(first["raw_score"], 0.1)
        self.assertEqual(second["raw_score"], 0.4)
        self.assertEqual(second["rank"], 3)

    async def test_idempotency_survives_settings_change_and_conflicts_on_changed_request(self):
        first = self.create(session_id="s", idempotency_key="same-key")
        same = self.store.create_run("Who is Ada Rail?", "s", {"changed": True},
            idempotency_key="same-key", execution_mode="fixture")
        self.assertEqual(first["run_id"], same["run_id"])
        with self.assertRaises(HarnessError) as failure:
            self.create(input="A different request", session_id="s", idempotency_key="same-key")
        self.assertEqual(failure.exception.code, "IDEMPOTENCY_CONFLICT")
        with self.assertRaises(HarnessError):
            self.store.get_run(first["run_id"], owner="another-user")

    async def test_retry_is_recorded_and_failed_tool_attempt_not_reclassified_empty(self):
        run = self.create()
        knowledge = FixtureKnowledge(transient=True)
        result = await Runtime(self.store, self.settings, FixtureModel([tool_response(), final_response()]), knowledge).run(run["run_id"])
        self.assertEqual(result["status"], "completed")
        invocations = self.store.tool_invocations(run["run_id"])
        self.assertEqual([row["status"] for row in invocations], ["failed", "completed"])
        self.assertEqual([row["attempt"] for row in invocations], [1, 2])
        self.assertEqual(knowledge.calls, 2)

    async def test_unknown_tool_fails_and_has_matching_event(self):
        response = tool_response()
        response["tool_calls"][0]["name"] = "execute_shell"
        run = self.create()
        result = await Runtime(self.store, self.settings, FixtureModel([response]), FixtureKnowledge()).run(run["run_id"])
        self.assertEqual(result["error"]["code"], "TOOL_NOT_ALLOWED")
        self.assertTrue(any(event["type"] == "tool.failed" for event in self.store.events(run["run_id"])))

    async def test_invalid_and_unsupported_evidence_do_not_become_success(self):
        for responses, expected in [([final_response()], "INVALID_CITATION"),
                                    ([tool_response(), final_response("A claim. [S999]")], "INVALID_CITATION")]:
            run = self.create()
            result = await Runtime(self.store, self.settings, FixtureModel(responses), FixtureKnowledge()).run(run["run_id"])
            self.assertEqual(result["status"], "failed")
            self.assertEqual(result["error"]["code"], expected)

    async def test_cancel_inflight_model_has_no_completed_answer(self):
        entered = asyncio.Event()
        class BlockingModel:
            async def respond(self, messages, tools, on_delta=None):
                entered.set()
                await asyncio.sleep(10)
                return final_response()
        run = self.create()
        task = asyncio.create_task(Runtime(self.store, self.settings, BlockingModel(), FixtureKnowledge()).run(run["run_id"]))
        await asyncio.wait_for(entered.wait(), 2)
        self.store.request_cancel(run["run_id"])
        result = await asyncio.wait_for(task, 2)
        self.assertEqual(result["status"], "cancelled")
        self.assertIsNone(result["answer"])
        self.assertFalse(any(event["type"] == "answer.final" for event in self.store.events(run["run_id"])))

    async def test_cancel_sync_read_waits_then_never_starts_next_model_call(self):
        model = FixtureModel([tool_response(), final_response()])
        knowledge = FixtureKnowledge(delay=0.25)
        run = self.create()
        task = asyncio.create_task(Runtime(self.store, self.settings, model, knowledge).run(run["run_id"]))
        while knowledge.calls == 0:
            await asyncio.sleep(0.01)
        self.store.request_cancel(run["run_id"])
        await asyncio.sleep(0.05)
        self.assertEqual(self.store.get_run(run["run_id"])["status"], "cancelling")
        result = await task
        self.assertEqual(result["status"], "cancelled")
        self.assertEqual(model.calls, 1)

    async def test_resume_requires_snapshot_and_unadvanced_session(self):
        run = self.create(session_id="resume-session")
        self.store.claim_run(run["run_id"])
        self.store.save_checkpoint(run["run_id"], {"messages": [], "model_turns": 0})
        self.store.mark_interrupted()
        with self.assertRaises(HarnessError) as changed:
            self.store.resume_run(run["run_id"], {"different": True})
        self.assertEqual(changed.exception.code, "RESUME_CONFIG_CHANGED")
        resumed = self.store.resume_run(run["run_id"], self.settings.snapshot())
        self.assertEqual(resumed["status"], "queued")
        self.assertIsNone(resumed["terminal_seq"])
        self.store.claim_run(run["run_id"])
        self.store.mark_interrupted()
        later = self.create(input="A later question", session_id="resume-session")
        self.store.claim_run(later["run_id"])
        self.store.finish_run(later["run_id"], "completed", answer="Later answer", outcome="answered")
        with self.assertRaises(HarnessError) as advanced:
            self.store.resume_run(run["run_id"], self.settings.snapshot())
        self.assertEqual(advanced.exception.code, "RESUME_SESSION_ADVANCED")

    async def test_worker_lock_prevents_second_executor_from_interrupting_live_run(self):
        entered = asyncio.Event()
        class BlockingRuntime:
            async def run(inner, run_id):
                entered.set()
                try:
                    await asyncio.sleep(10)
                except asyncio.CancelledError:
                    self.store.finish_run(run_id, "interrupted")
                    raise
        first = Worker(self.store, BlockingRuntime())
        second = Worker(self.store, BlockingRuntime())
        run = self.create()
        self.assertTrue(await first.start())
        await asyncio.wait_for(entered.wait(), 2)
        self.assertFalse(await second.start())
        self.assertEqual(self.store.get_run(run["run_id"])["status"], "running")
        await second.stop()
        await first.stop()
        self.assertEqual(self.store.get_run(run["run_id"])["status"], "interrupted")

    async def test_sigkill_restart_resumes_pending_read_and_preserves_attempts(self):
        run = self.create(session_id="crash-session")
        marker = Path(self.temp.name) / "read-started"
        script = r'''
import asyncio, sys, time
from pathlib import Path
from tests.test_runtime_core import FixtureSettings, FixtureModel, FixtureKnowledge, tool_response
from railhub_runtime.store import Store
from railhub_runtime.runtime import Runtime
from railhub_runtime.worker import Worker
class CrashRead(FixtureKnowledge):
    def search(self, *args, **kwargs):
        Path(sys.argv[2]).write_text("fixture read started")
        time.sleep(30)
        return super().search(*args, **kwargs)
async def main():
    store = Store(sys.argv[1])
    worker = Worker(store, Runtime(store, FixtureSettings(), FixtureModel([tool_response()]), CrashRead()))
    await worker.start()
    await asyncio.Event().wait()
asyncio.run(main())
'''
        process = subprocess.Popen([sys.executable, "-c", script, self.store.path, str(marker)],
                                   cwd=Path(__file__).resolve().parents[1], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            for _ in range(300):
                if marker.exists() or process.poll() is not None:
                    break
                await asyncio.sleep(0.01)
            self.assertTrue(marker.exists(), "Fixture child never reached the read checkpoint")
            process.kill()
            process.wait(timeout=3)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=3)
            process.communicate()
        model = FixtureModel([final_response()])
        worker = Worker(self.store, Runtime(self.store, self.settings, model, FixtureKnowledge()))
        try:
            self.assertTrue(await worker.start())
            interrupted = self.store.get_run(run["run_id"])
            self.assertEqual(interrupted["status"], "interrupted")
            self.assertEqual(self.store.tool_invocations(run["run_id"])[0]["status"], "interrupted")
            self.assertTrue(self.store.resume_status(run["run_id"], self.settings.snapshot())["can_resume"])
            self.store.resume_run(run["run_id"], self.settings.snapshot())
            for _ in range(300):
                result = self.store.get_run(run["run_id"])
                if result["status"] in {"completed", "failed"}:
                    break
                await asyncio.sleep(0.01)
            self.assertEqual(result["status"], "completed", result.get("error"))
            invocations = self.store.tool_invocations(run["run_id"])
            self.assertEqual([item["attempt"] for item in invocations], [1, 2])
            self.assertEqual([item["status"] for item in invocations], ["interrupted", "completed"])
            self.assertEqual(model.calls, 1, "Resume must continue after the persisted tool-selection response")
            self.assertEqual(result["usage"]["model_calls"], 2)
            self.assertEqual(result["usage"]["tool_calls"], 2)
            self.assertEqual(len(self.store.history("crash-session")), 2)
            self.assertEqual(self.store.events(run["run_id"])[-1]["seq"], result["terminal_seq"])
        finally:
            await worker.stop()


if __name__ == "__main__":
    unittest.main()
