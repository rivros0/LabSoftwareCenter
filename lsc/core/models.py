from dataclasses import dataclass, field, asdict
from typing import Any
import uuid


def new_id() -> str:
    return uuid.uuid4().hex


@dataclass
class Computer:
    name: str
    address: str
    hostname: str = ""
    group: str = "Predefinito"
    os: str = ""
    connection: str = "non verificata"
    admin: str = "non verificato"
    checked_at: str = ""
    inventory_at: str = ""
    inventory_state: str = "non disponibile"
    reboot: bool = False
    deployment_hold: bool = False
    id: str = field(default_factory=new_id)


def default_codes() -> list[int]:
    return [0, 3010, 1641]


@dataclass
class Software:
    name: str
    publisher: str = ""
    category: str = ""
    description: str = ""
    desired_version: str = ""
    installer: str = ""
    installer_type: str = "EXE"
    install_args: str = ""
    uninstall_args: str = ""
    winget_id: str = ""
    match_name: str = ""
    match_publisher: str = ""
    product_code: str = ""
    strategy: str = "direct"
    valid_codes: list[int] = field(default_factory=default_codes)
    reboot_required: bool = False
    timeout: int = 900
    notes: str = ""
    allow_parallel_versions: bool = False
    version_aliases: dict[str, str] = field(default_factory=dict)
    id: str = field(default_factory=new_id)


@dataclass
class PlanItem:
    computer_id: str
    software_id: str
    action: str
    reason: str
    previous: str = ""
    requested: str = ""
    blocked: bool = False
    id: str = field(default_factory=new_id)


def to_dict(value: Any) -> dict:
    return asdict(value)
