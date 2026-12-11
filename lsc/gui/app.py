import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog
from dataclasses import asdict
from functools import partial
from pathlib import Path
import queue
import logging
import os
from logging.handlers import QueueHandler
from lsc.storage.logger import SecretFilter, redactor
import time
import json
from lsc.gui.widgets import Table, Form
from lsc.core.models import Computer, Software, new_id
from lsc.core.computers import expand_addresses, validate_target, import_computers
from lsc.core.inventory_manager import inventory_available, matches
from lsc.core.version_manager import compare_versions, Comparison
from lsc.core.diagnostics_manager import DiagnosticsManager
from lsc.storage.database import export_csv, now
from lsc.storage.configuration import Configuration


SECTIONS = ["Dashboard", "Postazioni", "Inventario software", "Catalogo software", "Distribuzione", "Diagnostica", "Registro operazioni", "Impostazioni"]
COLORS = {"conforme": "#166534", "precedente": "#854d0e", "successiva": "#1e40af", "assente": "#475569", "errore": "#991b1b", "non disponibile / scaduto": "#6b21a8", "non confrontabile": "#6b21a8"}


class Application:
    def __init__(self, root, database, config, config_path, backend, tasks, deployment):
        self.root = root
        self.database = database
        self.config = config
        self.config_path = config_path
        self.backend = backend
        self.tasks = tasks
        self.deployment = deployment
        self.section = "Dashboard"
        self.table = None
        self.status = tk.StringVar(value="Pronto")
        self.view = tk.StringVar(value="Per software")
        self.station = tk.StringVar()
        self.inventory_filter = tk.StringVar(value="Tutti")
        self.matrix_query = tk.StringVar()
        self.matrix_order = tk.StringVar(value="Software A–Z")
        self.diag_rows = []
        self.results = {}
        self.started_at = {}
        self.last_refresh = time.monotonic()
        self.root.title("LabSoftwareCenter 0.3.0")
        self.root.geometry("1400x850")
        self.root.minsize(1000, 650)
        self.style = ttk.Style(root)
        self.style.theme_use("clam")
        self.apply_theme()
        ttk.Label(root, textvariable=self.status, padding=8).pack(side="bottom", fill="x")
        # Console permanente: i worker inviano record, solo Tk aggiorna i widget.
        self.log_queue = queue.Queue(maxsize=5000)
        self.log_handler = QueueHandler(self.log_queue)
        self.log_handler.addFilter(SecretFilter())
        logging.getLogger("lsc").addHandler(self.log_handler)
        self.log_panel = ttk.Frame(root, padding=(12, 4))
        self.log_panel.pack(side="bottom", fill="x")
        log_bar = ttk.Frame(self.log_panel)
        log_bar.pack(fill="x")
        ttk.Label(log_bar, text="Log attività in tempo reale").pack(side="left")
        ttk.Button(log_bar, text="STOP - Termina tutte le operazioni", command=self.stop_all_operations).pack(side="left", padx=12)
        ttk.Button(log_bar, text="Copia", command=self.copy_live_log).pack(side="right")
        ttk.Button(log_bar, text="Pulisci", command=self.clear_live_log).pack(side="right")
        self.follow_log = tk.BooleanVar(value=True)
        ttk.Checkbutton(log_bar, text="Scorrimento automatico", variable=self.follow_log).pack(side="right")
        log_body = ttk.Frame(self.log_panel)
        log_body.pack(fill="x")
        self.live_log = tk.Text(log_body, height=7, wrap="word", font=("Consolas", 10), state="disabled")
        scroll = ttk.Scrollbar(log_body, command=self.live_log.yview)
        self.live_log.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.live_log.pack(fill="both", expand=True)
        self.apply_theme()
        logging.getLogger("lsc").info("Console attività avviata")
        sidebar = ttk.Frame(root, padding=18, width=230)
        sidebar.pack(side="left", fill="y")
        ttk.Label(sidebar, text="LSC", font=("Segoe UI", 28, "bold")).pack(anchor="w")
        ttk.Label(sidebar, text="LabSoftwareCenter", font=("Segoe UI", 11)).pack(anchor="w", pady=(0, 24))
        self.mode = "REALE · WINDOWS"
        if backend.demo:
            self.mode = "DEMO · DATI SIMULATI"
        ttk.Label(sidebar, text=self.mode, foreground="#d97706", font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(0, 16))
        for name in SECTIONS:
            ttk.Button(sidebar, text=name, command=partial(self.show, name)).pack(fill="x", pady=4, ipady=5)
        ttk.Label(sidebar, text="v0.3.0 · agentless", font=("Segoe UI", 10)).pack(side="bottom", anchor="w")
        self.content = ttk.Frame(root, padding=22)
        self.content.pack(fill="both", expand=True)
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.show("Dashboard")
        self.root.after(150, self.poll)

    def apply_theme(self):
        background = "#101827"
        panel = "#182438"
        foreground = "#e5eaf2"
        if self.config.theme == "light":
            background = "#f1f5f9"
            panel = "#ffffff"
            foreground = "#172033"
        self.root.configure(bg=background)
        if hasattr(self, "live_log"):
            self.live_log.configure(bg=panel, fg=foreground, insertbackground=foreground)
        self.style.configure(".", background=background, foreground=foreground, font=("Segoe UI", 10))
        self.style.configure("TFrame", background=background)
        self.style.configure("TButton", background=panel, padding=7)
        self.style.map("TButton", background=[("active", "#2563eb")], foreground=[("active", "white")])
        self.style.configure("TEntry", fieldbackground=panel, foreground=foreground)
        self.style.configure("TCombobox", fieldbackground=panel, foreground=foreground)
        self.style.map("TCombobox", fieldbackground=[("readonly", panel)], foreground=[("readonly", foreground)])
        self.style.configure("Treeview", background=panel, fieldbackground=panel, foreground=foreground, rowheight=31)
        self.style.configure("Treeview.Heading", background=background, foreground=foreground, padding=7)
        self.style.map("Treeview", background=[("selected", "#2563eb")], foreground=[("selected", "white")])
        self.style.configure("Card.TFrame", background=panel)
        self.style.configure("Card.TLabel", background=panel)

    def show(self, section):
        self.section = section
        self.table = None
        for child in self.content.winfo_children():
            child.destroy()
        ttk.Label(self.content, text=section, font=("Segoe UI", 24, "bold")).pack(anchor="w", pady=(0, 5))
        ttk.Label(self.content, text=self.mode + "   •   Gestione centralizzata delle postazioni").pack(anchor="w", pady=(0, 18))
        self.toolbar = ttk.Frame(self.content)
        self.toolbar.pack(fill="x", pady=(0, 5))
        self.buttonbar = ttk.Frame(self.content)
        self.buttonbar.pack(fill="x", pady=(0, 12))
        self.button_count = 0
        renderers = {"Dashboard": self.dashboard, "Postazioni": self.computers, "Inventario software": self.inventory,
                     "Catalogo software": self.catalog, "Distribuzione": self.distribution, "Diagnostica": self.diagnostics,
                     "Registro operazioni": self.operations, "Impostazioni": self.settings}
        renderers[section]()

    def button(self, text, command):
        index = self.button_count
        self.button_count += 1
        ttk.Button(self.buttonbar, text=text, command=command).grid(row=index // 5, column=index % 5, sticky="ew", padx=(0, 6), pady=3)

    def table_for(self, columns, rows, checkboxes=False, height=10):
        self.table = Table(self.content, columns, rows, checkboxes, height)
        self.table.pack(fill="both", expand=True)
        return self.table

    def dashboard(self):
        computers = self.database.computers()
        operations = self.database.operations()
        names = set()
        updates = 0
        for computer in computers:
            entries = self.database.inventory(computer.id)
            if entries is not None:
                names.update((entry["DisplayName"], entry["Publisher"]) for entry in entries)
            for software in self.database.software():
                if entries is not None and inventory_available(computer, self.config.inventory_max_age_hours):
                    for entry in matches(software, entries):
                        if compare_versions(str(entry["DisplayVersion"]), software.desired_version, software.version_aliases) == Comparison.OLDER:
                            updates += 1
        values = [("Postazioni", len(computers), "#60a5fa"),
                  ("Raggiungibili", sum(c.connection == "online" for c in computers), "#4ade80"),
                  ("Non raggiungibili", sum(c.connection == "offline" for c in computers), "#f87171"),
                  ("Online non amministrabili", sum(c.connection == "online" and c.admin != "disponibile" for c in computers), "#fbbf24"),
                  ("Software rilevati", len(names), "#60a5fa"), ("Da aggiornare", updates, "#fbbf24"),
                  ("Operazioni in corso", self.tasks.active_count(), "#60a5fa"),
                  ("Errori / indeterminate", sum(o.get("result") in {"errore", "indeterminata"} for o in operations), "#f87171"),
                  ("Riavvio richiesto", sum(c.reboot for c in computers), "#fbbf24")]
        cards = ttk.Frame(self.content)
        cards.pack(fill="x", pady=(0, 20))
        for index, (label, value, color) in enumerate(values):
            card = ttk.Frame(cards, style="Card.TFrame", padding=16)
            card.grid(row=index // 3, column=index % 3, sticky="ew", padx=5, pady=5)
            cards.columnconfigure(index % 3, weight=1)
            ttk.Label(card, text=str(value), foreground=color, font=("Segoe UI", 25, "bold"), style="Card.TLabel").pack(anchor="w")
            ttk.Label(card, text=label, style="Card.TLabel").pack(anchor="w")
        self.button("Aggiorna riepilogo", partial(self.show, "Dashboard"))
        ttk.Label(self.content, text="Ultime operazioni", font=("Segoe UI", 14, "bold")).pack(anchor="w", pady=6)
        self.table_for(["Data", "Postazione", "Software", "Operazione", "Risultato"], [(o["id"], [o.get(k, "") for k in ["date", "computer", "software", "action", "result"]]) for o in operations[:20]])

    def computers(self):
        self.button("Aggiungi", self.add_computer)
        self.button("Modifica", self.edit_computer)
        self.button("Elimina", self.delete_computer)
        self.button("Importa CSV", self.import_csv)
        self.button("Esporta", self.export)
        self.button("Verifica stato", self.check_selected)
        self.button("Inventario", self.inventory_selected)
        self.button("Rimuovi sospensione", self.release_hold)
        columns = ["Nome", "Indirizzo", "Hostname", "Gruppo", "Sistema", "Connessione", "Accesso admin", "Ultima verifica", "Ultimo inventario"]
        rows = [(c.id, [c.name, c.address, c.hostname, c.group, c.os, c.connection, c.admin, c.checked_at, c.inventory_at]) for c in self.database.computers()]
        self.table_for(columns, rows, True)
        ttk.Label(self.content, text="Checkbox: clic sulla prima colonna. Intestazione ☐: seleziona tutte le righe filtrate. Intervalli: CIDR, massimo 256 indirizzi.").pack(anchor="w", pady=8)

    def add_computer(self):
        Form(self.root, "Aggiungi postazioni", {"indirizzi": "", "nome (singola postazione)": "", "gruppo": "Predefinito", "autorizzo intervalli CIDR": False}, self.save_new_computers)

    def save_new_computers(self, values):
        targets = expand_addresses(values["indirizzi"], values["autorizzo intervalli CIDR"])
        if not targets:
            raise ValueError("Inserire almeno un indirizzo")
        existing = {c.address.casefold() for c in self.database.computers()}
        for target in targets:
            if target.casefold() not in existing:
                name = target
                if len(targets) == 1 and values["nome (singola postazione)"]:
                    name = values["nome (singola postazione)"]
                self.database.save(Computer(name, target, group=values["gruppo"]))
        self.show("Postazioni")

    def release_hold(self):
        if self.tasks.active_count():
            messagebox.showinfo("Attività", "Attendere la fine delle attività")
            return
        computers = self.selected_computers()
        if computers and messagebox.askyesno("Verifica manuale necessaria", "Confermi di aver verificato manualmente che tutti gli installer remoti sulle postazioni selezionate sono terminati? Sarà necessario acquisire un nuovo inventario."):
            for computer in computers:
                computer.deployment_hold = False
                computer.inventory_state = "non disponibile"
                self.database.save(computer)
            self.show("Postazioni")

    def edit_computer(self):
        if self.tasks.active_count():
            messagebox.showinfo("Attività", "Attendere la fine delle attività prima di modificare postazioni")
            return
        selected = self.selected_computers()
        if len(selected) != 1:
            messagebox.showinfo("Selezione", "Selezionare una sola postazione")
            return
        computer = selected[0]
        fields = {key: getattr(computer, key) for key in ["name", "address", "hostname", "group"]}
        Form(self.root, "Modifica postazione / gruppo", fields, partial(self.save_computer, computer))

    def save_computer(self, computer, values):
        validate_target(values["address"])
        if values["hostname"]:
            validate_target(values["hostname"])
        if not values["name"].strip():
            raise ValueError("Nome richiesto")
        if values["address"] != computer.address or values["hostname"] != computer.hostname:
            computer.inventory_state = "non disponibile"
            computer.inventory_at = ""
            computer.connection = "non verificata"
            computer.admin = "non verificato"
        for key, value in values.items():
            setattr(computer, key, value)
        self.database.save(computer)
        self.show("Postazioni")

    def delete_computer(self):
        if self.tasks.active_count():
            messagebox.showinfo("Attività in corso", "Attendere la fine delle attività prima di eliminare postazioni")
            return
        selected = self.selected_computers()
        if selected and messagebox.askyesno("Elimina", "Eliminare le postazioni selezionate e i relativi inventari?"):
            for computer in selected:
                self.database.delete("computers", computer.id)
            self.show("Postazioni")

    def import_csv(self):
        path = filedialog.askopenfilename(filetypes=[("CSV", "*.csv")])
        if path:
            try:
                computers = import_computers(Path(path))
                existing = {c.address.casefold() for c in self.database.computers()}
                for computer in computers:
                    if computer.address.casefold() not in existing:
                        self.database.save(computer)
                        existing.add(computer.address.casefold())
                self.show("Postazioni")
            except Exception as error:
                messagebox.showerror("Importazione", str(error))

    def selected_computers(self):
        if self.table is None:
            return []
        identifiers = self.table.selected_ids()
        return [c for c in self.database.computers() if c.id in identifiers]

    def check_selected(self):
        for computer in self.selected_computers():
            self.submit("diagnostics:" + computer.id, self.check_one, computer)

    def check_one(self, computer):
        results = DiagnosticsManager(self.backend, self.config).run(computer)
        lookup = {result.step: result for result in results}
        if lookup["TCP 445"].state == "successo" or lookup["Ping ICMP"].state == "successo":
            computer.connection = "online"
        else:
            computer.connection = "offline"
        required = ["Autenticazione SMB", "Condivisione ADMIN$", "Gestione servizi", "Esecuzione PsExec", "PowerShell remoto"]
        computer.admin = "disponibile"
        for step in required:
            if lookup[step].state != "successo":
                computer.admin = step + ": " + lookup[step].state
                break
        # Un timeout SCM non annulla la prova positiva di esecuzione remota.
        remote_states = [lookup[name].state for name in ["Esecuzione PsExec", "PowerShell remoto"]]
        if "eseguito: timeout terminazione" in remote_states:
            computer.admin = "Esecuzione verificata; timeout terminazione"
        elif "successo" in remote_states and computer.admin != "disponibile":
            computer.admin = "Esecuzione verificata; controlli parziali"
        computer.checked_at = now()
        if lookup["Hostname remoto"].state in {"successo", "eseguito: timeout terminazione"} and not self.backend.demo:
            hostname = lookup["Hostname remoto"].output.strip().splitlines()[0]
            try:
                computer.hostname = validate_target(hostname)
            except ValueError:
                pass
        self.database.save(computer)
        return computer.name, results

    def inventory_selected(self):
        for computer in self.selected_computers():
            self.submit("inventory:" + computer.id, self.acquire_one, computer)

    def acquire_one(self, computer):
        try:
            entries = self.backend.inventory(computer)
            self.database.save_inventory(computer, entries)
            return computer.name + ": " + str(len(entries)) + " programmi"
        except Exception:
            computer.inventory_state = "errore"
            self.database.save(computer)
            raise

    def inventory(self):
        for value in ["Per software", "Per postazione", "Matrice"]:
            ttk.Radiobutton(self.toolbar, text=value, variable=self.view, value=value, command=partial(self.show, "Inventario software")).pack(side="left", padx=4)
        self.button("Esporta", self.export)
        self.button("Aggiorna software", partial(self.inventory_action, "update"))
        self.button("Disinstalla", partial(self.inventory_action, "uninstall"))
        self.button("Aggiungi a catalogo", self.inventory_to_catalog)
        computers = self.database.computers()
        packages = self.inventory_packages()
        if self.view.get() == "Per postazione":
            choices = [c.name + " | " + c.address for c in computers]
            if self.station.get() not in choices and choices:
                self.station.set(choices[0])
            combo = ttk.Combobox(self.content, textvariable=self.station, values=choices, state="readonly")
            combo.pack(fill="x", pady=(0, 8))
            combo.bind("<<ComboboxSelected>>", self.inventory_station_changed)
            chosen = None
            for computer in computers:
                if self.station.get() == computer.name + " | " + computer.address:
                    chosen = computer
            rows = []
            if chosen:
                ttk.Label(self.content, text="Stato: " + chosen.inventory_state + " · " + (chosen.inventory_at or "mai acquisito")).pack(anchor="w", pady=6)
                entries = self.database.inventory(chosen.id)
                for index, entry in enumerate(entries or []):
                    rows.append((str(index), [entry.get(key, "") for key in ["DisplayName", "DisplayVersion", "Publisher", "InstallDate", "InstallLocation", "ProductCode"]]))
            self.table_for(["Software", "Versione", "Produttore", "Installato il", "Percorso", "ProductCode"], rows)
            return
        if self.view.get() == "Matrice":
            self.matrix(computers, packages)
            return
        ttk.Label(self.content, text="Assenti conteggiati solo su inventari validi; sconosciuti ed errori sono separati. Doppio clic: dettaglio delle postazioni.").pack(anchor="w", pady=(0, 8))
        rows = []
        for software in packages:
            versions = set()
            installed = absent = older = unknown = 0
            for computer in computers:
                state, version = self.cell(computer, software)
                if state in {"errore", "non disponibile / scaduto"}:
                    unknown += 1
                elif state == "assente":
                    absent += 1
                else:
                    installed += 1
                    versions.add(version)
                    if state == "precedente":
                        older += 1
            rows.append((software.id, [software.name, software.publisher, ", ".join(sorted(versions)), installed, absent, older, unknown, software.desired_version]))
        self.table_for(["Software", "Produttore", "Versioni", "Installato", "Assente", "Da aggiornare", "Sconosciuto/errore", "Desiderata"], rows)
        self.table.tree.bind("<Double-1>", self.software_details)

    def inventory_packages(self):
        packages = self.database.software()
        seen = set()
        for computer in self.database.computers():
            for entry in self.database.inventory(computer.id) or []:
                if any(matches(software, [entry]) for software in packages):
                    continue
                identity = (entry["DisplayName"], entry["Publisher"])
                if identity not in seen:
                    software = Software(entry["DisplayName"], str(entry["Publisher"]))
                    software.id = "inventory:" + str(len(seen))
                    packages.append(software)
                    seen.add(identity)
        return packages

    def cell(self, computer, software):
        if computer.inventory_state == "errore":
            return "errore", "ERRORE"
        entries = self.database.inventory(computer.id)
        if entries is None or not inventory_available(computer, self.config.inventory_max_age_hours):
            return "non disponibile / scaduto", "?"
        found = matches(software, entries)
        if not found:
            return "assente", "—"
        version = ", ".join(str(entry["DisplayVersion"]) for entry in found)
        if len(found) > 1:
            return "non confrontabile", version + " (multiple)"
        if not software.desired_version:
            return "non confrontabile", version
        return compare_versions(version, software.desired_version, software.version_aliases).value, version

    def matrix(self, computers, packages):
        search_row = ttk.Frame(self.content)
        search_row.pack(fill="x", pady=5)
        ttk.Label(search_row, text="Ricerca (Invio):").pack(side="left")
        entry = ttk.Entry(search_row, textvariable=self.matrix_query)
        entry.pack(side="left", padx=8, fill="x", expand=True)
        entry.bind("<Return>", self.inventory_station_changed)
        order = ttk.Combobox(search_row, textvariable=self.matrix_order, values=["Software A–Z", "Software Z–A"], state="readonly", width=20)
        order.pack(side="left")
        order.bind("<<ComboboxSelected>>", self.inventory_station_changed)
        packages = sorted(packages, key=package_name, reverse=self.matrix_order.get() == "Software Z–A")
        computers = sorted(computers, key=computer_name)
        controls = ttk.Frame(self.content)
        controls.pack(fill="x", pady=8)
        ttk.Label(controls, text="Filtro stato:").pack(side="left")
        combo = ttk.Combobox(controls, textvariable=self.inventory_filter, values=["Tutti"] + list(COLORS), state="readonly")
        combo.pack(side="left", padx=8)
        combo.bind("<<ComboboxSelected>>", self.inventory_station_changed)
        for label, color in COLORS.items():
            tk.Label(controls, text=label, background=color, foreground="white", padx=4).pack(side="left", padx=2)
        holder = ttk.Frame(self.content)
        holder.pack(fill="both", expand=True)
        canvas = tk.Canvas(holder, background="#182438", highlightthickness=0)
        scroll_y = ttk.Scrollbar(holder, orient="vertical", command=canvas.yview)
        scroll_x = ttk.Scrollbar(self.content, orient="horizontal", command=canvas.xview)
        canvas.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)
        scroll_y.pack(side="right", fill="y")
        canvas.pack(fill="both", expand=True)
        scroll_x.pack(fill="x")
        self.matrix_columns = ["Software"] + [c.name for c in computers]
        self.matrix_rows = []
        width = 145
        height = 38
        for col, label in enumerate(self.matrix_columns):
            canvas.create_rectangle(col * width, 0, (col + 1) * width, height, fill="#25354d", outline="#475569")
            canvas.create_text(col * width + 8, 19, text=label[:22], anchor="w", fill="white")
        row_index = 1
        for software in packages:
            if self.matrix_query.get().casefold() not in (software.name + " " + software.publisher).casefold():
                continue
            cells = [self.cell(computer, software) for computer in computers]
            if self.inventory_filter.get() != "Tutti" and not any(state == self.inventory_filter.get() for state, version in cells):
                continue
            self.matrix_rows.append([software.name] + [version + " [" + state + "]" for state, version in cells])
            canvas.create_text(8, row_index * height + 19, text=software.name[:22], anchor="w", fill="white")
            for col, (state, version) in enumerate(cells, 1):
                canvas.create_rectangle(col * width, row_index * height, (col + 1) * width, (row_index + 1) * height, fill=COLORS[state], outline="#475569")
                canvas.create_text(col * width + 8, row_index * height + 19, text=version[:20], anchor="w", fill="white")
            row_index += 1
        canvas.configure(scrollregion=(0, 0, max(1, len(self.matrix_columns)) * width, row_index * height))

    def inventory_station_changed(self, event):
        self.show("Inventario software")

    def software_details(self, event):
        identifiers = self.table.selected_ids()
        if not identifiers:
            return
        for software in self.inventory_packages():
            if software.id == identifiers[0]:
                window = tk.Toplevel(self.root)
                window.title(software.name)
                window.geometry("850x450")
                rows = [(c.id, [c.name, *self.cell(c, software), c.inventory_at]) for c in self.database.computers()]
                Table(window, ["Postazione", "Stato", "Versione", "Ultimo inventario"], rows).pack(fill="both", expand=True, padx=15, pady=15)

    def inventory_to_catalog(self):
        identifiers = self.table.selected_ids()
        for software in self.inventory_packages():
            if software.id in identifiers:
                software.id = new_id()
                Form(self.root, "Configura software rilevato", self.package_fields(software), partial(self.save_package, software), "Verificare criteri e parametri silenziosi prima di distribuire.")
                break

    def inventory_action(self, action):
        if self.view.get() != "Per software":
            messagebox.showinfo("Vista", "Selezionare il software nella vista Per software")
            return
        identifiers = self.table.selected_ids()
        packages = [s for s in self.database.software() if s.id in identifiers]
        if not packages:
            messagebox.showinfo("Catalogo", "Configurare prima il software nel catalogo")
            return
        self.plan_dialog(self.database.computers(), packages, action)

    def catalog(self):
        self.button("Importa installer", self.import_installers)
        self.button("Importa cartella", self.import_installer_folder)
        self.button("Aggiungi manualmente", self.add_package)
        self.button("Modifica", self.edit_package)
        self.button("Elimina", self.delete_package)
        self.button("Esporta", self.export)
        self.table_for(["Nome", "Produttore", "Categoria", "Versione desiderata", "Tipo", "Strategia", "Installer", "WinGet"], [(s.id, [s.name, s.publisher, s.category, s.desired_version, s.installer_type, s.strategy, s.installer, s.winget_id]) for s in self.database.software()], True)
        ttk.Label(self.content, text="Strategie: direct, uninstall_first, reinstall, winget. Riconoscimento: glob nome/produttore oppure ProductCode. Alias versioni: oggetto JSON.").pack(anchor="w", pady=10)

    def package_fields(self, software):
        values = asdict(software)
        values.pop("id")
        return values

    def import_installers(self):
        paths = filedialog.askopenfilenames(parent=self.root, initialdir=self.config.installer_dir or None,
                                            filetypes=[("Installer Windows", "*.exe *.msi")])
        self.review_installers(list(paths))

    def import_installer_folder(self):
        folder = filedialog.askdirectory(parent=self.root)
        if folder:
            self.review_installers(sorted(str(p) for p in Path(folder).iterdir()
                                          if p.is_file() and p.suffix.lower() in {".exe", ".msi"}))

    def review_installers(self, paths):
        # Una scheda alla volta: nessun installer viene eseguito o salvato senza conferma.
        from lsc.core.installer_import import analyze
        for path in paths:
            try:
                package = analyze(path)
                existing = next((p for p in self.database.software()
                                 if p.name.casefold() == package.name.casefold()), None)
                if existing:
                    if not messagebox.askyesno("Software esistente", "Aggiornare la scheda di " + existing.name + "?", parent=self.root):
                        continue
                    existing.installer = package.installer
                    existing.desired_version = package.desired_version
                    existing.notes = package.notes
                    if existing.installer_type != package.installer_type:
                        existing.install_args = package.install_args
                        existing.product_code = package.product_code
                        existing.uninstall_args = ""
                    existing.installer_type = package.installer_type
                    package = existing
                window = Form(self.root, "Conferma importazione installer", self.package_fields(package),
                              partial(self.save_package, package),
                              "Controllare nome, versione e parametri silenziosi. I profili sono suggerimenti, non collaudi. " + package.notes)
                self.root.wait_window(window)
            except Exception as error:
                messagebox.showerror("Importazione non riuscita", redactor.clean(error), parent=self.root)

    def add_package(self):
        software = Software("")
        if self.config.installer_dir:
            software.installer = self.config.installer_dir
        Form(self.root, "Nuovo software", self.package_fields(software), partial(self.save_package, software), "uninstall_args è il comando completo verificato. valid_codes: array JSON; version_aliases: oggetto JSON. Nessun comando non silenzioso verrà dedotto.")

    def edit_package(self):
        ids = self.table.selected_ids()
        for software in self.database.software():
            if software.id in ids:
                Form(self.root, "Modifica software", self.package_fields(software), partial(self.save_package, software))
                break

    def save_package(self, software, values):
        if not values["name"].strip():
            raise ValueError("Nome richiesto")
        if values["installer_type"] not in {"EXE", "MSI"}:
            raise ValueError("Tipo: EXE o MSI")
        if values["strategy"] not in {"direct", "uninstall_first", "reinstall", "winget"}:
            raise ValueError("Strategia non valida")
        if values["timeout"] < 1:
            raise ValueError("Timeout positivo richiesto")
        if not values["valid_codes"] or any(type(code) != int for code in values["valid_codes"]):
            raise ValueError("Codici di uscita interi richiesti")
        if any(not isinstance(value, str) for value in values["version_aliases"].values()):
            raise ValueError("Gli alias devono essere stringhe")
        for key, value in values.items():
            setattr(software, key, value)
        self.database.save(software)
        self.show("Catalogo software")

    def delete_package(self):
        if self.tasks.active_count():
            messagebox.showinfo("Attività in corso", "Attendere la fine delle attività")
            return
        if messagebox.askyesno("Catalogo", "Eliminare i software selezionati?"):
            for identifier in self.table.selected_ids():
                self.database.delete("software", identifier)
            self.show("Catalogo software")

    def distribution(self):
        ttk.Label(self.content, text="Seleziona postazioni e software; il riepilogo permette di simulare o confermare ogni piano. Nessun downgrade automatico.", wraplength=1050).pack(anchor="w", pady=(0, 10))
        lists = ttk.Panedwindow(self.content, orient="horizontal")
        lists.pack(fill="both", expand=True)
        self.deploy_computers = Table(lists, ["Postazione", "Gruppo", "Inventario"], [(c.id, [c.name, c.group, c.inventory_state]) for c in self.database.computers()], True, height=5)
        self.deploy_packages = Table(lists, ["Software", "Versione", "Strategia"], [(s.id, [s.name, s.desired_version, s.strategy]) for s in self.database.software()], True, height=5)
        lists.add(self.deploy_computers, weight=1)
        lists.add(self.deploy_packages, weight=1)
        self.action = tk.StringVar(value="update")
        ttk.Combobox(self.toolbar, textvariable=self.action, values=["install", "update", "uninstall", "reinstall"], width=14, state="readonly").pack(side="left", padx=(0, 8))
        self.button("Pianifica", self.plan_selected)
        self.button("Aggiorna inventario", self.refresh_distribution_inventory)
        self.button("Ripeti errori", self.retry_failed)
        self.button("Annulla in coda", self.cancel_pending)
        self.button("Script autorizzato", self.script_selected)
        self.progress = ttk.Progressbar(self.content, mode="determinate", maximum=100)
        self.progress.pack(fill="x", pady=12)
        self.progress_label = ttk.Label(self.content, text="Nessuna distribuzione in corso")
        self.progress_label.pack(anchor="w")
        self.result_table = Table(self.content, ["Postazione", "Software", "Fase", "Durata (s)", "Risultato", "Riavvio", "Output"], height=5)
        self.result_table.pack(fill="x", pady=8)
        self.refresh_progress()

    def refresh_distribution_inventory(self):
        computers = [c for c in self.database.computers() if c.id in self.deploy_computers.selected_ids()]
        self.refresh_plan_inventory(computers)

    def refresh_plan_inventory(self, computers):
        if not computers:
            messagebox.showinfo("Inventario", "Selezionare almeno una postazione")
            return
        if self.tasks.active_count():
            messagebox.showinfo("Inventario", "Attendere la fine delle attività")
            return
        for computer in computers:
            self.submit("inventory:" + computer.id, self.acquire_one, computer)

    def conditional_install(self, window, computers, packages):
        if not messagebox.askyesno("Installazione condizionata",
                "Ignorare soltanto la mancanza di un inventario recente? Prima di installare verrà comunque acquisito un inventario remoto. Se fallisce, nessun installer sarà eseguito.", parent=window):
            return
        plan = self.deployment.plan(computers, packages, "install", refresh_on_execution=True)
        window.destroy()
        self.display_plan(plan, computers, packages)

    def plan_selected(self):
        computers = [c for c in self.database.computers() if c.id in self.deploy_computers.selected_ids()]
        packages = [s for s in self.database.software() if s.id in self.deploy_packages.selected_ids()]
        self.plan_dialog(computers, packages, self.action.get())

    def plan_dialog(self, computers, packages, action):
        if not computers or not packages:
            messagebox.showinfo("Selezione", "Selezionare almeno una postazione e un software")
            return
        plan = self.deployment.plan(computers, packages, action)
        self.display_plan(plan, computers, packages)

    def display_plan(self, plan, computers, packages):
        window = tk.Toplevel(self.root)
        window.title("Riepilogo · " + self.mode)
        window.geometry("1150x600")
        computer_map = {c.id: c for c in computers}
        package_map = {s.id: s for s in packages}
        rows = []
        for item in plan:
            state = "pronta"
            if item.blocked:
                state = "BLOCCATA"
            if item.action == "skip":
                state = "nessuna operazione"
            rows.append((item.id, [computer_map[item.computer_id].name, package_map[item.software_id].name, item.action, item.previous, item.requested, state, item.reason, self.plan_hint(item)]))
        ttk.Label(window, text="Verificare il piano per ciascuna macchina. Le voci bloccate e conformi non saranno eseguite.", padding=12).pack(anchor="w")
        table = Table(window, ["Postazione", "Software", "Azione", "Precedente", "Richiesta", "Stato", "Motivo del blocco / esito", "Suggerimento"], rows)
        table.pack(fill="both", expand=True, padx=12)
        buttons = ttk.Frame(window, padding=12)
        buttons.pack(fill="x")
        ttk.Button(buttons, text="Simula · nessuna esecuzione", command=partial(self.simulate, plan)).pack(side="left", padx=5)
        ttk.Button(buttons, text="Aggiorna inventario", command=partial(self.refresh_and_close_plan, window, computers)).pack(side="left", padx=5)
        if any(item.blocked and item.action == "install" and item.reason.startswith("Inventario") for item in plan):
            ttk.Button(buttons, text="Installazione condizionata", command=partial(self.conditional_install, window, computers, packages)).pack(side="left", padx=5)
        ttk.Button(buttons, text="Conferma esecuzione", command=partial(self.execute_plan, window, plan, computer_map, package_map)).pack(side="right")

    def refresh_and_close_plan(self, window, computers):
        if self.tasks.active_count():
            messagebox.showinfo("Inventario", "Attendere la fine delle attività", parent=window)
            return
        self.refresh_plan_inventory(computers)
        window.destroy()
        self.status.set("Inventario in aggiornamento: ricalcolare il piano al termine")

    def plan_hint(self, item):
        if not item.blocked:
            return "Verificare il piano prima della conferma"
        if item.reason.startswith("Inventario"):
            return "Aggiornare inventario; verificare credenziali e log"
        if item.reason.startswith("Postazione sospesa"):
            return "Verificare che non siano attivi installer remoti"
        if item.reason.startswith("Installazioni parallele"):
            return "Controllare le versioni installate"
        if item.reason.startswith("Configurare"):
            return "Impostare la versione desiderata nel catalogo"
        return "Controllare versione e alias nel catalogo"

    def simulate(self, plan):
        data = self.deployment.simulate(plan)
        computers = {c.id: c.name for c in self.database.computers()}
        packages = {s.id: s.name for s in self.database.software()}
        rows = []
        for item in data:
            rows.append((item["id"], [computers.get(item["computer_id"], "Postazione rimossa"),
                packages.get(item["software_id"], "Software rimosso"), item["action"],
                item["previous"], item["requested"], item["reason"], " → ".join(item["phases"])]))
        window = tk.Toplevel(self.root)
        window.title("SIMULAZIONE · nessuna modifica alle postazioni")
        window.geometry("1150x550")
        ttk.Label(window, text="SIMULAZIONE: il piano è stato calcolato senza trasferire file o eseguire comandi remoti.", padding=12).pack(anchor="w")
        Table(window, ["Postazione", "Software", "Azione", "Precedente", "Richiesta", "Motivo", "Fasi previste"], rows).pack(fill="both", expand=True, padx=12, pady=12)

    def execute_plan(self, window, plan, computers, packages):
        if self.tasks.active_count():
            messagebox.showinfo("Attività in corso", "Attendere la fine delle attività prima di avviare un nuovo piano", parent=window)
            return
        if not any(not item.blocked and item.action != "skip" for item in plan):
            messagebox.showinfo("Distribuzione", "Nessuna operazione eseguibile. Consultare motivo e suggerimento.", parent=window)
            return
        if not messagebox.askyesno("Conferma " + self.mode, "Eseguire le operazioni pronte sulle postazioni indicate?", parent=window):
            return
        try:
            self.deployment.submit(plan, computers, packages)
            self.results = {}
            for item in plan:
                if not item.blocked and item.action != "skip":
                    self.results[item.id] = dict(id=item.id, computer=computers[item.computer_id].name, software=packages[item.software_id].name, phase="in coda", result="in coda", duration=0)
            window.destroy()
            self.show("Distribuzione")
        except Exception as error:
            messagebox.showerror("Distribuzione", str(error))

    def retry_failed(self):
        items = list(self.deployment.failed.values())
        if not items:
            messagebox.showinfo("Ripeti", "Nessun errore ripetibile nella sessione. Gli esiti indeterminati richiedono verifica manuale.")
            return
        computers = self.database.computers()
        packages = self.database.software()
        c_map = {c.id: c for c in computers}
        s_map = {s.id: s for s in packages}
        plan = []
        for item in items:
            if item.computer_id in c_map and item.software_id in s_map:
                plan.extend(self.deployment.plan([c_map[item.computer_id]], [s_map[item.software_id]], item.action))
        self.display_plan(plan, computers, packages)

    def cancel_pending(self):
        self.deployment.cancel_pending()
        self.status.set("Annullate solo le attività non iniziate. Gli installer attivi proseguono.")

    def script_selected(self):
        computers = [c for c in self.database.computers() if c.id in self.deploy_computers.selected_ids()]
        if not computers:
            messagebox.showinfo("Script", "Selezionare le postazioni destinatarie")
            return
        path = filedialog.askopenfilename(filetypes=[("Script amministrativo", "*.ps1 *.bat *.cmd")])
        if not path:
            return
        source = Path(path)
        try:
            contents = source.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError) as error:
            messagebox.showerror("Script", str(error))
            return
        window = tk.Toplevel(self.root)
        window.title("Autorizza script · " + self.mode)
        window.geometry("950x650")
        ttk.Label(window, text="Destinatari: " + ", ".join(c.name for c in computers), wraplength=900, padding=10).pack(fill="x")
        text = tk.Text(window, wrap="none")
        text.pack(fill="both", expand=True)
        text.insert("1.0", contents)
        text.configure(state="disabled")
        ttk.Button(window, text="Autorizzo esplicitamente ed eseguo", command=partial(self.authorize_script, window, computers, source, contents)).pack(pady=12)

    def authorize_script(self, window, computers, source, contents):
        if self.tasks.active_count():
            messagebox.showinfo("Attività", "Attendere la fine delle attività prima di eseguire script")
            return
        if not messagebox.askyesno("Conferma", "Confermare l'esecuzione dello script visualizzato?", parent=window):
            return
        # Execute exactly the reviewed bytes using a dedicated local temporary copy.
        import tempfile
        directory = Path(tempfile.mkdtemp(prefix="lsc-reviewed-"))
        for computer in computers:
            computer_directory = directory / computer.id
            computer_directory.mkdir()
            reviewed = computer_directory / source.name
            reviewed.write_text(contents, encoding="utf-8-sig")
            self.submit("script:" + computer.id, self.run_script, computer, reviewed)
        window.destroy()

    def run_script(self, computer, path):
        identifier = new_id()
        started = time.monotonic()
        result = "errore"
        output = ""
        code = None
        try:
            command = self.backend.run_script(computer, path, self.config.timeout)
            code = command.code
            output = command.stdout + command.stderr
            if command.timed_out:
                result = "indeterminata"
            elif code == 0:
                result = "completata"
            entries = self.backend.inventory(computer)
            self.database.save_inventory(computer, entries)
        except Exception as error:
            output = str(error)
        finally:
            try:
                path.unlink(missing_ok=True)
                path.parent.rmdir()
                path.parent.parent.rmdir()
            except OSError:
                pass
        if result == "indeterminata":
            computer.deployment_hold = True
            computer.inventory_state = "errore"
            self.database.save(computer)
        self.database.record(dict(id=identifier, date=now(), computer=computer.name, software=path.name, action="script autorizzato", duration=round(time.monotonic() - started, 2), code=code, result=result, output=output, demo=self.backend.demo))
        return result + ": " + computer.name

    def refresh_progress(self):
        if self.section != "Distribuzione":
            return
        rows = []
        completed = 0
        for identifier, result in self.results.items():
            if result.get("phase") == "terminata":
                completed += 1
            duration = result.get("duration", 0)
            if result.get("phase") not in {"terminata", "in coda"} and identifier in self.started_at:
                duration = round(time.monotonic() - self.started_at[identifier], 1)
            rows.append((identifier, [result.get("computer", ""), result.get("software", ""), result.get("phase", ""), duration, result.get("result", ""), result.get("reboot", False), result.get("output", "")]))
        self.result_table.set_rows(rows)
        total = len(rows)
        self.progress["value"] = 0
        if total:
            self.progress["value"] = completed * 100 / total
        self.progress_label.configure(text=f"{completed}/{total} operazioni terminate · {self.tasks.active_count()} attività attive")

    def diagnostics(self):
        self.button("Verifica selezionate", self.check_selected)
        self.button("Esporta risultati", self.export_diagnostics)
        self.table_for(["Postazione", "Indirizzo", "Accesso amministrativo"], [(c.id, [c.name, c.hostname or c.address, c.admin]) for c in self.database.computers()], True, height=5)
        ttk.Label(self.content, text="Risultati indipendenti · nessuna modifica automatica di firewall, UAC, registro o criteri", padding=8).pack(anchor="w")
        self.diagnostic_table = Table(self.content, ["Postazione", "Verifica", "Stato", "Durata", "Output", "Suggerimento"], self.diag_rows, height=6)
        self.diagnostic_table.pack(fill="both", expand=True)
        self.diagnostic_table.tree.bind("<Double-1>", self.diagnostic_details)

    def diagnostic_details(self, event):
        ids = self.diagnostic_table.selected_ids()
        for identifier, values in self.diag_rows:
            if identifier in ids:
                messagebox.showinfo("Dettaglio diagnostico", "\n\n".join(str(value) for value in values))

    def export_diagnostics(self):
        self.export_table(self.diagnostic_table)

    def operations(self):
        self.button("Aggiorna", partial(self.show, "Registro operazioni"))
        self.button("Esporta CSV", self.export)
        self.table_for(["Data", "Postazione", "Software", "Precedente", "Richiesta", "Rilevata", "Tipo", "Durata", "Codice", "Risultato", "Output"], [(o["id"], [o.get(key, "") for key in ["date", "computer", "software", "previous", "requested", "detected", "action", "duration", "code", "result", "output"]]) for o in self.database.operations()])
        self.table.tree.bind("<Double-1>", self.operation_details)

    def operation_details(self, event):
        ids = self.table.selected_ids()
        for operation in self.database.operations():
            if operation["id"] in ids:
                window = tk.Toplevel(self.root)
                window.title("Dettaglio operazione")
                text = tk.Text(window, width=110, height=30, wrap="word")
                text.pack(fill="both", expand=True)
                text.insert("1.0", json.dumps(operation, indent=2, ensure_ascii=False))
                text.configure(state="disabled")

    def settings(self):
        self.button("Modifica impostazioni", self.edit_settings)
        self.button("Credenziali di sessione", self.session_credentials)
        self.button("Individua PsExec", self.choose_psexec)
        self.button("Sito ufficiale PsExec", self.psexec_website)
        self.table_for(["Impostazione", "Valore"], [(key, [key, str(value)]) for key, value in asdict(self.config).items()])
        ttk.Label(self.content, text="""Password solo in memoria. DEMO e REALE usano database separati; la modalità si sceglie all'avvio.
PsExec non è incluso. Gli account espliciti richiedono consenso alla password nella riga di comando.
Gli intervalli automatici eseguono diagnostica solo sulle postazioni configurate; 0 li disabilita.""", wraplength=1000, padding=12).pack(anchor="w")

    def edit_settings(self):
        if self.tasks.active_count():
            messagebox.showinfo("Attività", "Attendere la fine delle attività prima di cambiare impostazioni")
            return
        Form(self.root, "Impostazioni", asdict(self.config), self.save_settings, "auth_mode: current, local, domain. theme: dark, light. diagnostic_timeouts: oggetto JSON, secondi per verifica.")

    def save_settings(self, values):
        config = Configuration(**values)
        if set(config.diagnostic_timeouts) != set(self.config.diagnostic_timeouts):
            raise ValueError("Preservare tutte le chiavi dei timeout diagnostici")
        config.save(self.config_path)
        from lsc.core.task_manager import TaskManager
        from lsc.core.deployment_manager import DeploymentManager
        from lsc.core.authentication import Credentials
        self.tasks.shutdown()
        self.tasks = TaskManager(config.parallel)
        self.config = config
        from lsc.storage.logger import configure_logging
        log_directory = self.config_path.parent / "logs"
        if config.log_dir:
            log_directory = Path(config.log_dir)
        configure_logging(log_directory)
        # La riconfigurazione del file di log rimuove gli handler precedenti.
        logging.getLogger("lsc").addHandler(self.log_handler)
        if not self.backend.demo:
            from lsc.core.remote import WindowsBackend
            self.backend = WindowsBackend(config, Credentials(config.auth_mode, config.username, domain=config.domain), self.backend.resource_dir)
        self.deployment = DeploymentManager(self.database, self.backend, config, self.tasks)
        self.apply_theme()
        self.show("Impostazioni")

    def session_credentials(self):
        if self.backend.demo:
            messagebox.showinfo("DEMO", "La modalità DEMO non usa credenziali reali")
            return
        if self.tasks.active_count():
            messagebox.showinfo("Attività", "Attendere la fine delle attività")
            return
        credentials = self.backend.psexec.credentials
        password = ""
        consent = False
        if self.config.auth_mode != "current":
            password = simpledialog.askstring("Password di sessione", "Password (non verrà salvata)", show="*", parent=self.root)
            if password is None:
                return
            consent = messagebox.askyesno("Limite di sicurezza PsExec", "Per questo account PsExec riceverà la password negli argomenti del processo, visibili agli amministratori locali. Autorizzare per questa sessione? SMB usa invece le API Windows.")
        from lsc.core.authentication import Credentials
        credentials = Credentials(self.config.auth_mode, self.config.username, password, self.config.domain, consent)
        self.backend.psexec.credentials = credentials
        self.backend.smb.credentials = credentials
        self.status.set("Credenziali aggiornate in memoria per questa sessione")

    def choose_psexec(self):
        if self.tasks.active_count():
            return
        path = filedialog.askopenfilename(filetypes=[("PsExec Microsoft", "PsExec*.exe")])
        if path:
            values = asdict(self.config)
            values["psexec_path"] = path
            self.save_settings(values)

    def psexec_website(self):
        import webbrowser
        webbrowser.open("https://learn.microsoft.com/sysinternals/downloads/psexec")

    def export(self):
        if self.section == "Inventario software" and self.view.get() == "Matrice":
            path = filedialog.asksaveasfilename(defaultextension=".csv")
            if path:
                export_csv(Path(path), self.matrix_columns, self.matrix_rows)
            return
        if self.section == "Postazioni":
            path = filedialog.asksaveasfilename(defaultextension=".csv")
            if path:
                identifiers = self.table.tree.get_children()
                rows = [[c.name, c.address, c.hostname, c.group] for c in self.database.computers() if c.id in identifiers]
                export_csv(Path(path), ["name", "address", "hostname", "group"], rows)
            return
        self.export_table(self.table)

    def export_table(self, table):
        if table:
            path = filedialog.asksaveasfilename(defaultextension=".csv")
            if path:
                try:
                    export_csv(Path(path), table.columns, table.export_rows())
                except OSError as error:
                    messagebox.showerror("Esportazione", str(error))

    def submit(self, identifier, function, *args):
        if not identifier.startswith("deploy:"):
            for key, future in self.tasks.futures.items():
                if key.startswith("deploy:") and not future.done():
                    messagebox.showinfo("Distribuzione attiva", "Attendere la fine della distribuzione prima di avviare altre attività")
                    return
        try:
            self.tasks.submit(identifier, function, *args)
        except Exception as error:
            messagebox.showerror("Attività", str(error))

    def stop_all_operations(self):
        # Ferma i worker e impedisce la ripartenza automatica della diagnostica.
        self.config.refresh_seconds = 0
        self.deployment.cancel_pending()
        self.tasks.stop_all()
        logging.getLogger("lsc").error("STOP richiesto dall'utente: attività locali in arresto; verificare eventuali installer remoti.")
        self.status.set("Arresto richiesto; attendere la terminazione dei worker locali")

    def copy_live_log(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.live_log.get("1.0", "end-1c"))

    def clear_live_log(self):
        self.live_log.configure(state="normal")
        self.live_log.delete("1.0", "end")
        self.live_log.configure(state="disabled")

    def drain_live_log(self):
        # Limite per ciclo e storico limitato: evita di bloccare Tkinter.
        formatter = logging.Formatter("%(asctime)s | %(levelname)s | %(message)s", datefmt="%H:%M:%S")
        self.live_log.configure(state="normal")
        for index in range(200):
            try:
                record = self.log_queue.get_nowait()
            except queue.Empty:
                break
            self.live_log.insert("end", redactor.clean(formatter.format(record)) + "\n")
        lines = int(self.live_log.index("end-1c").split(".")[0])
        if lines > 3000:
            self.live_log.delete("1.0", f"{lines - 3000 + 1}.0")
        if self.follow_log.get():
            self.live_log.see("end")
        self.live_log.configure(state="disabled")

    def poll(self):
        self.drain_live_log()
        refresh = False
        try:
            while True:
                state, identifier, data = self.tasks.events.get_nowait()
                if state == "progress":
                    self.results[identifier] = data
                    logging.getLogger("lsc").info("Distribuzione %s | %s", data.get("computer", identifier), data.get("phase", ""))
                    if identifier not in self.started_at:
                        self.started_at[identifier] = time.monotonic()
                    continue
                label = identifier
                if ":" in identifier:
                    kind, computer_id = identifier.split(":", 1)
                    for computer in self.database.computers():
                        if computer.id == computer_id:
                            label = kind + " · " + computer.name
                            break
                states = {"started": "Avviata", "completed": "Completata", "cancelled": "Annullata", "error": "Errore"}
                self.status.set(states.get(state, state) + " · " + label)
                logging.getLogger("lsc").info("%s | %s", states.get(state, state), label)
                if state == "error":
                    self.status.set("Errore · " + redactor.clean(data))
                    logging.getLogger("lsc").error("%s | %s", label, data)
                if state == "cancelled" and identifier.startswith("deploy:"):
                    computer_id = identifier.split(":", 1)[1]
                    name = computer_id
                    for computer in self.database.computers():
                        if computer.id == computer_id:
                            name = computer.name
                    for result in self.results.values():
                        if result.get("computer") == name and result.get("phase") == "in coda":
                            result.update(phase="terminata", result="annullata")
                if state == "completed" and identifier.startswith("diagnostics:"):
                    name, results = data
                    self.diag_rows = [(i, values) for i, values in self.diag_rows if values[0] != name]
                    for result in results:
                        self.diag_rows.append((new_id(), [name, result.step, result.state, round(result.duration, 2), result.output, result.suggestion]))
                if state in {"completed", "error", "cancelled"}:
                    refresh = True
        except queue.Empty:
            pass
        if refresh and self.section in {"Dashboard", "Postazioni", "Inventario software", "Diagnostica", "Registro operazioni"}:
            self.show(self.section)
        self.refresh_progress()
        if self.config.refresh_seconds and time.monotonic() - self.last_refresh >= self.config.refresh_seconds:
            self.last_refresh = time.monotonic()
            if self.tasks.active_count() == 0:
                for computer in self.database.computers():
                    self.submit("diagnostics:" + computer.id, self.check_one, computer)
        self.root.after(200, self.poll)

    def close(self):
        # La chiusura esplicita non attende i timeout dei worker.
        # Il recupero al prossimo avvio riconcilia le distribuzioni interrotte.
        logger = logging.getLogger("lsc")
        active = self.tasks.active_count()
        logger.error("CHIUSURA RICHIESTA: arresto immediato; attività non terminate: %s. Eventuali operazioni remote già avviate possono continuare.", active)
        try:
            self.tasks.stop_all()
            self.tasks.shutdown()
        finally:
            # Rendere persistente il messaggio prima dell'uscita forzata.
            logging.shutdown()
            # ThreadPoolExecutor attende i worker anche con wait=False:
            # uscita esplicita necessaria per non bloccare la chiusura.
            os._exit(1)


def package_name(software):
    return software.name.casefold()


def computer_name(computer):
    return computer.name.casefold()
