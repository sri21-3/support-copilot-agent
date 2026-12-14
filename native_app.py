"""Native Windows 11 launcher for Support Copilot.

Opens a native WebView2 window immediately (with a loading screen), boots the
FastAPI backend in the background on a free local port, then loads the
futuristic frontend. Falls back to Microsoft Edge app mode, then the default
browser, if pywebview / WebView2 is unavailable.

Run:  python native_app.py
"""
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import threading
import time
from urllib.request import urlopen
import webbrowser

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

APP_TITLE = "Support Copilot — Neural IT Command Center"
HOST = "127.0.0.1"
BACKEND_TIMEOUT_SECONDS = 180

LOADING_HTML = """
<!DOCTYPE html><html><head><meta charset="utf-8"><style>
  html,body{margin:0;height:100%;background:#060913;color:#e2e8f0;
    font-family:"Segoe UI",system-ui,sans-serif;display:flex;align-items:center;justify-content:center}
  .wrap{text-align:center}
  .ring{width:64px;height:64px;margin:0 auto 22px;border-radius:50%;
    border:3px solid rgba(34,211,238,.15);border-top-color:#22d3ee;animation:spin 1s linear infinite;
    box-shadow:0 0 24px rgba(34,211,238,.25)}
  h1{font-size:15px;letter-spacing:.14em;margin:0 0 6px;font-weight:800}
  p{font-size:12px;color:#94a3b8;letter-spacing:.06em;margin:0}
  @keyframes spin{to{transform:rotate(360deg)}}
</style></head><body><div class="wrap">
  <div class="ring"></div><h1>SUPPORT COPILOT</h1><p id="msg">Booting neural IT engine…</p>
</div></body></html>
"""

ERROR_HTML = """
<!DOCTYPE html><html><head><meta charset="utf-8"><style>
  html,body{margin:0;height:100%;background:#060913;color:#e2e8f0;
    font-family:"Segoe UI",system-ui,sans-serif;display:flex;align-items:center;justify-content:center}
  .card{max-width:520px;padding:28px;border:1px solid rgba(239,68,68,.4);border-radius:16px;background:rgba(15,23,42,.8)}
  h1{font-size:16px;color:#f87171;margin:0 0 10px} p{font-size:13px;color:#94a3b8;line-height:1.5}
  code{color:#22d3ee}
</style></head><body><div class="card">
  <h1>Backend failed to start</h1>
  <p>{detail}</p>
  <p>Make sure the project dependencies are installed: <code>pip install -r requirements.txt</code></p>
</div></body></html>
"""


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((HOST, 0))
        return s.getsockname()[1]


def _is_healthy(base_url: str) -> bool:
    try:
        with urlopen(f"{base_url}/api/health", timeout=1) as resp:
            return resp.status == 200
    except Exception:
        return False


class BackendRunner:
    """Imports and runs the FastAPI backend in a background thread."""

    def __init__(self, port: int) -> None:
        self.port = port
        self.base_url = f"http://{HOST}:{port}"
        self.server = None
        self.error: str | None = None

    def start(self) -> None:
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self) -> None:
        try:
            import uvicorn

            from backend.main import app

            config = uvicorn.Config(
                app,
                host=HOST,
                port=self.port,
                log_level="warning",
                log_config=None,
                use_colors=False,
            )
            self.server = uvicorn.Server(config)
            self.server.run()
        except Exception as exc:
            self.error = f"{type(exc).__name__}: {exc}"

    def wait_until_ready(self, timeout: float = BACKEND_TIMEOUT_SECONDS) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.error:
                return False
            if _is_healthy(self.base_url):
                return True
            time.sleep(0.4)
        if not self.error:
            self.error = f"Timed out after {int(timeout)} seconds."
        return False

    def stop(self) -> None:
        if self.server is not None:
            self.server.should_exit = True


def _find_edge() -> str | None:
    for c in (
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
    ):
        if c.exists():
            return str(c)
    return shutil.which("msedge")


def _run_native_window(backend: BackendRunner) -> bool:
    """Show a native WebView2 window. Blocks until closed. Returns False if unavailable."""
    try:
        import webview
    except Exception:
        return False

    def _boot(window) -> None:
        if backend.wait_until_ready():
            window.load_url(backend.base_url)
        else:
            window.load_html(ERROR_HTML.replace("{detail}", backend.error or "Unknown error."))

    try:
        window = webview.create_window(
            APP_TITLE,
            html=LOADING_HTML,
            width=1280,
            height=820,
            min_size=(960, 640),
            background_color="#060913",
        )
        webview.start(_boot, window, gui="edgechromium")
        return True
    except Exception as exc:
        print(f"Native WebView2 window unavailable ({exc}); falling back to Edge app mode.")
        return False


def main() -> None:
    backend = BackendRunner(_free_port())
    backend.start()

    if _run_native_window(backend):
        backend.stop()
        return

    # Fallback: Edge app-mode window (still looks like a native app), then default browser.
    print("Starting backend...")
    if not backend.wait_until_ready():
        print(f"Backend failed to start: {backend.error}")
        sys.exit(1)

    edge = _find_edge()
    if edge:
        subprocess.Popen([edge, f"--app={backend.base_url}", "--window-size=1280,820"])
    else:
        webbrowser.open(backend.base_url)

    print(f"Support Copilot running at {backend.base_url} — press Ctrl+C to stop.")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        backend.stop()


if __name__ == "__main__":
    main()
