import multiprocessing
import logging
from lsc.storage.logger import redactor
import time
from lsc.core.cancellation import checkpoint


class PipeLogHandler(logging.Handler):
    def __init__(self, connection):
        super().__init__()
        self.connection = connection

    def emit(self, record):
        try:
            self.connection.send(("log", (record.levelno, redactor.clean(record.getMessage()))))
        except (OSError, EOFError):
            pass


def _child(connection, function, args):
    logger = logging.getLogger("lsc")
    logger.setLevel(logging.INFO)
    logger.addHandler(PipeLogHandler(connection))
    # Registrare il segreto anche nel processo spawn, prima di qualsiasi log.
    for argument in args:
        credentials = getattr(argument, "credentials", None)
        if credentials is not None:
            redactor.add(credentials.password)
    logger.info("Worker isolato avviato: %s", function.__name__)
    try:
        connection.send((True, function(*args)))
    except Exception as error:
        connection.send((False, (type(error).__name__, str(error))))
    finally:
        connection.close()


def bounded_call(function, args: tuple, timeout: int):
    # Isolate blocking DNS/SMB APIs: timing out a Future alone would leak workers.
    context = multiprocessing.get_context("spawn")
    receive, send = context.Pipe(duplex=False)
    process = context.Process(target=_child, args=(send, function, args), daemon=True)
    checkpoint()
    process.start()
    send.close()
    try:
        deadline = time.monotonic() + timeout
        last_phase = "avvio worker"
        while True:
            checkpoint()
            if time.monotonic() < deadline:
                if not receive.poll(0.1):
                    continue
                succeeded, value = receive.recv()
                if succeeded == "log":
                    level, last_phase = value
                    logging.getLogger("lsc.worker").log(level, "%s", redactor.clean(last_phase))
                    continue
                break
            process.terminate()
            process.join(5)
            if process.is_alive():
                process.kill()
                process.join()
            raise TimeoutError("Timeout worker " + function.__name__ + "; ultima fase: " + redactor.clean(last_phase))
        checkpoint()
        if not succeeded:
            name, message = value
            if name == "PermissionError":
                raise PermissionError(message)
            if name == "TimeoutError":
                raise TimeoutError(message)
            raise RuntimeError(message)
        return value
    finally:
        receive.close()
        process.join(1)
        if process.is_alive():
            process.terminate()
            process.join()
