import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageTk

from core import paths

BG = "#0e1524"
CARD = "#141d30"
LINE = "#25324a"
TEXT = "#f0e9da"
MUTED = "#94a1b5"
GOLD = "#e9c47a"
GOLD2 = "#b8933f"
BTN = "#1c2940"
BTN_HOVER = "#26364f"


def _btn(parent, text, cmd, width=None):
    b = tk.Button(parent, text=text, command=cmd, bg=BTN, fg=TEXT, activebackground=BTN_HOVER,
                  activeforeground=TEXT, relief="flat", bd=0, padx=10, pady=6, cursor="hand2",
                  font=("Microsoft YaHei", 9), highlightthickness=0)
    if width:
        b.configure(width=width)
    return b


class ControlWindow:
    def __init__(self, root, app, ds, settings):
        self.root = root
        self.app = app
        self.ds = ds
        self.settings = settings
        root.title("海克斯助手 · 峡谷情报局")
        root.geometry("436x920")
        root.configure(bg=BG)
        root.minsize(420, 640)
        try:
            root.iconbitmap(paths.asset_path("assets/app.ico"))
        except Exception:
            try:
                self._win_icon = ImageTk.PhotoImage(Image.open(paths.asset_path("assets/app_64.png")))
                root.iconphoto(True, self._win_icon)
            except Exception:
                pass
        root.protocol("WM_DELETE_WINDOW", app.quit)
        self._build()

    def _card(self, parent, **pack):
        f = tk.Frame(parent, bg=CARD, highlightbackground=LINE, highlightthickness=1)
        f.pack(fill="x", padx=14, pady=(0, 10), **pack)
        return f

    def _mini_btn(self, parent, text, cmd):
        return tk.Button(parent, text=text, command=cmd, bg=BTN, fg=TEXT, activebackground=BTN_HOVER,
                         activeforeground=TEXT, relief="flat", bd=0, padx=8, pady=2, cursor="hand2",
                         font=("Microsoft YaHei", 8), highlightthickness=0)

    def _build(self):
        root = self.root
        # scrollable body so nothing is clipped on smaller screens
        canvas = tk.Canvas(root, bg=BG, highlightthickness=0, bd=0)
        try:
            st = ttk.Style(root)
            st.theme_use("clam")
            st.configure("Dark.Vertical.TScrollbar", background="#1e2b43", troughcolor="#0b1220",
                         bordercolor="#0b1220", arrowcolor="#94a1b5", darkcolor="#1e2b43",
                         lightcolor="#1e2b43", gripcount=0, relief="flat", width=10)
            vsb = ttk.Scrollbar(root, orient="vertical", command=canvas.yview,
                                style="Dark.Vertical.TScrollbar")
        except Exception:
            vsb = tk.Scrollbar(root, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        self.canvas = canvas
        body = tk.Frame(canvas, bg=BG)
        self.body = body
        win = canvas.create_window((0, 0), window=body, anchor="nw")

        def _on_body(_e):
            canvas.configure(scrollregion=canvas.bbox("all"))

        def _on_canvas(e):
            canvas.itemconfigure(win, width=e.width)

        body.bind("<Configure>", _on_body)
        canvas.bind("<Configure>", _on_canvas)

        def _wheel(e):
            try:
                canvas.yview_scroll(int(-1 * (e.delta / 120)), "units")
            except Exception:
                pass

        canvas.bind("<Enter>", lambda e: canvas.bind_all("<MouseWheel>", _wheel))
        canvas.bind("<Leave>", lambda e: canvas.unbind_all("<MouseWheel>"))

        # header
        head = tk.Frame(body, bg=BG)
        head.pack(fill="x", padx=16, pady=(14, 10))
        try:
            logo = Image.open(paths.asset_path("assets/app_256.png")).resize((48, 48), Image.LANCZOS)
            self._logo_img = ImageTk.PhotoImage(logo)
            tk.Label(head, image=self._logo_img, bg=BG, bd=0).pack(side="left", padx=(0, 11))
        except Exception:
            pass
        htxt = tk.Frame(head, bg=BG)
        htxt.pack(side="left", fill="x", expand=True)
        tk.Label(htxt, text="海克斯助手", bg=BG, fg=TEXT,
                 font=("Microsoft YaHei", 17, "bold")).pack(anchor="w")
        tk.Label(htxt, text="峡谷情报局 · ARAM 海克斯大乱斗局内推荐", bg=BG, fg=GOLD2,
                 font=("Microsoft YaHei", 8)).pack(anchor="w", pady=(1, 0))
        tk.Label(htxt, text="只读截屏识别 · 不读内存 · 不自动操作", bg=BG, fg=MUTED,
                 font=("Microsoft YaHei", 7)).pack(anchor="w", pady=(1, 0))

        # status card
        st = self._card(body)
        inner = tk.Frame(st, bg=CARD)
        inner.pack(fill="x", padx=12, pady=10)
        row1 = tk.Frame(inner, bg=CARD)
        row1.pack(fill="x")
        self.dot = tk.Label(row1, text="●", bg=CARD, fg="#6b7890", font=("Microsoft YaHei", 10))
        self.dot.pack(side="left")
        self.status_lbl = tk.Label(row1, text="等待客户端 / 对局", bg=CARD, fg=MUTED,
                                   font=("Microsoft YaHei", 9))
        self.status_lbl.pack(side="left", padx=(6, 0))
        self.phase_lbl = tk.Label(row1, text="", bg=CARD, fg=MUTED, font=("Microsoft YaHei", 8))
        self.phase_lbl.pack(side="right")
        self.hero_lbl = tk.Label(inner, text="当前英雄：—", bg=CARD, fg=GOLD,
                                 font=("Microsoft YaHei", 14, "bold"))
        self.hero_lbl.pack(anchor="w", pady=(8, 0))

        # data version + update card
        dcard = self._card(body)
        din = tk.Frame(dcard, bg=CARD)
        din.pack(fill="x", padx=12, pady=10)
        dtop = tk.Frame(din, bg=CARD)
        dtop.pack(fill="x")
        tk.Label(dtop, text="数据版本", bg=CARD, fg=GOLD2, font=("Microsoft YaHei", 9, "bold")).pack(side="left")
        self.update_btn = tk.Button(dtop, text="检查数据更新", command=self.app.check_updates,
                                    bg=BTN, fg=TEXT, activebackground=BTN_HOVER, activeforeground=TEXT,
                                    relief="flat", bd=0, padx=9, pady=2, cursor="hand2",
                                    font=("Microsoft YaHei", 8), highlightthickness=0)
        self.update_btn.pack(side="right")
        self.data_lbl = tk.Label(din, text="—", bg=CARD, fg=TEXT, font=("Microsoft YaHei", 11, "bold"))
        self.data_lbl.pack(anchor="w", pady=(5, 0))
        self.data_sub = tk.Label(din, text="", bg=CARD, fg=MUTED, font=("Microsoft YaHei", 7),
                                 justify="left", wraplength=380)
        self.data_sub.pack(anchor="w", pady=(2, 0))

        # actions
        act = tk.Frame(body, bg=BG)
        act.pack(fill="x", padx=14, pady=(0, 10))
        act.columnconfigure(0, weight=1)
        act.columnconfigure(1, weight=1)
        self.btn_scan = _btn(act, "立即识别  F6", self.app.scan_now)
        self.btn_scan.grid(row=0, column=0, sticky="ew", padx=(0, 5), pady=(0, 6))
        self.btn_auto = _btn(act, "自动识别：开  F7", self.app.toggle_auto)
        self.btn_auto.grid(row=0, column=1, sticky="ew", padx=(5, 0), pady=(0, 6))
        self.btn_overlay = _btn(act, "悬浮窗：显示  F8", self.app.toggle_overlay)
        self.btn_overlay.grid(row=1, column=0, sticky="ew", padx=(0, 5))
        self.btn_sim = _btn(act, "模拟三选一（测试）", self.app.open_simulator)
        self.btn_sim.grid(row=1, column=1, sticky="ew", padx=(5, 0))

        # candidates card
        ccard = self._card(body)
        cin = tk.Frame(ccard, bg=CARD)
        cin.pack(fill="x", padx=12, pady=10)
        top = tk.Frame(cin, bg=CARD)
        top.pack(fill="x")
        tk.Label(top, text="识别结果", bg=CARD, fg=GOLD2, font=("Microsoft YaHei", 9, "bold")).pack(side="left")
        tk.Label(top, text="点选 = 记录你选了这张（F9/F10/F11）", bg=CARD, fg=MUTED,
                 font=("Microsoft YaHei", 7)).pack(side="right")
        self.cand_frame = tk.Frame(cin, bg=CARD)
        self.cand_frame.pack(fill="x", pady=(8, 0))
        self.cand_empty = tk.Label(self.cand_frame, text="尚未识别到三选一界面", bg=CARD, fg=MUTED,
                                   font=("Microsoft YaHei", 9))
        self.cand_empty.pack(anchor="w")

        # owned card
        ocard = self._card(body)
        oin = tk.Frame(ocard, bg=CARD)
        oin.pack(fill="x", padx=12, pady=10)
        otop = tk.Frame(oin, bg=CARD)
        otop.pack(fill="x")
        tk.Label(otop, text="已选强化", bg=CARD, fg=GOLD2, font=("Microsoft YaHei", 9, "bold")).pack(side="left")
        tk.Button(otop, text="清空", command=self.app.clear_owned, bg=CARD, fg=MUTED, relief="flat",
                  activebackground=CARD, activeforeground=TEXT, bd=0, cursor="hand2",
                  font=("Microsoft YaHei", 8)).pack(side="right")
        self.owned_lbl = tk.Label(oin, text="（暂无）", bg=CARD, fg=MUTED, justify="left",
                                  wraplength=380, font=("Microsoft YaHei", 9))
        self.owned_lbl.pack(anchor="w", pady=(4, 0))

        # manual hero card
        mcard = self._card(body)
        min_ = tk.Frame(mcard, bg=CARD)
        min_.pack(fill="x", padx=12, pady=10)
        tk.Label(min_, text="手动指定英雄（客户端未连接时用）", bg=CARD, fg=GOLD2,
                 font=("Microsoft YaHei", 9, "bold")).pack(anchor="w")
        mrow = tk.Frame(min_, bg=CARD)
        mrow.pack(fill="x", pady=(7, 0))
        self.hero_entry = tk.Entry(mrow, bg="#0b1220", fg=TEXT, insertbackground=TEXT, relief="flat",
                                   highlightthickness=1, highlightbackground=LINE, highlightcolor=GOLD,
                                   font=("Microsoft YaHei", 9))
        self.hero_entry.pack(side="left", fill="x", expand=True, ipady=5)
        self.hero_entry.insert(0, "")
        _btn(mrow, "设定", self._manual_hero).pack(side="left", padx=(6, 0))
        tk.Label(min_, text="支持中文名、英文名或简拼，如：亚索 / Yasuo / ys", bg=CARD, fg=MUTED,
                 font=("Microsoft YaHei", 7)).pack(anchor="w", pady=(5, 0))

        # settings card
        scard = self._card(body)
        sin = tk.Frame(scard, bg=CARD)
        sin.pack(fill="x", padx=12, pady=10)
        tk.Label(sin, text="悬浮窗设置", bg=CARD, fg=GOLD2, font=("Microsoft YaHei", 9, "bold")).pack(anchor="w")
        lw = 13
        prow = tk.Frame(sin, bg=CARD)
        prow.pack(fill="x", pady=(6, 2))
        tk.Label(prow, text="位置", bg=CARD, fg=MUTED, font=("Microsoft YaHei", 8), width=lw, anchor="w").pack(side="left")
        self.pos_var = tk.StringVar(value=self.settings.get("overlay_pos", "left"))
        for val, label in (("left", "左侧"), ("right", "右侧")):
            tk.Radiobutton(prow, text=label, value=val, variable=self.pos_var, command=self._pos_changed,
                           bg=CARD, fg=TEXT, selectcolor="#0b1220", activebackground=CARD, activeforeground=TEXT,
                           font=("Microsoft YaHei", 8)).pack(side="left", padx=(6, 0))
        drow = tk.Frame(sin, bg=CARD)
        drow.pack(fill="x", pady=2)
        tk.Label(drow, text="自定义位置", bg=CARD, fg=MUTED, font=("Microsoft YaHei", 8), width=lw,
                 anchor="w").pack(side="left")
        self.drag_btn = self._mini_btn(drow, "拖动悬浮窗", self.app.start_overlay_drag)
        self.drag_btn.pack(side="left")
        self._mini_btn(drow, "重置位置", self.app.reset_overlay_pos).pack(side="left", padx=(6, 0))
        mrow = tk.Frame(sin, bg=CARD)
        mrow.pack(fill="x", pady=2)
        tk.Label(mrow, text="推荐样式", bg=CARD, fg=MUTED, font=("Microsoft YaHei", 8), width=lw,
                 anchor="w").pack(side="left")
        self.simple_var = tk.StringVar(value="simple" if self.settings.get("simple_mode", False) else "detail")
        for val, label in (("detail", "详细"), ("simple", "简洁(只显示首推)")):
            tk.Radiobutton(mrow, text=label, value=val, variable=self.simple_var, command=self._mode_changed,
                           bg=CARD, fg=TEXT, selectcolor="#0b1220", activebackground=CARD, activeforeground=TEXT,
                           font=("Microsoft YaHei", 8)).pack(side="left", padx=(6, 0))
        frow = tk.Frame(sin, bg=CARD)
        frow.pack(fill="x", pady=2)
        tk.Label(frow, text="非三选一时", bg=CARD, fg=MUTED, font=("Microsoft YaHei", 8), width=lw,
                 anchor="w").pack(side="left")
        self.fold_var = tk.StringVar(value="fold" if self.settings.get("auto_fold", True) else "full")
        for val, label in (("fold", "折叠小条"), ("full", "完整构筑")):
            tk.Radiobutton(frow, text=label, value=val, variable=self.fold_var, command=self._fold_changed,
                           bg=CARD, fg=TEXT, selectcolor="#0b1220", activebackground=CARD, activeforeground=TEXT,
                           font=("Microsoft YaHei", 8)).pack(side="left", padx=(6, 0))
        hrow = tk.Frame(sin, bg=CARD)
        hrow.pack(fill="x", pady=2)
        tk.Label(hrow, text="热键", bg=CARD, fg=MUTED, font=("Microsoft YaHei", 8), width=lw,
                 anchor="w").pack(side="left")
        self._mini_btn(hrow, "热键设置…", self.app.open_hotkey_dialog).pack(side="left")
        self.hotkey_lbl = tk.Label(hrow, text="", bg=CARD, fg=MUTED, font=("Microsoft YaHei", 8))
        self.hotkey_lbl.pack(side="left", padx=(8, 0))
        self._slider(sin, "大小", "scale", 0.75, 1.35, 0.05)
        self._slider(sin, "不透明度", "opacity", 0.6, 1.0, 0.04)
        self._slider(sin, "画面检测间隔(秒)", "scan_interval", 0.4, 3.0, 0.2)

        # log
        lcard = self._card(body)
        lin = tk.Frame(lcard, bg=CARD)
        lin.pack(fill="x", padx=12, pady=10)
        tk.Label(lin, text="运行日志", bg=CARD, fg=GOLD2, font=("Microsoft YaHei", 9, "bold")).pack(anchor="w")
        self.log_box = tk.Text(lin, height=6, bg="#0b1220", fg=MUTED, relief="flat", bd=0,
                               font=("Consolas", 8), wrap="word", highlightthickness=1, highlightbackground=LINE)
        self.log_box.pack(fill="x", pady=(6, 0))
        self.log_box.configure(state="disabled")

        # footer
        tk.Label(body, text="数据：ARAMKit 16.24（2026-12-13）· 推荐分为派生指标，仅供参考", bg=BG, fg="#5f6c82",
                 font=("Microsoft YaHei", 7)).pack(pady=(2, 8))

    def _slider(self, parent, label, key, lo, hi, step):
        row = tk.Frame(parent, bg=CARD)
        row.pack(fill="x", pady=2)
        tk.Label(row, text=label, bg=CARD, fg=MUTED, width=13, anchor="w",
                 font=("Microsoft YaHei", 8)).pack(side="left")
        var = tk.DoubleVar(value=float(self.settings.get(key, lo)))
        val_lbl = tk.Label(row, text=self._fmt_val(key, var.get()), bg=CARD, fg=TEXT, width=6,
                           font=("Microsoft YaHei", 8))

        def on_move(v):
            val_lbl.config(text=self._fmt_val(key, float(v)))

        def on_release(v):
            self.settings.set(key, round(float(v), 2))
            if self.app.on_setting_changed:
                self.app.on_setting_changed(key)

        sc = tk.Scale(row, from_=lo, to=hi, resolution=step, orient="horizontal", variable=var,
                      showvalue=False, bg=CARD, fg=TEXT, troughcolor="#0b1220", highlightthickness=0,
                      activebackground=GOLD, sliderrelief="flat", bd=0, length=190,
                      command=on_move)
        sc.bind("<ButtonRelease-1>", lambda e, s=sc: on_release(s.get()))
        sc.pack(side="left", fill="x", expand=True)
        val_lbl.pack(side="right")

    @staticmethod
    def _fmt_val(key, v):
        if key == "scan_interval":
            return "%.1f" % v
        if key == "opacity":
            return "%d%%" % round(v * 100)
        return "%.2f" % v

    def _pos_changed(self):
        self.settings.set("overlay_pos", self.pos_var.get())
        # switching left/right clears a custom dragged position
        self.settings.set("overlay_nx", None)
        self.settings.set("overlay_ny", None)
        if self.app.on_setting_changed:
            self.app.on_setting_changed("overlay_pos")

    def _mode_changed(self):
        self.settings.set("simple_mode", self.simple_var.get() == "simple")
        if self.app.on_setting_changed:
            self.app.on_setting_changed("simple_mode")

    def _fold_changed(self):
        self.settings.set("auto_fold", self.fold_var.get() == "fold")
        if self.app.on_setting_changed:
            self.app.on_setting_changed("auto_fold")

    def set_dragging(self, on):
        try:
            self.drag_btn.config(text="拖动中…松开即保存" if on else "拖动悬浮窗")
        except Exception:
            pass

    def sync_view_settings(self):
        try:
            self.simple_var.set("simple" if self.settings.get("simple_mode", False) else "detail")
            self.fold_var.set("fold" if self.settings.get("auto_fold", True) else "full")
        except Exception:
            pass

    def update_hotkey_label(self, labels):
        try:
            self.hotkey_lbl.config(text="%s/%s · %s" % (
                labels.get("scan", "F6"), labels.get("fold", "F5"), "/".join(labels.get("pick") or [])))
        except Exception:
            pass

    def _manual_hero(self):
        text = self.hero_entry.get().strip()
        if not text:
            return
        champ = None
        # direct match
        champ = self.ds.champ_by_any(text)
        if champ is None:
            # partial by Chinese / English / pinyin initials from site
            low = text.lower()
            for c in self.ds.champ_list():
                if low in (c.get("name") or "").lower() or low in (c.get("nameEn") or "").lower():
                    champ = c
                    break
        if champ is None:
            pinyins = self.app.pinyin_map.get(text.lower(), [])
            for c in self.ds.champ_list():
                if c.get("name") in pinyins:
                    champ = c
                    break
        if champ is None:
            self.log("未找到英雄：" + text)
            return
        self.app.set_hero_manual(champ)

    # ---- updates ----
    def set_status(self, text, color="#7bd88f", phase=""):
        self.status_lbl.config(text=text)
        self.dot.config(fg=color)
        self.phase_lbl.config(text=phase or "")

    def set_hero(self, name):
        self.hero_lbl.config(text="当前英雄：" + (name or "—"))

    def set_data_info(self, main_text, sub_text="", color=MUTED):
        self.data_lbl.config(text=main_text)
        self.data_sub.config(text=sub_text, fg=color)

    def set_update_busy(self, busy):
        try:
            if busy:
                self.update_btn.config(text="正在检查…", state="disabled")
            else:
                self.update_btn.config(text="检查数据更新", state="normal")
        except Exception:
            pass

    def set_candidates(self, cands):
        for w in self.cand_frame.winfo_children():
            w.destroy()
        if not cands:
            self.cand_empty = tk.Label(self.cand_frame, text="尚未识别到三选一界面", bg=CARD, fg=MUTED,
                                       font=("Microsoft YaHei", 9))
            self.cand_empty.pack(anchor="w")
            return
        for i, c in enumerate(cands[:3]):
            pos = c.get("pos", i)
            tag = "  ★首推" if c.get("best") else ""
            obs = c.get("ownedBestSyn")
            link = ""
            if obs and obs.get("gain") is not None:
                link = "  联动%s %+.1f%%" % (obs.get("partnerName") or "", obs.get("gain") or 0)
            txt = "%d  %s   %s 分   %s%s%s" % (
                pos + 1, c.get("name"), c.get("total"),
                c.get("build", {}).get("archetypeCn") if c.get("build") else "", link, tag)
            b = tk.Button(self.cand_frame, text=txt, command=lambda idx=pos: self.app.mark_pick(idx),
                          bg="#1a2740" if not c.get("best") else "#2a3148",
                          fg=GOLD if c.get("best") else TEXT, relief="flat",
                          anchor="w", padx=10, pady=5, activebackground=BTN_HOVER, activeforeground=TEXT,
                          cursor="hand2", font=("Microsoft YaHei", 9))
            b.pack(fill="x", pady=2)

    def set_owned(self, owned):
        if not owned:
            self.owned_lbl.config(text="（暂无）")
        else:
            self.owned_lbl.config(text="  ·  ".join(x.get("name") or "" for x in owned))

    def set_auto(self, on):
        self.btn_auto.config(text="自动识别：%s  F7" % ("开" if on else "关"))

    def set_overlay(self, on):
        self.btn_overlay.config(text="悬浮窗：%s  F8" % ("显示" if on else "隐藏"))

    def log(self, msg):
        try:
            self.log_box.configure(state="normal")
            self.log_box.insert("end", msg + "\n")
            lines = int(self.log_box.index("end-1c").split(".")[0])
            if lines > 200:
                self.log_box.delete("1.0", "end-%d.0" % 150)
            self.log_box.see("end")
            self.log_box.configure(state="disabled")
        except Exception:
            pass
