"""One OS-locked worker consumes the durable local queue independently of SSE."""
from __future__ import annotations

import asyncio
import contextlib
import fcntl
import os
import uuid
from pathlib import Path


class Worker:
    def __init__(self, store, runtime, poll_interval: float = 0.1, lock_path=None):
        self.store, self.runtime = store, runtime
        self.poll_interval = poll_interval
        self.worker_id = f"worker_{os.getpid()}_{uuid.uuid4().hex[:8]}"
        self.lock_path = Path(lock_path or (store.path + ".worker.lock"))
        self._lock_file = None
        self._task = None
        self.current_run_id = None

    @property
    def owns_lock(self) -> bool:
        return self._lock_file is not None

    @property
    def is_running(self) -> bool:
        return self.owns_lock and self._task is not None and not self._task.done()

    async def start(self) -> bool:
        if self.is_running:
            return True
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        handle = self.lock_path.open("a+")
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            handle.close()
            return False
        self._lock_file = handle
        handle.seek(0)
        handle.truncate()
        handle.write(self.worker_id + "\n")
        handle.flush()
        # The lock proves there is no live executor for this local database.
        # An API-only process must never perform this recovery action.
        self.store.mark_interrupted()
        self._task = asyncio.create_task(self._loop(), name=self.worker_id)
        return True

    async def _loop(self):
        while True:
            run = self.store.claim_next(self.worker_id)
            if run is None:
                await asyncio.sleep(self.poll_interval)
                continue
            self.current_run_id = run["run_id"]
            try:
                await self.runtime.run(run["run_id"])
            except asyncio.CancelledError:
                raise
            except Exception:
                # Runtime normally persists structured failures itself. Protect
                # the queue if an injected/custom runtime fails unexpectedly.
                self.store.finish_run(run["run_id"], "failed", error={
                    "code": "WORKER_EXECUTION_ERROR", "message": "The worker could not complete this task."})
            finally:
                self.current_run_id = None

    async def stop(self):
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None
        if self._lock_file is not None:
            fcntl.flock(self._lock_file.fileno(), fcntl.LOCK_UN)
            self._lock_file.close()
            self._lock_file = None

    async def run_forever(self):
        if not await self.start():
            raise RuntimeError("Another worker already owns this runtime database.")
        try:
            await self._task
        finally:
            await self.stop()
