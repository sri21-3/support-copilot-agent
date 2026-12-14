from pathlib import Path
import subprocess
import sys
import time
from urllib.request import urlopen
import webbrowser

PROJECT_ROOT = Path(__file__).resolve().parent.parent
BACKEND_URL = "http://127.0.0.1:8000"
HEALTH_URL = f"{BACKEND_URL}/api/health"


def _find_python_executable() -> str:
    """Prefer the project's .venv Python even if launched from system/Anaconda Python."""
    candidates = [
        PROJECT_ROOT / ".venv" / "Scripts" / "python.exe",
        PROJECT_ROOT.parent / "Scripts" / "python.exe",
        PROJECT_ROOT.parent.parent / "Scripts" / "python.exe",
    ]
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    return sys.executable


def _is_backend_running() -> bool:
    try:
        with urlopen(HEALTH_URL, timeout=1) as resp:
            return resp.status == 200
    except Exception:
        return False


def launch(open_browser: bool = True) -> None:
    """Ensure the FastAPI backend is running, then open the futuristic frontend."""
    backend_proc = None

    if not _is_backend_running():
        py_exe = _find_python_executable()
        print(f"Starting Support Copilot backend automatically using {py_exe}...")
        backend_proc = subprocess.Popen(
            [py_exe, "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", "8000"],
            cwd=str(PROJECT_ROOT),
        )
        for _ in range(40):
            if _is_backend_running():
                break
            time.sleep(0.5)

    print(f"Support Copilot is live at {BACKEND_URL}")
    if open_browser:
        webbrowser.open(BACKEND_URL)

    if backend_proc is not None:
        try:
            backend_proc.wait()
        except KeyboardInterrupt:
            backend_proc.terminate()


if __name__ == "__main__":
    launch(open_browser=True)
