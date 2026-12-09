import copy
import threading
from lsc.core.models import Computer, Software
from lsc.core.process import CommandResult


class DemoBackend:
    demo = True

    def __init__(self):
        self.lock = threading.Lock()
        self.entries = {}

    def seed(self, database):
        if database.computers():
            for computer in database.computers():
                self.entries[computer.id] = database.inventory(computer.id) or []
            return
        from lsc.storage.database import now
        from lsc.core.inventory_manager import FIELDS
        software = Software("Editor DEMO", "Produttore dimostrativo", desired_version="2.0", match_name="Editor DEMO", install_args="/S")
        database.save(software)
        versions = ["1.0", "2.0", "3.0", "", "1.5", "1.0", "1.0", "1.0"]
        for index, version in enumerate(versions, 1):
            computer = Computer(f"DEMO-{index:02}", f"demo-{index:02}.invalid", group="Laboratorio DEMO", os="Windows 10 (simulato)")
            computer.connection = "online"
            computer.admin = "disponibile"
            computer.checked_at = now()
            if index == 5:
                computer.connection = "offline"
            if index == 6:
                computer.admin = "accesso negato"
            entries = []
            if version:
                entry = dict.fromkeys(FIELDS, "")
                entry.update(DisplayName=software.name, DisplayVersion=version, Publisher=software.publisher, QuietUninstallString='"C:\\Demo\\uninstall.exe" /S')
                entries.append(entry)
            self.entries[computer.id] = entries
            database.save(computer)
            if index not in {5, 6}:
                database.save_inventory(computer, entries)

    def inventory(self, computer):
        if computer.connection == "offline":
            raise TimeoutError("DEMO: postazione offline")
        if computer.admin == "accesso negato":
            raise PermissionError("DEMO: credenziali non valide")
        with self.lock:
            return copy.deepcopy(self.entries.get(computer.id, []))

    def execute(self, computer, software, action, entries, operation_id):
        from lsc.core.inventory_manager import matches, FIELDS
        if computer.name.endswith("07"):
            return CommandResult(1603, "DEMO: installazione fallita")
        if computer.name.endswith("08"):
            return CommandResult(-1, "DEMO: timeout, esito indeterminato", timed_out=True)
        current = copy.deepcopy(entries)
        for item in matches(software, entries):
            current.remove(item)
        if action != "uninstall":
            item = dict.fromkeys(FIELDS, "")
            item.update(DisplayName=software.name, DisplayVersion=software.desired_version, Publisher=software.publisher, QuietUninstallString="demo /S")
            current.append(item)
        with self.lock:
            self.entries[computer.id] = current
        if computer.name.endswith("04"):
            return CommandResult(3010, "DEMO: riavvio richiesto")
        return CommandResult(0, "DEMO: operazione completata")

    def run_script(self, computer, path, timeout):
        return CommandResult(0, "DEMO: script simulato, nessun codice eseguito")
