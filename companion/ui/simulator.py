import random
import tkinter as tk

from PIL import Image, ImageDraw, ImageTk

from core import capture, paths
from ui import theme as T

RARITY_COLOR = {
    "prismatic": (201, 139, 255, 255),
    "gold": (227, 191, 111, 255),
    "silver": (203, 213, 226, 255),
}


class SimulatorWindow:
    def __init__(self, parent, ds, on_change=None):
        self.ds = ds
        self.on_change = on_change
        self.win = tk.Toplevel(parent)
        self.win.title("ARAM Simulator")
        self.win.configure(bg="#0b1220")
        self.win.resizable(False, False)
        self.win.attributes("-topmost", True)
        self.label = tk.Label(self.win, bd=0, bg="#0b1220")
        self.label.pack()
        bar = tk.Frame(self.win, bg="#0b1220")
        bar.pack(fill="x", pady=8)
        tk.Button(bar, text="换一组", command=self.new_round, bg="#1c2740", fg="#e9dcc0",
                  activebackground="#26344f", relief="flat", padx=18, pady=5).pack(side="left", padx=(18, 8))
        tk.Button(bar, text="模拟选完卡", command=self.show_done, bg="#1c2740", fg="#e9dcc0",
                  activebackground="#26344f", relief="flat", padx=18, pady=5).pack(side="left", padx=(8, 0))
        tk.Button(bar, text="关闭", command=self.close, bg="#1c2740", fg="#e9dcc0",
                  activebackground="#26344f", relief="flat", padx=18, pady=5).pack(side="left", padx=(8, 0))
        self.hero = None
        self.done = False
        self.picks = []
        self._photo = None
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Escape>", lambda e: self.close())
        self.new_round()

    def exists(self):
        try:
            return bool(self.win.winfo_exists())
        except Exception:
            return False

    def close(self):
        try:
            self.win.destroy()
        except Exception:
            pass

    def rect(self):
        return capture.window_rect_for_tk(self.win)

    def image_rect(self):
        """Only the 1280x720 card canvas (excludes title bar and buttons)."""
        return capture.window_rect_for_tk(self.label)

    def set_hero(self, champ):
        self.hero = champ
        self.new_round()

    def show_done(self):
        """Blank the card screen to simulate 'player picked a card' (for testing auto-record)."""
        self.done = True
        self.render()
        if self.on_change:
            self.on_change()

    def new_round(self):
        self.done = False
        ds = self.ds
        champ = self.hero
        if champ is None:
            champs = ds.champ_list()
            champ = random.choice(champs)
            self.hero = champ
        pool = ds.hero_augments(champ)
        if len(pool) < 3:
            pool = list(ds.augments.values())
        by_rarity = {}
        for au in pool:
            by_rarity.setdefault(au.get("rarity") or "silver", []).append(au)
        rare = random.choice([r for r, v in by_rarity.items() if len(v) >= 3] or list(by_rarity.keys()))
        picks = random.sample(by_rarity[rare], 3)
        self.picks = picks
        self.render()
        if self.on_change:
            self.on_change()

    def render(self):
        W, H = 1280, 720
        img = Image.new("RGB", (W, H), (9, 15, 27))
        d = ImageDraw.Draw(img)
        if self.done:
            d.text((W // 2, 330), "已选择卡牌（模拟）", font=T.get_font(24, True),
                   fill=(210, 200, 180), anchor="mm")
            d.text((W // 2, 380), "等待助手自动记录并切换为当前构筑推荐…", font=T.get_font(15),
                   fill=(120, 132, 152), anchor="mm")
            self._photo = ImageTk.PhotoImage(img)
            self.label.configure(image=self._photo)
            return
        # backdrop hint
        for i in range(0, H, 4):
            shade = int(9 + 6 * (1 - i / H))
            d.line([0, i, W, i], fill=(shade, shade + 5, shade + 15))
        d.text((W // 2, 34), "海克斯大乱斗 · 三选一模拟界面", font=T.get_font(15, True),
               fill=(120, 132, 152), anchor="mm")
        cw, ch, gap = 250, 430, 26
        total = cw * 3 + gap * 2
        x0 = (W - total) // 2
        y0 = 98
        for i, au in enumerate(self.picks):
            x = x0 + i * (cw + gap)
            rc = RARITY_COLOR.get(au.get("rarity"), RARITY_COLOR["silver"])
            d.rounded_rectangle([x, y0, x + cw, y0 + ch], radius=14, fill=(13, 21, 36),
                                outline=rc, width=3)
            d.rounded_rectangle([x + 6, y0 + 6, x + cw - 6, y0 + ch - 6], radius=10,
                                outline=(255, 255, 255, 20), width=1)
            # icon
            isz = 96
            icon_path = paths.asset_path(au.get("icon") or "")
            tile = T.icon_tile(icon_path, isz, radius=18, bg=(20, 30, 48, 255), border=(90, 100, 120, 120))
            img.paste(tile, (x + (cw - isz) // 2, y0 + 40), tile)
            # name (around 42% of screen height: y0+202)
            ny = y0 + 196
            d.text((x + cw // 2, ny), au.get("name") or "", font=T.get_font(20, True),
                   fill=(244, 238, 226), anchor="mm")
            d.text((x + cw // 2, ny + 28), au.get("rarityCn") or "", font=T.get_font(11),
                   fill=rc, anchor="mm")
            # description
            desc = au.get("detail") or "（暂无描述）"
            lines = T.wrap_text(d, desc, T.get_font(12), cw - 34, 7)
            for li, line in enumerate(lines):
                d.text((x + cw // 2, ny + 62 + li * 19), line, font=T.get_font(12),
                       fill=(176, 186, 202), anchor="ma")
        # reroll pill
        d.rounded_rectangle([W // 2 - 78, 592, W // 2 + 78, 630], radius=10, fill=(22, 32, 50),
                            outline=(90, 104, 128), width=1)
        d.text((W // 2, 611), "刷新", font=T.get_font(13, True), fill=(220, 210, 190), anchor="mm")
        self._photo = ImageTk.PhotoImage(img)
        self.label.configure(image=self._photo)
