"""Run plans in worker processes, so several solves can use several CPU cores at the same time.

Threads cannot do this: HiGHS keeps global scheduler state, and two threads solving at once in one process
crash the interpreter. Each worker process builds its own scenario context the first time it is asked to solve
(the historical data cache is read from disk, not downloaded), then keeps it.

Used when ``workers > 1``; with one worker the API solves in its own process exactly as before.
"""
from __future__ import annotations

import multiprocessing as mp
import os
import threading
import uuid
from collections import OrderedDict
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from typing import Any, Callable

_factory: Callable[[], Any] | None = None
_ctx: Any = None
_phases: Any = None


def _init(factory: Callable[[], Any], phases: Any) -> None:
    global _factory, _phases
    _factory, _phases = factory, phases


def _solve(jid: str, req: Any) -> dict:
    """Runs in a worker process. Progress goes back to the API process through the shared queue."""
    global _ctx
    from .service import solve_plan
    if _ctx is None:
        _ctx = _factory()
    return solve_plan(req, _ctx, lambda phase: _phases.put((jid, phase)))


def default_workers() -> int:
    """GOALWISE_WORKERS if set, otherwise a quarter of the cores (at most 4, at least 1): a solve is mostly
    single-threaded, but every worker holds a copy of the model and the data (a few hundred MB)."""
    env = os.environ.get("GOALWISE_WORKERS")
    if env not in (None, ""):
        return max(1, int(env))
    return max(1, min(4, (os.cpu_count() or 1) // 4))


class ProcessRunner:
    """Callable ``(request, report) -> result`` for :class:`JobStore`; the processes start on the first plan."""

    def __init__(self, context_factory: Callable[[], Any], workers: int):
        self._factory, self.workers = context_factory, workers
        self._lock = threading.Lock()
        self._pool: ProcessPoolExecutor | None = None
        self._mp = mp.get_context("spawn")
        self._phases = self._mp.Queue()
        self._reporters: dict[str, Callable[[str], None]] = {}
        self._reader: threading.Thread | None = None

    def _start(self) -> ProcessPoolExecutor:
        with self._lock:
            if self._pool is None:
                self._pool = ProcessPoolExecutor(self.workers, mp_context=self._mp, initializer=_init,
                                                 initargs=(self._factory, self._phases))
                if self._reader is None:
                    self._reader = threading.Thread(target=self._listen, name="plan-progress", daemon=True)
                    self._reader.start()
            return self._pool

    def _listen(self) -> None:
        while True:
            item = self._phases.get()
            if item is None:
                return
            jid, phase = item
            report = self._reporters.get(jid)
            if report is not None:
                report(phase)

    def __call__(self, req: Any, report: Callable[[str], None]) -> dict:
        jid = uuid.uuid4().hex
        self._reporters[jid] = report
        try:
            return self._start().submit(_solve, jid, req).result()
        except BrokenProcessPool:
            with self._lock:                    # a worker died (out of memory, killed): start fresh for the next plan
                self._pool = None
            raise RuntimeError("A solver process stopped unexpectedly. Please try again.") from None
        finally:
            self._reporters.pop(jid, None)

    def shutdown(self) -> None:
        with self._lock:
            pool, self._pool = self._pool, None
        if pool is not None:
            pool.shutdown(wait=False, cancel_futures=True)
        try:
            self._phases.put(None)
        except (ValueError, OSError):
            pass


class ResultCache:
    """The last few finished plans, keyed by the whole request. A plan is deterministic (seeded), so asking for the
    same inputs again returns the stored answer at once instead of solving again. Lost on restart."""

    def __init__(self, runner: Callable[[Any, Callable[[str], None]], dict], size: int = 32):
        self._runner, self._size = runner, size
        self._items: "OrderedDict[str, dict]" = OrderedDict()
        self._lock = threading.Lock()

    def __call__(self, req: Any, report: Callable[[str], None]) -> dict:
        key = req.model_dump_json()
        with self._lock:
            hit = self._items.get(key)
            if hit is not None:
                self._items.move_to_end(key)
        if hit is not None:
            report("Reusing the answer to identical inputs")
            return dict(hit, meta=dict(hit["meta"], cached=True))
        out = self._runner(req, report)
        with self._lock:
            self._items[key] = out
            while len(self._items) > self._size:
                self._items.popitem(last=False)
        return out
