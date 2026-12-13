"""Installing and opening Docker for the person, after they pressed the button. start.py uses this file too, before any package is
installed, so it only needs Python itself. Nothing here takes input from outside: the commands are fixed."""
import os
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


def _desktop():
    """Docker Desktop on Windows, for everybody or for one user"""
    places = [Path(os.getenv("ProgramFiles", "C:/Program Files")) / "Docker/Docker", Path(os.getenv("LocalAppData", "C:/")) / "Programs/DockerDesktop"]
    return next((p for p in places if WINDOWS and (p / "Docker Desktop.exe").exists()), None)


def installed():
    found = _desktop()
    if found and not shutil.which("docker"):  # just installed: this program does not have the new folder on its PATH yet
        os.environ["PATH"] += os.pathsep + str(found / "resources/bin")
    return bool(shutil.which("docker") or found or (MAC and MAC_APP.exists()))


def installer():
    """the system's own way to install it, or None: then the person uses the official page"""
    if WINDOWS and shutil.which("winget"):
        return ["winget", "install", "--exact", "--id", "Docker.DockerDesktop", "--source", "winget",
                "--accept-source-agreements", "--accept-package-agreements", "--disable-interactivity"]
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
    """installs Docker when it is missing, opens it and waits for it: {"installed", "ready"}"""
    with _one:                                # pressed twice: the second one finds it done
        if not installed():
            command = installer()
            try:
                if command:
                    subprocess.run(command, stdin=subprocess.DEVNULL, timeout=INSTALL_S)
            except (OSError, subprocess.TimeoutExpired):
                pass
            if not installed():
                return {"installed": False, "ready": False}
        if not answers() and (opening := turn_on()):
            until = time.time() + READY_S
            while not answers() and time.time() < until and not opening.poll():        # poll: above 0 when opening it failed
                time.sleep(2)
        return {"installed": True, "ready": answers()}
