"""Segnale di arresto isolato per ciascuna attività."""
import threading

_context = threading.local()


class OperationCancelled(TimeoutError):
    """Esito remoto potenzialmente indeterminato dopo arresto locale."""


def bind(event):
    _context.event = event


def checkpoint():
    event = getattr(_context, "event", None)
    if event is not None and event.is_set():
        raise OperationCancelled("Operazione interrotta dall'utente; verificare eventuale attività remota.")
