"""CARA desktop app: double-click the CARA icon (made by desktop/install.ps1) and CARA opens in its own window.

What it does, all on this laptop:
  1. shows a small "Starting CARA..." window;
  2. rebuilds the interface if its source changed since the last build (needs Node.js; skipped otherwise);
  3. starts the CARA API (port 8000) and Ollama / Llama 3 if they are not already running;
  4. serves the built interface on http://localhost:5180 (only reachable from this laptop);
  5. opens it in a Microsoft Edge app window (no address bar, its own icon in the taskbar). Edge is used on purpose:
     its built-in speech recognition is what CARA listens with, so no extra speech software is needed;
  6. when the CARA window is closed, stops what it started.

Internet is still needed for sign-in (Supabase), YouTube, and Edge's speech recognition.
Logs: %LOCALAPPDATA%\\CARA\\logs
"""

from __future__ import annotations

import functools
import http.server
import logging
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
DIST = FRONTEND / "dist"
APP_PORT = 5180
API = "http://127.0.0.1:8000"
OLLAMA = "http://127.0.0.1:11434"
DATA = Path(os.environ.get("LOCALAPPDATA", str(ROOT))) / "CARA"
LOGS = DATA / "logs"
NO_WINDOW = 0x08000000 if os.name == "nt" else 0           # CREATE_NO_WINDOW: no console windows pop up
EDGE_PATHS = [Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe",
              Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Microsoft/Edge/Application/msedge.exe",
              Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft/Edge/Application/msedge.exe"]

LOGS.mkdir(parents=True, exist_ok=True)
logging.basicConfig(filename=LOGS / "launcher.log", level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("cara.desktop")


def is_up(url: str, timeout: float = 1.5) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status < 500
    except Exception:
        return False


def wait_for(url: str, seconds: float) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if is_up(url):
            return True
        time.sleep(0.5)
    return False


def python_exe() -> str:
    """python.exe next to pythonw.exe (the shortcut runs this file with pythonw, which has no console)."""
    exe = Path(sys.executable)
    candidate = exe.with_name("python.exe")
    return str(candidate if candidate.exists() else exe)


# ---------------------------------------------------------------- the interface (built files, single-page app)
class SpaHandler(http.server.SimpleHTTPRequestHandler):
    """Serves frontend/dist; any unknown path without a file extension gets index.html (client-side routes)."""

    def send_head(self):
        path = self.translate_path(self.path)
        if not os.path.exists(path) and "." not in Path(self.path.split("?")[0]).name:
            self.path = "/index.html"
        return super().send_head()

    def end_headers(self):
        if self.path.endswith(".html") or self.path == "/":
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def log_message(self, *args):
        pass


def newest_source_time() -> float:
    newest = 0.0
    for base in (FRONTEND / "src", FRONTEND / "public"):
        for p in base.rglob("*"):
            if p.is_file():
                newest = max(newest, p.stat().st_mtime)
    for f in ("index.html", "package.json", "vite.config.js", "tailwind.config.js"):
        p = FRONTEND / f
        if p.exists():
            newest = max(newest, p.stat().st_mtime)
    return newest


def build_if_needed(status) -> None:
    index = DIST / "index.html"
    if index.exists() and index.stat().st_mtime >= newest_source_time():
        return
    npm = shutil.which("npm.cmd") or shutil.which("npm")
    if not npm:
        if index.exists():
            log.warning("interface source changed but Node.js is not installed; using the existing build")
            return
        raise RuntimeError("The CARA interface has not been built and Node.js is not installed. Run desktop\\install.ps1.")
    status("Updating the CARA interface…")
    with open(LOGS / "build.log", "w", encoding="utf-8") as out:
        r = subprocess.run([npm, "run", "build"], cwd=FRONTEND, stdout=out, stderr=subprocess.STDOUT,
                           creationflags=NO_WINDOW)
    if r.returncode != 0:
        raise RuntimeError(f"Building the interface failed (see {LOGS / 'build.log'}).")


# ---------------------------------------------------------------- services
class Services:
    def __init__(self):
        self.started: list[tuple[str, subprocess.Popen]] = []
        self.server: http.server.ThreadingHTTPServer | None = None

    def start_api(self, status) -> None:
        if is_up(f"{API}/health"):
            log.info("API already running")
            return
        status("Starting the CARA engine (models)…")
        out = open(LOGS / "backend.log", "a", encoding="utf-8")
        p = subprocess.Popen([python_exe(), "-m", "uvicorn", "app.main:app", "--app-dir", "backend",
                              "--host", "127.0.0.1", "--port", "8000"],
                             cwd=ROOT, stdout=out, stderr=subprocess.STDOUT, creationflags=NO_WINDOW)
        self.started.append(("api", p))
        if not wait_for(f"{API}/health", 120):
            raise RuntimeError(f"The CARA engine did not start (see {LOGS / 'backend.log'}).")

    def start_ollama(self, status) -> None:
        if is_up(f"{OLLAMA}/api/tags"):
            return
        exe = shutil.which("ollama") or str(Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Ollama/ollama.exe")
        if not Path(exe).exists() and not shutil.which("ollama"):
            log.warning("Ollama not found: CARA will use its fixed wording instead of Llama 3")
            return
        status("Starting Llama 3 (Ollama)…")
        out = open(LOGS / "ollama.log", "a", encoding="utf-8")
        p = subprocess.Popen([exe, "serve"], stdout=out, stderr=subprocess.STDOUT, creationflags=NO_WINDOW)
        self.started.append(("ollama", p))
        if not wait_for(f"{OLLAMA}/api/tags", 30):
            log.warning("Ollama did not answer; CARA will use its fixed wording")

    def serve_interface(self) -> None:
        handler = functools.partial(SpaHandler, directory=str(DIST))
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", APP_PORT), handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self) -> None:
        if self.server:
            self.server.shutdown()
        for name, p in reversed(self.started):
            log.info("stopping %s", name)
            p.terminate()
            try:
                p.wait(10)
            except subprocess.TimeoutExpired:
                p.kill()


def find_edge() -> str:
    for p in EDGE_PATHS:
        if p.exists():
            return str(p)
    found = shutil.which("msedge")
    if found:
        return found
    raise RuntimeError("Microsoft Edge was not found. CARA's window and voice use Edge.")


def open_window(edge: str) -> subprocess.Popen:
    profile = DATA / "edge-profile"        # CARA's own profile: remembers the sign-in and the microphone permission
    # "localhost", not "127.0.0.1": YouTube refuses to play most record-label videos (official music videos, the
    # "Artist - Topic" tracks) in a page opened by a bare IP address (player error 150), but plays them on localhost.
    # Both names are this laptop; the server still listens only on this laptop.
    return subprocess.Popen([edge, f"--app=http://localhost:{APP_PORT}/", f"--user-data-dir={profile}",
                             "--no-first-run", "--no-default-browser-check", "--window-size=1440,900",
                             "--autoplay-policy=no-user-gesture-required"])


# ---------------------------------------------------------------- splash window + main
def main() -> int:
    edge = None
    try:
        edge = find_edge()
    except RuntimeError as e:
        return fail(str(e))

    # Already running (CARA was opened twice): just open another window.
    if is_up(f"http://127.0.0.1:{APP_PORT}/"):
        log.info("CARA already running: opening a window")
        open_window(edge)
        return 0

    services = Services()
    state = {"error": None, "done": False, "text": "Starting CARA…"}

    def status(text):
        state["text"] = text
        log.info(text)

    def start():
        try:
            build_if_needed(status)
            services.start_ollama(status)
            services.start_api(status)
            services.serve_interface()
            status("Opening CARA…")
        except Exception as e:                         # shown to the driver in plain words
            log.exception("start-up failed")
            state["error"] = str(e)
        state["done"] = True

    threading.Thread(target=start, daemon=True).start()
    splash(state)
    if state["error"]:
        services.stop()
        return fail(state["error"])

    window = open_window(edge)
    log.info("CARA window open")
    window.wait()
    log.info("CARA window closed: shutting down")
    services.stop()
    return 0


def splash(state) -> None:
    try:
        import tkinter as tk
    except ImportError:
        while not state["done"]:
            time.sleep(0.2)
        return
    root = tk.Tk()
    root.overrideredirect(True)
    w, h = 380, 150
    root.geometry(f"{w}x{h}+{(root.winfo_screenwidth() - w) // 2}+{(root.winfo_screenheight() - h) // 2}")
    root.configure(bg="#0F131B")
    tk.Label(root, text="CARA", fg="#00D4FF", bg="#0F131B", font=("Segoe UI", 26, "bold")).pack(pady=(22, 0))
    label = tk.Label(root, text=state["text"], fg="#C7CCD6", bg="#0F131B", font=("Segoe UI", 10))
    label.pack(pady=(8, 0))
    icon = Path(__file__).with_name("cara.ico")
    if icon.exists():
        try:
            root.iconbitmap(str(icon))
        except Exception:
            pass

    def tick():
        label.configure(text=state["text"])
        if state["done"]:
            root.destroy()
        else:
            root.after(200, tick)

    tick()
    root.mainloop()


def fail(message: str) -> int:
    log.error(message)
    try:
        import tkinter as tk
        from tkinter import messagebox
        tk.Tk().withdraw()
        messagebox.showerror("CARA could not start", f"{message}\n\nDetails: {LOGS}")
    except Exception:
        try:  # no tkinter: plain Windows message box
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, f"{message}\n\nDetails: {LOGS}", "CARA could not start", 0x10)
        except Exception:
            print(message, file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
