"""Native adapters for explicitly supported VSIX packages; never execute archive code."""
import hashlib
from pathlib import Path

SAVE_TYPING_ID = 'myide-local.save-typing'
SAVE_TYPING_SHA256 = '3706a378da9df513971d8d655b82df0dceb4918184b99e640d3f7e8c6c517460'

def native_adapter(path, ident, version):
    if ident != SAVE_TYPING_ID or version != '1.0.0':
        return None
    path = Path(path)
    if path.stat().st_size != 3758:
        return None
    return 'save-typing' if hashlib.sha256(path.read_bytes()).hexdigest() == SAVE_TYPING_SHA256 else None

def clamp_delay(value):
    try:
        return max(100, min(60000, int(value)))
    except (TypeError, ValueError, OverflowError):
        return 1000
