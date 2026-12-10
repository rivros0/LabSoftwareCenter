from concurrent.futures import ThreadPoolExecutor
import queue
import threading
from lsc.core.cancellation import bind, checkpoint, OperationCancelled


class TaskManager:
    def __init__(self, parallel: int = 3):
        self.executor = ThreadPoolExecutor(max_workers=parallel, thread_name_prefix="lsc")
        self.events = queue.Queue()
        self.futures = {}
        self.stop_event = threading.Event()
        self.lock = threading.Lock()
        self.closing = False

    def submit(self, identifier, function, *args):
        with self.lock:
            if self.closing:
                raise RuntimeError("Applicazione in chiusura")
            if self.stop_event.is_set():
                if any(not future.done() for future in self.futures.values()):
                    raise RuntimeError("Arresto attività in corso")
                self.stop_event = threading.Event()
            existing = self.futures.get(identifier)
            if existing is not None and not existing.done():
                raise ValueError("Attività già in corso")
            future = self.executor.submit(self._run, identifier, function, args, self.stop_event)
            self.futures[identifier] = future
        return future

    def _run(self, identifier, function, args, stop_event):
        bind(stop_event)
        self.events.put(("started", identifier, None))
        try:
            checkpoint()
            result = function(*args)
            checkpoint()
            self.events.put(("completed", identifier, result))
        except OperationCancelled:
            self.events.put(("cancelled", identifier, None))
        except Exception as error:
            from lsc.storage.logger import redactor
            self.events.put(("error", identifier, redactor.clean(error)))

    def stop_all(self):
        self.stop_event.set()
        return self.cancel_pending()

    def cancel_pending(self):
        cancelled = []
        with self.lock:
            for identifier, future in self.futures.items():
                if future.cancel():
                    cancelled.append(identifier)
                    self.events.put(("cancelled", identifier, None))
        return cancelled

    def active_count(self):
        with self.lock:
            return sum(not future.done() for future in self.futures.values())

    def shutdown(self):
        self.closing = True
        self.cancel_pending()
        self.executor.shutdown(wait=False, cancel_futures=True)
