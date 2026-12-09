from dataclasses import dataclass
import os
from lsc.storage.logger import redactor


@dataclass(repr=False)
class Credentials:
    mode: str = "current"
    username: str = ""
    password: str = ""
    domain: str = ""
    allow_process_password: bool = False

    def __post_init__(self):
        redactor.add(self.password)

    def account(self, target: str) -> str:
        if self.mode == "current":
            return ""
        if not self.username or not self.password:
            raise ValueError("Nome utente e password di sessione richiesti")
        if "\\" in self.username or "@" in self.username:
            return self.username
        if self.mode == "domain":
            if not self.domain:
                raise ValueError("Dominio richiesto")
            return self.domain + "\\" + self.username
        # For local accounts an explicit COMPUTER\user is preferable to an IP.
        if not self.domain:
            raise ValueError("Specificare NOMECOMPUTER per l'account locale")
        return self.domain + "\\" + self.username

    def psexec_arguments(self, target: str) -> list[str]:
        if self.mode == "current":
            return []
        if not self.allow_process_password:
            raise PermissionError("PsExec richiede la password nella riga di comando: consenso di sessione necessario")
        return ["-u", self.account(target), "-p", self.password]
