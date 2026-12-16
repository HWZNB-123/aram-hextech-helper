import json
import re
from core import paths

_PUNCT_RE = re.compile(r"[\s!！？?。，,、：:·\-—_（）()\[\]【】\"'“”‘’~`|/\\]")


def norm_text(t):
    return _PUNCT_RE.sub("", str(t or "")).lower()


class DataStore:
    def __init__(self, path=None):
        if path is None:
            path = paths.active_data_file()
        self.source_path = path
        try:
            with open(path, encoding="utf-8") as f:
                self.raw = json.load(f)
        except Exception:
            # corrupted user pack -> fall back to bundled data
            path = paths.data_file()
            self.source_path = path
            with open(path, encoding="utf-8") as f:
                self.raw = json.load(f)
        self.meta = self.raw.get("meta") or {}
        self.champions = self.raw.get("champions") or {}
        self.augments = self.raw.get("augments") or {}
        self.items = self.raw.get("items") or {}

        self._by_key = {}
        self._by_id = {}
        self._by_name = {}
        for slug, c in self.champions.items():
            if c.get("key"):
                self._by_key[str(c["key"])] = c
            for v in (c.get("id"), c.get("slug"), c.get("nameEn")):
                if v:
                    self._by_id[str(v).lower()] = c
            if c.get("name"):
                self._by_name[c["name"]] = c

        self._pairs = {}
        for p in self.raw.get("comboPairs") or []:
            try:
                a, b = sorted([int(p["a"]), int(p["b"])])
            except (TypeError, ValueError, KeyError):
                continue
            self._pairs[(a, b)] = p

        self._aug_norms = [(aid, a.get("name") or "", norm_text(a.get("name")))
                           for aid, a in self.augments.items()]

    # ---- lookups ----
    def champ_by_any(self, value):
        if value is None:
            return None
        s = str(value).strip()
        if not s:
            return None
        if s.lower().startswith("game_character_displayname_"):
            s = s[len("game_character_displayname_"):]
        if s in self._by_name:
            return self._by_name[s]
        low = s.lower()
        if low in self._by_id:
            return self._by_id[low]
        if s in self._by_key:
            return self._by_key[s]
        # try without spaces/underscores
        low2 = low.replace(" ", "").replace("'", "")
        for k, c in self._by_id.items():
            if k.replace(" ", "").replace("'", "") == low2:
                return c
        return None

    def champ_list(self):
        return sorted(self.champions.values(), key=lambda c: c.get("name") or "")

    def hero_augments(self, champ, rarity=None):
        if not champ:
            return []
        out = []
        augs = champ.get("augments") or {}
        rarities = [rarity] if rarity else ["prismatic", "gold", "silver"]
        for rk in rarities:
            for i, au in enumerate(augs.get(rk) or []):
                au = dict(au)
                au["rarity"] = au.get("rarity") or rk
                au["_rarity_index"] = i
                out.append(au)
        return out

    def hero_augment(self, champ, aid):
        if not champ:
            return None
        for au in self.hero_augments(champ):
            if str(au.get("id")) == str(aid):
                return au
        return None

    def augment(self, aid):
        return self.augments.get(str(aid))

    def item(self, iid):
        return self.items.get(str(iid))

    def build_for_augment(self, champ, aid):
        if not champ:
            return None
        for b in champ.get("augmentBuilds") or []:
            if str(b.get("augmentId")) == str(aid):
                return b
        return None

    def default_variant(self, champ):
        variants = (champ or {}).get("variants") or []
        if not variants:
            return None, None
        v = max(variants, key=lambda x: (x.get("winRate") or 0))
        plans = v.get("plans") or []
        return v, (plans[0] if plans else None)

    def best_build(self, champ, owned_ids):
        """Pick the strongest bound build among owned augments, else best default variant."""
        if not champ:
            return None
        owned = set(str(x) for x in owned_ids or [])
        candidates = [b for b in (champ.get("augmentBuilds") or []) if str(b.get("augmentId")) in owned]
        if candidates:
            # prefer the build with highest augmentation win rate (same metric shown in tool)
            b = max(candidates, key=lambda x: (x.get("buildWinRate") or 0, x.get("augWinRate") or 0))
            return {
                "source": "augment",
                "archetypeCn": b.get("archetypeCn") or b.get("archetype") or "推荐流派",
                "winRate": b.get("buildWinRate"),
                "sample": b.get("buildSample"),
                "six": b.get("six") or [],
                "order": b.get("order") or [],
                "basedOn": b.get("name"),
                "augmentId": b.get("augmentId"),
            }
        v, plan = self.default_variant(champ)
        if not v or not plan:
            return None
        return {
            "source": "default",
            "archetypeCn": v.get("name") or "推荐流派",
            "winRate": plan.get("winRate") or v.get("winRate"),
            "sample": plan.get("sampleCount") or v.get("sampleCount"),
            "six": plan.get("six") or [],
            "order": plan.get("order") or [],
            "basedOn": None,
            "augmentId": None,
        }

    def pair(self, a_id, b_id):
        try:
            a, b = sorted([int(a_id), int(b_id)])
        except (TypeError, ValueError):
            return None
        return self._pairs.get((a, b))
