"""Screen recognizer for the ARAM: Mayhem three-card augment choice.

Fast path: locate the three bright name lines (OpenCV), then run RapidOCR
recognition-only on each small crop (~50 ms total).
Fallback: full RapidOCR detection over the card region (slower, more tolerant).
"""
import difflib
import threading

import cv2
import numpy as np
from PIL import Image

from core.data import norm_text


class AugmentRecognizer:
    def __init__(self, ds, roi=None, target_width=1200):
        self.ds = ds
        self.roi = roi or (0.05, 0.03, 0.95, 0.80)
        self.target_width = target_width
        self._engine = None
        self._lock = threading.Lock()
        self._names = [(aid, a.get("name") or "", norm_text(a.get("name")))
                       for aid, a in ds.augments.items()]

    def warm_up(self):
        with self._lock:
            self._get_engine()

    def _get_engine(self):
        if self._engine is None:
            from rapidocr_onnxruntime import RapidOCR
            self._engine = RapidOCR()
        return self._engine

    # ---- fuzzy name matching ----
    def _match_line(self, text, min_score=0.62):
        nl = norm_text(text)
        if len(nl) < 2:
            return None
        raw = str(text or "").strip().strip("\u3000 ")
        best = None
        for aid, name, nn in self._names:
            if not nn:
                continue
            if nl == nn:
                score = 1.0
            elif nn in nl or nl in nn:
                score = 0.95 - min(0.2, abs(len(nn) - len(nl)) * 0.05)
            else:
                ratio = difflib.SequenceMatcher(None, nl, nn).ratio()
                recall = sum(1 for ch in set(nl) if ch in nn) / max(len(set(nl)), 1)
                score = max(ratio, ratio * 0.6 + recall * 0.4)
            # prefer the exact spelling (e.g. 罪恶快感！ vs 罪恶快感) on equal fuzzy scores
            key = score + (0.001 if raw == name else 0.0)
            if best is None or key > best[0]:
                best = (key, score, aid, name)
        if best and best[1] >= min_score:
            return (min(best[0], 1.0), best[2], best[3])
        return None

    # ---- fast path ----
    @staticmethod
    def _find_name_groups(gray, W, H):
        """Return candidate title-row groups (each = 3 boxes), most title-like first."""
        y0, y1 = int(H * 0.28), int(H * 0.58)
        band = gray[y0:y1, :]
        min_h = max(4, int(H * 0.0145))
        max_h = max(min_h + 2, int(H * 0.045))
        min_w, max_w = W * 0.035, W * 0.34

        def groups_for(thr):
            bright = cv2.threshold(band, thr, 255, cv2.THRESH_BINARY)[1]
            kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (max(3, int(W * 0.012)), 1))
            merged = cv2.dilate(bright, kernel, iterations=2)
            cnts, _ = cv2.findContours(merged, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            boxes = []
            for c in cnts:
                x, y, w, h = cv2.boundingRect(c)
                if w < min_w or w > max_w:
                    continue
                if h < min_h or h > max_h:
                    continue
                ar = w / float(max(h, 1))
                if ar < 3.8 or ar > 13.0:
                    continue
                cx = x + w / 2.0
                if cx < W * 0.14 or cx > W * 0.86:
                    continue
                boxes.append((int(x), int(y + y0), int(w), int(h)))

            groups = []
            for b in sorted(boxes, key=lambda b: b[1] + b[3] / 2.0):
                cy = b[1] + b[3] / 2.0
                placed = False
                for g in groups:
                    if abs(g["cy"] - cy) <= H * 0.02:
                        g["items"].append(b)
                        g["cy"] = sum(i[1] + i[3] / 2.0 for i in g["items"]) / len(g["items"])
                        placed = True
                        break
                if not placed:
                    groups.append({"cy": cy, "items": [b]})

            out = []
            for g in groups:
                items = g["items"]
                hs = sorted(i[3] for i in items)
                med = hs[len(hs) // 2]
                items = [i for i in items if abs(i[3] - med) <= max(1, med * 0.25)]
                items.sort(key=lambda b: b[0])
                sel = []
                for b in items:
                    cx = b[0] + b[2] / 2.0
                    if all(abs(cx - (s[0] + s[2] / 2.0)) > W * 0.12 for s in sel):
                        sel.append(b)
                if len(sel) != 3:
                    continue
                cs = sorted(b[0] + b[2] / 2.0 for b in sel)
                fr = [c / float(W) for c in cs]
                g1, g2 = fr[1] - fr[0], fr[2] - fr[1]
                if not (0.16 <= fr[0] <= 0.36 and 0.42 <= fr[1] <= 0.58 and 0.64 <= fr[2] <= 0.84
                        and 0.15 <= g1 <= 0.33 and 0.15 <= g2 <= 0.33 and abs(g1 - g2) <= 0.07):
                    continue
                med_w = sorted(b[2] for b in sel)[1]
                ar_med = med_w / float(max(med, 1))
                score = (med / float(H)) * 120.0 + 3.0 + (1.5 if 4.2 <= ar_med <= 9.0 else 0.0)
                out.append((score, sel))
            return out

        merged = {}
        for thr in (150, 130, 175, 110):
            for score, sel in groups_for(thr):
                key = tuple(sorted(sel))
                if key not in merged or score > merged[key][0]:
                    merged[key] = (score, sel)
        ordered = sorted(merged.values(), key=lambda item: -item[0])
        return [sel for _, sel in ordered[:4]]

    @classmethod
    def _find_name_boxes(cls, gray, W, H):
        groups = cls._find_name_groups(gray, W, H)
        return groups[0] if groups else []

    def _recognize_crop(self, pil_crop, min_h=44):
        if pil_crop.height < min_h:
            f = min_h / float(max(pil_crop.height, 1))
            pil_crop = pil_crop.resize((int(pil_crop.width * f), int(pil_crop.height * f)), Image.LANCZOS)
        arr = np.array(pil_crop.convert("RGB"))[:, :, ::-1].copy()
        with self._lock:
            engine = self._get_engine()
            res, _ = engine(arr, use_det=False, use_cls=False)
        if not res:
            return "", 0.0
        return res[0][0], float(res[0][1])

    def precheck(self, image):
        """Cheap scene gate: do card-name text rows exist? Returns boxes (no OCR)."""
        try:
            im = image.convert("RGB")
            W, H = im.size
            if W > 1440:
                f = 1280.0 / float(W)
                im = im.resize((1280, max(1, int(H * f))), Image.BILINEAR)
            W, H = im.size
            gray = cv2.cvtColor(np.array(im), cv2.COLOR_RGB2GRAY)
            return self._find_name_boxes(gray, W, H)
        except Exception:
            return []

    # ---- icon fallback (only augments with a unique icon, strict margin to avoid false hits) ----
    def _init_icon_index(self):
        if getattr(self, "_icon_tpls", None) is not None:
            return
        from core import paths
        by_icon = {}
        for aid, a in self.ds.augments.items():
            ic = a.get("icon")
            if ic:
                by_icon.setdefault(ic, []).append(str(aid))
        tpls = []
        for ic, idlist in by_icon.items():
            if len(idlist) != 1:
                continue
            try:
                im = Image.open(paths.asset_path(ic)).convert("RGBA").resize((96, 96), Image.LANCZOS)
            except Exception:
                continue
            arr = np.array(im).astype(np.float32)
            alpha = arr[:, :, 3] / 255.0
            lum = (0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]) * alpha
            tpls.append((idlist[0], lum))
        self._icon_tpls = tpls

    def _match_icon(self, im, box, W, H):
        try:
            self._init_icon_index()
            tpls = getattr(self, "_icon_tpls", None)
            if not tpls:
                return None
            x, y, w, h = box
            h = max(h, 4)
            s0 = 8.6 * h
            cx, cy = x + w / 2.0, y - 6.8 * h
            pad = int(s0 * 0.45)
            left, top = int(cx - s0 / 2 - pad), int(cy - s0 / 2 - pad)
            right, bottom = int(cx + s0 / 2 + pad), int(cy + s0 / 2 + pad)
            left, top = max(0, left), max(0, top)
            right, bottom = min(W, right), min(H, bottom)
            if right - left < 12 or bottom - top < 12:
                return None
            region = cv2.cvtColor(np.array(im.crop((left, top, right, bottom)).convert("RGB")), cv2.COLOR_RGB2GRAY).astype(np.float32)
            scores = {}
            for aid, lum in tpls:
                best = -1.0
                for sc in (0.82, 0.92, 1.02, 1.12):
                    sz = int(s0 * sc)
                    if sz < 10 or sz >= region.shape[0] or sz >= region.shape[1]:
                        continue
                    tpl = cv2.resize(lum, (sz, sz), interpolation=cv2.INTER_AREA)
                    res = cv2.matchTemplate(region, tpl, cv2.TM_CCOEFF_NORMED)
                    _, mx, _, _ = cv2.minMaxLoc(res)
                    if mx > best:
                        best = float(mx)
                if best > 0:
                    nm = (self.ds.augments.get(aid) or {}).get("name") or aid
                    if best > scores.get(nm, 0):
                        scores[nm] = best
            if not scores:
                return None
            ranked = sorted(scores.items(), key=lambda kv: -kv[1])
            name, score = ranked[0]
            second = ranked[1][1] if len(ranked) > 1 else 0.0
            if score < 0.90 or (score - second) < 0.04:
                return None
            aid = next((a for a, v in self.ds.augments.items() if v.get("name") == name), None)
            if not aid:
                return None
            return {"id": str(aid), "name": name, "score": round(score, 3)}
        except Exception:
            return None

    def recognize_fast(self, image):
        im = image.convert("RGB")
        W, H = im.size
        gray = cv2.cvtColor(np.array(im), cv2.COLOR_RGB2GRAY)
        groups = self._find_name_groups(gray, W, H)
        attempts = ((0.16, 0.55, 44), (0.28, 0.85, 76), (0.42, 1.05, 120))
        best_found = []
        for boxes in groups[:3]:
            found = []
            for (x, y, w, h) in boxes:
                best = None
                for (px, py, min_h) in attempts:
                    crop = im.crop((max(0, x - int(w * px)), max(0, y - int(h * py)),
                                    min(W, x + w + int(w * px)), min(H, y + h + int(h * py))))
                    text, conf = self._recognize_crop(crop, min_h=min_h)
                    m = self._match_line(text)
                    if not m:
                        continue
                    score, aid, name = m
                    combined = score * 0.7 + min(conf, 1.0) * 0.3
                    if combined < 0.60:
                        continue
                    cand = {"id": aid, "name": name, "match": round(score, 3), "conf": round(conf, 3),
                            "rank_score": round(combined, 3), "x": x + w / 2.0, "y": y + h / 2.0,
                            "text": text, "method": "ocr"}
                    if best is None or cand["rank_score"] > best["rank_score"]:
                        best = cand
                    if combined >= 0.92:
                        break
                if best:
                    found.append(best)
            if len(found) >= 2:
                best_found = found
                break
            if len(found) > len(best_found):
                best_found = found
        by_id = {}
        for f in best_found:
            cur = by_id.get(f["id"])
            if cur is None or f["rank_score"] > cur["rank_score"]:
                by_id[f["id"]] = f
        ordered = sorted(by_id.values(), key=lambda f: f["x"])
        return {
            "ok": len(ordered) >= 2,
            "candidates": ordered,
            "count": len(ordered),
            "method": "fast",
            "debug": {"groups": len(groups), "boxes": len(groups[0]) if groups else 0},
        }

    # ---- slow fallback: full detection OCR over card region ----
    def recognize_slow(self, image):
        im = image.convert("RGB")
        w, h = im.size
        x0, y0, x1, y1 = self.roi
        crop = im.crop((int(w * x0), int(h * y0), int(w * x1), int(h * y1)))
        cw, ch = crop.size
        scale = min(1.25, max(0.6, self.target_width / float(max(cw, 1))))
        if abs(scale - 1.0) > 0.02:
            crop = crop.resize((max(1, int(cw * scale)), max(1, int(ch * scale))), Image.LANCZOS)
        arr = np.array(crop)[:, :, ::-1].copy()
        with self._lock:
            engine = self._get_engine()
            result, _ = engine(arr)
        lines = []
        for box, text, conf in (result or []):
            xs = [float(p[0]) for p in box]
            ys = [float(p[1]) for p in box]
            bw = (max(xs) - min(xs)) / scale
            bh = (max(ys) - min(ys)) / scale
            cx = sum(xs) / 4.0 / scale + w * x0
            cy = sum(ys) / 4.0 / scale + h * y0
            lines.append({"text": text, "conf": float(conf), "x": cx, "y": cy, "bw": bw, "bh": bh})
        matches = []
        for ln in lines:
            # only card-title-sized lines inside the title band (skip skill descriptions etc.)
            if not (h * 0.28 <= ln["y"] <= h * 0.58):
                continue
            if ln["bh"] < h * 0.008 or ln["bh"] > h * 0.060:
                continue
            if ln["bw"] < w * 0.020 or ln["bw"] > w * 0.30:
                continue
            if ln["bw"] < ln["bh"] * 1.7:
                continue
            m = self._match_line(ln["text"], min_score=0.60)
            if not m:
                continue
            score, aid, name = m
            combined = score * 0.7 + min(ln["conf"], 1.0) * 0.3
            if combined < 0.60:
                continue
            matches.append({
                "id": aid, "name": name, "match": round(score, 3), "conf": round(ln["conf"], 3),
                "rank_score": round(combined, 3), "x": ln["x"], "y": ln["y"], "text": ln["text"],
            })
        # keep only the best match per card column (prevents two cards marked as "left")
        cols = {}
        for m in matches:
            frac = m["x"] / float(max(w, 1))
            pos = 0 if frac < 0.39 else (1 if frac < 0.61 else 2)
            cur = cols.get(pos)
            if cur is None or m["rank_score"] > cur["rank_score"]:
                cols[pos] = m
        ordered = [cols[k] for k in sorted(cols) if k in cols][:3]
        return {
            "ok": len(ordered) >= 2,
            "candidates": ordered,
            "count": len(ordered),
            "method": "slow",
            "debug": {"lines": len(lines), "matches": len(matches)},
        }

    def recognize(self, image, allow_slow=True):
        try:
            res = self.recognize_fast(image)
            if res["ok"] or not allow_slow:
                return res
        except Exception:
            res = {"ok": False, "candidates": [], "count": 0, "method": "fast", "debug": {}}
        if allow_slow:
            try:
                slow = self.recognize_slow(image)
                if slow["ok"] or not res.get("candidates"):
                    return slow
            except Exception:
                pass
        return res
