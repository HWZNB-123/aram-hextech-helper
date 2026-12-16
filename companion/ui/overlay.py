import tkinter as tk

from PIL import Image, ImageDraw, ImageTk

from core import capture, paths
from ui import theme as T

TRANSPARENT = "#010203"
BASE_W = 296
DEFAULT_HOTKEYS = {"scan": "F6", "auto": "F7", "overlay": "F8", "fold": "F5",
                   "pick": ["F9", "F10", "F11"], "control": "F12"}


class Overlay:
    def __init__(self, root, ds, settings):
        self.root = root
        self.ds = ds
        self.settings = settings
        self.win = tk.Toplevel(root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        try:
            self.win.attributes("-transparentcolor", TRANSPARENT)
        except Exception:
            pass
        try:
            self.win.attributes("-disabled", True)
        except Exception:
            pass
        self.win.configure(bg=TRANSPARENT)
        self.label = tk.Label(self.win, bg=TRANSPARENT, bd=0, highlightthickness=0)
        self.label.pack()
        self.toggle_cb = None
        self._noactivate_applied = False
        self.btn_win = tk.Toplevel(root)
        self.btn_win.overrideredirect(True)
        self.btn_win.attributes("-topmost", True)
        try:
            self.btn_win.attributes("-transparentcolor", TRANSPARENT)
        except Exception:
            pass
        self.btn_win.configure(bg=TRANSPARENT)
        self.btn_label = tk.Label(self.btn_win, bg=TRANSPARENT, bd=0, highlightthickness=0, cursor="hand2")
        self.btn_label.pack()
        self.btn_label.bind("<Button-1>", self._on_shrink_click)
        self._btn_photo = None
        self.btn_win.withdraw()
        self.mode = "idle"
        self.data = None
        self.visible = True
        self.scale = 1.0
        self._photo = None
        self.rect = None
        self.hotkeys = {k: (list(v) if isinstance(v, list) else v) for k, v in DEFAULT_HOTKEYS.items()}
        self.screen_rect = None
        self.dragging = False
        self._drag_off = None
        self._on_pos_saved = None

    # ---------------- public API ----------------
    def set_hotkeys(self, hotkeys):
        if hotkeys:
            self.hotkeys = hotkeys
            self.refresh()

    def set_visible(self, v):
        self.visible = bool(v)
        if self.visible:
            self.win.deiconify()
            self.win.attributes("-topmost", True)
            self.refresh()
        else:
            self.screen_rect = None
            self.win.withdraw()
            try:
                self.btn_win.withdraw()
            except Exception:
                pass

    def show_recommend(self, hero_name, candidates, owned=None, rec_build=None, advice=None):
        self.mode = "recommend"
        self.data = {"hero": hero_name or "", "candidates": candidates or [], "owned": owned or [],
                     "rec_build": rec_build or None, "advice": advice or None}
        self.refresh()

    def show_build(self, hero_name, summary, build=None):
        self.mode = "build"
        self.data = {"hero": hero_name or "", "summary": summary or {}, "build": build, "fallback": build}
        self.refresh()

    def show_idle(self, text="海克斯助手待命"):
        self.mode = "idle"
        self.data = {"text": text}
        self.refresh()

    def set_game_rect(self, rect):
        self.rect = rect

    # ---------------- dragging ----------------
    def set_draggable(self, on, on_saved=None):
        self.dragging = bool(on)
        try:
            self.win.attributes("-disabled", not self.dragging)
        except Exception:
            pass
        if self.dragging:
            self._on_pos_saved = on_saved
            self.label.configure(cursor="fleur")
            for w in (self.label, self.win):
                w.bind("<ButtonPress-1>", self._drag_start)
                w.bind("<B1-Motion>", self._drag_move)
                w.bind("<ButtonRelease-1>", self._drag_end)
        else:
            self._on_pos_saved = None
            try:
                self.label.configure(cursor="")
                for w in (self.label, self.win):
                    w.unbind("<ButtonPress-1>")
                    w.unbind("<B1-Motion>")
                    w.unbind("<ButtonRelease-1>")
            except Exception:
                pass
        self.refresh()

    def _drag_start(self, e):
        if not self.dragging:
            return
        self._drag_off = (e.x_root - self.win.winfo_x(), e.y_root - self.win.winfo_y())

    def _drag_move(self, e):
        if not self.dragging or not self._drag_off:
            return
        x = e.x_root - self._drag_off[0]
        y = e.y_root - self._drag_off[1]
        self.win.geometry("+%d+%d" % (x, y))

    def _drag_end(self, e):
        if not self.dragging:
            return
        rect = self.rect or capture.find_game_window() or capture.primary_screen_rect()
        x, y = self.win.winfo_x(), self.win.winfo_y()
        nx = (x - rect["left"]) / float(max(rect["width"], 1))
        ny = (y - rect["top"]) / float(max(rect["height"], 1))
        nx = max(0.0, min(0.95, nx))
        ny = max(0.0, min(0.90, ny))
        cb = self._on_pos_saved
        self.set_draggable(False)
        if cb:
            cb(nx, ny)

    def set_toggle_callback(self, cb):
        self.toggle_cb = cb

    def _on_shrink_click(self, _e=None):
        try:
            if callable(self.toggle_cb):
                self.toggle_cb()
        except Exception:
            pass
        return "break"

    def _btn_should_expand(self):
        if self.mode == "recommend":
            return bool(self.settings.get("simple_mode", False))
        if self.mode == "build":
            return bool(self.settings.get("auto_fold", True))
        return None

    def _make_btn_image(self, s, show_plus):
        bw = max(16, int(20 * s))
        bh = max(15, int(18 * s))
        img = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([0, 0, bw - 1, bh - 1], radius=max(4, int(5 * s)),
                            fill=(20, 28, 44, 242), outline=(233, 196, 122, 220), width=1)
        col = (240, 208, 138, 255)
        cx, cy = bw // 2, bh // 2
        arm = max(3, int(4.2 * s))
        th = max(1, int(1.6 * s))
        d.line([cx - arm, cy, cx + arm, cy], fill=col, width=th)
        if show_plus:
            d.line([cx, cy - arm, cx, cy + arm], fill=col, width=th)
        return img

    def _apply_noactivate(self):
        try:
            import ctypes
            hwnd = self.btn_win.winfo_id()
            parent = ctypes.windll.user32.GetParent(hwnd)
            target = parent or hwnd
            GWL_EXSTYLE = -20
            WS_EX_NOACTIVATE = 0x08000000
            WS_EX_TOOLWINDOW = 0x00000080
            cur = ctypes.windll.user32.GetWindowLongW(target, GWL_EXSTYLE)
            ctypes.windll.user32.SetWindowLongW(target, GWL_EXSTYLE,
                                                (cur | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW) & 0xFFFFFFFF)
            self._noactivate_applied = True
        except Exception:
            pass

    def _update_shrink_button(self, s, x, y, w, h):
        try:
            expand = self._btn_should_expand()
            if expand is None or self.dragging or not self.visible:
                self.btn_win.withdraw()
                return
            img = self._make_btn_image(s, show_plus=expand)
            self._btn_photo = ImageTk.PhotoImage(img)
            self.btn_label.configure(image=self._btn_photo, width=img.width, height=img.height)
            bx = x + w - img.width - max(2, int(4 * s))
            by = y + max(2, int(3 * s))
            self.btn_win.geometry("%dx%d+%d+%d" % (img.width, img.height, bx, by))
            self.btn_win.deiconify()
            self.btn_win.attributes("-topmost", True)
            try:
                self.btn_win.attributes("-alpha", max(0.88, float(self.settings.get("opacity", 0.94))))
            except Exception:
                pass
            if not self._noactivate_applied:
                self._apply_noactivate()
        except Exception:
            pass

    # ---------------- geometry ----------------
    def refresh(self):
        if not self.visible:
            return
        try:
            rect = self.rect or capture.find_game_window() or capture.primary_screen_rect()
            base_scale = max(0.78, min(1.55, rect["height"] / 1080.0))
            self.scale = base_scale * float(self.settings.get("scale", 1.0) or 1.0)
            img = self._render()
            w, h = img.size
            if self.dragging:
                dd = ImageDraw.Draw(img)
                bh = int(20 * self.scale)
                dd.rectangle([0, 0, w, bh], fill=(233, 196, 122, 245))
                dd.text((w // 2, bh // 2), "按住拖动，松开保存位置", font=T.get_font(9 * self.scale, True),
                        fill=(16, 22, 34, 255), anchor="mm")
            self._photo = ImageTk.PhotoImage(img)
            self.label.configure(image=self._photo, width=w, height=h)
            if self.dragging:
                x, y = self.win.winfo_x(), self.win.winfo_y()
            else:
                x, y = self._x(rect, w), self._y(rect, h)
            self.win.geometry("%dx%d+%d+%d" % (w, h, x, y))
            self.win.attributes("-topmost", True)
            self.win.attributes("-alpha", float(self.settings.get("opacity", 0.94)))
            self.screen_rect = (int(x), int(y), int(w), int(h))
            self._update_shrink_button(self.scale, int(x), int(y), w, h)
        except Exception:
            pass

    def _x(self, rect, w):
        nx = self.settings.get("overlay_nx")
        ny = self.settings.get("overlay_ny")
        if nx is not None and ny is not None:
            x = rect["left"] + float(nx) * rect["width"]
        else:
            margin = max(4, int(rect["width"] * 0.006))
            if self.settings.get("overlay_pos", "left") == "right":
                x = rect["left"] + rect["width"] - w - margin
            else:
                x = rect["left"] + margin
        return int(max(rect["left"], min(x, rect["left"] + max(0, rect["width"] - w))))

    def _y(self, rect, h):
        nx = self.settings.get("overlay_nx")
        ny = self.settings.get("overlay_ny")
        if nx is not None and ny is not None:
            y = rect["top"] + float(ny) * rect["height"]
        else:
            y = rect["top"] + int(rect["height"] * 0.17)
        return int(max(rect["top"] + 4, min(y, rect["top"] + max(4, rect["height"] - h - 4))))

    # ---------------- drawing dispatch ----------------
    def _render(self):
        s = self.scale
        if self.mode == "recommend" and self.data and self.data.get("candidates"):
            if self.settings.get("simple_mode", False):
                return self._render_recommend_simple(s)
            return self._render_recommend(s)
        if self.mode == "build":
            if self.settings.get("auto_fold", True):
                return self._render_build_compact(s)
            return self._render_build(s)
        return self._render_idle(s)

    def _hk(self, key, default=""):
        v = self.hotkeys.get(key)
        if isinstance(v, list):
            return "/".join(v)
        return v or default

    @staticmethod
    def _g1(v):
        if v is None:
            return "—"
        return ("+" if v > 0 else "") + ("%.1f" % v) + "%"

    def _render_idle(self, s):
        W = int(228 * s)
        H = int(44 * s)
        img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([0, 0, W - 1, H - 1], radius=int(12 * s), fill=T.BG, outline=T.BORDER, width=1)
        d.ellipse([int(14 * s), H // 2 - int(4 * s), int(22 * s), H // 2 + int(4 * s)], fill=T.GOLD)
        d.text((int(30 * s), H // 2), self.data.get("text") if self.data else "海克斯助手待命",
               font=T.get_font(12 * s, True), fill=T.TEXT, anchor="lm")
        d.text((W - int(12 * s), H // 2), self._hk("scan", "F6"), font=T.get_font(10 * s), fill=T.MUTED, anchor="rm")
        return img

    def _draw_advice(self, d, img, s, W, pad, advice, y):
        styles = {
            "keep": ((32, 46, 38, 238), (110, 176, 128, 170), (154, 222, 166, 255)),
            "refresh": ((58, 42, 24, 238), (224, 164, 92, 190), (247, 199, 128, 255)),
            "neutral": ((28, 40, 60, 238), (90, 104, 128, 160), T.TEXT),
        }
        bg, bd, fg = styles.get(advice.get("kind"), styles["neutral"])
        bh = int(22 * s)
        d.rounded_rectangle([pad, y, W - pad, y + bh], radius=int(8 * s), fill=bg, outline=bd, width=1)
        d.ellipse([pad + int(7 * s), y + bh // 2 - int(3 * s), pad + int(13 * s), y + bh // 2 + int(3 * s)], fill=fg)
        txt = T.ellipsis(d, advice.get("text") or "", T.get_font(9.3 * s, True), W - 2 * pad - int(26 * s))
        d.text((pad + int(19 * s), y + bh // 2), txt, font=T.get_font(9.3 * s, True), fill=fg, anchor="lm")
        return bh

    # ---------------- recommend (detailed) ----------------
    def _render_recommend(self, s):
        data = self.data
        cands = data["candidates"][:3]
        rec_build = data.get("rec_build") or {}
        rb_items = (rec_build.get("six") or [])[:6]
        advice = data.get("advice")
        owned_ids = data.get("owned") or []
        hero_name = data.get("hero") or ""
        has_hero = bool(hero_name) and hero_name != "未识别英雄"
        pad = int(10 * s)
        W = int(BASE_W * s)
        head_h = int(34 * s)
        advice_h = int(25 * s) if advice else 0
        row_h = int((90 if owned_ids else 74) * s)
        gap = int(6 * s)
        foot_h = int(22 * s)
        blk_next = rec_build.get("next_text")
        if rb_items:
            block_h = int((104 if blk_next else 88) * s)
        elif not has_hero:
            block_h = int(42 * s)
        else:
            block_h = 0
        H = pad + head_h + advice_h + len(cands) * (row_h + gap) - gap + int(8 * s) + block_h + foot_h + pad
        img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([0, 0, W - 1, H - 1], radius=int(15 * s), fill=T.BG, outline=T.BORDER, width=1)
        # header
        d.ellipse([pad, pad + int(5 * s), pad + int(7 * s), pad + int(12 * s)], fill=T.GOLD)
        d.text((pad + int(12 * s), pad + int(3 * s)), "海克斯三选一", font=T.get_font(11.5 * s, True), fill=T.GOLD)
        hero = T.ellipsis(d, hero_name, T.get_font(10 * s), W * 0.36)
        d.text((W - pad - int(22 * s), pad + int(4 * s)), hero, font=T.get_font(10 * s), fill=T.MUTED, anchor="ra")

        y = pad + head_h
        if advice:
            self._draw_advice(d, img, s, W, pad, advice, y)
            y += advice_h

        pick_keys = self.hotkeys.get("pick") or ["F9", "F10", "F11"]
        for i, c in enumerate(cands):
            top = i == 0
            box = [pad, y, W - pad, y + row_h]
            d.rounded_rectangle(box, radius=int(10 * s), fill=T.ROW_TOP if top else T.ROW,
                                outline=T.BORDER_TOP if top else (70, 82, 104, 120), width=1)
            cx, cy, r = pad + int(17 * s), y + row_h // 2, int(10.5 * s)
            d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=T.GOLD if top else (58, 70, 92, 255))
            d.text((cx, cy), str(i + 1), font=T.get_font(10.5 * s, True),
                   fill=(16, 22, 34, 255) if top else T.TEXT, anchor="mm")
            isz = int(40 * s)
            tile = T.icon_tile(paths.asset_path(c.get("icon") or ""), isz)
            img.alpha_composite(tile, (pad + int(32 * s), y + (row_h - isz) // 2))
            tx = pad + int(32 * s) + isz + int(8 * s)
            score_txt = str(c.get("total", "—"))
            sw = d.textlength(score_txt, font=T.get_font(18 * s, True))
            d.text((W - pad - int(8 * s), y + int(9 * s)), score_txt,
                   font=T.get_font(18 * s, True), fill=T.GOLD, anchor="ra")
            d.text((W - pad - int(8 * s), y + int(29 * s)), "/100", font=T.get_font(7.5 * s),
                   fill=T.DIM, anchor="ra")
            name_w = max(30, W - pad - int(8 * s) - sw - tx - int(10 * s))
            name = T.ellipsis(d, c.get("name") or "", T.get_font(12.5 * s, True), name_w)
            d.text((tx, y + int(8 * s)), name, font=T.get_font(12.5 * s, True), fill=T.TEXT)
            fit = c.get("fitGain")
            if fit is not None:
                fit_txt = "适配 " + self._g1(fit)
            elif c.get("fitRank"):
                fit_txt = "适配 #%s" % c.get("fitRank")
            else:
                fit_txt = "适配 —"
            syn = c.get("bestSyn")
            syn_txt = "组合 " + self._g1(syn.get("gain")) if syn else "组合 —"
            if c.get("unrated"):
                metrics = "新强化 · 暂无统计数据"
            else:
                metrics = "收益 %s · %s · %s" % (self._g1(c.get("earnGain")), fit_txt, syn_txt)
            metrics = T.ellipsis(d, metrics, T.get_font(9 * s), W - pad - tx - int(2 * s))
            d.text((tx, y + int(29 * s)), metrics, font=T.get_font(9 * s), fill=T.MUTED)
            # inline hotkey hint + build direction
            pos = int(c.get("pos", i))
            key = pick_keys[pos] if pos < len(pick_keys) else "?"
            b = c.get("build") or {}
            items = b.get("six") or []
            if b.get("archetypeCn"):
                names = " / ".join(x.get("name") or "" for x in items[:3])
                build_txt = "按%s → %s%s" % (key, b.get("archetypeCn"), (" · " + names) if names else "")
            elif rb_items:
                build_txt = "按%s → 沿用下方当前推荐出装" % key
            else:
                build_txt = "按%s → 指定英雄后显示专属出装" % key
            build_txt = T.ellipsis(d, build_txt, T.get_font(9.2 * s), W - pad - tx - int(2 * s))
            d.text((tx, y + int(46 * s)), build_txt, font=T.get_font(9.2 * s), fill=T.GOLD_DIM)
            if owned_ids:
                obs = c.get("ownedBestSyn")
                if obs and obs.get("gain") is not None:
                    pg = obs.get("gain") or 0
                    link_txt = "联动 已选「%s」%s" % (obs.get("partnerName") or "", self._g1(pg))
                    if obs.get("sample"):
                        link_txt += " · %s局" % format(int(obs["sample"]), ",")
                    link_col = T.GOOD if pg > 0 else (T.MUTED if pg == 0 else T.GOLD_DIM)
                else:
                    link_txt = "联动 已选：暂无实测组合（样本≥300局计入）"
                    link_col = T.DIM
                link_txt = T.ellipsis(d, link_txt, T.get_font(8.8 * s), W - pad - tx - int(2 * s))
                d.text((tx, y + int(63 * s)), link_txt, font=T.get_font(8.8 * s), fill=link_col)
            y += row_h + gap

        # persistent recommended build block
        if rb_items:
            bt = y + int(2 * s)
            bh = block_h - int(2 * s)
            d.rounded_rectangle([pad, bt, W - pad, bt + bh], radius=int(10 * s), fill=T.ROW,
                                outline=(70, 82, 104, 120), width=1)
            d.text((pad + int(8 * s), bt + int(6 * s)), "当前推荐出装", font=T.get_font(8.8 * s), fill=T.MUTED)
            gold = rec_build.get("gold")
            if gold is not None:
                d.text((W - pad - int(8 * s), bt + int(6 * s)), "金币 %d" % int(gold),
                       font=T.get_font(8.8 * s), fill=T.GOLD, anchor="ra")
            arch = rec_build.get("archetypeCn") or "推荐流派"
            if rec_build.get("basedOn"):
                arch_txt = "%s · 适配「%s」" % (arch, rec_build.get("basedOn"))
            else:
                arch_txt = arch
            arch_txt = T.ellipsis(d, arch_txt, T.get_font(10.8 * s, True), W * 0.62)
            d.text((pad + int(8 * s), bt + int(20 * s)), arch_txt, font=T.get_font(10.8 * s, True), fill=T.GOLD)
            wr = rec_build.get("winRate")
            if wr is not None:
                d.text((W - pad - int(8 * s), bt + int(20 * s)), "胜率 %.1f%%" % wr,
                       font=T.get_font(9.2 * s, True), fill=T.GOOD, anchor="ra")
            n = len(rb_items)
            isz = int(27 * s)
            igap = int(4 * s)
            total_w = n * isz + (n - 1) * igap
            ix = (W - total_w) // 2
            iy = bt + int(38 * s)
            for it in rb_items:
                tile = T.icon_tile(paths.asset_path(it.get("image") or ""), isz, radius=int(6 * s),
                                   bg=(24, 34, 52, 255))
                img.alpha_composite(tile, (int(ix), int(iy)))
                ix += isz + igap
            names = " / ".join(x.get("name") or "" for x in rb_items[:3])
            if n > 3:
                names += " 等6件"
            names = T.ellipsis(d, names, T.get_font(8.6 * s), W - 2 * pad - int(16 * s))
            d.text((W // 2, iy + isz + int(3 * s)), names, font=T.get_font(8.6 * s), fill=T.MUTED, anchor="ma")
            if blk_next:
                nt = T.ellipsis(d, blk_next, T.get_font(8.8 * s, True), W - 2 * pad - int(16 * s))
                d.text((W // 2, iy + isz + int(15 * s)), nt, font=T.get_font(8.8 * s, True),
                       fill=T.GOLD, anchor="ma")
        elif not has_hero:
            bt = y + int(2 * s)
            d.rounded_rectangle([pad, bt, W - pad, bt + int(38 * s)], radius=int(10 * s),
                                fill=(46, 38, 24, 235), outline=(224, 164, 92, 160), width=1)
            d.text((pad + int(8 * s), bt + int(4 * s)), "未识别英雄，暂无专属出装",
                   font=T.get_font(9.3 * s, True), fill=T.GOLD)
            d.text((pad + int(8 * s), bt + int(20 * s)),
                   "按 %s 打开面板手动指定英雄即可显示" % self._hk("control", "F12"),
                   font=T.get_font(8.6 * s), fill=T.MUTED)

        # footer
        fy = H - pad - foot_h + int(4 * s)
        d.line([pad, fy - int(4 * s), W - pad, fy - int(4 * s)], fill=(60, 72, 94, 130), width=1)
        tip = "未按键则自动记首推 · %s 隐藏 · %s 重扫" % (self._hk("overlay", "F8"), self._hk("scan", "F6"))
        d.text((W // 2, fy + foot_h // 2 - int(2 * s)), tip, font=T.get_font(8.5 * s), fill=T.DIM, anchor="mm")
        return img

    # ---------------- recommend (simple mode) ----------------
    def _render_recommend_simple(self, s):
        data = self.data
        cands = data["candidates"][:3]
        top = cands[0]
        rec_build = data.get("rec_build") or {}
        advice = data.get("advice")
        hero_name = data.get("hero") or ""
        pad = int(10 * s)
        W = int(BASE_W * s)
        head_h = int(32 * s)
        advice_h = int(25 * s) if advice else 0
        body_h = int(86 * s)
        others_h = int(17 * s) * max(0, len(cands) - 1)
        b_line = None
        if rec_build.get("archetypeCn"):
            items = rec_build.get("cur_items") or rec_build.get("seq") or rec_build.get("six") or []
            if rec_build.get("next_text"):
                names = " / ".join(x.get("name") or "" for x in items[:2])
                b_line = "出装：%s · %s ｜ %s" % (rec_build.get("archetypeCn"), names, rec_build.get("next_text"))
            else:
                names = " / ".join(x.get("name") or "" for x in items[:3])
                b_line = "推荐出装：%s%s" % (rec_build.get("archetypeCn"), (" · " + names) if names else "")
        build_h = int(28 * s) if b_line else 0
        foot_h = int(20 * s)
        H = pad + head_h + advice_h + body_h + others_h + (int(8 * s) if build_h else 0) + build_h + foot_h + pad
        img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([0, 0, W - 1, H - 1], radius=int(15 * s), fill=T.BG, outline=T.BORDER, width=1)
        d.ellipse([pad, pad + int(5 * s), pad + int(7 * s), pad + int(12 * s)], fill=T.GOLD)
        d.text((pad + int(12 * s), pad + int(3 * s)), "海克斯三选一 · 简洁", font=T.get_font(11 * s, True), fill=T.GOLD)
        d.text((W - pad - int(22 * s), pad + int(4 * s)), T.ellipsis(d, hero_name, T.get_font(10 * s), W * 0.36),
               font=T.get_font(10 * s), fill=T.MUTED, anchor="ra")
        y = pad + head_h
        if advice:
            self._draw_advice(d, img, s, W, pad, advice, y)
            y += advice_h
        # first pick big row
        d.rounded_rectangle([pad, y, W - pad, y + body_h], radius=int(11 * s), fill=T.ROW_TOP,
                            outline=T.BORDER_TOP, width=1)
        isz = int(50 * s)
        img.alpha_composite(T.icon_tile(paths.asset_path(top.get("icon") or ""), isz),
                            (pad + int(9 * s), y + (body_h - isz) // 2))
        tx = pad + int(9 * s) + isz + int(9 * s)
        sw = d.textlength(str(top.get("total", "—")), font=T.get_font(24 * s, True))
        d.text((W - pad - int(9 * s), y + int(8 * s)), str(top.get("total", "—")),
               font=T.get_font(24 * s, True), fill=T.GOLD, anchor="ra")
        d.text((W - pad - int(9 * s), y + int(36 * s)), "首推", font=T.get_font(8.5 * s, True),
               fill=T.GOLD_DIM, anchor="ra")
        name_w = max(30, W - pad - int(9 * s) - sw - tx - int(8 * s))
        d.text((tx, y + int(8 * s)), T.ellipsis(d, top.get("name") or "", T.get_font(15 * s, True), name_w),
               font=T.get_font(15 * s, True), fill=T.TEXT)
        pos = int(top.get("pos", 0))
        keys = self.hotkeys.get("pick") or ["F9", "F10", "F11"]
        key = keys[pos] if pos < len(keys) else ""
        obs = top.get("ownedBestSyn")
        if data.get("owned") and obs and obs.get("gain") is not None:
            m = "联动「%s」%s · 收益 %s" % (
                obs.get("partnerName") or "", self._g1(obs.get("gain")), self._g1(top.get("earnGain")))
        else:
            m = "按%s选 · 收益 %s · 适配 %s" % (
                key, T.fmt_gain(top.get("earnGain")),
                ("#" + str(top.get("fitRank"))) if top.get("fitRank") and top.get("fitGain") is None
                else T.fmt_gain(top.get("fitGain")))
        d.text((tx, y + int(31 * s)), T.ellipsis(d, m, T.get_font(9 * s), W - pad - tx - int(30 * s)),
               font=T.get_font(9 * s), fill=T.MUTED)
        b = top.get("build") or {}
        sub = ("→ %s" % b.get("archetypeCn")) if b.get("archetypeCn") else "→ 沿用下方推荐出装"
        d.text((tx, y + int(46 * s)), T.ellipsis(d, sub, T.get_font(9.2 * s), W - pad - tx - int(30 * s)),
               font=T.get_font(9.2 * s), fill=T.GOLD_DIM)
        y += body_h + int(4 * s)
        # other two lines
        for i, c in enumerate(cands[1:], start=2):
            pos2 = int(c.get("pos", i - 1))
            k2 = keys[pos2] if pos2 < len(keys) else ""
            line = "%d. %s   %s 分   (%s)" % (i, c.get("name") or "", c.get("total", "—"), k2)
            d.text((pad + int(4 * s), y), T.ellipsis(d, line, T.get_font(9.4 * s), W - 2 * pad - int(8 * s)),
                   font=T.get_font(9.4 * s), fill=T.MUTED)
            y += int(17 * s)
        # build line
        if b_line:
            y += int(4 * s)
            d.rounded_rectangle([pad, y, W - pad, y + int(24 * s)], radius=int(8 * s), fill=T.ROW,
                                outline=(70, 82, 104, 120), width=1)
            d.text((pad + int(7 * s), y + int(12 * s)),
                   T.ellipsis(d, b_line, T.get_font(8.9 * s), W - 2 * pad - int(14 * s)),
                   font=T.get_font(8.9 * s), fill=T.GOLD, anchor="lm")
            y += build_h
        # footer
        fy = H - pad - foot_h + int(4 * s)
        tip = "未按键自动记首推 · %s 隐藏" % self._hk("overlay", "F8")
        d.text((W // 2, fy + foot_h // 2 - int(2 * s)), tip, font=T.get_font(8.3 * s), fill=T.DIM, anchor="mm")
        return img

    # ---------------- build compact bar (folded) ----------------
    def _render_build_compact(self, s):
        data = self.data or {}
        summary = data.get("summary") or {}
        build = data.get("build") or summary.get("build") or data.get("fallback") or {}
        hero = data.get("hero") or ""
        has_hero = bool(hero) and hero != "未识别英雄"
        pad = int(10 * s)
        W = int(268 * s)
        H = int(68 * s)
        img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([0, 0, W - 1, H - 1], radius=int(12 * s), fill=T.BG, outline=T.BORDER, width=1)
        if not has_hero:
            d.text((pad, int(10 * s)), "海克斯助手 · 未识别英雄", font=T.get_font(10.5 * s, True), fill=T.TEXT)
            d.text((pad, int(29 * s)), "按 %s 打开面板手动指定英雄" % self._hk("control", "F12"),
                   font=T.get_font(8.8 * s), fill=T.GOLD)
            return img
        arch = build.get("archetypeCn") or ""
        title = hero + ((" · " + arch) if arch else "")
        d.ellipse([pad, int(11 * s), pad + int(6 * s), int(17 * s)], fill=T.GOLD)
        d.text((pad + int(11 * s), int(14 * s)),
               T.ellipsis(d, title, T.get_font(10.8 * s, True), W - pad * 2 - int(64 * s) - int(20 * s)),
               font=T.get_font(10.8 * s, True), fill=T.TEXT, anchor="lm")
        gold = build.get("gold")
        if gold is not None:
            d.text((W - pad - int(22 * s), int(14 * s)), "金币 %d" % int(gold), font=T.get_font(8.6 * s),
                   fill=T.GOLD, anchor="rm")
        next_text = build.get("next_text")
        n_owned = len(summary.get("owned") or [])
        if next_text:
            d.text((pad, int(34 * s)), T.ellipsis(d, next_text, T.get_font(9.4 * s, True), W - pad * 2),
                   font=T.get_font(9.4 * s, True), fill=T.GOLD, anchor="lm")
        else:
            # no live data / no next item
            nxt = (build.get("seq") or build.get("six") or [])
            if nxt:
                line = "可购：%s" % (nxt[0].get("name") or "")
            else:
                line = "按 %s 识别三选一" % self._hk("scan", "F6")
            d.text((pad, int(34 * s)), T.ellipsis(d, line, T.get_font(8.8 * s), W - pad * 2 - int(40 * s)),
                   font=T.get_font(8.8 * s), fill=T.MUTED, anchor="lm")
            if n_owned:
                d.text((W - pad - int(22 * s), int(34 * s)), "已选%d" % n_owned, font=T.get_font(8.4 * s),
                       fill=T.MUTED, anchor="rm")
        hint = "按 %s 展开完整构筑 · %s 重扫" % (self._hk("fold", "F5"), self._hk("scan", "F6"))
        d.text((pad, int(52 * s)), hint, font=T.get_font(8.0 * s), fill=T.DIM, anchor="lm")
        return img

    # ---------------- build full (detailed mode) ----------------
    def _render_build(self, s):
        data = self.data or {}
        summary = data.get("summary") or {}
        build = data.get("build") or summary.get("build") or data.get("fallback") or {}
        owned = summary.get("owned") or []
        combos = summary.get("combos") or []
        items = (build.get("seq") or build.get("six") or [])[:6]
        has_items = bool(items)
        tip = build.get("enemy_tip")
        owned_ids = [str(x) for x in (build.get("owned_ids") or [])]
        pad = int(11 * s)
        W = int(BASE_W * s)
        head_h = int(34 * s)
        own_h = int(70 * s) if owned else int(28 * s)
        if has_items:
            build_h = int((248 if tip else 226) * s)
        else:
            build_h = int(34 * s)
        combo_h = int(26 * s) * min(len(combos), 2)
        foot_h = int(22 * s)
        H = pad + head_h + own_h + build_h + combo_h + int(6 * s) + foot_h + pad
        img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([0, 0, W - 1, H - 1], radius=int(15 * s), fill=T.BG, outline=T.BORDER, width=1)
        # header
        hero = "当前英雄 · " + (data.get("hero") or "未识别")
        d.text((pad, pad + int(3 * s)), T.ellipsis(d, hero, T.get_font(13 * s, True), W - 2 * pad),
               font=T.get_font(13 * s, True), fill=T.TEXT)
        d.text((W - pad - int(22 * s), pad + int(5 * s)), "ARAM: MAYHEM", font=T.get_font(8.5 * s), fill=T.DIM, anchor="ra")
        y = pad + head_h
        # owned augments
        d.text((pad, y), "已选强化", font=T.get_font(9.5 * s), fill=T.MUTED)
        y += int(16 * s)
        if owned:
            x = pad
            for o in owned[:3]:
                isz = int(26 * s)
                img.alpha_composite(T.icon_tile(paths.asset_path(o.get("icon") or ""), isz), (x, y))
                nm = T.ellipsis(d, o.get("name") or "", T.get_font(9.5 * s), int(62 * s))
                d.text((x + isz // 2, y + isz + int(3 * s)), nm, font=T.get_font(9.5 * s),
                       fill=T.TEXT, anchor="ma")
                x += int(72 * s)
        else:
            d.text((pad, y), "尚未记录（选完卡会自动按首推记录，按 %s/%s/%s 可改）" % tuple(
                (self.hotkeys.get("pick") or ["F9", "F10", "F11"])[:3]),
                font=T.get_font(8.8 * s), fill=T.DIM)
        y = pad + head_h + own_h
        # build card
        if build:
            d.rounded_rectangle([pad, y, W - pad, y + build_h - int(6 * s)], radius=int(11 * s),
                                fill=T.ROW, outline=(70, 82, 104, 120), width=1)
            by = y + int(8 * s)
            d.text((pad + int(10 * s), by), "推荐流派", font=T.get_font(9 * s), fill=T.MUTED)
            arch = build.get("archetypeCn") or "—"
            d.text((pad + int(10 * s), by + int(13 * s)),
                   T.ellipsis(d, arch, T.get_font(13.5 * s, True), W * 0.52),
                   font=T.get_font(13.5 * s, True), fill=T.GOLD)
            wr = build.get("winRate")
            if wr is not None:
                d.text((W - pad - int(10 * s), by + int(1 * s)), "胜率 %.1f%%" % wr,
                       font=T.get_font(10 * s, True), fill=T.GOOD, anchor="ra")
            right2 = None
            gold = build.get("gold")
            if gold is not None:
                right2 = "金币 %d" % int(gold)
                r2col = T.GOLD
            elif build.get("basedOn"):
                right2 = "依据 " + build.get("basedOn")
                r2col = T.DIM
            if right2:
                d.text((W - pad - int(10 * s), by + int(20 * s)),
                       T.ellipsis(d, right2, T.get_font(8.5 * s), W * 0.42),
                       font=T.get_font(8.5 * s), fill=r2col, anchor="ra")
            # grid 3x2 with purchase order + owned/next highlighting
            gy = y + int(49 * s)
            cell_w = (W - 2 * pad - int(16 * s)) / 3.0
            cell_h = int(82 * s)
            for idx, it in enumerate(items):
                iid = str(it.get("id"))
                is_owned = iid in owned_ids
                is_next = bool(build.get("next_item")) and str((build.get("next_item") or {}).get("id")) == iid
                cx = pad + int(8 * s) + (idx % 3) * cell_w + cell_w / 2
                cy = gy + (idx // 3) * cell_h
                isz = int(36 * s)
                if is_owned:
                    tbg, tbd = (20, 42, 32, 255), (112, 204, 144, 225)
                elif is_next:
                    tbg, tbd = (52, 42, 22, 255), (233, 196, 122, 235)
                else:
                    tbg, tbd = (24, 34, 52, 255), (90, 102, 126, 140)
                tile = T.icon_tile(paths.asset_path(it.get("image") or ""), isz, radius=int(8 * s),
                                   bg=tbg, border=tbd)
                img.alpha_composite(tile, (int(cx - isz / 2), int(cy)))
                # order badge
                br = int(8.2 * s)
                bx, byy = int(cx - isz / 2) + 1, int(cy) + 1
                d.ellipse([bx, byy, bx + 2 * br, byy + 2 * br],
                          fill=T.GOLD if is_next else (30, 42, 62, 242),
                          outline=(20, 28, 42, 255), width=1)
                d.text((bx + br, byy + br), str(idx + 1), font=T.get_font(7.8 * s, True),
                       fill=(16, 22, 34, 255) if is_next else T.TEXT, anchor="mm")
                if is_owned:
                    # small green check dot
                    ex, ey, er = int(cx + isz / 2) - 2, int(cy) + 2, int(7 * s)
                    d.ellipse([ex - er, ey, ex + er, ey + 2 * er], fill=(96, 190, 126, 255))
                    d.line([ex - er * 0.45, ey + er, ex - er * 0.1, ey + er * 1.4, ex + er * 0.5, ey + er * 0.55],
                           fill=(12, 26, 18, 255), width=max(1, int(1.5 * s)), joint="curve")
                nm = it.get("name") or ""
                lines = T.wrap_text(d, nm, T.get_font(8.6 * s), cell_w - int(5 * s), 2)
                ty = cy + isz + int(2 * s)
                for li, line in enumerate(lines):
                    d.text((cx, ty + li * int(9.6 * s)), line, font=T.get_font(8.6 * s),
                           fill=T.TEXT, anchor="ma")
                sy = ty + int(22 * s)
                if is_owned:
                    st, col = "已拥有", (150, 220, 166, 255)
                elif is_next:
                    cost = it.get("cost")
                    if gold is not None and cost:
                        if gold >= cost:
                            st, col = "下一件·金币够", T.GOLD
                        else:
                            st, col = "下一件·差%d" % int(cost - gold), T.GOLD
                    else:
                        st, col = "下一件", T.GOLD
                else:
                    st, col = None, None
                if st:
                    st = T.ellipsis(d, st, T.get_font(8.1 * s), cell_w - int(3 * s))
                    d.text((cx, sy), st, font=T.get_font(8.1 * s, True), fill=col, anchor="ma")
            if tip:
                d.text((pad + int(9 * s), gy + 2 * cell_h + int(4 * s)),
                       T.ellipsis(d, tip, T.get_font(8.7 * s, True), W - 2 * pad - int(18 * s)),
                       font=T.get_font(8.7 * s, True), fill=(244, 186, 118, 255))
        else:
            d.text((pad, y + int(6 * s)), "该英雄暂无出装数据", font=T.get_font(10 * s), fill=T.MUTED)
        y = pad + head_h + own_h + build_h
        for cb in combos[:2]:
            txt = "%s + %s" % (cb.get("aName"), cb.get("bName"))
            d.text((pad, y + int(2 * s)), T.ellipsis(d, txt, T.get_font(10 * s), W * 0.52),
                   font=T.get_font(10 * s), fill=T.TEXT)
            d.text((W - pad, y + int(2 * s)),
                   "%s · %s 局" % (T.fmt_gain(cb.get("gain")), format(cb.get("sample") or 0, ",")),
                   font=T.get_font(9.5 * s), fill=T.gain_color(cb.get("gain")), anchor="ra")
            y += int(26 * s)
        # footer
        fy = H - pad - foot_h + int(4 * s)
        d.line([pad, fy - int(4 * s), W - pad, fy - int(4 * s)], fill=(60, 72, 94, 130), width=1)
        tip = "%s 收起 · %s 重扫 · %s 选卡 · %s 隐藏" % (
            self._hk("fold", "F5"), self._hk("scan", "F6"), self._hk("pick", "F9/F10/F11"),
            self._hk("overlay", "F8"))
        d.text((W // 2, fy + foot_h // 2 - int(2 * s)), tip, font=T.get_font(8.0 * s), fill=T.DIM, anchor="mm")
        return img
