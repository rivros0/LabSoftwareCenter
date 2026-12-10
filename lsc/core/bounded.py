import multiprocessing
import queue
import time
from lsc.core.cancellation import checkpoint


def _child(connection, function, args):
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
        while not receive.poll(0.1):
            checkpoint()
            if time.monotonic() < deadline:
                continue
            process.terminate()
            process.join(5)
            if process.is_alive():
                process.kill()
                process.join()
            raise TimeoutError("Timeout della verifica/trasferimento; eventuali file parziali restano nella directory LSC dedicata")
        checkpoint()
        succeeded, value = receive.recv()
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
