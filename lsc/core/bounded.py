import multiprocessing
import queue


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
    process.start()
    send.close()
    try:
        if not receive.poll(timeout):
            process.terminate()
            process.join(5)
            if process.is_alive():
                process.kill()
                process.join()
            raise TimeoutError("Timeout della verifica/trasferimento; eventuali file parziali restano nella directory LSC dedicata")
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
