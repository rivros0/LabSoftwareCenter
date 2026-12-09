import json
import fnmatch
from datetime import datetime, timezone, timedelta
from lsc.core.models import Software, Computer

FIELDS = ("DisplayName", "DisplayVersion", "Publisher", "InstallDate", "InstallLocation",
          "UninstallString", "QuietUninstallString", "WindowsInstaller", "ProductCode")


def parse_inventory(output: str) -> list[dict]:
    # A protocol marker keeps PsExec/PowerShell banners out of the JSON parser.
    if "LSC_JSON_BEGIN" in output:
        output = output.split("LSC_JSON_BEGIN", 1)[1].split("LSC_JSON_END", 1)[0].strip()
    data = json.loads(output.lstrip("\ufeff"))
    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list):
        raise ValueError("L'inventario deve essere un array JSON")
    result = []
    for entry in data:
        if not isinstance(entry, dict) or not isinstance(entry.get("DisplayName"), str):
            raise ValueError("Voce di inventario non valida")
        cleaned = {}
        for key in FIELDS:
            value = entry.get(key, "")
            if value is None:
                value = ""
            if isinstance(value, (dict, list)):
                raise ValueError("Campo inventario non scalare")
            cleaned[key] = value
        if cleaned["DisplayName"].strip():
            result.append(cleaned)
    return result


def matches(software: Software, entries: list[dict]) -> list[dict]:
    result = []
    name = software.match_name or software.name
    for entry in entries:
        if software.product_code:
            if str(entry.get("ProductCode", "")).casefold() != software.product_code.casefold():
                continue
        elif not fnmatch.fnmatchcase(str(entry.get("DisplayName", "")).casefold(), name.casefold()):
            continue
        if software.match_publisher:
            if not fnmatch.fnmatchcase(str(entry.get("Publisher", "")).casefold(), software.match_publisher.casefold()):
                continue
        result.append(entry)
    return result


def inventory_available(computer: Computer, max_age_hours: int) -> bool:
    if computer.inventory_state != "disponibile" or not computer.inventory_at:
        return False
    try:
        acquired = datetime.fromisoformat(computer.inventory_at)
        return datetime.now(timezone.utc) - acquired < timedelta(hours=max_age_hours)
    except (ValueError, TypeError):
        return False
