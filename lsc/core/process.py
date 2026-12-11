from dataclasses import dataclass
import locale
import logging
from pathlib import Path
import subprocess
import time
from lsc.core.cancellation import checkpoint, OperationCancelled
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
        checkpoint()
        with subprocess.Popen(arguments, stdout=subprocess.PIPE, stderr=subprocess.PIPE, shell=False, **options) as process:
            logger.info("Processo %s avviato: PID=%s", executable, process.pid)
            last_timeout = None
            next_report = 5
            reported = {"stdout": "", "stderr": ""}
            try:
                while True:
                    checkpoint()
                    remaining = timeout - (time.monotonic() - started)
                    if remaining <= 0:
                        if last_timeout is not None:
                            raise last_timeout
                        raise subprocess.TimeoutExpired(arguments[0], timeout)
                    try:
                        stdout, stderr = process.communicate(timeout=min(0.2, remaining))
                        break
                    except subprocess.TimeoutExpired as error:
                        last_timeout = error
                        elapsed = time.monotonic() - started
                        # communicate restituisce snapshot cumulativi quando disponibili.
                        # Su Windows possono restare vuoti fino alla chiusura delle pipe.
                        for channel, raw in [("stdout", error.stdout), ("stderr", error.stderr)]:
                            current = redactor.clean(decode_output(raw))
                            previous = reported[channel]
                            if current and current != previous:
                                delta = current
                                if current.startswith(previous):
                                    delta = current[len(previous):]
                                logger.info("%s PID=%s %s: %s", executable, process.pid, channel, delta)
                                reported[channel] = current
                        if elapsed >= next_report:
                            logger.info("Processo %s PID=%s ancora in attesa (%.1f s), poll=%s", executable, process.pid, elapsed, process.poll())
                            next_report += 5
                        if time.monotonic() - started >= timeout:
                            raise error
            except subprocess.TimeoutExpired as error:
                process.kill()
                stdout, stderr = process.communicate()
                if stdout:
                    error.output = stdout
                if stderr:
                    error.stderr = stderr
                raise
            except OperationCancelled:
                process.kill()
                process.communicate()
                raise
        logger.info("Processo %s terminato: codice %s, durata %.2f s", executable, process.returncode, time.monotonic() - started)
        return CommandResult(process.returncode, redactor.clean(decode_output(stdout)),
                             redactor.clean(decode_output(stderr)), time.monotonic() - started)
    except subprocess.TimeoutExpired as error:
        logger.warning("Timeout processo %s dopo %.2f s | stdout: %s | stderr: %s", executable, time.monotonic() - started, redactor.clean(decode_output(error.stdout)), redactor.clean(decode_output(error.stderr)))
        # Only the local client is stopped. A remote installer may still be running.
        return CommandResult(-1, redactor.clean(decode_output(error.stdout)),
                             redactor.clean(decode_output(error.stderr)), time.monotonic() - started, True)
