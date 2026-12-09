import sys
import shutil
from pathlib import Path

def app_root():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent

def python_executable():
    if not getattr(sys, "frozen", False):
        return sys.executable

    local = app_root() / ".venv" / "Scripts" / "python.exe"

    if local.exists():
        return str(local)

    python = shutil.which("python.exe")

    if python:
        return python

    raise RuntimeError("Python não encontrado.")
