import re
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path


class Redactor:
    def __init__(self):
        self.secrets: set[str] = set()

    def add(self, secret: str) -> None:
        if secret:
            self.secrets.add(secret)

    def clean(self, text: object) -> str:
        result = str(text)
        for secret in sorted(self.secrets, key=len, reverse=True):
            result = result.replace(secret, "[RISERVATO]")
        result = re.sub(r'(?i)((?:password|passwd|token|secret)\s*[:=]\s*)(?:"[^"\n]*"|\S+)', r'\1[RISERVATO]', result)
        return result


redactor = Redactor()


class SecretFilter(logging.Filter):
    def filter(self, record):
        record.msg = redactor.clean(record.getMessage())
        record.args = ()
        if record.exc_info:
            record.exc_info = None
            record.exc_text = "Eccezione: dettagli riservati omessi"
        return True


def configure_logging(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(directory / "lsc.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    handler.addFilter(SecretFilter())
    handler.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | %(message)s"))
    logger = logging.getLogger("lsc")
    for previous in list(logger.handlers):
        previous.close()
        logger.removeHandler(previous)
    logger.addHandler(handler)
    logging.getLogger("lsc").setLevel(logging.INFO)
