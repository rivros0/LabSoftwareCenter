import re
from enum import Enum


class Comparison(str, Enum):
    OLDER = "precedente"
    EQUAL = "conforme"
    NEWER = "successiva"
    UNKNOWN = "non confrontabile"


def parse_version(value: str):
    match = re.fullmatch(r"[vV]?(\d+(?:\.\d+)*)(?:-(\w+(?:[.-]\w+)*))?(?:\+[\w.-]+)?", value.strip())
    if match is None:
        return None
    numbers = tuple(int(part) for part in match.group(1).split("."))
    while len(numbers) > 1 and numbers[-1] == 0:
        numbers = numbers[:-1]
    prerelease = match.group(2)
    return numbers, prerelease


def compare_versions(installed: str, desired: str, aliases: dict | None = None) -> Comparison:
    aliases = aliases or {}
    left = parse_version(aliases.get(installed, installed))
    right = parse_version(aliases.get(desired, desired))
    if left is None or right is None:
        return Comparison.UNKNOWN
    width = max(len(left[0]), len(right[0]))
    a = left[0] + (0,) * (width - len(left[0]))
    b = right[0] + (0,) * (width - len(right[0]))
    if a < b:
        return Comparison.OLDER
    if a > b:
        return Comparison.NEWER
    if left[1] == right[1]:
        return Comparison.EQUAL
    if left[1] is None:
        return Comparison.NEWER
    if right[1] is None:
        return Comparison.OLDER
    a_parts = re.split(r"[.-]", left[1])
    b_parts = re.split(r"[.-]", right[1])
    for first, second in zip(a_parts, b_parts):
        if first == second:
            continue
        if first.isdigit() and second.isdigit():
            if int(first) < int(second):
                return Comparison.OLDER
            return Comparison.NEWER
        if first.isdigit():
            return Comparison.OLDER
        if second.isdigit():
            return Comparison.NEWER
        if first < second:
            return Comparison.OLDER
        return Comparison.NEWER
    if len(a_parts) < len(b_parts):
        return Comparison.OLDER
    return Comparison.NEWER
