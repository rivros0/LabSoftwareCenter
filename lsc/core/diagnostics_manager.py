from dataclasses import dataclass
import socket
import time
from lsc.core.bounded import bounded_call
from lsc.core.process import run_command
from lsc.storage.logger import redactor


@dataclass
class DiagnosticResult:
    step: str
    state: str
    output: str
    suggestion: str
    duration: float


STEPS = [("dns", "Risoluzione DNS"), ("ping", "Ping ICMP"), ("tcp445", "TCP 445"),
         ("tcp135", "TCP 135"), ("smb", "Autenticazione SMB"),
         ("admin_share", "Condivisione ADMIN$"), ("services", "Gestione servizi"),
         ("psexec", "Esecuzione PsExec"), ("powershell", "PowerShell remoto"),
         ("hostname", "Hostname remoto"), ("identity", "Identità remota")]


def resolve_target(target):
    return str(socket.getaddrinfo(target, None))


def probe_share(smb, target, share):
    with smb.session(target, share) as directory:
        if share == "ADMIN$":
            next(directory.iterdir(), None)
    return "Sessione autenticata; accesso verificato"


def classify(text: str, step: str) -> tuple[str, str]:
    lowered = text.casefold()
    if any(token in lowered for token in ["1326", "logon failure", "credenziali non valide", "password is incorrect"]):
        return "credenziali non valide", "Verificare formato account, password e criteri di autenticazione."
    if any(token in lowered for token in ["access is denied", "accesso negato", "permission", "error 5", "winerror 5"]):
        return "accesso negato", "Verificare privilegi amministrativi e restrizioni UAC remote senza modificarli automaticamente."
    if "1219" in lowered:
        return "accesso negato", "Sessione SMB con altre credenziali: gestirla manualmente; LSC non disconnette le sessioni dell'utente."
    if step == "admin_share":
        return "condivisione amministrativa non disponibile", "Verificare ADMIN$, privilegi e criteri della macchina."
    if step == "services":
        return "servizio remoto non accessibile", "Verificare Service Control Manager, RPC e regole firewall."
    if step.startswith("tcp"):
        return "porta non raggiungibile", "Verificare routing, ACL e firewall con l'amministratore di rete."
    return "errore di esecuzione", "Controllare l'output, i percorsi e i criteri di sicurezza."


class DiagnosticsManager:
    def __init__(self, backend, config):
        self.backend = backend
        self.config = config

    def run(self, computer) -> list[DiagnosticResult]:
        results = []
        for step, label in STEPS:
            started = time.monotonic()
            timeout = self.config.diagnostic_timeouts[step]
            try:
                output = self._step(step, computer, timeout)
                state = "successo"
                suggestion = ""
            except TimeoutError as error:
                state = "timeout"
                output = str(error)
                suggestion = "Verificare connettività; un timeout ICMP da solo non prova l'assenza di accesso amministrativo."
            except Exception as error:
                output = str(error)
                state, suggestion = classify(output, step)
            results.append(DiagnosticResult(label, state, redactor.clean(output), suggestion, time.monotonic() - started))
        return results

    def _step(self, step, computer, timeout):
        if self.backend.demo:
            if computer.connection == "offline":
                raise TimeoutError("DEMO: postazione offline")
            if computer.admin == "accesso negato" and step in {"smb", "admin_share", "psexec", "powershell", "services", "hostname", "identity"}:
                raise PermissionError("DEMO: credenziali non valide (1326)")
            return "DEMO: " + step + " riuscito"
        target = self.backend.target(computer)
        if step == "dns":
            return bounded_call(resolve_target, (target,), timeout)
        if step.startswith("tcp"):
            with socket.create_connection((target, int(step[3:])), timeout=timeout):
                return "Porta aperta"
        if step == "ping":
            result = run_command(["ping.exe", "-n", "1", "-w", str(timeout * 1000), target], timeout)
        elif step in {"smb", "admin_share"}:
            share = "IPC$"
            if step == "admin_share":
                share = "ADMIN$"
            return bounded_call(probe_share, (self.backend.smb, target, share), timeout)
        elif step == "services":
            return bounded_call(probe_services, (self.backend.smb, target, timeout), timeout)
        elif step == "psexec":
            result = self.backend.psexec.run(target, ["cmd.exe", "/d", "/c", "ver"], timeout)
        else:
            scripts = {"powershell": "'PowerShell '+$PSVersionTable.PSVersion.ToString()",
                       "hostname": "$env:COMPUTERNAME",
                       "identity": "[Security.Principal.WindowsIdentity]::GetCurrent().Name"}
            result = self.backend.powershell.run(target, scripts[step], timeout)
        if result.timed_out:
            raise TimeoutError(result.stdout + result.stderr)
        if result.code:
            raise RuntimeError(result.stdout + result.stderr)
        return result.stdout + result.stderr


def probe_services(smb, target, timeout):
    with smb.session(target, "IPC$"):
        result = run_command(["sc.exe", "\\\\" + target, "query", "LanmanServer"], timeout)
        if result.timed_out:
            raise TimeoutError(result.stdout + result.stderr)
        if result.code:
            raise RuntimeError(result.stdout + result.stderr)
        return result.stdout + result.stderr
