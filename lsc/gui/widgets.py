import tkinter as tk
from tkinter import ttk, messagebox
from functools import partial


class Table(ttk.Frame):
    def __init__(self, parent, columns, rows=(), checkboxes=False, height=16):
        super().__init__(parent)
        self.columns = columns
        self.checkboxes = checkboxes
        self.checked = set()
        self.all_rows = []
        self.search = tk.StringVar()
        self.search.trace_add("write", self.filter)
        ttk.Entry(self, textvariable=self.search).pack(fill="x", pady=(0, 8))
        container = ttk.Frame(self)
        container.pack(fill="both", expand=True)
        show = "headings"
        if checkboxes:
            show = "tree headings"
        self.tree = ttk.Treeview(container, columns=columns, show=show, selectmode="extended", height=height)
        if checkboxes:
            self.tree.heading("#0", text="☐", command=self.toggle_all)
            self.tree.column("#0", width=42, stretch=False)
        for column in columns:
            self.tree.heading(column, text=column, command=partial(self.sort, column, False))
            self.tree.column(column, width=145, minwidth=80)
        y = ttk.Scrollbar(container, orient="vertical", command=self.tree.yview)
        x = ttk.Scrollbar(self, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=y.set, xscrollcommand=x.set)
        y.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)
        x.pack(fill="x")
        self.tree.bind("<Button-1>", self.clicked)
        self.set_rows(rows)

    def set_rows(self, rows):
        self.all_rows = list(rows)
        self.checked.intersection_update({str(row[0]) for row in self.all_rows})
        self.filter()

    def filter(self, *args):
        selected = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        query = self.search.get().casefold()
        for identifier, values in self.all_rows:
            if query not in " ".join(str(value) for value in values).casefold():
                continue
            marker = "☐"
            if str(identifier) in self.checked:
                marker = "☑"
            self.tree.insert("", "end", iid=str(identifier), text=marker, values=values)
        for identifier in selected:
            if self.tree.exists(identifier):
                self.tree.selection_add(identifier)

    def clicked(self, event):
        if self.checkboxes and self.tree.identify_column(event.x) == "#0":
            identifier = self.tree.identify_row(event.y)
            if identifier:
                if identifier in self.checked:
                    self.checked.remove(identifier)
                    self.tree.item(identifier, text="☐")
                else:
                    self.checked.add(identifier)
                    self.tree.item(identifier, text="☑")

    def toggle_all(self):
        identifiers = set(self.tree.get_children())
        if identifiers.issubset(self.checked):
            self.checked.difference_update(identifiers)
        else:
            self.checked.update(identifiers)
        self.filter()

    def selected_ids(self):
        if self.checked:
            return list(self.checked)
        return list(self.tree.selection())

    def sort(self, column, reverse):
        pairs = []
        for identifier in self.tree.get_children():
            value = self.tree.set(identifier, column)
            try:
                key = (0, float(value))
            except ValueError:
                key = (1, value.casefold())
            pairs.append((key, identifier))
        pairs.sort(reverse=reverse)
        for index, (_, identifier) in enumerate(pairs):
            self.tree.move(identifier, "", index)
        self.tree.heading(column, command=partial(self.sort, column, not reverse))

    def export_rows(self):
        return [self.tree.item(identifier, "values") for identifier in self.tree.get_children()]


class Form(tk.Toplevel):
    def __init__(self, parent, title, values, callback, help_text=""):
        super().__init__(parent)
        self.title(title)
        self.geometry("720x650")
        self.callback = callback
        self.variables = {}
        self.types = {}
        if help_text:
            ttk.Label(self, text=help_text, wraplength=680).pack(fill="x", padx=16, pady=10)
        canvas = tk.Canvas(self, highlightthickness=0)
        scroll = ttk.Scrollbar(self, orient="vertical", command=canvas.yview)
        self.body = ttk.Frame(canvas, padding=16)
        self.canvas = canvas
        self.window_id = canvas.create_window((0, 0), window=self.body, anchor="nw")
        canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        canvas.pack(fill="both", expand=True)
        self.body.bind("<Configure>", self.resize)
        canvas.bind("<Configure>", self.fit)
        import json
        for index, (key, value) in enumerate(values.items()):
            self.types[key] = type(value)
            if isinstance(value, (list, dict)):
                value = json.dumps(value, ensure_ascii=False)
            variable = tk.StringVar(value=str(value))
            self.variables[key] = variable
            ttk.Label(self.body, text=key).grid(row=index, column=0, sticky="w", pady=5, padx=(0, 12))
            ttk.Entry(self.body, textvariable=variable, width=55).grid(row=index, column=1, sticky="ew", pady=5)
        self.body.columnconfigure(1, weight=1)
        ttk.Button(self, text="Salva", command=self.save).pack(pady=12)
        self.transient(parent)
        self.grab_set()

    def resize(self, event):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def fit(self, event):
        self.canvas.itemconfigure(self.window_id, width=event.width)

    def save(self):
        import json
        try:
            values = {}
            for key, variable in self.variables.items():
                value = variable.get()
                kind = self.types[key]
                if kind in {list, dict}:
                    value = json.loads(value)
                    if not isinstance(value, kind):
                        raise ValueError("Tipo JSON non valido: " + key)
                elif kind == bool:
                    if value.lower() not in {"true", "false"}:
                        raise ValueError("Usare True oppure False: " + key)
                    value = value.lower() == "true"
                elif kind == int:
                    value = int(value)
                values[key] = value
            self.callback(values)
        except Exception as error:
            messagebox.showerror("Dati non validi", str(error), parent=self)
            return
        self.destroy()
