"""Game window detection and screen capture (read-only)."""
import ctypes
import time

import mss
import psutil
from PIL import Image, ImageGrab

try:
    import win32gui
    import win32process
except Exception:  # pragma: no cover
    win32gui = None
    win32process = None

DPI_SET = False


def enable_dpi_awareness():
    global DPI_SET
    if DPI_SET:
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass
    DPI_SET = True


def _proc_name(hwnd):
    try:
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        return psutil.Process(pid).name().lower()
    except Exception:
        return ""


def cursor_pos():
    """Current mouse cursor position in screen pixels (or None)."""
    try:
        import win32api
        return win32api.GetCursorPos()
    except Exception:
        return None


def find_game_window():
    """Return client rect of the in-game window, or None."""
    if win32gui is None:
        return None
    found = []

    def cb(hwnd, _):
        try:
            if not win32gui.IsWindowVisible(hwnd):
                return
            title = win32gui.GetWindowText(hwnd) or ""
            if "league of legends" not in title.lower():
                return
            pname = _proc_name(hwnd)
            if pname and pname not in ("league of legends.exe", "league of legends (tm) client.exe"):
                return
            cr = win32gui.GetClientRect(hwnd)
            w, h = cr[2] - cr[0], cr[3] - cr[1]
            if w < 640 or h < 480:
                return
            pt = win32gui.ClientToScreen(hwnd, (0, 0))
            found.append({"hwnd": hwnd, "title": title, "left": pt[0], "top": pt[1], "width": w, "height": h})
        except Exception:
            pass

    try:
        win32gui.EnumWindows(cb, None)
    except Exception:
        return None
    if not found:
        return None
    # prefer the big in-game window
    found.sort(key=lambda r: -(r["width"] * r["height"]))
    return found[0]


def is_foreground(hwnd):
    if win32gui is None or not hwnd:
        return False
    try:
        fg = win32gui.GetForegroundWindow()
        if fg == hwnd:
            return True
        _, p1 = win32process.GetWindowThreadProcessId(fg)
        _, p2 = win32process.GetWindowThreadProcessId(hwnd)
        return p1 == p2
    except Exception:
        return False


def grab_rect(rect):
    """Capture a screen rect into a PIL RGB image. rect = left, top, width, height."""
    try:
        with mss.mss() as sct:
            shot = sct.grab({"left": int(rect["left"]), "top": int(rect["top"]),
                             "width": int(rect["width"]), "height": int(rect["height"])})
            return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
    except Exception:
        l, t = int(rect["left"]), int(rect["top"])
        return ImageGrab.grab(bbox=(l, t, l + int(rect["width"]), t + int(rect["height"])), all_screens=True).convert("RGB")


def primary_screen_rect():
    with mss.mss() as sct:
        m = sct.monitors[0]
        return {"left": m["left"], "top": m["top"], "width": m["width"], "height": m["height"]}


def window_rect_for_tk(win):
    """Rect for a tkinter Toplevel/Tk window."""
    win.update_idletasks()
    win.update()
    return {"left": win.winfo_rootx(), "top": win.winfo_rooty(),
            "width": win.winfo_width(), "height": win.winfo_height()}
