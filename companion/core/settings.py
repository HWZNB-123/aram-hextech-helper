import json
import os
from core import paths

DEFAULTS = {
    "overlay_pos": "left",
    "opacity": 0.94,
    "auto_scan": True,
    "scan_interval": 0.6,
    "lol_path": "",
    "scale": 1.0,
    "update_manifest_url": "",
    "auto_update": True,
    "hotkeys": {"scan": "f6", "toggle_auto": "f7", "toggle_overlay": "f8", "toggle_fold": "f5",
                "pick1": "f9", "pick2": "f10", "pick3": "f11", "control": "f12"},
    "auto_fold": True,
    "simple_mode": False,
    "overlay_nx": None,
    "overlay_ny": None,
    "settings_version": 2,
}


class Settings:
    def __init__(self):
        self.path = os.path.join(paths.app_dir(), "settings.json")
        self.data = dict(DEFAULTS)
        loaded = {}
        try:
            if os.path.isfile(self.path):
                loaded = json.load(open(self.path, "r", encoding="utf-8"))
                if isinstance(loaded, dict):
                    self.data.update(loaded)
        except Exception:
            loaded = {}
        # migrate legacy default scan interval (2.0s) to the faster 0.6s gate
        try:
            if isinstance(loaded, dict) and int(loaded.get("settings_version", 1) or 1) < 2:
                if float(self.data.get("scan_interval", 2.0) or 2.0) >= 1.9:
                    self.data["scan_interval"] = 0.6
                self.data["settings_version"] = 2
                self.save()
        except Exception:
            pass

    def get(self, k, default=None):
        return self.data.get(k, DEFAULTS.get(k, default))

    def set(self, k, v):
        self.data[k] = v
        self.save()

    def save(self):
        try:
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=2)
        except Exception:
            pass
