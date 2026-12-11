from dataclasses import dataclass
import socket
import json
import re
import logging
from lsc.core.cancellation import checkpoint, OperationCancelled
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


logger = logging.getLogger("lsc.diagnostics")

# Indicazioni specifiche: il timeout non dimostra un errore di credenziali.
TIMEOUT_HINTS = {
    "dns": "Verificare DNS e nome host; confrontare con l'indirizzo IP.",
    "ping": "ICMP potrebbe essere filtrato; verificare TCP 445.",
    "tcp445": "Verificare firewall SMB, routing e servizio Server.",
    "tcp135": "Verificare RPC Endpoint Mapper e firewall.",
    "smb": "Verificare TCP 445, autenticazione IPC$, dominio e sessioni SMB esistenti.",
    "admin_share": "Verificare ADMIN$, privilegi e restrizioni UAC remote.",
    "services": "Verificare RPC, Service Control Manager e porte RPC dinamiche.",
    "psexec": "Verificare PsExec, ADMIN$, creazione del servizio remoto e antivirus.",
    "powershell": "Verificare avvio PowerShell tramite PsExec e criteri di sicurezza.",
    "hostname": "Verificare esecuzione remota PsExec/PowerShell.",
    "identity": "Verificare esecuzione remota PsExec/PowerShell.",
}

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
            logger.info("ADMIN$ %s: lettura directory avviata", target)
            next(directory.iterdir(), None)
            logger.info("ADMIN$ %s: lettura directory riuscita", target)
    return "Sessione autenticata; accesso verificato"


def classify(text: str, step: str) -> tuple[str, str]:
    lowered = text.casefold()
    if any(token in lowered for token in ["1326", "logon failure", "credenziali non valide", "password is incorrect", "nome utente o password non corretta", "nome utente o password non corretti"]):
        return "credenziali non valide", "Verificare formato account, password e criteri di autenticazione."
    if any(token in lowered for token in ["access is denied", "accesso negato", "permission", "error 5", "winerror 5"]):
        return "accesso negato", "Verificare privilegi amministrativi e restrizioni UAC remote senza modificarli automaticamente."
    if "1219" in lowered:
        return "accesso negato", "Sessione SMB con altre credenziali: gestirla manualmente; LSC non disconnette le sessioni dell'utente."
    if step == "admin_share":
        return "condivisione amministrativa non disponibile", "Verificare ADMIN$, privilegi e criteri della macchina."
    if any(token in lowered for token in ["1722", "rpc server is unavailable", "server rpc non disponibile"]):
        return "RPC non disponibile", "Verificare firewall RPC e servizio RPC sulla postazione."
    if step == "services":
        return "servizio remoto non accessibile", "Verificare Service Control Manager, RPC e regole firewall."
    if step.startswith("tcp"):
        return "porta non raggiungibile", "Verificare routing, ACL e firewall con l'amministratore di rete."
    return "errore di esecuzione", "Controllare l'output, i percorsi e i criteri di sicurezza."


class RemoteCompletedTimeout(TimeoutError):
    """Il comando remoto è terminato, ma il client locale non si è chiuso."""


def remote_exit_confirmed(result):
    return result.timed_out and bool(re.search(r"exited on [^\r\n]+ with error code 0\.", result.stderr, re.I))


class DiagnosticsManager:
    def __init__(self, backend, config):
        self.backend = backend
        self.config = config

    def run(self, computer) -> list[DiagnosticResult]:
        results = []
        self.remote_summary = None
        self.remote_warning = False
        for step, label in STEPS:
            checkpoint()
            started = time.monotonic()
            timeout = self.config.diagnostic_timeouts[step]
            logger.info("[%s] %s: avvio (limite %s s)", computer.address, label, timeout)
            try:
                output = self._step(step, computer, timeout)
                state = "successo"
                suggestion = ""
            except OperationCancelled:
                raise
            except RemoteCompletedTimeout as error:
                state = "eseguito: timeout terminazione"
                output = str(error)
                suggestion = "Comando remoto concluso; verificare terminazione locale e pulizia PSEXESVC."
            except TimeoutError as error:
                state = "timeout"
                output = f"{label}: limite {timeout} s superato. {error}"
                suggestion = TIMEOUT_HINTS[step]
            except Exception as error:
                output = str(error)
                state, suggestion = classify(output, step)
            duration = time.monotonic() - started
            output = redactor.clean(output)
            logger.info("[%s] %s: %s (%.2f s) | %s | %s", computer.address, label, state, duration, output, suggestion)
            results.append(DiagnosticResult(label, state, output, suggestion, duration))
        return results

    def _step(self, step, computer, timeout):
        if self.backend.demo:
            if computer.connection == "offline":
                raise TimeoutError("DEMO: postazione offline")
            if computer.admin == "accesso negato" and step in {"smb", "admin_share", "psexec", "powershell", "services", "hostname", "identity"}:
                raise PermissionError("DEMO: credenziali non valide (1326)")
            return "DEMO: " + step + " riuscito"
        target = self.backend.target(computer)
        if step == "smb":
            credentials = self.backend.smb.credentials
            logger.info("[%s] Autenticazione: modalità=%s, utente=%s, dominio=%s, password presente=%s", target, credentials.mode, credentials.username, credentials.domain, bool(credentials.password))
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
            # Separare autenticazione SMB e interrogazione SCM: due budget distinti.
            logger.info("[%s] SCM fase 1/2: autenticazione IPC$ (limite %s s)", target, timeout)
            try:
                bounded_call(probe_share, (self.backend.smb, target, "IPC$"), timeout)
            except TimeoutError as error:
                raise TimeoutError("SCM fase 1: apertura IPC$ non completata. " + str(error)) from error
            logger.info("[%s] SCM fase 2/2: sc.exe query LanmanServer tramite sessione IPC$ (limite %s s)", target, timeout)
            try:
                return bounded_call(probe_services, (self.backend.smb, target, timeout), timeout + 5)
            except TimeoutError as error:
                raise TimeoutError("SCM fase 2: interrogazione servizio o riapertura IPC$ non completata. " + str(error)) from error
        elif step == "psexec":
            result = self.backend.psexec.run(target, ["cmd.exe", "/d", "/c", "ver"], timeout)
        else:
            # Una sola sessione PowerShell per tutte le informazioni remote.
            if step == "powershell":
                script = "@{powershell=$PSVersionTable.PSVersion.ToString();hostname=$env:COMPUTERNAME;identity=[Security.Principal.WindowsIdentity]::GetCurrent().Name} | ConvertTo-Json -Compress"
                result = self.backend.powershell.run(target, script, timeout)
                if result.code == 0 or remote_exit_confirmed(result):
                    self.remote_summary = json.loads(result.stdout.strip())
                    self.remote_warning = result.timed_out
            elif self.remote_summary is not None:
                value = str(self.remote_summary[step])
                if self.remote_warning:
                    raise RemoteCompletedTimeout(value)
                return value
            else:
                raise RuntimeError("Informazione non disponibile: sessione PowerShell diagnostica non riuscita")
        if remote_exit_confirmed(result):
            raise RemoteCompletedTimeout(result.stdout + "\n" + result.stderr)
        if result.timed_out:
            raise TimeoutError(f"Processo locale interrotto dopo {result.duration:.2f} s. Output parziale: {result.stdout} {result.stderr}")
        if result.code:
            raise RuntimeError(f"Codice uscita {result.code}. stdout: {result.stdout}; stderr: {result.stderr}")
        return result.stdout + result.stderr


def probe_services(smb, target, timeout):
    with smb.session(target, "IPC$"):
        logger.info("[%s] IPC$ aperta: avvio interrogazione SCM LanmanServer", target)
        result = run_command(["sc.exe", "\\\\" + target, "query", "LanmanServer"], timeout)
        if result.timed_out:
            raise TimeoutError(f"Processo locale interrotto dopo {result.duration:.2f} s. Output parziale: {result.stdout} {result.stderr}")
        if result.code:
            raise RuntimeError(f"Codice uscita {result.code}. stdout: {result.stdout}; stderr: {result.stderr}")
        return result.stdout + result.stderr
