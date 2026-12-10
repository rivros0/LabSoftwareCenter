from dataclasses import dataclass
import locale
import logging
from pathlib import Path
import subprocess
import time
from lsc.storage.logger import redactor


@dataclass
class CommandResult:
    code: int
    stdout: str
    stderr: str = ""
    duration: float = 0
    timed_out: bool = False


def decode_output(value: bytes | str | None) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if value.startswith((b"\xff\xfe", b"\xfe\xff")):
        return value.decode("utf-16", errors="replace")
    try:
        return value.decode("utf-8-sig")
    except UnicodeDecodeError:
        return value.decode(locale.getpreferredencoding(False), errors="replace")


def run_command(arguments: list[str], timeout: int) -> CommandResult:
    # Non registrare argomenti: possono contenere password o script riservati.
    logger = logging.getLogger("lsc.process")
    executable = Path(arguments[0]).name
    logger.info("Avvio processo %s (timeout %s s)", executable, timeout)
    started = time.monotonic()
    options = {}
    if hasattr(subprocess, "CREATE_NO_WINDOW"):
        options["creationflags"] = subprocess.CREATE_NO_WINDOW
    try:
        process = subprocess.run(arguments, capture_output=True, timeout=timeout, shell=False, **options)
        logger.info("Processo %s terminato: codice %s, durata %.2f s", executable, process.returncode, time.monotonic() - started)
        return CommandResult(process.returncode, redactor.clean(decode_output(process.stdout)),
                             redactor.clean(decode_output(process.stderr)), time.monotonic() - started)
    except subprocess.TimeoutExpired as error:
        logger.warning("Timeout processo %s dopo %.2f s", executable, time.monotonic() - started)
        # Only the local client is stopped. A remote installer may still be running.
        return CommandResult(-1, redactor.clean(decode_output(error.stdout)),
                             redactor.clean(decode_output(error.stderr)), time.monotonic() - started, True)
