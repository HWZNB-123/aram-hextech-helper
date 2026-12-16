import json
import os
import sys


def resource_base():
    """Directory that holds bundled data/ and assets/ (works for source and PyInstaller onefile)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return sys._MEIPASS
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def data_file():
    return os.path.join(resource_base(), "data", "companion_data.json")


def user_data_file():
    """Downloaded/updated pack lives next to the app's writable data dir."""
    d = os.path.join(app_dir(), "data")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "companion_data.json")


def _pack_rank(path):
    try:
        if not os.path.isfile(path) or os.path.getsize(path) <= 1024:
            return None
        with open(path, "r", encoding="utf-8") as f:
            meta = (json.load(f) or {}).get("meta") or {}
        return (str(meta.get("dataDate") or ""), str(meta.get("builtAt") or ""))
    except Exception:
        return None


def active_data_file():
    """Pick the newest usable pack between the downloaded one and the bundled one."""
    u = user_data_file()
    b = data_file()
    cands = []
    for p, pri in ((u, 1), (b, 0)):
        r = _pack_rank(p)
        if r:
            cands.append((r, pri, p))
    if not cands:
        return b
    cands.sort(key=lambda x: (x[0][0], x[0][1], x[1]))
    return cands[-1][2]


def asset_path(rel):
    if not rel:
        return ""
    return os.path.join(resource_base(), rel.replace("/", os.sep))


def app_dir():
    """Writable directory for settings/logs. Portable next to the exe when possible."""
    if getattr(sys, "frozen", False):
        exe_dir = os.path.dirname(sys.executable)
        if os.access(exe_dir, os.W_OK):
            d = os.path.join(exe_dir, "HextechHelper_data")
            os.makedirs(d, exist_ok=True)
            return d
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    d = os.path.join(base, "HextechHelper")
    os.makedirs(d, exist_ok=True)
    return d


def log_dir():
    d = os.path.join(app_dir(), "logs")
    os.makedirs(d, exist_ok=True)
    return d
