"""Analisi statica: non avvia mai il programma di installazione."""
import hashlib
import json
import os
from pathlib import Path
import re
from lsc.core.models import Software
from lsc.core.process import run_command

# Profili suggeriti, da confermare su una postazione pilota.
PROFILES = [
    (r"^7z(\d{2})(\d{2})", "7-Zip", "Igor Pavlov", "/S"),
    (r"^vlc[-_]", "VLC media player", "VideoLAN", "/S"),
    (r"^npp[.\-_]", "Notepad++", "", "/S"),
    (r"^firefox", "Mozilla Firefox", "Mozilla", "/S"),
    (r"^python[-_]", "Python", "Python Software Foundation", "/quiet InstallAllUsers=1 PrependPath=1"),
    (r"^git[-_]", "Git", "", "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART"),
    (r"^vscode", "Microsoft Visual Studio Code", "Microsoft", "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART"),
]


def digest(path):
    checksum = hashlib.sha256()
    with Path(path).open("rb") as stream:
        while True:
            chunk = stream.read(1024 * 1024)
            if not chunk:
                break
            checksum.update(chunk)
    return checksum.hexdigest()


def analyze(path):
    path = Path(path).resolve(strict=True)
    if not path.is_file() or path.suffix.lower() not in {".exe", ".msi"}:
        raise ValueError("Selezionare un installer EXE o MSI")
    package = Software(path.stem, installer=str(path), installer_type=path.suffix[1:].upper())
    metadata = {}
    if os.name == "nt":
        # Il percorso viene passato come letterale PowerShell, senza eseguire il file.
        literal = "'" + str(path).replace("'", "''") + "'"
        script = "$p=" + literal + "; "
        script += """
$v=(Get-Item -LiteralPath $p).VersionInfo
$s=Get-AuthenticodeSignature -LiteralPath $p
$r=@{name=$v.ProductName;version=$v.ProductVersion;publisher=$v.CompanyName;signature=[string]$s.Status}
if ([IO.Path]::GetExtension($p) -eq '.msi') {
 $i=New-Object -ComObject WindowsInstaller.Installer
 $d=$i.OpenDatabase($p,0)
 foreach ($pair in @(@('ProductName','name'),@('ProductVersion','version'),@('Manufacturer','publisher'),@('ProductCode','code'))) {
  $q="SELECT Value FROM Property WHERE Property='"+$pair[0]+"'"
  $view=$d.OpenView($q); $view.Execute(); $record=$view.Fetch()
  if ($record) { $r[$pair[1]]=$record.StringData(1) }
  $view.Close()
 }
}
$r | ConvertTo-Json -Compress
"""
        result = run_command(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script], 30)
        if result.code == 0:
            try:
                metadata = json.loads(result.stdout)
            except ValueError:
                metadata = {}
    package.name = metadata.get("name") or package.name
    package.publisher = metadata.get("publisher") or ""
    package.desired_version = metadata.get("version") or ""
    package.product_code = metadata.get("code") or ""
    confidence = "manuale: parametri da definire"
    for pattern, name, publisher, arguments in PROFILES:
        match = re.search(pattern, path.stem, re.I)
        if match:
            package.name = name
            package.publisher = package.publisher or publisher
            package.install_args = arguments
            confidence = "profilo dedotto, non collaudato"
            if name == "7-Zip":
                package.desired_version = ".".join(match.groups())
            break
    if not package.desired_version:
        version = re.search(r"\d+(?:\.\d+)+", path.stem)
        if version:
            package.desired_version = version.group()
    if package.installer_type == "MSI":
        package.install_args = "/qn /norestart"
        confidence = "MSI standard, da collaudare"
    package.match_name = package.name + "*"
    package.notes = "Importazione: " + confidence + "; SHA256=" + digest(path) + "; firma=" + str(metadata.get("signature", "non verificata")) + "; byte=" + str(path.stat().st_size)
    return package
