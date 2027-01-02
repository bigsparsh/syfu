"""Run the packaged app in a private local browser window."""
import argparse
import json
import os
import secrets
import shutil
import site
import socket
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from pathlib import Path

if sys.stdout is None:
    sys.stdout = sys.stderr = open(os.devnull, "w")

BASE = Path(__file__).resolve().parent
site.addsitedir(str(BASE / "vendor"))
sys.path.insert(0, str(BASE / "src"))

from platformdirs import user_data_path
from syfu import backup


def window(url, profile):
    candidates = [shutil.which(n) for n in ("microsoft-edge", "google-chrome", "chromium")]
    candidates += [Path(os.environ.get(k, "")) / path for k in ("PROGRAMFILES(X86)", "PROGRAMFILES")
                   for path in ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe")
                   if os.environ.get(k)]
    candidates.append(Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"))
    for binary in candidates:
        if binary and Path(binary).is_file():
            subprocess.Popen([binary, "--app="+url, "--user-data-dir="+str(profile),
                              "--no-first-run", "--no-default-browser-check"])
            return
    webbrowser.open(url)


def serve(sock, args, root):
    os.environ["SYFU_HOME"] = str(root)
    os.environ["PYTHON_DOTENV_DISABLED"] = "1"
    import uvicorn
    from fastapi import HTTPException, Request
    from fastapi.responses import FileResponse, RedirectResponse, Response
    from fastapi.staticfiles import StaticFiles
    from starlette.background import BackgroundTask
    from syfu.main import app
    from syfu import provider
    from syfu import google_auth, google_actions

    host = "127.0.0.1:" + str(sock.getsockname()[1])
    origin = "http://" + host
    token = secrets.token_urlsafe(32)
    entry = "/open/" + secrets.token_urlsafe(32)
    last_seen = time.monotonic()
    app.include_router(provider.router, prefix="/api")
    google_auth.active = True
    app.include_router(google_auth.router, prefix="/api")

    lifecycle = {}
    show_startup = False
    def reopen():
        nonlocal entry
        entry = "/open/" + secrets.token_urlsafe(32)
        window(origin+entry, root.parent / "browser")

    if sys.platform == "win32" and not args.headless:
        from syfu import screens
        app.include_router(screens.routes(root,reopen,lambda: quit_app(),lifecycle))

    @app.middleware("http")
    async def authorize(request: Request, call_next):
        nonlocal entry, last_seen
        if request.headers.get("host") != host or request.headers.get("origin", origin) != origin:
            return Response(status_code=403)
        if request.url.path == entry:
            entry = None
            target = "/#/dashboard/settings?section=screens" if args.screen_settings or show_startup else "/#/dashboard"
            if args.sessions:
                target = "/#/dashboard/timeline?view=sessions"
            if args.screen_context:
                target = "/#/dashboard/memory?tab=screens"
            if args.jobs:
                target = "/#/dashboard/jobs"
            if args.insights:
                target = "/#/dashboard/memory?tab=insights"
            if args.behavior:
                target = "/#/dashboard/analytics?tab=behavior"
            if args.accountability:
                target = "/#/dashboard/analytics?tab=accountability"
            response = RedirectResponse("/#/dashboard/timeline" if args.timeline else target)
            response.set_cookie("syfu", token, httponly=True, samesite="strict")
        elif request.cookies.get("syfu") != token:
            return Response(status_code=403)
        else:
            last_seen = time.monotonic()
            response = await call_next(request)
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/desktop")
    def desktop():
        pending = root / "browser.json"
        return {"screenControls": sys.platform == "win32" and not args.headless, "workspace": str(root), "restore": json.loads(pending.read_text("utf-8"))
                if pending.exists() else None}

    @app.post("/api/desktop/obsidian")
    def open_obsidian(note_id: str = ""):
        from urllib.parse import quote
        from syfu import memory
        from background.protection import checked
        name = "brain/index.md"
        if note_id:
            name = next((path for key,path,_ in memory.markdown()
                         if key == note_id and path.startswith("brain/")), None)
            if not name:
                raise HTTPException(404,"Select a Markdown note inside the shared vault.")
        path = checked(root,name)
        if not path.is_file():
            raise HTTPException(404,"Vault note unavailable.")
        uri = "obsidian://open?path="+quote(str(path),safe="")
        if not args.headless:
            try:
                if sys.platform == "win32":
                    os.startfile(uri)
                else:
                    subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open",uri])
            except OSError:
                raise HTTPException(503,"Install Obsidian and open the brain folder as a vault.") from None
        return {"opened":name}

    @app.post("/api/desktop/memory-folder")
    def open_memory_folder(note_id: str = ""):
        from syfu.memory import storage_folder

        folder = storage_folder(note_id).resolve()
        if not folder.is_relative_to(root) or not folder.is_dir():
            raise HTTPException(404, "Memory folder is unavailable.")
        if not args.headless:
            try:
                if sys.platform == "win32":
                    os.startfile(str(folder), "open")
                else:
                    command = "open" if sys.platform == "darwin" else "xdg-open"
                    subprocess.Popen([command, str(folder)])
            except OSError:
                raise HTTPException(503, "Could not open the system file manager.") from None
        return {"folder": folder.relative_to(root).as_posix()}

    @app.post("/api/desktop/restored")
    def restored():
        (root / "browser.json").unlink(missing_ok=True)

    @app.post("/api/desktop/backup")
    def download(data: dict[str, str]):
        with tempfile.NamedTemporaryFile(delete=False, suffix=".zip") as tmp:
            path = Path(tmp.name)
        try:
            backup.export(root, path, data)
            return FileResponse(path, filename="SYFU-backup.zip", background=BackgroundTask(path.unlink))
        except Exception:
            path.unlink(missing_ok=True)
            raise

    @app.post("/api/desktop/quit")
    def quit_app():
        if lifecycle:
            lifecycle["stop"]()
        server.should_exit = True

    app.mount("/", StaticFiles(directory=BASE / "web", html=True))
    server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level="warning"))
    url = origin + entry

    def open_when_ready():
        nonlocal last_seen, show_startup
        while not server.started:
            time.sleep(.1)
        last_seen = time.monotonic()
        if args.headless:
            print(url, flush=True)
        else:
            if lifecycle:
                try:
                    configured = lifecycle["startup"](args.index_screen_text)
                    show_startup = args.keep_running and not configured
                except Exception:
                    show_startup = True
            window(url, root.parent / "browser")
        keep_running = args.keep_running and bool(lifecycle)
        while not server.should_exit:
            time.sleep(5)
            if keep_running and lifecycle["tray_ready"]():
                continue
            if time.monotonic() - last_seen > 300 and not (lifecycle and lifecycle["active"]()):
                server.should_exit = True

    threading.Thread(target=open_when_ready, daemon=True).start()
    server.run(sockets=[sock])


def activate_window():
    """Bring an existing Windows desktop session to the foreground."""
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes
    ui = ctypes.WinDLL("user32")
    ui.FindWindowW.argtypes = (wintypes.LPCWSTR, wintypes.LPCWSTR)
    ui.FindWindowW.restype = wintypes.HWND
    handle = ui.FindWindowW("Chrome_WidgetWin_1", "SYFU")
    if not handle:
        return False
    hwnd = wintypes.HWND(handle)
    if ui.IsIconic(hwnd):
        ui.ShowWindow(hwnd, 9)
    ui.SetForegroundWindow(hwnd)
    return True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--home", type=Path, default=user_data_path("SYFU", appauthor=False) / "workspace")
    parser.add_argument("--port", type=int, default=48761)
    parser.add_argument("--restore", nargs="?", const="")
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--keep-running", action="store_true",
                        help="Keep scheduled jobs running in the Windows tray after the dashboard closes.")
    parser.add_argument("--screen-settings", action="store_true")
    parser.add_argument("--jobs", action="store_true")
    parser.add_argument("--insights", action="store_true")
    parser.add_argument("--behavior", action="store_true")
    parser.add_argument("--accountability", action="store_true")
    parser.add_argument("--sessions", action="store_true")
    parser.add_argument("--index-screen-text", action="store_true", help="Enable local raw OCR storage and queue existing screenshots")
    parser.add_argument("--timeline", action="store_true")
    parser.add_argument("--screen-context", action="store_true")
    args = parser.parse_args()
    root = args.home.expanduser().resolve()
    with socket.socket() as sock:
        if sys.platform == "win32":
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", args.port))
        except OSError:
            if not args.headless and args.restore is None and args.port == 48761 and activate_window():
                return
            raise SystemExit("SYFU is already running or the port is in use. Choose Open SYFU from the tray.")
        if args.restore is not None:
            source = args.restore or input("Path to trusted SYFU backup ZIP: ").strip().strip('"')
            old = backup.restore(root, source)
            print("Restored.", "Previous workspace: "+str(old) if old.exists() else "")
            return
        serve(sock, args, root)


if __name__ == "__main__":
    try:
        main()
    except BaseException as exc:
        if sys.executable.lower().endswith("pythonw.exe"):
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, str(exc), "SYFU startup", 16)
        raise
