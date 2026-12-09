import csv
import io
import json
import sqlite3
import threading
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from lsc.core.models import Computer, Software
from lsc.storage.logger import redactor


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def safe_cell(value):
    text = str(value)
    if text.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + text
    return text


def export_csv(path: Path, columns: list[str], rows: list) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(columns)
        for row in rows:
            writer.writerow([safe_cell(cell) for cell in row])


def clean_values(value):
    if isinstance(value, str):
        return redactor.clean(value)
    if isinstance(value, dict):
        return {key: clean_values(item) for key, item in value.items()}
    if isinstance(value, list):
        return [clean_values(item) for item in value]
    return value


class Database:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.connection = sqlite3.connect(path, check_same_thread=False)
        self.connection.row_factory = sqlite3.Row
        with self.connection:
            self.connection.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS computers(id TEXT PRIMARY KEY, data TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS software(id TEXT PRIMARY KEY, data TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS inventories(computer_id TEXT PRIMARY KEY, data TEXT NOT NULL, acquired TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS operations(id TEXT PRIMARY KEY, data TEXT NOT NULL);
            """)

    def save(self, entity) -> None:
        if isinstance(entity, Computer):
            table = "computers"
        elif isinstance(entity, Software):
            table = "software"
        else:
            raise TypeError("Entità non supportata")
        with self.lock, self.connection:
            self.connection.execute(f"INSERT INTO {table} VALUES (?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data", (entity.id, json.dumps(asdict(entity))))

    def computers(self) -> list[Computer]:
        with self.lock:
            return [Computer(**json.loads(row[0])) for row in self.connection.execute("SELECT data FROM computers ORDER BY rowid")]

    def software(self) -> list[Software]:
        with self.lock:
            return [Software(**json.loads(row[0])) for row in self.connection.execute("SELECT data FROM software ORDER BY rowid")]

    def delete(self, table: str, identifier: str) -> None:
        if table not in {"computers", "software"}:
            raise ValueError("Tabella non valida")
        with self.lock, self.connection:
            self.connection.execute(f"DELETE FROM {table} WHERE id=?", (identifier,))
            if table == "computers":
                self.connection.execute("DELETE FROM inventories WHERE computer_id=?", (identifier,))

    def inventory(self, computer_id: str):
        with self.lock:
            row = self.connection.execute("SELECT data FROM inventories WHERE computer_id=?", (computer_id,)).fetchone()
        if row is None:
            return None
        return json.loads(row[0])

    def save_inventory(self, computer: Computer, entries: list[dict]) -> None:
        computer.inventory_at = now()
        computer.inventory_state = "disponibile"
        with self.lock, self.connection:
            self.connection.execute("INSERT OR REPLACE INTO inventories VALUES (?,?,?)", (computer.id, json.dumps(entries), computer.inventory_at))
            self.save(computer)

    def record(self, operation: dict) -> None:
        data = clean_values(operation)
        with self.lock, self.connection:
            self.connection.execute("INSERT OR REPLACE INTO operations VALUES (?,?)", (data["id"], json.dumps(data)))

    def operations(self) -> list[dict]:
        with self.lock:
            return [json.loads(row[0]) for row in self.connection.execute("SELECT data FROM operations ORDER BY rowid DESC")]

    def close(self):
        with self.lock:
            self.connection.close()
