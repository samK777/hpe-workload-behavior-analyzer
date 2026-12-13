"""Installing and opening Docker for the person, after they pressed the button. start.py uses this file too, before any package is
installed, so it only needs Python itself. Nothing here takes input from outside: the commands are fixed."""
import base64
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

PAGE = "https://www.docker.com/products/docker-desktop"
WINDOWS, MAC = os.name == "nt", sys.platform == "darwin"
MAC_APP = Path("/Applications/Docker.app")
INSTALL_S, READY_S = 1800, 300                # a slow connection; the first opening, with Docker's terms to accept
_one = threading.Lock()
_ready = False                                # Windows has what Docker runs on: found once, it stays
_restart = False                              # Windows has to restart once before Docker can work
QUIET = {"stdin": subprocess.DEVNULL, "capture_output": True, "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}

# Docker Desktop runs on WSL, which many Windows computers do not have yet. Adding it needs one administrator permission.
ADD_WSL = """
Write-Host 'Adding the part of Windows that Docker needs (WSL). This window closes by itself.'
dism.exe /online /enable-feature /featurename:VirtualMachinePlatform /all /norestart
$restart = $LASTEXITCODE -eq 3010
$null | wsl.exe --install --no-distribution --web-download
if ($LASTEXITCODE) { $null | wsl.exe --install --no-distribution }
$null | wsl.exe --update --web-download
if ($LASTEXITCODE) { $null | wsl.exe --update }
if ($restart) { exit 3010 }
exit 0
"""


def _desktop():
    """Docker Desktop on Windows, for everybody or for one user"""
    places = [Path(os.getenv("ProgramFiles", "C:/Program Files")) / "Docker/Docker", Path(os.getenv("LocalAppData", "C:/")) / "Programs/DockerDesktop"]
    return next((p for p in places if WINDOWS and (p / "Docker Desktop.exe").exists()), None)


def installed():
    found = _desktop()
    if found and not shutil.which("docker"):  # just installed: this program does not have the new folder on its PATH yet
        os.environ["PATH"] += os.pathsep + str(found / "resources/bin")
    return bool(shutil.which("docker") or found or (MAC and MAC_APP.exists()))


def _ok(*command, seconds=20):
    try:
        return subprocess.run(command, timeout=seconds, **QUIET).returncode == 0
    except (OSError, subprocess.TimeoutExpired):      # without WSL, Windows may wait for a key instead of answering
        return False


def _virtual_machines():
    """is the Windows feature "Virtual Machine Platform" on"""
    return _ok("powershell", "-NoProfile", "-Command", "if ((Get-CimInstance Win32_OptionalFeature -Filter "
               "\"Name='VirtualMachinePlatform'\").InstallState -ne 1) { exit 1 }", seconds=60)


def _without_wsl():
    """somebody chose Docker's other engine (Hyper-V), which does not need WSL"""
    try:
        text = (Path(os.getenv("AppData", "C:/")) / "Docker/settings-store.json").read_text(encoding="utf-8")
    except (OSError, ValueError):
        return False
    return bool(re.search(r'"WslEngineEnabled"\s*:\s*false', text, re.I))


def windows_ready():
    """has Windows the parts that Docker runs on? Always yes on other systems"""
    global _ready
    if not WINDOWS or _ready or _without_wsl():
        return True
    wsl = (Path(os.getenv("ProgramFiles", "C:/Program Files")) / "WSL/wsl.exe").exists() or _ok("wsl.exe", "--version")
    _ready = wsl and _virtual_machines()
    return _ready


def _prepare_windows():
    """adds them, after Windows itself asked for permission. True: Windows has to restart"""
    was_on = _virtual_machines()
    script = base64.b64encode(ADD_WSL.encode("utf-16-le")).decode()
    code = None
    try:
        code = subprocess.run(["powershell", "-NoProfile", "-Command", "try { $p = Start-Process powershell -Verb RunAs -Wait -PassThru "
                               f"-ArgumentList '-NoProfile','-EncodedCommand','{script}'; exit $p.ExitCode }} catch {{ exit 1 }}"],
                              timeout=INSTALL_S, **QUIET).returncode
    except (OSError, subprocess.TimeoutExpired):
        pass
    return code == 3010 or (not was_on and _virtual_machines())


def _open_after_restart():
    """Windows opens this app once by itself after the restart, so that nobody has to remember where they were"""
    start = Path(__file__).resolve().parents[3] / "start.bat"
    try:
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\RunOnce") as key:
            winreg.SetValueEx(key, "WorkloadBehaviorAnalyzer", 0, winreg.REG_SZ, f'cmd /c start "" "{start}"')
    except (ImportError, OSError):
        pass                                  # the icon on the desktop does the same


def busy():
    """is Docker being installed or opened right now"""
    return _one.locked()


def needs_restart():
    return _restart


def installer():
    """the system's own way to install it, or None: then the person uses the official page"""
    if WINDOWS and shutil.which("winget"):
        return ["winget", "install", "--exact", "--id", "Docker.DockerDesktop", "--source", "winget",
                "--accept-source-agreements", "--accept-package-agreements", "--disable-interactivity",
                "--override", "install --quiet --accept-license --backend=wsl-2"]      # the person accepted the terms before this
    brew = MAC and shutil.which("brew")
    return [brew, "install", "colima", "docker"] if brew else None     # the small open-source version: no password, no window


def answers():
    try:
        return subprocess.run(["docker", "info"], capture_output=True, timeout=15).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def turn_on():
    """opens Docker and returns the process that does it, or None when this program does not know how"""
    quiet = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if MAC and MAC_APP.exists():
        return subprocess.Popen(["open", "-a", "Docker"], **quiet)
    if MAC and shutil.which("colima"):
        return subprocess.Popen(["colima", "start"], **quiet)
    if found := _desktop():
        return subprocess.Popen([str(found / "Docker Desktop.exe")], **quiet)
    return None


def set_up():
    """installs what is missing, opens Docker and waits for it: {"installed", "ready"}, and on Windows sometimes "restart" (needed once)
    or "refused" (Windows did not get permission)"""
    global _restart
    with _one:                                # pressed twice: the second one finds it done
        if answers():
            return {"installed": True, "ready": True}
        if not _restart and not windows_ready():
            _restart = _prepare_windows()
            if not _restart and not windows_ready():
                return {"installed": installed(), "ready": False, "refused": True}
        if not installed():
            command = installer()
            try:
                if command:
                    subprocess.run(command, stdin=subprocess.DEVNULL, timeout=INSTALL_S)
            except (OSError, subprocess.TimeoutExpired):
                pass
            if not installed():
                return {"installed": False, "ready": False}
        if _restart:                          # one restart for everything; Docker cannot start before it
            _open_after_restart()
            return {"installed": True, "ready": False, "restart": True}
        if not answers() and (opening := turn_on()):
            until = time.time() + READY_S
            while not answers() and time.time() < until and not opening.poll():        # poll: above 0 when opening it failed
                time.sleep(2)
        return {"installed": True, "ready": answers()}
