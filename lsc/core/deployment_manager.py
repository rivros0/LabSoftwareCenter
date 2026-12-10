from dataclasses import asdict
import threading
import time
from pathlib import Path
from lsc.core.models import PlanItem
from lsc.core.inventory_manager import inventory_available, matches
from lsc.core.version_manager import Comparison, compare_versions
from lsc.storage.database import now
from lsc.storage.logger import redactor


def exit_status(code: int, valid_codes: list[int]) -> tuple[bool, bool]:
    return code in valid_codes, code in {3010, 1641}


def plan_operation(computer, software, inventory, action="update", max_age=24, refresh_on_execution=False):
    item = PlanItem(computer.id, software.id, action, "", requested=software.desired_version)
    if computer.deployment_hold:
        item.reason = "Postazione sospesa dopo esito indeterminato: verifica manuale richiesta"
        item.blocked = True
        return item
    if inventory is None or not inventory_available(computer, max_age):
        item.reason = "Inventario non disponibile, in errore o scaduto"
        if refresh_on_execution and action == "install" and software.desired_version and software.strategy == "direct":
            item.reason = "Installazione condizionata: inventario remoto obbligatorio prima di eseguire"
            return item
        item.blocked = True
        return item
    found = matches(software, inventory)
    item.previous = ", ".join(str(entry["DisplayVersion"]) for entry in found)
    if len(found) > 1:
        item.blocked = True
        item.reason = "Installazioni parallele: selezione manuale richiesta; nessuna rimozione automatica"
        return item
    if not software.desired_version and action != "uninstall":
        item.reason = "Configurare la versione desiderata prima di distribuire"
        item.blocked = True
        return item
    if not found:
        if action == "uninstall":
            item.action = "skip"
            item.reason = "Software già assente"
        else:
            item.action = "install"
            item.reason = "Software assente"
        return item
    if action == "uninstall":
        item.reason = "Disinstallazione esplicita"
        return item
    comparison = compare_versions(item.previous, software.desired_version, software.version_aliases)
    if comparison == Comparison.UNKNOWN:
        item.blocked = True
        item.reason = "Versione non confrontabile: configurare alias o intervenire manualmente"
    elif comparison == Comparison.NEWER:
        item.action = "skip"
        item.reason = "Versione successiva conservata: nessun downgrade"
    elif comparison == Comparison.EQUAL and action != "reinstall":
        item.action = "skip"
        item.reason = "Versione conforme"
    elif comparison == Comparison.EQUAL:
        item.reason = "Reinstallazione esplicita"
    else:
        item.reason = "Aggiornamento alla versione desiderata"
    return item


class DeploymentManager:
    def __init__(self, database, backend, config, tasks):
        self.database = database
        self.backend = backend
        self.config = config
        self.tasks = tasks
        self.locks = {}
        self.lock = threading.Lock()
        self.pending = {}
        self.failed = {}
        self.running_items = set()
        self.cancelled_items = set()
        # Restore only the latest known result per computer/package pair.
        seen = set()
        for operation in self.database.operations():
            computer_id = operation.get("computer_id")
            software_id = operation.get("software_id")
            key = (computer_id, software_id)
            if key in seen or not all(key):
                continue
            seen.add(key)
            if operation.get("result") == "errore":
                self.failed[key] = PlanItem(computer_id, software_id, operation.get("action", "update"), "Errore precedente")

    def plan(self, computers, software, action, refresh_on_execution=False):
        result = []
        for computer in computers:
            for package in software:
                result.append(plan_operation(computer, package, self.database.inventory(computer.id), action, self.config.inventory_max_age_hours, refresh_on_execution))
        return result

    def simulate(self, plan):
        result = []
        for item in plan:
            phases = ["inventario preventivo", "eventuale disinstallazione preventiva", "trasferimento SMB e SHA-256", "esecuzione silenziosa", "verifica inventario", "pulizia se esito noto"]
            if item.blocked or item.action == "skip":
                phases = []
            result.append(dict(asdict(item), simulation=True, phases=phases))
        return result

    def submit(self, plan, computers, packages):
        # One job per host serializes packages without starving pool workers on locks.
        by_host = {}
        for item in plan:
            if not item.blocked and item.action != "skip":
                by_host.setdefault(item.computer_id, []).append(item)
        for computer_id, items in by_host.items():
            computer = computers[computer_id]
            for item in items:
                self.database.record(dict(id=item.id, date=now(), computer=computer.name,
                    software=packages[item.software_id].name, previous=item.previous,
                    requested=item.requested, action=item.action, duration=0,
                    result="in coda", phase="in coda", output="", demo=self.backend.demo,
                    computer_id=computer_id, software_id=item.software_id))
            self.pending[computer_id] = items
            self.tasks.submit("deploy:" + computer_id, self._host, computers[computer_id], items, packages)

    def _host(self, computer, items, packages):
        with self.lock:
            machine_lock = self.locks.setdefault(computer.id, threading.Lock())
        with machine_lock:
            results = []
            for item in items:
                with self.lock:
                    cancelled = item.id in self.cancelled_items
                    if not cancelled:
                        self.running_items.add(item.id)
                if cancelled:
                    operation = self._record_cancelled(item, computer.name, packages[item.software_id].name)
                else:
                    try:
                        operation = self._execute(computer, packages[item.software_id], item)
                    finally:
                        with self.lock:
                            self.running_items.discard(item.id)
                results.append(operation)
            self.pending.pop(computer.id, None)
            return results

    def _execute(self, computer, software, item):
        started = time.monotonic()
        operation = dict(id=item.id, date=now(), computer=computer.name, software=software.name,
                         previous=item.previous, requested=item.requested, detected="", action=item.action,
                         duration=0, code=None, result="in corso", phase="inventario preventivo", output="", reboot=False,
                         computer_id=computer.id, software_id=software.id, demo=self.backend.demo)
        self.database.record(operation)
        self.tasks.events.put(("progress", item.id, operation.copy()))
        try:
            # Reacquire before EACH package: the confirmed plan may have gone stale.
            if computer.deployment_hold:
                raise ValueError("Postazione sospesa: verifica manuale richiesta")
            entries = self.backend.inventory(computer)
            self.database.save_inventory(computer, entries)
            fresh = plan_operation(computer, software, entries, item.action, self.config.inventory_max_age_hours)
            if fresh.blocked:
                raise ValueError(fresh.reason)
            if fresh.action == "skip":
                operation.update(result="nessuna operazione", output=fresh.reason)
                return operation
            removal = fresh.action == "reinstall" or (software.strategy in {"uninstall_first", "reinstall"} and fresh.previous and fresh.action != "uninstall")
            if removal:
                operation["phase"] = "disinstallazione preventiva"
                self._progress(operation)
                result = self.backend.execute(computer, software, "uninstall", entries, item.id)
                self._check_result(result, software, operation)
                entries = self.backend.inventory(computer)
                self.database.save_inventory(computer, entries)
                if matches(software, entries):
                    raise RuntimeError("Disinstallazione precedente non verificata: aggiornamento sospeso")
            operation["phase"] = "esecuzione " + fresh.action
            self._progress(operation)
            result = self.backend.execute(computer, software, fresh.action, entries, item.id)
            self._check_result(result, software, operation)
            operation["phase"] = "verifica inventario"
            self._progress(operation)
            after = self.backend.inventory(computer)
            self.database.save_inventory(computer, after)
            found = matches(software, after)
            operation["detected"] = ", ".join(str(entry["DisplayVersion"]) for entry in found)
            if fresh.action == "uninstall":
                verified = not found
            else:
                verified = len(found) == 1 and compare_versions(str(found[0]["DisplayVersion"]), software.desired_version, software.version_aliases) == Comparison.EQUAL
            if not verified:
                raise RuntimeError("Codice installer accettato ma risultato non confermato dall'inventario")
            operation["result"] = "completata"
            computer.reboot = computer.reboot or operation["reboot"] or software.reboot_required
            self.database.save(computer)
            self.failed.pop((computer.id, software.id), None)
        except TimeoutError as error:
            operation.update(result="indeterminata", output=redactor.clean(error))
            computer.inventory_state = "errore"
            computer.deployment_hold = True
            self.database.save(computer)
            # Never offer blind retry after a timeout; a remote installer can still run.
        except Exception as error:
            operation.update(result="errore", output=redactor.clean(error))
            self.failed[(computer.id, software.id)] = item
        finally:
            operation["duration"] = round(time.monotonic() - started, 2)
            operation["phase"] = "terminata"
            self.database.record(operation)
            self._progress(operation)
        return operation

    def _check_result(self, result, software, operation):
        operation.update(code=result.code, output=result.stdout + "\n" + result.stderr)
        if result.timed_out:
            raise TimeoutError("Esito indeterminato: installer remoto potenzialmente attivo. " + operation["output"])
        valid, reboot = exit_status(result.code, software.valid_codes)
        operation["reboot"] = operation["reboot"] or reboot
        if not valid:
            raise RuntimeError("Installer fallito (" + str(result.code) + "): " + operation["output"])

    def _progress(self, operation):
        self.tasks.events.put(("progress", operation["id"], operation.copy()))

    def _record_cancelled(self, item, computer, software):
        operation = dict(id=item.id, date=now(), computer=computer, software=software,
                         action=item.action, result="annullata", phase="terminata", duration=0,
                         output="Annullata prima dell'avvio", demo=self.backend.demo,
                         computer_id=item.computer_id, software_id=item.software_id)
        self.database.record(operation)
        self._progress(operation)
        return operation

    def cancel_pending(self):
        with self.lock:
            for items in list(self.pending.values()):
                for item in items:
                    if item.id not in self.running_items:
                        self.cancelled_items.add(item.id)
        cancelled = self.tasks.cancel_pending()
        for identifier in cancelled:
            if identifier.startswith("deploy:"):
                computer_id = identifier.split(":", 1)[1]
                for item in self.pending.pop(computer_id, []):
                    computers = {c.id: c.name for c in self.database.computers()}
                    packages = {s.id: s.name for s in self.database.software()}
                    self._record_cancelled(item, computers.get(computer_id, computer_id), packages.get(item.software_id, item.software_id))
        return cancelled
