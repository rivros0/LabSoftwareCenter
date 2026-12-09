import argparse
import multiprocessing
import os
from pathlib import Path
import sys
import tkinter as tk
from tkinter import messagebox
from lsc.storage.configuration import Configuration
from lsc.storage.database import Database
from lsc.storage.logger import configure_logging
from lsc.core.authentication import Credentials
from lsc.core.demo import DemoBackend
from lsc.core.remote import WindowsBackend
from lsc.core.task_manager import TaskManager
from lsc.core.deployment_manager import DeploymentManager
from lsc.gui.app import Application


def main():
    parser = argparse.ArgumentParser(description="LabSoftwareCenter · gestione agentless Windows")
    parser.add_argument("--demo", action="store_true", help="Interfaccia con dati simulati e nessuna operazione remota")
    parser.add_argument("--data-dir", type=Path, help="Directory dei dati personali")
    arguments = parser.parse_args()
    root = tk.Tk()
    root.withdraw()
    demo = arguments.demo
    if not demo:
        if not messagebox.askyesno("Modalità operativa", "Avviare la modalità REALE Windows?\nScegliere No per DEMO con dati simulati."):
            demo = True
    if not demo and os.name != "nt":
        messagebox.showerror("Windows richiesto", "La modalità reale richiede Windows. Avviare con --demo su Linux.")
        root.destroy()
        return 2
    directory = arguments.data_dir
    if directory is None:
        base = os.environ.get("LOCALAPPDATA")
        if base:
            directory = Path(base) / "LabSoftwareCenter"
        else:
            directory = Path.home() / ".local" / "share" / "LabSoftwareCenter"
    if demo:
        directory = directory / "demo"
    else:
        directory = directory / "real"
    try:
        config_path = directory / "config.json"
        config = Configuration.load(config_path)
        database = Database(directory / "lsc.db")
        log_directory = directory / "logs"
        if config.log_dir:
            log_directory = Path(config.log_dir)
        configure_logging(log_directory)
        if demo:
            backend = DemoBackend()
            backend.seed(database)
        else:
            resource_dir = Path(__file__).resolve().parent
            if getattr(sys, "frozen", False):
                resource_dir = Path(sys._MEIPASS)
            backend = WindowsBackend(config, Credentials(config.auth_mode, config.username, domain=config.domain), resource_dir)
        # A previous interrupted process cannot prove its remote installer stopped.
        for operation in database.operations():
            if operation.get("result") == "in coda":
                operation.update(result="annullata", phase="applicazione interrotta", output="Attività mai avviata; ripianificare dall'inventario corrente")
                database.record(operation)
            if operation.get("result") == "in corso":
                operation.update(result="indeterminata", phase="applicazione interrotta", output="Verificare manualmente l'installer remoto prima di ripetere")
                database.record(operation)
                for computer in database.computers():
                    if computer.id == operation.get("computer_id"):
                        computer.deployment_hold = True
                        computer.inventory_state = "errore"
                        database.save(computer)
        tasks = TaskManager(config.parallel)
        deployment = DeploymentManager(database, backend, config, tasks)
        app = Application(root, database, config, config_path, backend, tasks, deployment)
        root.deiconify()
        root.mainloop()
        return 0
    except Exception as error:
        from lsc.storage.logger import redactor
        messagebox.showerror("Avvio non riuscito", redactor.clean(error))
        root.destroy()
        return 1


if __name__ == "__main__":
    multiprocessing.freeze_support()
    raise SystemExit(main())
