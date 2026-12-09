import csv
import ipaddress
import re
from pathlib import Path
from lsc.core.models import Computer


def validate_target(target: str) -> str:
    value = target.strip()
    try:
        address = ipaddress.ip_address(value)
        if address.version != 4:
            raise ValueError("Per SMB/PsExec usare IPv4 o FQDN")
        return str(address)
    except ValueError:
        if re.fullmatch(r"(?=.{1,253}$)[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?", value):
            if all(part and len(part) <= 63 and not part.startswith("-") and not part.endswith("-") for part in value.split(".")):
                if not all(part.isdigit() for part in value.split(".")):
                    return value
        raise ValueError("Indirizzo IPv4 o hostname non valido")


def expand_addresses(text: str, authorize_range: bool = False) -> list[str]:
    result = []
    for token in re.split(r"[,;\s]+", text.strip()):
        if not token:
            continue
        if "/" in token:
            if not authorize_range:
                raise ValueError("Autorizzare esplicitamente l'intervallo")
            network = ipaddress.IPv4Network(token, strict=False)
            if network.num_addresses > 256:
                raise ValueError("Intervallo massimo: 256 indirizzi")
            result.extend(str(address) for address in network.hosts())
        else:
            result.append(validate_target(token))
        if len(result) > 256:
            raise ValueError("Massimo 256 postazioni per inserimento")
    return list(dict.fromkeys(result))


def import_computers(path: Path) -> list[Computer]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    result = []
    for row in rows:
        address = validate_target(row.get("address", ""))
        result.append(Computer(row.get("name") or address, address, row.get("hostname", ""), row.get("group") or "Predefinito"))
    return result
