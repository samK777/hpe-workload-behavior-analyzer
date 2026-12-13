#!/usr/bin/env python3
"""Start the whole project with one command:  python3 start.py      (Windows: py start.py)

It installs what is missing, trains the models the first time, builds the console, starts the service and opens the browser.
Needs only Python 3.10 or newer. Docker (for tests and fixes) and Ollama (for other languages) are used when they are there.

  --no-browser   do not open the browser
  --prepare      install, train and build, then stop
  --port 8001    use another port (default 8000, or the next free one)
  --practice     show what a fix would do, but change nothing"""
import argparse
import hashlib
import json
import os
import platform
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACKEND, FRONTEND = ROOT / "backend", ROOT / "frontend"
VENV = BACKEND / ".venv"
WINDOWS, MAC = os.name == "nt", sys.platform == "darwin"
PYTHON = VENV / ("Scripts/python.exe" if WINDOWS else "bin/python")
RESTARTS = 3                                  # times in a row the service is started again when it stops by itself
STAMPS = VENV / "start.json"                  # what was installed, trained and built last time
LOCAL = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # a proxy set for the internet cannot reach this computer
OLLAMA = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")


def say(text):
    print(f"\n> {text}", flush=True)


def stop(text):
    sys.exit(f"\nCould not continue: {text}")


def run(*cmd, cwd=ROOT, why, env=None, tries=1):
    """tries: for downloads, which can fail once on a slow connection"""
    for n in range(1, tries + 1):
        if subprocess.run([str(c) for c in cmd], cwd=cwd, env=env).returncode == 0:
            return
        if n < tries:
            say(f"{why} did not work. Trying again in {5 * n} seconds ({n + 1} of {tries})")
            time.sleep(5 * n)
    stop(f"{why} failed. The reason is in the lines above." + (" Check the internet connection and start again: it continues where it stopped." if tries > 1 else ""))


def stamp(*paths):
    """changes whenever one of these files changes"""
    h = hashlib.sha256(platform.python_version().encode())
    for p in paths:
        for f in sorted(x for x in p.rglob("*") if x.is_file()) if p.is_dir() else [p]:
            h.update(f.relative_to(ROOT).as_posix().encode() + f.read_bytes())
    return h.hexdigest()[:16]


def once(name, value, there, do):
    """do() only when its inputs changed or its result is missing"""
    try:
        done = json.loads(STAMPS.read_text())
    except (OSError, ValueError):                 # the first start, or a file cut off half way: do the work again
        done = {}
    if done.get(name) == value and there:
        return
    do()
    STAMPS.write_text(json.dumps({**done, name: value}))


# ------------------------------------------------------------------ install, train, build
def install():
    if not PYTHON.exists():
        say("Creating a private Python folder (backend/.venv)")
        run(sys.executable, "-m", "venv", VENV, why="Creating the Python folder (on Debian and Ubuntu: sudo apt install python3-venv)")
    if not quiet(str(PYTHON), "-m", "pip", "--version", seconds=60):           # a folder made by another tool may lack pip
        run(PYTHON, "-m", "ensurepip", "--upgrade", why="Preparing pip (deleting backend/.venv and starting again also helps)")
    needs = BACKEND / "requirements.txt"

    def pip():
        say("Installing Python packages. The first time this takes a few minutes")
        run(PYTHON, "-m", "pip", "install", "-q", "--disable-pip-version-check", "-r", needs, why="Installing the Python packages", tries=3)
    once("packages", stamp(needs), True, pip)


def train():
    def go():
        say("Training the models on the team's data. The first time this takes a few minutes")
        run(PYTHON, "train_models.py", cwd=BACKEND, why="Training the models")
    inputs = [BACKEND / "train_models.py", BACKEND / "requirements.txt", BACKEND / "data/language",
              BACKEND / "app/services/language.py", BACKEND / "app/services/root_cause.py"]
    once("models", stamp(*inputs), (BACKEND / "models/model_meta.json").exists() and (BACKEND / "models/language.pkl").exists(), go)


def npm():
    """npm on this computer, or a private copy of Node.js installed with pip"""
    found = shutil.which("npm")
    if found and shutil.which("node"):
        v = subprocess.run(["node", "--version"], capture_output=True, text=True).stdout.strip().lstrip("v")
        parts = [int(x) for x in v.split(".")[:2] if x.isdigit()]
        if parts >= [22, 12] or (parts and parts[0] == 20 and parts >= [20, 19]):
            return [found], os.environ.copy()
    say("Node.js 22 is not on this computer, so a private copy goes into backend/.venv")
    run(PYTHON, "-m", "pip", "install", "-q", "--disable-pip-version-check", "nodejs-wheel>=22.12,<25", why="Installing Node.js", tries=3)
    return [str(PYTHON.parent / ("npm.exe" if WINDOWS else "npm"))], {**os.environ, "PATH": f"{PYTHON.parent}{os.pathsep}{os.environ['PATH']}"}


def build():
    def go():
        cmd, env = npm()
        say("Building the console")
        run(*cmd, "ci", "--no-audit", "--no-fund", cwd=FRONTEND, env=env, why="Installing the parts of the console", tries=3)
        run(*cmd, "run", "build", cwd=FRONTEND, env=env, why="Building the console")
    inputs = [FRONTEND / x for x in ("src", "public", "index.html", "package-lock.json", "vite.config.ts") if (FRONTEND / x).exists()]
    once("console", stamp(*inputs), (FRONTEND / "dist/index.html").exists(), go)


# ------------------------------------------------------------------ optional helpers
def quiet(*cmd, seconds=15):
    try:
        return subprocess.run(cmd, capture_output=True, timeout=seconds).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


DOCKER_PAGE = "https://www.docker.com/products/docker-desktop"


def windows_docker():
    """Docker Desktop on Windows, for everybody or for one user. A program that was just installed is not on the PATH of this window yet"""
    for folder in (Path(os.getenv("ProgramFiles", "C:/Program Files")) / "Docker/Docker", Path(os.getenv("LocalAppData", "")) / "Programs/DockerDesktop"):
        if (folder / "Docker Desktop.exe").exists():
            if not shutil.which("docker"):
                os.environ["PATH"] += os.pathsep + str(folder / "resources/bin")
            return folder / "Docker Desktop.exe"


def offer_docker():
    """asks once, and only when somebody can answer"""
    later = f"Everything works except the tests and fixes. To add them later: {DOCKER_PAGE}"
    if not sys.stdin.isatty():
        return say(f"Docker is not installed. {later}")

    asked = []

    def ask():
        asked.append(True)
        say("Docker Desktop is not installed. The tests and fixes need it; everything else works without it.\n"
            "  It is free for students, personal use and small companies, and large (several GB on disk).")
        try:
            answer = input("  Install it now? Your system may ask for your password. [y/N] ")
        except EOFError:
            answer = ""
        if answer.strip().lower() not in ("y", "yes"):
            return say(later)
        cmd = (["winget", "install", "--exact", "--id", "Docker.DockerDesktop", "--source", "winget"] if WINDOWS and shutil.which("winget")
               else ["brew", "install", "--cask", "docker-desktop"] if MAC and shutil.which("brew") else None)
        if cmd and subprocess.run(cmd).returncode == 0:
            return say("Docker Desktop is installed. Accept its terms in its own window. If it asks to restart the computer, do that and start this again")
        say("Its official page is opening. Install it from there, then start this again")
        webbrowser.open(DOCKER_PAGE)
    once("docker", "asked", True, ask)
    if not asked:
        say(f"Docker is not installed. {later}")


def docker():
    desktop = windows_docker() if WINDOWS else None
    if not shutil.which("docker") and not (MAC and Path("/Applications/Docker.app").exists()):
        offer_docker()
        desktop = windows_docker() if WINDOWS else None
        if not desktop and not shutil.which("docker"):
            return
    if quiet("docker", "info"):
        return
    if MAC and Path("/Applications/Docker.app").exists():
        subprocess.run(["open", "-a", "Docker"])
    elif MAC and shutil.which("colima"):
        subprocess.Popen(["colima", "start"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    elif desktop:
        subprocess.Popen([str(desktop)])
    else:
        return say("Docker is installed but not running. Start it to use the tests and fixes. Everything else works.")
    say("Docker is starting. Tests and fixes are ready in about a minute")


def ollama_models():
    try:
        with LOCAL.open(f"{OLLAMA}/api/tags", timeout=2) as r:
            return [m["name"] for m in json.load(r)["models"]]
    except (OSError, ValueError, KeyError):
        return None


def translator():
    """start Ollama and fetch Qwen in the background; returns the process to stop at the end, if any"""
    if os.getenv("TRANSLATOR", "").lower() == "off":
        return None
    exe = shutil.which("ollama")
    if not exe:
        say("Ollama is not installed, so questions work in English, Hindi and Hinglish. For more languages: https://ollama.com/download")
        return None
    server, have = None, ollama_models()
    if have is None:
        server = subprocess.Popen([exe, "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(20):
            time.sleep(0.5)
            have = ollama_models()
            if have is not None:
                break
    if have is not None and not any(m.startswith("qwen") for m in have):
        code = "import psutil; print(psutil.virtual_memory().total)"
        gb = int(subprocess.run([str(PYTHON), "-c", code], capture_output=True, text=True).stdout or 0) / 1e9
        model, size = ("qwen2.5:7b", "4.7 GB") if gb > 15 else ("qwen2.5:3b", "1.9 GB") if gb > 7 else ("qwen2.5:1.5b", "1 GB")
        say(f"Downloading the translator ({model}, {size}) in the background. English works already")

        def pull():
            ok = subprocess.run([exe, "pull", model], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
            say("The translator is ready. You can now ask in other languages" if ok else f"The translator could not be downloaded. Try later: ollama pull {model}")
        threading.Thread(target=pull, daemon=True).start()
    return server


# ------------------------------------------------------------------ the service
def ours(port):
    try:
        with LOCAL.open(f"http://127.0.0.1:{port}/openapi.json", timeout=2) as r:
            return json.load(r)["info"]["title"] == "HPE Workload Analyser"
    except (OSError, ValueError, KeyError):
        return False


def free(port):
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--prepare", action="store_true")
    ap.add_argument("--practice", action="store_true")
    ap.add_argument("--port", type=int, default=8000)
    a = ap.parse_args()
    if not 1 <= a.port <= 65000:
        stop("--port must be a number from 1 to 65000")
    if sys.version_info < (3, 10):
        stop(f"Python 3.10 or newer is needed, this is {platform.python_version()}. Get it from https://www.python.org/downloads")

    install()
    train()
    build()
    if a.prepare:
        return say("Ready. Start it with: python3 start.py")

    if ours(a.port):
        say(f"It is already running: http://localhost:{a.port}")
        return None if a.no_browser else webbrowser.open(f"http://localhost:{a.port}")
    port = next((p for p in range(a.port, a.port + 20) if free(p)), None) or stop(f"no free port from {a.port}")

    docker()
    helper = translator()
    env = {"PREPARE_TESTS": "true", **os.environ}
    # a fix still needs a click, and only ever touches the test containers this program started itself
    saved = (BACKEND / ".env").read_text(encoding="utf-8") if (BACKEND / ".env").exists() else ""
    if a.practice:
        env["AUTO_APPLY"] = "false"
    elif "AUTO_APPLY" not in env and not any(line.strip().startswith("AUTO_APPLY=") for line in saved.splitlines()):
        env["AUTO_APPLY"] = "true"
    service, opened, n = None, a.no_browser, 0
    try:
        while n <= RESTARTS:
            service = subprocess.Popen([str(PYTHON), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"],
                                       cwd=BACKEND, env=env)
            began, told = time.time(), False
            while not ours(port):
                if service.poll() is not None:
                    stop("the service did not start. The reason is in the lines above. If it names a model file, delete the folder backend/models and start again.")
                if time.time() - began > 60 and not told:
                    told = True
                    say("Still starting. On a slow or busy computer this can take a few minutes")
                time.sleep(0.5)
            say(f"Ready: http://localhost:{port}     (press Ctrl+C here to stop)")
            if not opened:
                opened = webbrowser.open(f"http://localhost:{port}") or True
            service.wait()
            if ours(port):                                        # started twice at nearly the same time: the other one runs
                return say(f"It is already running in another window: http://localhost:{port}")
            n = n + 1 if time.time() - began < 600 else 1          # it ran well for a while: count from the start
            if n <= RESTARTS:
                say(f"The service stopped by itself. Starting it again ({n} of {RESTARTS}). The page connects again without help")
        stop("the service keeps stopping. The reason is in the lines above.")
    except KeyboardInterrupt:
        say("Stopping")
    finally:
        for p in (service, helper):
            if p and p.poll() is None:
                p.terminate()
                try:
                    p.wait(10)
                except subprocess.TimeoutExpired:
                    p.kill()


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, signal.default_int_handler)          # a normal "stop" ends the service too
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("\nStopped")
    except OSError as e:                          # no space, no permission, a file held open by another program
        stop(f"{e.strerror or e}{f' ({e.filename})' if e.filename else ''}. Check free disk space and that this folder may be written to, then start again.")
