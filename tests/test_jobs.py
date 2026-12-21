import threading
import time

from src.api.jobs import JobStore


def wait_for(store, jid, status, timeout=10):
    t0 = time.time()
    while time.time() - t0 < timeout:
        j = store.get(jid)
        if j["status"] == status:
            return j
        time.sleep(0.02)
    raise AssertionError(f"job stayed {store.get(jid)['status']}, wanted {status}")


def make():
    gate, started, calls = threading.Event(), threading.Event(), []

    def runner(payload, report):
        calls.append(payload)
        started.set()
        report("working")
        gate.wait(10)
        return {"payload": payload}

    return JobStore(runner), gate, started, calls


def test_cancelled_queued_job_never_runs():
    store, gate, started, calls = make()
    a = store.submit("a")
    started.wait(5)
    b = store.submit("b")
    assert store.get(b)["status"] == "queued" and store.get(b)["queue_position"] == 1
    assert store.cancel(b) == "cancelled"
    gate.set()
    assert wait_for(store, a, "done")["result"] == {"payload": "a"}
    time.sleep(0.2)
    assert calls == ["a"] and store.get(b)["status"] == "cancelled" and store.get(b)["result"] is None
    store.shutdown()


def test_cancelled_running_job_discards_its_result():
    store, gate, started, _ = make()
    a = store.submit("a")
    started.wait(5)
    assert store.cancel(a) == "cancelled"
    gate.set()
    time.sleep(0.3)
    j = store.get(a)
    assert j["status"] == "cancelled" and j["result"] is None and j["phase"] == "Cancelled"
    store.shutdown()


def test_cancel_unknown_and_finished():
    store, gate, started, _ = make()
    gate.set()
    a = store.submit("a")
    wait_for(store, a, "done")
    assert store.cancel(a) == "done" and store.cancel("nope") is None
    assert "_future" not in store.get(a)                     # internals never leak into the API
    store.shutdown()


def test_runner_error_is_reported_and_next_job_still_runs():
    def runner(payload, report):
        if payload == "boom":
            raise ValueError("bad input")
        return payload

    store = JobStore(runner)
    bad, good = store.submit("boom"), store.submit("fine")
    assert "ValueError: bad input" in wait_for(store, bad, "error")["error"]
    assert wait_for(store, good, "done")["result"] == "fine"
    store.shutdown()


def test_only_the_newest_jobs_are_kept():
    store = JobStore(lambda p, r: p, keep=3)
    ids = [store.submit(i) for i in range(6)]
    wait_for(store, ids[-1], "done")
    assert store.get(ids[0]) is None and store.get(ids[-1]) is not None
    store.shutdown()
