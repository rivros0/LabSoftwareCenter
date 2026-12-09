import base64
import json
from pathlib import Path


def ps_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def encoded_command(script: str) -> list[str]:
    data = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    return ["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-EncodedCommand", data]


class PowerShellManager:
    def __init__(self, psexec):
        self.psexec = psexec

    def run(self, target: str, script: str, timeout: int):
        # UTF-8 output is also required for names containing accented characters.
        prefix = "$ErrorActionPreference='Stop'; [Console]::OutputEncoding=[Text.UTF8Encoding]::new(); "
        return self.psexec.run(target, encoded_command(prefix + script), timeout)
