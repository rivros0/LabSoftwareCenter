import threading
import pytest
from lsc.core.cancellation import bind, checkpoint, OperationCancelled
from lsc.core.task_manager import TaskManager


def test_checkpoint():
    event = threading.Event()
    bind(event)
    try:
        checkpoint()
        event.set()
        with pytest.raises(OperationCancelled):
            checkpoint()
    finally:
        bind(None)


def test_stop_and_restart():
    tasks = TaskManager(1)
    started = threading.Event()
    release = threading.Event()

    def worker():
        started.set()
        release.wait(5)
        checkpoint()

    try:
        active = tasks.submit("active", worker)
        assert started.wait(5)
        pending = tasks.submit("pending", checkpoint)
        tasks.stop_all()
        assert pending.cancelled()
        release.set()
        active.result(timeout=5)
        tasks.submit("new", checkpoint).result(timeout=5)
        events = []
        while not tasks.events.empty():
            events.append(tasks.events.get_nowait())
        assert ("cancelled", "active", None) in events
        assert ("completed", "new", None) in events
    finally:
        release.set()
        tasks.shutdown()
