"""Online data-pack updater.

Manifest (version.json) lives next to companion_data.json on the update host:
{
  "schema": 1, "dataVersion": "16.24.20261215", "patch": "16.24", "dataDate": "2026-12-15",
  "builtAt": "...", "file": "companion_data.json", "size": 123, "sha256": "..."
}
Update flow is strictly validated: hash + size + JSON schema, atomic replace, previous build kept as rollback.
"""
import hashlib
import json
import os
import ssl
import time
import urllib.parse
import urllib.request

from core import paths

_CTX = ssl._create_unverified_context()
_UA = "Mozilla/5.0 HextechHelperUpdater/1.2"
SOURCE_VERSIONS_URL = "https://data.aramkit.cn/data/versions.json"
# default manifest location (overridable through settings["update_manifest_url"])
DEFAULT_MANIFEST_URL = "https://lol-champion-data.app.workbuddy.host/update/version.json?sharecode=ANNUDMBNHV"


class UpdateError(Exception):
    pass


def _open(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": _UA, "Cache-Control": "no-cache"})
    return urllib.request.urlopen(req, context=_CTX, timeout=timeout)


def _read_json(url, timeout=15, max_bytes=8 * 1024 * 1024):
    with _open(url, timeout) as r:
        raw = r.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise UpdateError("response too large")
    return json.loads(raw.decode("utf-8"))


def validate_pack(data):
    """Return (ok, message). Raises nothing."""
    if not isinstance(data, dict):
        return False, "数据格式不是对象"
    meta = data.get("meta")
    if not isinstance(meta, dict):
        return False, "缺少 meta"
    champs = data.get("champions")
    augs = data.get("augments")
    if not isinstance(champs, dict) or len(champs) < 100:
        return False, "英雄数据不完整"
    if not isinstance(augs, dict) or len(augs) < 180:
        return False, "强化数据不完整"
    if not isinstance(data.get("comboPairs"), list) or len(data.get("comboPairs")) < 200:
        return False, "组合数据不完整"
    # spot-check a few fields used by the engine
    for aid, a in list(augs.items())[:30]:
        if not isinstance(a, dict) or not a.get("name"):
            return False, "强化记录异常: %s" % aid
    return True, "ok"


def read_manifest(url, timeout=12):
    try:
        m = _read_json(url, timeout, 256 * 1024)
    except Exception as e:
        raise UpdateError("无法获取版本清单：%s" % e)
    if not isinstance(m, dict) or not m.get("file") or not m.get("sha256"):
        raise UpdateError("版本清单内容无效")
    return m


def resolve_file_url(manifest_url, manifest):
    file_ref = manifest.get("file") or "companion_data.json"
    if file_ref.startswith("http://") or file_ref.startswith("https://"):
        url = file_ref
    else:
        url = urllib.parse.urljoin(manifest_url, file_ref)
    # keep sharecode / auth query params from the manifest URL on the file URL
    src_q = urllib.parse.parse_qsl(urllib.parse.urlparse(manifest_url).query, keep_blank_values=True)
    if src_q:
        parts = urllib.parse.urlparse(url)
        q = dict(urllib.parse.parse_qsl(parts.query, keep_blank_values=True))
        for k, v in src_q:
            q.setdefault(k, v)
        url = urllib.parse.urlunparse(parts._replace(query=urllib.parse.urlencode(q)))
    return url


def _patch_key(s):
    out = []
    for part in str(s or "").split("."):
        try:
            out.append(int(part))
        except ValueError:
            out.append(0)
    return tuple(out)


def is_newer(remote, local_meta):
    """Compare manifest vs local meta. Returns True only when remote is definitely newer."""
    if not remote:
        return False
    if remote.get("sha256") and local_meta.get("_sha256") and remote["sha256"] == local_meta["_sha256"]:
        return False
    rp, lp = _patch_key(remote.get("patch")), _patch_key(local_meta.get("patch"))
    if rp != lp:
        return rp > lp
    rd, ld = str(remote.get("dataDate") or ""), str(local_meta.get("dataDate") or "")
    if rd and ld and rd != ld:
        return rd > ld
    return str(remote.get("builtAt") or "") > str(local_meta.get("builtAt") or "")


def download_pack(manifest, manifest_url, timeout=60, progress_cb=None):
    url = resolve_file_url(manifest_url, manifest)
    tmp_dir = os.path.dirname(paths.user_data_file())
    os.makedirs(tmp_dir, exist_ok=True)
    tmp = os.path.join(tmp_dir, "companion_data.download.tmp")
    h = hashlib.sha256()
    got = 0
    total = int(manifest.get("size") or 0)
    try:
        with _open(url, timeout) as r, open(tmp, "wb") as f:
            while True:
                chunk = r.read(64 * 1024)
                if not chunk:
                    break
                f.write(chunk)
                h.update(chunk)
                got += len(chunk)
                if progress_cb:
                    try:
                        progress_cb(got, total)
                    except Exception:
                        pass
        if got < 1024:
            raise UpdateError("下载内容为空")
        if total and got != total:
            raise UpdateError("下载大小不符（%d/%d）" % (got, total))
        if h.hexdigest().lower() != str(manifest.get("sha256") or "").lower():
            raise UpdateError("SHA-256 校验失败")
        with open(tmp, "r", encoding="utf-8") as f:
            data = json.load(f)
        ok, msg = validate_pack(data)
        if not ok:
            raise UpdateError("数据校验失败：" + msg)
        # backup current user pack (if any) for rollback
        cur = paths.user_data_file()
        if os.path.isfile(cur):
            try:
                os.replace(cur, os.path.join(tmp_dir, "companion_data.prev.json"))
            except Exception:
                pass
        os.replace(tmp, cur)
        return data
    finally:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except Exception:
            pass


def rollback():
    d = os.path.dirname(paths.user_data_file())
    prev = os.path.join(d, "companion_data.prev.json")
    cur = paths.user_data_file()
    if os.path.isfile(prev):
        os.replace(prev, cur)
        return True
    if os.path.isfile(cur):
        os.remove(cur)
    return False


def source_latest(timeout=10):
    """ARAMKit source freshness: {'version','dataDate'} or None."""
    try:
        d = _read_json(SOURCE_VERSIONS_URL, timeout, 512 * 1024)
        latest = d.get("latest")
        row = next((v for v in d.get("versions") or [] if v.get("version") == latest), None)
        if row:
            return {"version": row.get("version"), "dataDate": row.get("dataDate")}
    except Exception:
        pass
    return None


def local_meta_with_hash(path):
    meta = {}
    sha = ""
    try:
        with open(path, "rb") as f:
            raw = f.read()
        sha = hashlib.sha256(raw).hexdigest()
        meta = (json.loads(raw.decode("utf-8")) or {}).get("meta") or {}
    except Exception:
        pass
    meta = dict(meta)
    meta["_sha256"] = sha
    return meta
