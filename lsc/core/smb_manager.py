import ctypes
import logging
import time
from ctypes import wintypes
import hashlib
import os
from pathlib import Path
import shutil
from contextlib import contextmanager
from lsc.core.computers import validate_target


class NETRESOURCE(ctypes.Structure):
    _fields_ = [("dwScope", wintypes.DWORD), ("dwType", wintypes.DWORD),
                ("dwDisplayType", wintypes.DWORD), ("dwUsage", wintypes.DWORD),
                ("lpLocalName", wintypes.LPWSTR), ("lpRemoteName", wintypes.LPWSTR),
                ("lpComment", wintypes.LPWSTR), ("lpProvider", wintypes.LPWSTR)]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter_read(stream):
            digest.update(block)
    return digest.hexdigest()


def iter_read(stream):
    while True:
        block = stream.read(1024 * 1024)
        if not block:
            break
        yield block


class SMBManager:
    def __init__(self, credentials):
        self.credentials = credentials

    @contextmanager
    def session(self, target: str, share: str = "ADMIN$"):
        target = validate_target(target)
        if os.name != "nt":
            raise OSError("SMB reale disponibile esclusivamente su Windows")
        remote = "\\\\" + target + "\\" + share
        resource = NETRESOURCE()
        resource.dwType = 1
        resource.lpRemoteName = remote
        account = self.credentials.account(target)
        password = None
        if account:
            password = self.credentials.password
        library = ctypes.WinDLL("mpr", use_last_error=True)
        connect = library.WNetAddConnection2W
        connect.argtypes = [ctypes.POINTER(NETRESOURCE), wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD]
        connect.restype = wintypes.DWORD
        logger = logging.getLogger('lsc.smb')
        logger.info('SMB %s: WNetAddConnection2W avvio, account=%s', remote, account or 'sessione corrente')
        started = time.monotonic()
        result = connect(ctypes.byref(resource), password, account or None, 0)
        logger.info('SMB %s: WNetAddConnection2W codice=%s durata=%.2f s', remote, result, time.monotonic() - started)
        if result == 1219:
            raise OSError(1219, "Sessione SMB con altre credenziali: risolvere manualmente senza disconnettere altre sessioni")
        if result:
            raise ctypes.WinError(result)
        # Do not disconnect: Windows may have reused a connection owned by the user.
        # No password is persisted by LSC; session lifetime is controlled by Windows.
        yield Path(remote)

    def transfer(self, target: str, installer: Path, operation_id: str, timeout: int = 120) -> tuple[str, Path]:
        from lsc.core.bounded import bounded_call
        return bounded_call(self._transfer, (target, installer, operation_id), timeout)

    def _transfer(self, target: str, installer: Path, operation_id: str) -> tuple[str, Path]:
        with self.session(target) as share:
            directory = share / "Temp" / ("LSC-" + operation_id)
            directory.mkdir(parents=True, exist_ok=False)
            destination = directory / installer.name
            shutil.copyfile(installer, destination)
            if sha256(installer) != sha256(destination):
                shutil.rmtree(directory)
                raise IOError("SHA-256 del trasferimento non corrispondente")
            # ADMIN$ is the Windows directory; remote code resolves it via $env:windir.
            relative = "Temp\\LSC-" + operation_id + "\\" + installer.name
            return relative, directory
