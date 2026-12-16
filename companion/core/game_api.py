"""Local game interfaces (read-only): LCU client API and Live Client Data API."""
import base64
import glob
import json
import os
import re
import ssl
import threading
import time
import urllib.request

import psutil

_CTX = ssl._create_unverified_context()
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                      urllib.request.HTTPSHandler(context=_CTX))


def http_json(url, headers=None, timeout=1.2):
    req = urllib.request.Request(url, headers=headers or {})
    with _OPENER.open(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "ignore"))


# ---------------- Live Client Data (in-game) ----------------
LIVE_BASE = "https://127.0.0.1:2999/liveclientdata"


def fetch_live():
    d = None
    try:
        d = http_json(LIVE_BASE + "/allgamedata", timeout=1.3)
    except Exception:
        # fallback: some setups expose only the smaller endpoints
        try:
            players = http_json(LIVE_BASE + "/playerlist", timeout=1.3)
            ap = http_json(LIVE_BASE + "/activeplayer", timeout=1.3)
            if isinstance(players, list) and players:
                d = {"activePlayer": ap or {}, "allPlayers": players, "gameData": {}}
        except Exception:
            return None
    if not isinstance(d, dict):
        return None
    ap = d.get("activePlayer") or {}
    players = d.get("allPlayers") or []
    keys = {ap.get("summonerName"), ap.get("riotIdGameName"), ap.get("riotId")}
    keys.discard(None)
    me = None
    for p in players:
        if p.get("summonerName") in keys or p.get("riotIdGameName") in keys:
            me = p
            break
    if me is None and players:
        me = next((p for p in players if not p.get("isBot")), players[0])
    gd = d.get("gameData") or {}
    items = []
    for it in (me or {}).get("items") or []:
        try:
            iv = int(it)
        except (TypeError, ValueError):
            continue
        if iv:
            items.append(iv)
    team = (me or {}).get("team")
    enemies = []
    if team:
        for p in players:
            if p is me:
                continue
            if p.get("team") and p.get("team") != team:
                cn = p.get("championName") or p.get("rawChampionName")
                if cn:
                    enemies.append(cn)
    return {
        "championName": (me or {}).get("championName"),
        "rawChampionName": (me or {}).get("rawChampionName"),
        "gameTime": gd.get("gameTime"),
        "gameMode": gd.get("gameMode"),
        "mapName": gd.get("mapName"),
        "level": ap.get("level"),
        "gold": ap.get("currentGold"),
        "items": items,
        "enemies": enemies,
    }


# ---------------- LCU client API (champ select / lobby) ----------------
def _candidate_dirs(extra_path=""):
    dirs = []
    for proc in psutil.process_iter(["name", "exe"]):
        try:
            name = (proc.info.get("name") or "").lower()
            if name in ("leagueclientux.exe", "leagueclient.exe", "league of legends.exe"):
                exe = proc.info.get("exe") or ""
                d = os.path.dirname(exe)
                for _ in range(4):
                    if d and d not in dirs:
                        dirs.append(d)
                    nd = os.path.dirname(d)
                    if nd == d:
                        break
                    d = nd
        except Exception:
            continue
    if extra_path and os.path.isdir(extra_path):
        dirs.insert(0, extra_path)
    for p in (r"C:\Program Files\Tencent\英雄联盟", r"C:\Program Files (x86)\Tencent\英雄联盟",
              r"C:\WeGameApps\英雄联盟", r"D:\WeGameApps\英雄联盟",
              r"C:\Riot Games\League of Legends", r"C:\Program Files\Riot Games\League of Legends"):
        if os.path.isdir(p) and p not in dirs:
            dirs.append(p)
    return dirs


def find_lcu_auth(extra_path=""):
    """Return (port, password) for the local League client API, or None."""
    for d in _candidate_dirs(extra_path):
        lf = os.path.join(d, "lockfile")
        if os.path.isfile(lf):
            try:
                raw = open(lf, "r", encoding="utf-8", errors="ignore").read().strip()
                if raw:
                    parts = raw.split(":")
                    if len(parts) >= 4 and parts[2].isdigit():
                        return int(parts[2]), parts[3]
            except Exception:
                pass
    # fallback: parse newest client log
    for d in _candidate_dirs(extra_path):
        logs = glob.glob(os.path.join(d, "**", "Logs", "LeagueClient Logs", "*_LeagueClientUx.log"), recursive=True)
        if not logs:
            continue
        try:
            latest = max(logs, key=os.path.getmtime)
            txt = open(latest, "r", encoding="utf-8", errors="ignore").read()
            port = re.search(r"--app-port=(\d+)", txt)
            tok = re.search(r"--remoting-auth-token=([\w\-]+)", txt)
            if port and tok:
                return int(port.group(1)), tok.group(1)
        except Exception:
            pass
    return None


def _lcu_get(auth, path, timeout=1.2):
    token = base64.b64encode(("riot:" + auth[1]).encode()).decode()
    return http_json("https://127.0.0.1:%d%s" % (auth[0], path),
                     headers={"Authorization": "Basic " + token, "Accept": "application/json"},
                     timeout=timeout)


def fetch_lcu(extra_path=""):
    auth = find_lcu_auth(extra_path)
    if not auth:
        return {"connected": False}
    try:
        session = _lcu_get(auth, "/lol-gameflow/v1/session")
    except Exception:
        return {"connected": False}
    phase = session.get("phase") or ""
    champ_key = None
    if phase in ("ChampSelect", "GameStart", "InProgress", "Reconnect"):
        try:
            cs = _lcu_get(auth, "/lol-champ-select/v1/session")
            cell = cs.get("localPlayerCellId")
            for p in cs.get("myTeam") or []:
                if p.get("cellId") == cell:
                    cid = p.get("championId") or p.get("championPickIntent") or 0
                    if cid:
                        champ_key = cid
                    break
        except Exception:
            pass
    return {"connected": True, "phase": phase, "championKey": champ_key}


class GamePoller(threading.Thread):
    """Polls Live Client (in-game) then LCU (champ select), calls on_state(dict)."""

    def __init__(self, on_state, ds, extra_path_fn=None, interval=1.2):
        super().__init__(daemon=True)
        self.on_state = on_state
        self.ds = ds
        self.extra_path_fn = extra_path_fn or (lambda: "")
        self.interval = interval
        self._stop = threading.Event()
        self._last = None

    def stop(self):
        self._stop.set()

    def run(self):
        while not self._stop.is_set():
            state = self._poll()
            if state != self._last:
                self._last = state
                try:
                    self.on_state(state)
                except Exception:
                    pass
            self._stop.wait(self.interval)

    def _poll(self):
        live = fetch_live()
        if live and (live.get("championName") or live.get("rawChampionName")):
            c = self.ds.champ_by_any(live.get("championName") or live.get("rawChampionName"))
            return {
                "connected": True, "source": "live", "phase": "InProgress",
                "champion": c.get("slug") if c else None,
                "championLabel": c.get("name") if c else (live.get("championName") or ""),
                "championKey": c.get("key") if c else None,
                "gameTime": live.get("gameTime"),
                "gold": live.get("gold"),
                "items": live.get("items") or [],
                "enemies": live.get("enemies") or [],
            }
        lcu = fetch_lcu(self.extra_path_fn())
        if lcu.get("connected"):
            key = lcu.get("championKey")
            c = self.ds.champ_by_any(str(key)) if key else None
            return {
                "connected": True, "source": "client", "phase": lcu.get("phase") or "",
                "champion": c.get("slug") if c else None,
                "championLabel": c.get("name") if c else ("" if not key else str(key)),
                "championKey": key,
                "gameTime": None,
                "gold": None, "items": [], "enemies": [],
            }
        return {"connected": False, "source": "none", "phase": "", "champion": None,
                "championLabel": "", "championKey": None, "gameTime": None,
                "gold": None, "items": [], "enemies": []}
