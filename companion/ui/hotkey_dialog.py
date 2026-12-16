import tkinter as tk
from tkinter import ttk, messagebox

OPTIONS = [
    ("F1", "f1"), ("F2", "f2"), ("F3", "f3"), ("F4", "f4"), ("F5", "f5"), ("F6", "f6"),
    ("F7", "f7"), ("F8", "f8"), ("F9", "f9"), ("F10", "f10"), ("F11", "f11"), ("F12", "f12"),
    ("Insert", "insert"), ("Home", "home"), ("PageUp", "page_up"), ("PageDown", "page_down"),
    ("End", "end"), ("Delete", "delete"),
]
LABEL_BY_KEY = {k: label for label, k in OPTIONS}
KEY_BY_LABEL = {label: k for label, k in OPTIONS}
ROWS = [
    ("scan", "立即识别"),
    ("toggle_auto", "自动识别开关"),
    ("toggle_overlay", "悬浮窗显示/隐藏"),
    ("toggle_fold", "折叠/展开悬浮窗"),
    ("pick1", "记录左卡"),
    ("pick2", "记录中卡"),
    ("pick3", "记录右卡"),
    ("control", "调出控制面板"),
]
BG = "#0e1524"
CARD = "#141d30"
TEXT = "#f0e9da"
MUTED = "#94a1b5"
GOLD = "#e9c47a"


class HotkeyDialog:
    def __init__(self, parent, current, on_save):
        self.on_save = on_save
        self.top = tk.Toplevel(parent)
        self.top.title("热键设置")
        self.top.configure(bg=BG)
        self.top.resizable(False, False)
        self.top.transient(parent)
        self.top.attributes("-topmost", True)
        self.vars = {}
        tk.Label(self.top, text="自定义全局热键", bg=BG, fg=TEXT,
                 font=("Microsoft YaHei", 13, "bold")).pack(anchor="w", padx=18, pady=(14, 2))
        tk.Label(self.top, text="如果 F 键和笔记本 Fn/其它软件冲突，可以换成 Insert、Home、PageUp 等。",
                 bg=BG, fg=MUTED, font=("Microsoft YaHei", 8)).pack(anchor="w", padx=18, pady=(0, 10))
        body = tk.Frame(self.top, bg=CARD, highlightbackground="#25324a", highlightthickness=1)
        body.pack(fill="x", padx=16, pady=(0, 10))
        for key, label in ROWS:
            row = tk.Frame(body, bg=CARD)
            row.pack(fill="x", padx=14, pady=5)
            tk.Label(row, text=label, bg=CARD, fg=MUTED, width=18, anchor="w",
                     font=("Microsoft YaHei", 9)).pack(side="left")
            cur = current.get(key) or ""
            var = tk.StringVar(value=LABEL_BY_KEY.get(cur, "F6"))
            self.vars[key] = var
            ttk.Combobox(row, state="readonly", values=[o[0] for o in OPTIONS], textvariable=var,
                         width=14, font=("Microsoft YaHei", 9)).pack(side="left")
        btns = tk.Frame(self.top, bg=BG)
        btns.pack(fill="x", padx=16, pady=(0, 14))
        tk.Button(btns, text="取消", command=self.top.destroy, bg="#1c2940", fg=TEXT, relief="flat",
                  activebackground="#26364f", activeforeground=TEXT, bd=0, padx=16, pady=5,
                  cursor="hand2", font=("Microsoft YaHei", 9)).pack(side="right")
        tk.Button(btns, text="保存热键", command=self._save, bg="#2a3148", fg=GOLD, relief="flat",
                  activebackground="#333c58", activeforeground=GOLD, bd=0, padx=16, pady=5,
                  cursor="hand2", font=("Microsoft YaHei", 9, "bold")).pack(side="right", padx=(0, 8))
        try:
            self.top.update_idletasks()
            self.top.geometry("+%d+%d" % (parent.winfo_rootx() + 30, parent.winfo_rooty() + 120))
        except Exception:
            pass

    def _save(self):
        result = {}
        for key, _ in ROWS:
            label = self.vars[key].get()
            result[key] = KEY_BY_LABEL.get(label, "f6")
        vals = [v for k, v in result.items() if k != "control"]
        if len(set(vals)) != len(vals):
            messagebox.showwarning("热键冲突", "同一按键不能绑定多个功能，请修改后再保存。", parent=self.top)
            return
        try:
            self.on_save(result)
            self.top.destroy()
        except Exception as e:
            messagebox.showerror("保存失败", str(e), parent=self.top)
