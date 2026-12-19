"""The Roblox player on this PC: opening it, running several, and updating it."""
from __future__ import annotations

import ctypes
import json
import os
import re
import subprocess
import tempfile
import threading
import time
import winreg
from ctypes import wintypes
from pathlib import Path

import core

_NO_WINDOW = subprocess.CREATE_NO_WINDOW
VERSION_URL = "https://clientsettingscdn.roblox.com/v2/client-version/WindowsPlayer"
INSTALLER_URL = "https://setup.rbxcdn.com/{}-RobloxPlayerInstaller.exe"

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
_kernel32.CreateMutexW.restype = wintypes.HANDLE
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


def is_running() -> bool:
    try:
        listing = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq RobloxPlayerBeta.exe", "/FO", "CSV", "/NH"],
            capture_output=True, text=True, errors="replace", creationflags=_NO_WINDOW, timeout=15)
    except (OSError, subprocess.SubprocessError) as error:
        raise core.AppError("Could not check whether Roblox is open.") from error
    return "robloxplayerbeta.exe" in listing.stdout.lower()


def roblox_pids() -> set[int]:
    """Process IDs of every open Roblox player."""
    try:
        listing = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq RobloxPlayerBeta.exe", "/FO", "CSV", "/NH"],
            capture_output=True, text=True, errors="replace", creationflags=_NO_WINDOW, timeout=15)
    except (OSError, subprocess.SubprocessError) as error:
        raise core.AppError("Could not check whether Roblox is open.") from error
    pids = set()
    for line in listing.stdout.splitlines():
        parts = [part.strip('"') for part in line.split('","')]
        if len(parts) > 1 and parts[0].lower().strip('"') == "robloxplayerbeta.exe" and parts[1].isdigit():
            pids.add(int(parts[1]))
    return pids


def close_all() -> str:
    """Close every Roblox player, including the hidden one it leaves in the background."""
    if not is_running():
        return "Roblox is not running."
    try:
        subprocess.run(["taskkill", "/F", "/IM", "RobloxPlayerBeta.exe"],
                       capture_output=True, creationflags=_NO_WINDOW, timeout=15)
    except (OSError, subprocess.SubprocessError) as error:
        raise core.AppError("Could not close Roblox.") from error
    for _ in range(20):
        if not is_running():
            return "Every Roblox window is closed."
        time.sleep(0.25)
    raise core.AppError("Roblox is still running. Close it in Task Manager.")


class MultiRoblox:
    """Lets several Roblox windows stay open, for as long as this app is running.

    Roblox uses these named locks to find and close an older window. Whoever creates
    them first owns them, so this must happen before any Roblox window opens.
    """
    NAMES = ("ROBLOX_singletonMutex", "ROBLOX_singletonEvent")

    def __init__(self, names=NAMES):
        self.names = names
        self.handles: list[int] = []

    def enable(self) -> bool:
        """False if Roblox, or another multi-Roblox tool, already holds a lock."""
        if self.handles:
            return True
        for name in self.names:
            ctypes.set_last_error(0)
            handle = _kernel32.CreateMutexW(None, True, name)
            taken = ctypes.get_last_error() != 0
            if handle:
                self.handles.append(handle)
            if not handle or taken:
                self.disable()
                return False
        return True

    def disable(self) -> None:
        for handle in self.handles:
            _kernel32.CloseHandle(handle)
        self.handles = []


def check_launcher(path: str) -> str:
    path = path.strip().strip('"')
    if path and (not path.lower().endswith(".exe") or not Path(path).is_file()):
        raise core.AppError("Choose a launcher program (.exe file) that exists.")
    return path


def open_link(uri: str, launcher: str = "") -> None:
    """Open a roblox-player link with the chosen launcher, or with the normal player."""
    try:
        if launcher:
            launcher = check_launcher(launcher)
            subprocess.Popen([launcher, uri], cwd=str(Path(launcher).parent))
        elif not other_launcher_in_charge() and (program := newest_player()):
            subprocess.Popen([str(program), uri], cwd=str(program.parent))
        else:
            os.startfile(uri)
    except OSError as error:
        raise core.AppError(
            "Your custom launcher did not open. Check it in Settings." if launcher else
            "Roblox did not open. Make sure the Roblox player is installed.") from error


# ---- updates -------------------------------------------------------------

def other_launcher_in_charge() -> bool:
    """True if Windows opens Roblox links with something that is not Roblox's own player."""
    try:
        command = winreg.QueryValue(winreg.HKEY_CLASSES_ROOT, r"roblox-player\shell\open\command")
    except OSError:
        return False
    return re.search(r"\\version-[0-9a-f]+\\RobloxPlayer\w*\.exe", command, re.I) is None


def installed_players() -> dict[str, Path]:
    """Every installed player, as version folder name -> program.

    This looks at the files. The registry can still name an old copy after Roblox
    moves between a per-user and an all-users install.
    """
    found: dict[str, Path] = {}
    for variable in ("LOCALAPPDATA", "ProgramFiles(x86)", "ProgramFiles"):
        if base := os.environ.get(variable):
            for program in Path(base, "Roblox", "Versions").glob("version-*/RobloxPlayerBeta.exe"):
                found[program.parent.name.lower()] = program
    return found


def file_version(path: Path) -> tuple[int, int]:
    """The program's version as two sortable numbers, (0, 0) if unknown."""
    library = ctypes.WinDLL("version")
    size = library.GetFileVersionInfoSizeW(str(path), None)
    data = ctypes.create_string_buffer(size or 1)
    info, length = ctypes.c_void_p(), wintypes.UINT()
    if not size or not library.GetFileVersionInfoW(str(path), 0, size, data) or not library.VerQueryValueW(
            data, "\\", ctypes.byref(info), ctypes.byref(length)):
        return 0, 0
    numbers = ctypes.cast(info, ctypes.POINTER(wintypes.DWORD))
    return numbers[2], numbers[3]


def newest_player() -> Path | None:
    return max(installed_players().values(), key=file_version, default=None)


def latest_version() -> tuple[str, str]:
    """(version folder, readable version number)"""
    status, _, reply = core._send("GET", VERSION_URL)
    try:
        data = json.loads(reply)
        folder, number = data["clientVersionUpload"], str(data["version"])
    except (ValueError, KeyError, TypeError) as error:
        raise core.AppError(f"Could not read the latest Roblox version (code {status}).") from error
    if not re.fullmatch(r"version-[0-9a-f]{8,32}", str(folder)):
        raise core.AppError("Roblox sent a version this app does not understand.")
    return folder, number


def signed_by_roblox(path: Path) -> bool:
    script = ("$s = Get-AuthenticodeSignature -LiteralPath $env:CHECK_FILE; "
              "if ($s.Status -eq 'Valid') { $s.SignerCertificate.Subject }")
    # A PowerShell 7 module path would stop Windows PowerShell loading this command.
    environment = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}
    environment["CHECK_FILE"] = str(path)
    powershell = Path(os.environ["SystemRoot"], "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    try:
        result = subprocess.run([str(powershell), "-NoProfile", "-NonInteractive", "-Command", script],
                                capture_output=True, text=True, errors="replace", env=environment,
                                creationflags=_NO_WINDOW, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return False
    return re.search(r"(?:^|, )O=Roblox Corporation(?:,|$)", result.stdout.strip()) is not None


_update_lock = threading.Lock()


def prepare_for_multi(progress=lambda text: None) -> None:
    """Update before launching. Otherwise Roblox updates itself and closes the other windows."""
    try:
        folder, number = latest_version()
    except core.AppError:
        return  # no version information, so let Roblox sort itself out
    if other_launcher_in_charge() or folder in installed_players():
        return
    if is_running():
        raise core.AppError(
            f"Roblox {number} must be installed first, or it would close your other windows. "
            "Use Close all Roblox in Settings, then launch again.")
    update(progress)


def update(progress=lambda text: None) -> str:
    """Install the latest Roblox if needed. Returns a sentence saying what happened."""
    with _update_lock:
        return _update(progress)


def _wait_for_install(process, folder: str, limit: float = 900, settle: float = 20) -> None:
    """Wait until the installer exits. It can linger, so a finished install also counts."""
    deadline = time.monotonic() + limit
    while time.monotonic() < deadline:
        try:
            process.wait(timeout=1)
            return
        except subprocess.TimeoutExpired:
            if folder in installed_players():
                deadline = min(deadline, time.monotonic() + settle)
                settle = limit  # only shorten the deadline once


def _update(progress) -> str:
    if other_launcher_in_charge():
        return "Another launcher handles Roblox on this PC, so it does its own updates."
    folder, number = latest_version()
    if folder in installed_players():
        return f"Roblox is up to date ({number})."
    if is_running():
        return f"Roblox {number} is available. Use Close all Roblox in Settings, then try again."
    progress(f"Downloading Roblox {number}…")
    status, _, data = core._send("GET", INSTALLER_URL.format(folder))
    if status != 200:
        raise core.AppError(f"Could not download the Roblox update (code {status}).")
    with tempfile.TemporaryDirectory(prefix="roblox-update-", ignore_cleanup_errors=True) as temporary:
        installer = Path(temporary) / "RobloxPlayerInstaller.exe"
        installer.write_bytes(data)
        if not signed_by_roblox(installer):
            raise core.AppError("The update was not signed by Roblox, so it was not installed.")
        if is_running():  # it may have been opened during the download
            return f"Roblox {number} is available. Use Close all Roblox in Settings, then try again."
        progress(f"Installing Roblox {number}…")
        try:
            process = subprocess.Popen([str(installer)])
        except OSError as error:
            raise core.AppError("The Roblox installer did not start.") from error
        _wait_for_install(process, folder)
    if folder in installed_players():
        return f"Roblox was updated to {number}."
    return "The Roblox installer closed, but the new version is not in place yet."
