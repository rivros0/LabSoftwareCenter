from pathlib import Path
import json
import re
import subprocess
import shutil
from lsc.core.psexec_manager import PsExecManager
from lsc.core.powershell_manager import PowerShellManager, ps_literal
from lsc.core.smb_manager import SMBManager
from lsc.core.inventory_manager import parse_inventory


def ensure_success(result):
    if result.timed_out:
        raise TimeoutError("Timeout: l'operazione remota potrebbe essere ancora attiva; verificare prima di ripetere")
    if result.code != 0:
        raise RuntimeError(result.stdout + "\n" + result.stderr)
    return result


def split_windows_arguments(text: str) -> list[str]:
    # Windows CommandLineToArgvW honors quoting without invoking cmd.exe.
    if not text.strip():
        return []
    import ctypes
    from ctypes import wintypes
    count = ctypes.c_int()
    function = ctypes.windll.shell32.CommandLineToArgvW
    function.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_int)]
    function.restype = ctypes.POINTER(wintypes.LPWSTR)
    pointer = function("placeholder " + text, ctypes.byref(count))
    if not pointer:
        raise ValueError("Argomenti Windows non validi")
    try:
        return [pointer[index] for index in range(1, count.value)]
    finally:
        ctypes.windll.kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        ctypes.windll.kernel32.LocalFree(pointer)


class WindowsBackend:
    demo = False

    def __init__(self, config, credentials, resource_dir: Path):
        self.config = config
        self.psexec = PsExecManager(config.psexec_path, credentials)
        self.powershell = PowerShellManager(self.psexec)
        self.smb = SMBManager(credentials)
        self.resource_dir = resource_dir

    def target(self, computer):
        return computer.hostname or computer.address

    def inventory(self, computer) -> list[dict]:
        script = (self.resource_dir / "scripts" / "inventory.ps1").read_text(encoding="utf-8")
        result = ensure_success(self.powershell.run(self.target(computer), script, self.config.timeout))
        entries = parse_inventory(result.stdout)
        if "LSC_SYSTEM_BEGIN" in result.stdout:
            metadata = result.stdout.split("LSC_SYSTEM_BEGIN", 1)[1].split("LSC_SYSTEM_END", 1)[0].strip()
            system = json.loads(metadata)
            if not isinstance(system, dict):
                raise ValueError("Metadati sistema non validi")
            computer.os = str(system.get("os", ""))
            computer.reboot = bool(system.get("reboot", False))
        return entries

    def execute(self, computer, software, action: str, entries: list[dict], operation_id: str):
        from lsc.core.inventory_manager import matches
        target = self.target(computer)
        if action == "uninstall":
            found = matches(software, entries)
            if len(found) != 1:
                raise ValueError("Disinstallazione richiede una corrispondenza univoca")
            item = found[0]
            if software.uninstall_args:
                # Catalog command is explicitly reviewed by the administrator.
                arguments = split_windows_arguments(software.uninstall_args)
            elif item.get("QuietUninstallString"):
                arguments = split_windows_arguments(str(item["QuietUninstallString"]))
            elif item.get("WindowsInstaller") and re.fullmatch(r"\{[0-9A-Fa-f-]{36}\}", str(item.get("ProductCode", ""))):
                arguments = ["msiexec.exe", "/x", item["ProductCode"], "/qn", "/norestart", "REBOOT=ReallySuppress"]
            else:
                raise ValueError("Nessun comando silenzioso verificato disponibile")
            if not arguments:
                raise ValueError("Comando di disinstallazione vuoto")
            return self._run_installer(target, arguments, software.timeout)
        if software.strategy == "winget":
            if not self.config.winget or not software.winget_id:
                raise ValueError("WinGet non configurato")
            arguments = ["winget.exe", "install", "--id", software.winget_id, "--exact", "--silent", "--disable-interactivity", "--accept-package-agreements", "--accept-source-agreements"]
            if software.desired_version:
                arguments.extend(["--version", software.desired_version])
            return self._run_installer(target, arguments, software.timeout)
        installer = Path(software.installer)
        if not installer.is_file() or installer.suffix.lower() not in {".exe", ".msi"}:
            raise ValueError("Installer EXE o MSI non disponibile")
        arguments = split_windows_arguments(software.install_args)
        if software.installer_type == "EXE" and not arguments:
            raise ValueError("Configurare e verificare i parametri silenziosi EXE")
        relative, directory = self.smb.transfer(target, installer, operation_id, self.config.timeout)
        # Resolve Windows directory remotely; never assume C:\Windows.
        script = "$file=Join-Path $env:windir " + ps_literal(relative) + "; "
        arguments = split_windows_arguments(software.install_args)
        if software.installer_type == "MSI":
            script += "$exe='msiexec.exe'; $a=@('/i',$file,'/qn','/norestart','REBOOT=ReallySuppress')"
        else:
            if not arguments:
                raise ValueError("Configurare e verificare i parametri silenziosi EXE")
            script += "$exe=$file; $a=@()"
        for argument in arguments:
            script += "; $a+=," + ps_literal(argument)
        script += "; & $exe @a; exit $LASTEXITCODE"
        result = self.powershell.run(target, script, software.timeout)
        if not result.timed_out:
            try:
                self._cleanup(target, directory)
            except (OSError, RuntimeError, TimeoutError):
                pass
        return result

    def _cleanup(self, target, directory):
        from lsc.core.bounded import bounded_call
        bounded_call(cleanup_remote, (self.smb, target, directory), self.config.timeout)

    def _run_installer(self, target, arguments, timeout):
        # PowerShell invokes literal argument arrays; no cmd /c or shell concatenation.
        script = "$exe=" + ps_literal(arguments[0]) + "; $a=@("
        script += ",".join(ps_literal(value) for value in arguments[1:])
        script += "); & $exe @a; exit $LASTEXITCODE"
        return self.powershell.run(target, script, timeout)

    def run_script(self, computer, path: Path, timeout: int):
        if path.suffix.lower() == ".ps1":
            return self.powershell.run(self.target(computer), path.read_text(encoding="utf-8-sig"), timeout)
        if path.suffix.lower() not in {".bat", ".cmd"}:
            raise ValueError("Script consentiti: ps1, bat, cmd")
        from lsc.core.models import new_id
        relative, directory = self.smb.transfer(self.target(computer), path, new_id(), self.config.timeout)
        script = "$file=Join-Path $env:windir " + ps_literal(relative) + "; & $file; exit $LASTEXITCODE"
        result = self.powershell.run(self.target(computer), script, timeout)
        if not result.timed_out:
            try:
                self._cleanup(self.target(computer), directory)
            except (OSError, RuntimeError, TimeoutError):
                pass
        return result


def cleanup_remote(smb, target, directory):
    with smb.session(target):
        shutil.rmtree(directory)
