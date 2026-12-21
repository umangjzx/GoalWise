"""Tiny in-memory job store: plans can take minutes, so ``POST`` returns an id and the client polls.

One worker thread runs jobs one at a time (a solve already uses the CPU), the rest wait in a queue. Jobs and
results are kept in memory only (the last ``keep`` jobs) and are lost on restart.
"""
from __future__ import annotations

import threading
import time
import traceback
import uuid
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable


class JobStore:
    def __init__(self, runner: Callable[[Any, Callable[[str], None]], dict], max_workers: int = 1, keep: int = 100):
        self._runner = runner
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="plan")
        self._jobs: "OrderedDict[str, dict]" = OrderedDict()
        self._lock = threading.Lock()
        self._keep = keep

    def submit(self, payload: Any) -> str:
        jid = uuid.uuid4().hex[:12]
        job = dict(id=jid, status="queued", phase="Waiting in the queue", created=time.time(), started=None,
                   finished=None, result=None, error=None, _payload=payload)
        with self._lock:
            self._jobs[jid] = job
            while len(self._jobs) > self._keep:
                self._jobs.popitem(last=False)
        job["_future"] = self._pool.submit(self._run, jid, payload)
        return jid

    def cancel(self, jid: str) -> str | None:
        """Cancel a plan. A queued job never runs; a running solve cannot be interrupted, so it is marked cancelled and
        its result is discarded (it still holds the worker until the solver returns). Returns the new status."""
        with self._lock:
            job = self._jobs.get(jid)
            if job is None:
                return None
            if job["status"] in ("done", "error", "cancelled"):
                return job["status"]
            fut = job.get("_future")
            was_queued = job["status"] == "queued"
            job.update(status="cancelled", phase="Cancelled", finished=time.time())
        if was_queued and fut is not None:
            fut.cancel()
        return "cancelled"

    def _run(self, jid: str, payload: Any) -> None:
        with self._lock:
            job = self._jobs.get(jid)
            if job is None or job["status"] == "cancelled":
                return
            job.update(status="running", started=time.time(), phase="Starting")

        def report(phase: str) -> None:
            with self._lock:
                if job["status"] == "running":
                    job["phase"] = phase

        try:
            res = self._runner(payload, report)
            with self._lock:
                if job["status"] == "running":                      # not cancelled meanwhile
                    job.update(status="done", result=res, finished=time.time(), phase="Done")
        except Exception as exc:                                    # surfaced to the client, logged server side
            traceback.print_exc()
            with self._lock:
                if job["status"] == "running":
                    job.update(status="error", error=f"{type(exc).__name__}: {exc}", finished=time.time())

    def get(self, jid: str) -> dict | None:
        with self._lock:
            job = self._jobs.get(jid)
            if job is None:
                return None
            now = time.time()
            # Count by submission order, not timestamp: time.time() has ~15 ms resolution on Windows, so two jobs
            # submitted back to back can share a `created` value and a timestamp comparison would miss one.
            ahead = 0
            for other_id, other in self._jobs.items():
                if other_id == jid:
                    break
                if other["status"] in ("queued", "running"):
                    ahead += 1
            public = {k: v for k, v in job.items() if not k.startswith("_")}
            return dict(public, elapsed=round((job["finished"] or now) - (job["started"] or job["created"]), 1),
                        queue_position=ahead if job["status"] == "queued" else 0)

    def payload(self, jid: str) -> Any:
        with self._lock:
            job = self._jobs.get(jid)
            return None if job is None else job.get("_payload")

    def active(self) -> int:
        """Jobs waiting or running."""
        with self._lock:
            return sum(1 for j in self._jobs.values() if j["status"] in ("queued", "running"))

    def shutdown(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)
