from concurrent.futures import ThreadPoolExecutor
import queue
import threading


class TaskManager:
    def __init__(self, parallel: int = 3):
        self.executor = ThreadPoolExecutor(max_workers=parallel, thread_name_prefix="lsc")
        self.events = queue.Queue()
        self.futures = {}
        self.lock = threading.Lock()
        self.closing = False

    def submit(self, identifier, function, *args):
        with self.lock:
            if self.closing:
                raise RuntimeError("Applicazione in chiusura")
            existing = self.futures.get(identifier)
            if existing is not None and not existing.done():
                raise ValueError("Attività già in corso")
            future = self.executor.submit(self._run, identifier, function, args)
            self.futures[identifier] = future
        return future

    def _run(self, identifier, function, args):
        self.events.put(("started", identifier, None))
        try:
            result = function(*args)
            self.events.put(("completed", identifier, result))
        except Exception as error:
            from lsc.storage.logger import redactor
            self.events.put(("error", identifier, redactor.clean(error)))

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
