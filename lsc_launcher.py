"""
LabSoftwareCenter Launcher - controlla automaticamente GitHub Releases, aggiorna solo su richiesta.

- Repository pubblica: accesso anonimo; token opzionale tramite ambiente.
- Installazione in una directory dell'utente, separata dai dati del laboratorio.
- Verifica SHA-256 e percorsi dei file prima di attivare un aggiornamento.
- L'ultima versione funzionante rimane disponibile anche senza rete.
"""

import hashlib
import json
import os
import pathlib
import platform
import queue
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import tkinter as tk
from tkinter import messagebox
import re
import urllib.parse
import urllib.error
import urllib.request
import zipfile

from launcher_config import CHECKSUM_ASSET, GITHUB_API_URL, GITHUB_REPOSITORY, RELEASE_ASSETS


def user_application_directory():
    """Cartella persistente del programma, mai dentro alle cartelle delle verifiche."""
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA")
        if not base:
            base = os.path.join(pathlib.Path.home(), "AppData", "Local")
        return pathlib.Path(base) / "LabSoftwareCenter" / "Launcher"

    base = os.environ.get("XDG_DATA_HOME")
    if not base:
        base = os.path.join(pathlib.Path.home(), ".local", "share")
    return pathlib.Path(base) / "lsc" / "launcher"


def platform_asset():
    """Seleziona unicamente archivi x86-64 per Windows o Linux."""
    if sys.platform not in RELEASE_ASSETS:
        raise RuntimeError("Piattaforma non supportata: " + sys.platform)

    architecture = platform.machine().lower()
    if architecture not in ("amd64", "x86_64"):
        raise RuntimeError("Architettura non supportata: " + architecture)

    return RELEASE_ASSETS[sys.platform]


# --- Accesso pubblico; token opzionale, mai salvato su disco ---
SESSION_TOKEN = ""

class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urllib.parse.urlsplit(newurl).scheme != "https":
            raise RuntimeError("Redirect non sicuro.")
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirected is not None:
            redirected.remove_header("Authorization")
        return redirected

def open_request(url, timeout, accept):
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc not in ("api.github.com", "github.com"):
        raise RuntimeError("Endpoint GitHub non valido.")
    headers = {"User-Agent": "LSC-Launcher/1.0", "Accept": accept}
    if SESSION_TOKEN and parsed.netloc == "api.github.com":
        headers["Authorization"] = "Bearer " + SESSION_TOKEN
    request = urllib.request.Request(url, headers=headers)
    return urllib.request.build_opener(SafeRedirect()).open(request, timeout=timeout)

def request_bytes(url, timeout=30):
    with open_request(url, timeout, "application/vnd.github+json") as response:
        return response.read()

def asset_bytes(url):
    with open_request(url, 60, "application/octet-stream") as response:
        return response.read()


def latest_release():
    """Legge una sola volta i metadati dell'ultima release pubblicata."""
    url = "{}/repos/{}/releases/latest".format(GITHUB_API_URL, GITHUB_REPOSITORY)
    info = json.loads(request_bytes(url).decode("utf-8"))
    version = str(info.get("tag_name", "")).strip()
    if not version or not version.startswith("v"):
        raise RuntimeError("La release non contiene un tag versione valido.")

    assets = {}
    for item in info.get("assets", []):
        name = item.get("name")
        address = item.get("browser_download_url")
        if SESSION_TOKEN or not address:
            address = item.get("url")
        if name and address:
            assets[name] = address

    return {"version": version, "assets": assets}


def version_sort_key(tag):
    """Confronto numerico dei tag vMAJOR.MINOR.PATCH (senza espressioni contratte)."""
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag):
        raise ValueError("Versione non valida")
    cleaned = tag[1:]
    parts = cleaned.split(".")
    if len(parts) != 3:
        raise ValueError("Versione non valida: " + tag)
    numbers = []
    for part in parts:
        numbers.append(int(part))
    return tuple(numbers)


def current_version(base):
    marker = base / "current.json"
    if not marker.is_file():
        return ""
    try:
        content = json.loads(marker.read_text(encoding="utf-8"))
        return str(content.get("version", ""))
    except (OSError, ValueError, TypeError):
        return ""


def previous_version(base):
    """Versione avviabile disponibile per un ripristino manuale."""
    manifest = base / "current.json"
    if not manifest.is_file():
        return ""
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
        candidate = str(data.get("previous", ""))
        if candidate and binary_for_version(base, candidate).is_file():
            return candidate
    except (OSError, ValueError, TypeError):
        pass
    return ""


def restore_previous(base):
    """Ripristina il puntatore senza cancellare né modificare i dati utente."""
    previous = previous_version(base)
    if not previous:
        raise RuntimeError("Non è disponibile una versione precedente valida.")
    current = current_version(base)
    temporary = base / "current.json.tmp"
    temporary.write_text(
        json.dumps({"version": previous, "previous": current}, indent=2),
        encoding="utf-8"
    )
    os.replace(temporary, base / "current.json")
    return previous


def binary_for_version(base, version):
    version_sort_key(version)
    spec = platform_asset()
    return base / "versions" / version / pathlib.Path(spec["binary"])


def local_executable(base):
    """Non avvia un file assente, anche se la manifestazione locale è corrotta."""
    version = current_version(base)
    if not version:
        return None
    try:
        executable = binary_for_version(base, version)
    except ValueError:
        return None
    if executable.is_file():
        return executable
    return None


def expected_sha256(checksums_text, filename):
    """SHA256SUMS.txt utilizza il formato standard sha256sum."""
    for line in checksums_text.splitlines():
        fields = line.strip().split()
        if len(fields) < 2:
            continue
        expected = fields[0]
        listed_name = fields[1].lstrip("*")
        if listed_name == filename:
            if len(expected) == 64:
                return expected.lower()
    raise RuntimeError("Checksum non trovato per " + filename)


def download_archive(address, destination):
    """Scrive l'archivio in streaming senza caricarlo tutto in RAM."""
    digest = hashlib.sha256()
    with open_request(address, 60, "application/octet-stream") as response:
        with open(destination, "wb") as output:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                digest.update(chunk)
                output.write(chunk)
    return digest.hexdigest()


def safe_member_path(root, member_name):
    """Blocca directory traversal e path assoluti negli archivi."""
    normalized = member_name.replace("\\", "/")
    item = pathlib.PurePosixPath(normalized)
    if item.is_absolute() or ".." in item.parts:
        raise RuntimeError("Percorso non consentito nell'archivio.")
    if ":" in normalized or any(part.endswith((" ", ".")) or pathlib.PureWindowsPath(part).is_reserved() for part in item.parts):
        raise RuntimeError("Percorso non consentito nell'archivio.")
    return root.joinpath(*item.parts)


def safe_symlink_target(root, link_path, link_target):
    """
    Convalida un link simbolico relativo all'interno del pacchetto Linux.

    PyInstaller include collegamenti relativi alle librerie condivise:
    sono ammessi soltanto quando il loro percorso risolto resta all'interno
    della directory di estrazione. Link assoluti o di fuga sono rifiutati.
    """
    if not link_target or os.path.isabs(link_target):
        raise RuntimeError("Link simbolico assoluto o vuoto nell'archivio.")
    if "\\\\" in link_target or "\\" in link_target or ":" in link_target:
        raise RuntimeError("Link simbolico non valido nell'archivio.")

    destination_root = root.resolve()
    target = (link_path.parent / link_target).resolve(strict=False)
    try:
        target.relative_to(destination_root)
    except ValueError as error:
        raise RuntimeError("Link simbolico esterno all'installazione.") from error
    return target


def unpack_archive(archive_path, destination):
    """
    Estrae file regolari e collegamenti simbolici interni al pacchetto.

    I link PyInstaller Linux vengono creati soltanto dopo i file regolari:
    impedisce che un percorso di output attraversi link creati dall'archivio.
    Non sono consentiti link assoluti, fughe dalla directory o hardlink.
    """
    destination.mkdir(parents=True, exist_ok=True)
    if archive_path.suffix == ".zip":
        with zipfile.ZipFile(archive_path) as archive:
            for member in archive.infolist():
                output = safe_member_path(destination, member.filename)
                mode = (member.external_attr >> 16) & 0o170000
                if mode == 0o120000:
                    raise RuntimeError("Link simbolici ZIP non ammessi.")
                if member.is_dir():
                    output.mkdir(parents=True, exist_ok=True)
                    continue
                output.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(member) as source:
                    with open(output, "wb") as target:
                        shutil.copyfileobj(source, target)
    else:
        with tarfile.open(archive_path, "r:gz") as archive:
            members = archive.getmembers()
            symbolic_links = []

            # Prima passata: convalida tutti i membri e tutti i link.
            for member in members:
                output = safe_member_path(destination, member.name)
                if member.issym():
                    safe_symlink_target(destination, output, member.linkname)
                    symbolic_links.append((member, output))
                    continue
                if not (member.isfile() or member.isdir()):
                    raise RuntimeError("Elemento non consentito nell'archivio.")

            # Seconda passata: scrive soltanto directory e file regolari.
            for member in members:
                if member.issym():
                    continue

                output = safe_member_path(destination, member.name)
                if member.isdir():
                    output.mkdir(parents=True, exist_ok=True)
                    continue

                output.parent.mkdir(parents=True, exist_ok=True)
                source = archive.extractfile(member)
                if source is None:
                    raise RuntimeError("Archivio incompleto.")
                with source:
                    with open(output, "wb") as target:
                        shutil.copyfileobj(source, target)
                if sys.platform == "linux":
                    os.chmod(output, member.mode & 0o755)

            # Ultima passata: crea i soli link relativi e confinati.
            # Non si possono sovrascrivere file o directory estratti.
            for member, output in symbolic_links:
                safe_symlink_target(destination, output, member.linkname)
                if output.exists() or output.is_symlink():
                    raise RuntimeError("Link simbolico duplicato nell'archivio.")
                if not output.parent.is_dir() or output.parent.is_symlink():
                    raise RuntimeError("Directory di link non consentita.")
                os.symlink(member.linkname, output)


def install_release(base, release):
    """
    Installa in una directory nuova, verifica l'avviabile e cambia il puntatore
    current.json soltanto a installazione completata. La vecchia release resta.
    """
    version = release["version"]
    version_sort_key(version)
    specification = platform_asset()
    archive_name = specification["archive"]
    assets = release["assets"]
    if archive_name not in assets or CHECKSUM_ASSET not in assets:
        raise RuntimeError("La release non contiene i file previsti per questa piattaforma.")

    checksum_text = asset_bytes(assets[CHECKSUM_ASSET]).decode("utf-8")
    expected = expected_sha256(checksum_text, archive_name)

    versions_directory = base / "versions"
    versions_directory.mkdir(parents=True, exist_ok=True)
    destination = versions_directory / version
    if destination.exists():
        executable = binary_for_version(base, version)
        if not executable.is_file():
            raise RuntimeError("Versione già presente ma incompleta: " + str(destination))
    else:
        with tempfile.TemporaryDirectory(prefix="lsc-update-", dir=base) as temp:
            working = pathlib.Path(temp)
            archive_path = working / archive_name
            actual = download_archive(assets[archive_name], archive_path)
            if actual != expected:
                raise RuntimeError("SHA-256 non corrispondente: download rifiutato.")

            staged = working / "staged"
            unpack_archive(archive_path, staged)
            executable = staged / pathlib.Path(specification["binary"])
            if not executable.is_file():
                raise RuntimeError("Eseguibile LabSoftwareCenter assente nel pacchetto scaricato.")
            os.replace(staged, destination)

    previous = current_version(base)
    if previous == version:
        previous = previous_version(base)

    manifest = base / "current.json"
    temporary_manifest = base / "current.json.tmp"
    temporary_manifest.write_text(
        json.dumps({"version": version, "previous": previous}, indent=2),
        encoding="utf-8"
    )
    os.replace(temporary_manifest, manifest)
    return binary_for_version(base, version)


def launch_application(executable):
    """Avvia LabSoftwareCenter come processo indipendente, senza intervenire sui suoi dati."""
    if sys.platform == "linux":
        executable.chmod(executable.stat().st_mode | 0o100)
    subprocess.Popen([str(executable)], cwd=str(executable.parent))


def main():
    global SESSION_TOKEN
    SESSION_TOKEN = os.environ.get("LSC_GITHUB_TOKEN", "")
    base = user_application_directory()
    base.mkdir(parents=True, exist_ok=True)
    events = queue.Queue()
    state = {"release": None, "busy": False, "checking": False}

    root = tk.Tk()
    root.title("LabSoftwareCenter - Avvio e aggiornamenti")
    # Layout centrato per Full HD, adattabile a DPI e finestre più piccole.
    root.update_idletasks()
    width = min(900, int(root.winfo_screenwidth() * 0.85))
    height = min(460, int(root.winfo_screenheight() * 0.75))
    left = (root.winfo_screenwidth() - width) // 2
    top = (root.winfo_screenheight() - height) // 2
    root.geometry(f"{width}x{height}+{left}+{top}")
    root.minsize(min(600, width), min(340, height))
    root.resizable(True, True)
    root.configure(bg="#f7f9fc")

    heading = tk.Label(
        root, text="LabSoftwareCenter", font=("Segoe UI", 22, "bold"),
        bg="#f7f9fc", fg="#223456"
    )
    heading.pack(pady=(28, 4))
    tk.Label(root, text="Gestione software del laboratorio", font=("Segoe UI", 12),
             bg="#f7f9fc", fg="#475569").pack(pady=(0, 18))

    current = current_version(base)
    description = "Versione installata: " + current
    if not current:
        description = "LabSoftwareCenter non ancora installato."

    version_label = tk.Label(root, text=description, bg="#f7f9fc", font=("Segoe UI", 12, "bold"))
    version_label.pack(pady=4)

    status = tk.Label(root, text="Controllo aggiornamenti in corso...", bg="#f7f9fc",
                      wraplength=630, font=("Segoe UI", 11), justify="center")
    status.pack(pady=8)

    controls = tk.Frame(root, bg="#f7f9fc")
    controls.pack(fill="x", padx=24, pady=18)
    for column in range(3):
        controls.grid_columnconfigure(column, weight=1, uniform="actions")
    launch_button = tk.Button(controls, text="Avvia LSC", font=("Segoe UI", 11), pady=8)
    launch_button.grid(row=0, column=0, sticky="ew", padx=5)
    update_button = tk.Button(
        controls, text="Aggiorna / Installa", font=("Segoe UI", 11), pady=8, state="disabled"
    )
    update_button.grid(row=0, column=1, sticky="ew", padx=5)
    rollback_button = tk.Button(
        controls, text="Versione precedente", font=("Segoe UI", 11), pady=8, state="disabled"
    )
    rollback_button.grid(row=0, column=2, sticky="ew", padx=5)

    check_button = tk.Button(root, text="Controlla aggiornamenti", font=("Segoe UI", 11), padx=16, pady=7)
    check_button.pack(pady=5)

    # Il messaggio segue la larghezza effettiva della finestra.
    def resize_status(event):
        if event.widget is root:
            status.configure(wraplength=max(200, event.width - 64))

    root.bind("<Configure>", resize_status)

    def refresh_restore_control():
        if previous_version(base):
            rollback_button.configure(state="normal")
        else:
            rollback_button.configure(state="disabled")

    def on_restore():
        if state["busy"] or state["checking"]:
            return
        candidate = previous_version(base)
        if not candidate:
            return
        if not messagebox.askyesno(
            "Ripristina LabSoftwareCenter",
            "Ripristinare la versione {}? I dati del laboratorio resteranno invariati.".format(
                candidate
            ),
        ):
            return
        try:
            restored = restore_previous(base)
            version_label.configure(text="Versione installata: " + restored)
            status.configure(text="Ripristinata la versione " + restored)
            refresh_restore_control()
        except (OSError, ValueError, RuntimeError) as error:
            messagebox.showerror("Ripristino LabSoftwareCenter", str(error))

    def on_launch():
        executable = local_executable(base)
        if executable is None:
            messagebox.showwarning(
                "LabSoftwareCenter", "Nessuna versione locale disponibile: effettuare l'installazione."
            )
            return
        try:
            launch_application(executable)
            root.destroy()
        except OSError as error:
            messagebox.showerror("Avvio LabSoftwareCenter", str(error))

    def install_worker(release):
        try:
            executable = install_release(base, release)
            events.put(("installed", str(executable)))
        except Exception as error:
            events.put(("install_error", str(error)))

    def on_update():
        if state["busy"] or state["checking"] or state["release"] is None:
            return
        release = state["release"]
        confirmation = messagebox.askyesno(
            "Aggiornamento LabSoftwareCenter",
            "Installare la versione {}?\nI dati del laboratorio non saranno modificati.".format(
                release["version"]
            ),
        )
        if not confirmation:
            return
        state["busy"] = True
        check_button.configure(state="disabled")
        launch_button.configure(state="disabled")
        rollback_button.configure(state="disabled")
        update_button.configure(state="disabled")
        status.configure(text="Download e verifica dell'aggiornamento in corso...")
        threading.Thread(target=install_worker, args=(release,), daemon=True).start()

    def check_worker():
        try:
            release = latest_release()
            events.put(("checked", release))
        except Exception as error:
            events.put(("check_error", str(error)))

    def on_check():
        global SESSION_TOKEN
        if state["busy"] or state["checking"]:
            return
        # La repository pubblica consente il controllo anonimo.
        state["checking"] = True
        state["release"] = None
        check_button.configure(state="disabled")
        update_button.configure(state="disabled")
        rollback_button.configure(state="disabled")
        status.configure(text="Controllo aggiornamenti in corso...")
        threading.Thread(target=check_worker, daemon=True).start()

    def poll_events():
        global SESSION_TOKEN
        try:
            while True:
                kind, value = events.get_nowait()
                if kind in ("checked", "check_error"):
                    state["checking"] = False
                    check_button.configure(state="normal")
                    refresh_restore_control()
                if kind == "checked":
                    state["release"] = value
                    local = current_version(base)
                    newer = True
                    if local:
                        try:
                            newer = version_sort_key(value["version"]) > version_sort_key(local)
                        except ValueError:
                            newer = value["version"] != local
                    if newer:
                        status.configure(text="Disponibile la versione " + value["version"])
                        update_button.configure(state="normal")
                    else:
                        status.configure(text="LabSoftwareCenter è aggiornato. Ultima versione online: " + value["version"])
                        update_button.configure(state="disabled")
                elif kind == "check_error":
                    SESSION_TOKEN = ""
                    status.configure(text="Controllo online non riuscito: {}\n"
                                     "Puoi riprovare con Controlla aggiornamenti o avviare LabSoftwareCenter offline.".format(value))
                elif kind == "installed":
                    state["busy"] = False
                    check_button.configure(state="normal")
                    new_version = current_version(base)
                    version_label.configure(text="Versione installata: " + new_version)
                    status.configure(text="Aggiornamento completato. LabSoftwareCenter pronto all'avvio.")
                    launch_button.configure(state="normal")
                    update_button.configure(state="disabled")
                    refresh_restore_control()
                elif kind == "install_error":
                    state["busy"] = False
                    check_button.configure(state="normal")
                    if local_executable(base):
                        launch_button.configure(state="normal")
                    else:
                        launch_button.configure(state="disabled")
                    refresh_restore_control()
                    status.configure(text="Aggiornamento non riuscito; versione precedente conservata.")
                    update_button.configure(state="normal")
                    messagebox.showerror("Aggiornamento LabSoftwareCenter", value)
        except queue.Empty:
            pass

        root.after(150, poll_events)

    launch_button.configure(command=on_launch)
    update_button.configure(command=on_update)
    rollback_button.configure(command=on_restore)
    check_button.configure(command=on_check)
    refresh_restore_control()
    if local_executable(base) is None:
        launch_button.configure(state="disabled")
    root.after(150, poll_events)
    if SESSION_TOKEN:
        on_check()
    else:
        root.after(100, on_check)
    root.mainloop()


if __name__ == "__main__":
    main()
