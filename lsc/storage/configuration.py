from dataclasses import dataclass, field, asdict
from pathlib import Path
import json
import os
import tempfile


def default_timeouts() -> dict[str, int]:
    return {"dns": 5, "ping": 3, "tcp445": 3, "tcp135": 3,
            "smb": 10, "admin_share": 10, "services": 10,
            "psexec": 30, "powershell": 30, "hostname": 15, "identity": 15}


@dataclass
class Configuration:
    psexec_path: str = ""
    domain: str = ""
    username: str = ""
    auth_mode: str = "current"
    timeout: int = 60
    parallel: int = 3
    installer_dir: str = ""
    log_dir: str = ""
    refresh_seconds: int = 0
    inventory_max_age_hours: int = 24
    winget: bool = False
    theme: str = "dark"
    diagnostic_timeouts: dict[str, int] = field(default_factory=default_timeouts)

    def validate(self) -> None:
        if self.auth_mode not in {"current", "local", "domain"}:
            raise ValueError("Modalità di autenticazione non valida")
        if not 1 <= self.parallel <= 24:
            raise ValueError("Parallelismo consentito: 1–24")
        if self.timeout < 1 or self.inventory_max_age_hours < 1 or self.refresh_seconds < 0:
            raise ValueError("Intervalli e timeout non validi")
        if self.theme not in {"light", "dark"}:
            raise ValueError("Tema non valido")
        if any(value < 1 for value in self.diagnostic_timeouts.values()):
            raise ValueError("Timeout diagnostici positivi richiesti")

    def save(self, path: Path) -> None:
        self.validate()
        path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                json.dump(asdict(self), stream, indent=2)
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    @classmethod
    def load(cls, path: Path):
        if not path.exists():
            return cls()
        data = json.loads(path.read_text(encoding="utf-8"))
        allowed = cls.__dataclass_fields__
        if set(data) - set(allowed):
            raise ValueError("Configurazione con campi non riconosciuti")
        result = cls(**data)
        result.validate()
        return result
