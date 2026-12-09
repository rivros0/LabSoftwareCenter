import os
from pathlib import Path
from lsc.core.computers import validate_target
from lsc.core.process import run_command


class PsExecManager:
    def __init__(self, path: str, credentials, runner=run_command):
        self.path = path
        self.credentials = credentials
        self.runner = runner

    def run(self, target: str, command: list[str], timeout: int):
        target = validate_target(target)
        if os.name != "nt":
            raise OSError("Le operazioni reali PsExec richiedono Windows")
        executable = Path(self.path)
        if not executable.is_file() or executable.name.lower() not in {"psexec.exe", "psexec64.exe", "psexec64a.exe"}:
            raise ValueError("Selezionare PsExec ufficiale Microsoft nelle impostazioni")
        arguments = [str(executable), "\\\\" + target, "-accepteula", "-nobanner", "-n", str(min(timeout, 60))]
        arguments.extend(self.credentials.psexec_arguments(target))
        arguments.extend(["-s", "-h"])
        arguments.extend(command)
        return self.runner(arguments, timeout)
