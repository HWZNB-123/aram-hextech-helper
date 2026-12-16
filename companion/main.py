import os
import queue
import sys
import threading
import time
import traceback

BASE = os.path.dirname(os.path.abspath(__file__))
if BASE not in sys.path:
    sys.path.insert(0, BASE)

import tkinter as tk

from core import capture, game_api, paths, recommend, updater
from core.data import DataStore
from core.recognizer import AugmentRecognizer
from core.settings import Settings
from ui.control import ControlWindow
from ui.overlay import Overlay
from ui.simulator import SimulatorWindow


class App:
    def __init__(self):
        capture.enable_dpi_awareness()
        self.ds = DataStore()
        self.settings = Settings()
        self.pinyin_map = self.ds.raw.get("pinyin") or {}
        self.recognizer = AugmentRecognizer(self.ds)

        self.hero = None
        self.hero_source = ""
        self.game_state = {"connected": False, "source": "none", "phase": ""}
        self.candidates = []
        self.candidates_by_pos = []
        self.owned = []
        self.miss_count = 0
        self.auto_scan = bool(self.settings.get("auto_scan", True))
        if "--demo" in sys.argv:
            self.auto_scan = True
        self.user_overlay_on = True
        self.scanning = False
        self._scan_lock = threading.Lock()
        self._stop = threading.Event()
        self.last_auto_ts = 0.0
        self.simulator = None
        self.sim_rect = None
        self.sim_active = False
        self._last_sig = None
        self._suppress_until = 0.0
        self._last_slow = 0.0
        self._updating = False
        self._last_update_check = time.time()
        self.update_manifest = None
        self.source_latest_info = None
        self.update_last_error = None
        self.live_ctx = {"gold": None, "items": [], "enemies": []}
        self._ctx_gold_shown = None
        self._last_live_refresh = 0.0
        self._round_pick_id = None
        self.last_round = None
        self._auto_picked = False
        self._warned_no_window = False
        self._hotkeys = self._load_hotkeys()
        self.overlay_dragging = False
        self._no_card_since = None
        self._boxes_no_text_since = None
        self._heartbeat_ts = 0.0
        self._last_cap_save = 0.0
        self._cursor_samples = []
        self._round_started_ts = 0.0
        self._round_rect = None
        self._clicks = []
        self._log_file = os.path.join(paths.log_dir(), "helper.log")

        self.root = tk.Tk()
        self.root.withdraw()
        self.root.deiconify()
        self.control = ControlWindow(self.root, self, self.ds, self.settings)
        self.overlay = Overlay(self.root, self.ds, self.settings)
        self.overlay.set_hotkeys(self.hotkey_labels())
        self.overlay.set_toggle_callback(self.toggle_fold)
        self.overlay.set_visible(False)
        self.control.update_hotkey_label(self.hotkey_labels())

        labels = self.hotkey_labels()
        self.ui(self.control.set_auto, self.auto_scan)
        self.ui(self.control.log, "海克斯助手已启动。%s 识别；%s 自动识别；%s 悬浮窗；%s 记录选卡；%s 调出面板。" % (
            labels["scan"], labels["auto"], labels["overlay"], "/".join(labels["pick"]), labels["control"]))
        self.ui(self.control.log, "数据：ARAMKit %s（%s）· 只读截屏识别，不读内存、不自动操作。" % (
            self.ds.meta.get("patch", "?"), self.ds.meta.get("dataDate", "?")))
        self.ui(self._refresh_data_info_ui)

        threading.Thread(target=self._warm_up, daemon=True).start()
        self.poller = game_api.GamePoller(self._on_state, self.ds,
                                          extra_path_fn=lambda: self.settings.get("lol_path", "") or "")
        self.poller.start()
        threading.Thread(target=self._auto_loop, daemon=True).start()
        self._start_hotkeys()
        self._start_mouse_listener()
        self.root.after(500, self._tick)
        self.root.after(3500, self._initial_update_check)
        if "--demo" in sys.argv:
            self.root.after(1600, self.open_simulator)
            if "--demo-autopick" in sys.argv:
                self.root.after(9000, self._demo_finish)
            if "--demo-refresh" in sys.argv:
                self.root.after(9000, self._demo_refresh)

    # ---------------- thread-safe UI helper ----------------
    def ui(self, fn, *args):
        try:
            self.root.after(0, lambda: fn(*args))
        except Exception:
            pass

    def log(self, msg):
        line = time.strftime("%H:%M:%S ") + str(msg)
        print("[ARAMHelper]", line, flush=True)
        try:
            with open(self._log_file, "a", encoding="utf-8") as f:
                f.write(time.strftime("%Y-%m-%d ") + line + "\n")
        except Exception:
            pass
        self.ui(self.control.log, line)

    def _warm_up(self):
        try:
            self.recognizer.warm_up()
            try:
                from PIL import Image as _PILImage
                self.recognizer.precheck(_PILImage.new("RGB", (2560, 1440)))
            except Exception:
                pass
            self.log("OCR 引擎已就绪。")
        except Exception as e:
            self.log("OCR 初始化失败：%r" % (e,))

    # ---------------- hotkeys config ----------------
    def _load_hotkeys(self):
        defaults = {"scan": "f6", "toggle_auto": "f7", "toggle_overlay": "f8", "toggle_fold": "f5",
                    "pick1": "f9", "pick2": "f10", "pick3": "f11", "control": "f12"}
        loaded = self.settings.get("hotkeys") or {}
        out = dict(defaults)
        if isinstance(loaded, dict):
            for k, v in loaded.items():
                if k in out and isinstance(v, str) and v.strip():
                    out[k] = v.strip().lower()
        return out

    @staticmethod
    def _hotkey_display(k):
        special = {"page_up": "PageUp", "page_down": "PageDown"}
        k = k or ""
        return special.get(k, k.upper() if len(k) <= 3 else k.capitalize())

    def hotkey_labels(self):
        hk = self._hotkeys
        return {
            "scan": self._hotkey_display(hk.get("scan")),
            "auto": self._hotkey_display(hk.get("toggle_auto")),
            "overlay": self._hotkey_display(hk.get("toggle_overlay")),
            "fold": self._hotkey_display(hk.get("toggle_fold")),
            "pick": [self._hotkey_display(hk.get("pick1")), self._hotkey_display(hk.get("pick2")),
                     self._hotkey_display(hk.get("pick3"))],
            "control": self._hotkey_display(hk.get("control")),
        }

    def apply_hotkeys(self, mapping):
        defaults = {"scan": "f6", "toggle_auto": "f7", "toggle_overlay": "f8", "toggle_fold": "f5",
                    "pick1": "f9", "pick2": "f10", "pick3": "f11", "control": "f12"}
        for k in defaults:
            if mapping and mapping.get(k):
                self._hotkeys[k] = mapping[k]
        self.settings.set("hotkeys", dict(self._hotkeys))
        labels = self.hotkey_labels()
        self.overlay.set_hotkeys(labels)
        self.control.update_hotkey_label(labels)
        self.log("热键已更新：%s 识别 / %s 自动 / %s 悬浮窗 / %s 选卡 / %s 面板" % (
            labels["scan"], labels["auto"], labels["overlay"], "/".join(labels["pick"]), labels["control"]))

    def open_hotkey_dialog(self):
        try:
            from ui.hotkey_dialog import HotkeyDialog
            HotkeyDialog(self.root, dict(self._hotkeys), self.apply_hotkeys)
        except Exception as e:
            self.log("打开热键设置失败：%r" % (e,))

    def toggle_fold(self):
        """F5: shrink/expand the overlay (simple recommend mode or folded build bar)."""
        if self.overlay.mode == "recommend" and self.candidates:
            new_val = not bool(self.settings.get("simple_mode", False))
            self.settings.set("simple_mode", new_val)
            self.log("悬浮窗推荐样式：%s" % ("简洁（只看首推）" if new_val else "详细"))
        else:
            new_fold = not bool(self.settings.get("auto_fold", True))
            self.settings.set("auto_fold", new_fold)
            self.log("悬浮窗：%s" % ("已折叠为小条（按 %s 展开）" % self.hotkey_labels()["fold"] if new_fold
                                   else "已展开完整构筑（按 %s 收起）" % self.hotkey_labels()["fold"]))
        try:
            self.control.sync_view_settings()
            self.control.update_hotkey_label(self.hotkey_labels())
        except Exception:
            pass
        self.overlay.refresh()
        self.overlay.set_visible(True)

    def _start_mouse_listener(self):
        try:
            from pynput import mouse

            def on_click(x, y, button, pressed):
                if pressed:
                    now = time.time()
                    try:
                        self._clicks.append((now, float(x), float(y)))
                        if len(self._clicks) > 16:
                            self._clicks = [c for c in self._clicks if now - c[0] < 15.0][-16:]
                    except Exception:
                        pass

            self._mouse_listener = mouse.Listener(on_click=on_click)
            self._mouse_listener.daemon = True
            self._mouse_listener.start()
        except Exception as e:
            self.log("鼠标点击监听不可用（自动记录将需要手动按选卡键）：%r" % (e,))

    # ---------------- data update ----------------
    def _manifest_url(self):
        u = (self.settings.get("update_manifest_url") or "").strip()
        return u or updater.DEFAULT_MANIFEST_URL

    def _initial_update_check(self):
        if self.settings.get("auto_update", True) and not self._updating:
            self._last_update_check = time.time()
            self.check_updates(auto=True)

    def _refresh_data_info_ui(self, status=None, color=None):
        meta = self.ds.meta or {}
        patch = meta.get("patch", "?")
        date = meta.get("dataDate", "?")
        online = (self.ds.source_path == paths.user_data_file())
        main = "%s · %s · %s" % (patch, date, "在线数据" if online else "内置数据")
        bits = []
        scope = str(meta.get("scope") or "").strip()
        if scope:
            bits.append(scope)
        if status is None:
            if self._updating:
                status, color = "正在检查更新…", "#e9c47a"
            elif self.update_last_error:
                status, color = "检查失败（离线可正常使用当前数据）", "#e0a45c"
            elif self.update_manifest:
                sl = self.source_latest_info or {}
                if sl.get("dataDate") and sl.get("dataDate") != date:
                    status, color = "已是最新 · ARAMKit 已有 %s 的数据待发布" % sl.get("dataDate"), "#e0a45c"
                elif sl.get("dataDate") == date:
                    status, color = "已是最新 · 与 ARAMKit 同步", "#7bd88f"
                else:
                    status, color = "已是最新", "#7bd88f"
            else:
                status, color = "尚未检查更新", "#94a1b5"
        bits.append(status)
        self.control.set_data_info(main, " · ".join(bits), color)

    def check_updates(self, auto=False):
        if self._updating:
            return
        self._updating = True
        self._last_update_check = time.time()
        self.ui(self.control.set_update_busy, True)
        self.ui(self._refresh_data_info_ui)
        threading.Thread(target=self._update_worker, args=(bool(auto),), daemon=True).start()

    def _update_worker(self, auto):
        err = None
        try:
            url = self._manifest_url()
            manifest = None
            if url:
                try:
                    manifest = updater.read_manifest(url)
                except Exception as e:
                    err = str(e)
            if manifest:
                self.update_manifest = manifest
                local_meta = updater.local_meta_with_hash(self.ds.source_path)
                if updater.is_newer(manifest, local_meta):
                    self.log("发现新数据 %s（%s），开始下载…" % (
                        manifest.get("dataVersion") or manifest.get("dataDate"), manifest.get("dataDate")))
                    try:
                        data = updater.download_pack(manifest, url)
                        m = data.get("meta") or {}
                        self.log("数据包已下载并通过校验：%s（%s）。" % (m.get("dataVersion") or m.get("dataDate"), m.get("dataDate")))
                        self.ui(self._reload_data, manifest)
                    except Exception as e:
                        err = "下载/校验失败：%s" % e
                        self.log("更新失败：%s（已保留当前数据）" % e)
                else:
                    self.log("数据已是最新：%s（%s）。" % (
                        self.ds.meta.get("dataVersion") or self.ds.meta.get("patch"), self.ds.meta.get("dataDate")))
            elif err:
                self.log("检查更新失败：%s" % err)
            sl = updater.source_latest()
            self.source_latest_info = sl
            self.update_last_error = err
            if manifest and sl and sl.get("dataDate") and sl.get("dataDate") != (self.update_manifest.get("dataDate") or ""):
                self.log("提示：ARAMKit 数据源日期为 %s，当前发布的数据包为 %s。" % (
                    sl.get("dataDate"), self.update_manifest.get("dataDate")))
        except Exception as e:
            self.update_last_error = ("%r" % (e,))[:160]
            self.log("检查更新异常：%r" % (e,))
        finally:
            self._updating = False
            self.ui(self.control.set_update_busy, False)
            self.ui(self._refresh_data_info_ui)

    def _reload_data(self, manifest=None):
        old_ds = self.ds
        old_hero = self.hero
        try:
            new_ds = DataStore()
        except Exception as e:
            try:
                updater.rollback()
            except Exception:
                pass
            self.log("新数据加载失败，已回滚：%r" % (e,))
            self.update_last_error = "新数据加载失败，已回滚"
            return
        self.ds = new_ds
        self.pinyin_map = new_ds.raw.get("pinyin") or {}
        self.recognizer = AugmentRecognizer(new_ds)
        threading.Thread(target=self.recognizer.warm_up, daemon=True).start()
        try:
            self.poller.ds = new_ds
        except Exception:
            pass
        if self.simulator and self.simulator.exists():
            self.simulator.ds = new_ds
        if old_hero:
            self.hero = new_ds.champ_by_any(old_hero.get("id") or old_hero.get("slug")) or old_hero
        self.owned = [a for a in self.owned if str(a) in new_ds.augments]
        if self.candidates_by_pos:
            ids = [c["id"] for c in sorted(self.candidates_by_pos, key=lambda c: c.get("pos", 0))]
            scored = recommend.recommend_candidates(new_ds, self.hero, ids, self.owned)
            for c in scored:
                try:
                    c["pos"] = ids.index(c["id"])
                except ValueError:
                    c["pos"] = 0
                c["posLabel"] = ["左", "中", "右"][c["pos"]] if c["pos"] < 3 else ""
            scored.sort(key=lambda c: -c["total"])
            for i, c in enumerate(scored):
                c["rank"] = i + 1
                c["best"] = (i == 0)
            self.candidates = scored
            self.candidates_by_pos = sorted(scored, key=lambda c: c.get("pos", 0))
            self.control.set_candidates(self.candidates_by_pos)
            self.overlay.show_recommend(self.hero.get("name") if self.hero else "", scored, self.owned,
                                        self._recommend_build_for_display(scored),
                                        recommend.refresh_suggestion(scored))
        else:
            self.refresh_build_view()
        self.control.set_hero(self.hero.get("name") if self.hero else "")
        if self.hero:
            self.control.set_owned(recommend.build_summary(new_ds, self.hero, self.owned)["owned"])
        self._last_sig = None
        meta = new_ds.meta or {}
        self.log("数据已切换到 %s（%s），来源：%s。" % (
            meta.get("dataVersion") or meta.get("patch"), meta.get("dataDate"),
            "在线更新" if new_ds.source_path == paths.user_data_file() else "内置"))
        self.source_latest_info = None
        self.update_last_error = None
        self._refresh_data_info_ui()

    # ---------------- game state ----------------
    def _on_state(self, state):
        self.game_state = state
        champ = None
        if state.get("champion"):
            champ = self.ds.champ_by_any(state["champion"])
        self.ui(self._apply_state, state, champ)

    def _apply_state(self, state, champ):
        if state.get("connected"):
            if state.get("source") == "live":
                self.control.set_status("对局中 · 已连接游戏", "#7bd88f", "LIVE")
            elif state.get("phase"):
                self.control.set_status("已连接客户端 · %s" % state.get("phase"), "#e9c47a", "LCU")
            else:
                self.control.set_status("已连接客户端", "#e9c47a", "LCU")
        else:
            self.control.set_status("等待客户端 / 对局", "#6b7890", "OFFLINE")
        if not champ and not self.hero:
            # Live API / LCU may both be unavailable; reuse the last known champion while in a game
            in_game = (state.get("phase") == "InProgress") or bool(capture.find_game_window())
            if in_game:
                last = self.settings.get("last_champion")
                if last:
                    champ = self.ds.champ_by_any(last)
        if champ and champ.get("slug") != (self.hero or {}).get("slug"):
            self.set_hero(champ, source="auto")
            if self.simulator and self.simulator.exists():
                self.simulator.set_hero(champ)
        if state.get("source") == "live":
            gw_now = capture.find_game_window()
            if gw_now:
                self._warned_no_window = False
            elif not self._warned_no_window:
                self._warned_no_window = True
                self.log("检测到对局但未找到游戏窗口：请把游戏显示模式设为「无边框」，否则悬浮窗无法显示。")
        self._apply_live_context(state)
        self._refresh_overlay_visibility()

    def _apply_live_context(self, state):
        items = []
        for x in state.get("items") or []:
            try:
                items.append(int(x))
            except (TypeError, ValueError):
                pass
        enemies = [str(x) for x in (state.get("enemies") or []) if x]
        gold = state.get("gold")
        prev = self.live_ctx or {}
        changed = (items != list(prev.get("items") or []) or enemies != list(prev.get("enemies") or []))
        shown_gold = self._ctx_gold_shown
        gold_changed = (gold is not None and (shown_gold is None or abs(gold - shown_gold) >= 120)
                        and time.time() - self._last_live_refresh > 4.0)
        if not changed and not gold_changed:
            # keep latest gold for calculations without forcing a redraw
            self.live_ctx = {"gold": gold if gold is not None else prev.get("gold"),
                             "items": items, "enemies": enemies}
            return
        self.live_ctx = {"gold": gold, "items": items, "enemies": enemies}
        self._ctx_gold_shown = gold
        self._last_live_refresh = time.time()
        if not self.hero:
            return
        if self.candidates:
            rec = self._recommend_build_for_display(self.candidates)
            self.overlay.show_recommend(self.hero.get("name") or "", self.candidates, self.owned, rec,
                                        recommend.refresh_suggestion(self.candidates))
        elif self.overlay.mode == "build":
            self.refresh_build_view()

    def set_hero(self, champ, source="manual"):
        self.hero = champ
        self.hero_source = source
        self.owned = []
        self.candidates = []
        self.candidates_by_pos = []
        self._last_sig = None
        self._suppress_until = 0.0
        self._warned_no_hero = False
        self._round_pick_id = None
        self.last_round = None
        self._auto_picked = False
        self._boxes_no_text_since = None
        self.control.set_hero(champ.get("name") if champ else "")
        self.control.set_candidates([])
        self.control.set_owned([])
        if champ:
            label = {"auto": "自动识别", "manual": "手动指定", "demo": "模拟器随机"}.get(source, source)
            self.log("当前英雄：%s（%s）" % (champ.get("name"), label))
            try:
                self.settings.set("last_champion", champ.get("slug"))
            except Exception:
                pass
            if self.simulator and self.simulator.exists():
                self.simulator.set_hero(champ)
        self.refresh_build_view()
        self._refresh_overlay_visibility()

    def set_hero_manual(self, champ):
        self.set_hero(champ, source="manual")

    # ---------------- overlay ----------------
    def _refresh_overlay_visibility(self):
        gw = capture.find_game_window()
        sim = self.sim_active and self.sim_rect is not None
        should_show = self.user_overlay_on and (bool(gw) or sim)
        if should_show:
            if gw:
                self.overlay.set_game_rect(gw)
            elif sim:
                self.overlay.set_game_rect(self.sim_rect)
            self.overlay.set_visible(True)
        else:
            self.overlay.set_visible(False)

    def toggle_overlay(self):
        self.user_overlay_on = not self.user_overlay_on
        self.ui(self.control.set_overlay, self.user_overlay_on)
        self._refresh_overlay_visibility()
        if self.user_overlay_on:
            self.overlay.refresh()
        self.log("悬浮窗：%s" % ("显示" if self.user_overlay_on else "隐藏"))

    def toggle_auto(self):
        self.auto_scan = not self.auto_scan
        self.settings.set("auto_scan", self.auto_scan)
        self.ui(self.control.set_auto, self.auto_scan)
        self.log("自动识别：%s" % ("开" if self.auto_scan else "关"))

    def on_setting_changed(self, key):
        if key in ("overlay_pos", "scale", "opacity", "simple_mode", "auto_fold"):
            self.overlay.refresh()

    def start_overlay_drag(self):
        if self.overlay_dragging:
            return
        if not self.user_overlay_on or not self.overlay.visible:
            self.log("悬浮窗当前未显示，无法拖动。")
            return
        self.overlay_dragging = True
        self.control.set_dragging(True)
        self.overlay.set_draggable(True, self._overlay_pos_saved)
        self.log("拖动悬浮窗到合适位置后松开鼠标，位置会自动保存。")

    def _overlay_pos_saved(self, nx, ny):
        self.overlay_dragging = False
        self.control.set_dragging(False)
        self.settings.set("overlay_nx", round(float(nx), 4))
        self.settings.set("overlay_ny", round(float(ny), 4))
        self.overlay.refresh()
        self.log("悬浮窗位置已保存。")

    def reset_overlay_pos(self):
        self.overlay_dragging = False
        self.control.set_dragging(False)
        if self.overlay.dragging:
            self.overlay.set_draggable(False)
        self.settings.set("overlay_nx", None)
        self.settings.set("overlay_ny", None)
        self.overlay.refresh()
        self.log("悬浮窗位置已重置为默认（左侧）。")

    def refresh_build_view(self):
        if not self.hero:
            self.overlay.show_idle("海克斯助手待命")
            return
        summary = recommend.build_summary(self.ds, self.hero, self.owned)
        build = self._enrich_build(self.ds.best_build(self.hero, self.owned))
        self.overlay.show_build(self.hero.get("name") or "", summary, build)

    def _enrich_build(self, build):
        if not build:
            return None
        b = dict(build)
        ctx = self.live_ctx or {}
        gold = ctx.get("gold")
        owned = [str(x) for x in (ctx.get("items") or [])]
        b["gold"] = int(gold) if isinstance(gold, (int, float)) else None
        b["owned_ids"] = owned
        seq, seen = [], set()
        for it in (b.get("order") or []) + (b.get("six") or []):
            if not it:
                continue
            iid = str(it.get("id"))
            if iid in seen:
                continue
            seen.add(iid)
            info = self.ds.items.get(iid) or {}
            it2 = dict(it)
            it2["cost"] = info.get("gold")
            it2["tags"] = info.get("tags") or []
            seq.append(it2)
        b["seq"] = seq[:6]
        nxt = next((it for it in b["seq"] if str(it.get("id")) not in owned), None) if b["seq"] else None
        b["next_item"] = nxt
        b["next_text"] = None
        if nxt and b["gold"] is not None:
            nm = nxt.get("name") or "下一件"
            cost = nxt.get("cost")
            if cost:
                diff = cost - b["gold"]
                b["next_text"] = ("下一件：%s（金币足够，可买）" % nm) if diff <= 0 else ("下一件：%s（还差 %d 金币）" % (nm, int(diff)))
            else:
                b["next_text"] = "下一件：%s" % nm
        b["enemy_tip"] = recommend.enemy_advice(self.ds, ctx.get("enemies") or [], b)
        return b

    # ---------------- scanning ----------------
    def _current_rect(self, manual=False):
        gw = capture.find_game_window()
        if gw:
            return gw, "game"
        if self.sim_rect:
            return dict(self.sim_rect), "sim"
        return None, None

    def scan_now(self):
        self.ui(self.control.log, "手动触发识别…")
        threading.Thread(target=self._scan_worker, args=(True,), daemon=True).start()

    def _mask_overlay(self, img, rect):
        """Black out our own overlay region so its text never pollutes OCR."""
        try:
            if not getattr(self, "user_overlay_on", True):
                return img
            ov = getattr(self, "overlay", None)
            if ov is None or not getattr(ov, "visible", False):
                return img
            orect = getattr(ov, "screen_rect", None)
            if not orect:
                return img
            ox, oy, ow, oh = orect
            left = max(0, int(ox - rect["left"]))
            top = max(0, int(oy - rect["top"]))
            right = min(img.width, int(ox + ow - rect["left"]))
            bottom = min(img.height, int(oy + oh - rect["top"]))
            if right - left < 2 or bottom - top < 2:
                return img
            out = img.copy()
            out.paste((0, 0, 0), (left, top, right, bottom))
            return out
        except Exception:
            return img

    def _scan_worker(self, manual):
        rect, src = self._current_rect(manual)
        if not rect:
            self.log("未找到游戏窗口。可先打开「模拟三选一」或进入对局后再试。")
            return
        if not self._scan_lock.acquire(blocking=False):
            return
        self.scanning = True
        try:
            img = capture.grab_rect(rect)
            img = self._mask_overlay(img, rect)
            pc = None
            if not manual:
                # cheap scene gate: skip OCR entirely when no card-name rows exist
                try:
                    boxes = self.recognizer.precheck(img)
                    pc = len(boxes) if boxes is not None else None
                except Exception:
                    pc = None
                if pc is not None and pc < 2:
                    if not self.candidates and time.time() - getattr(self, "_heartbeat_ts", 0.0) > 60.0:
                        self._heartbeat_ts = time.time()
                        self.log("扫描中：当前未检测到三选一（预检文字行 %d）" % pc)
                    self._on_no_candidates(False, src)
                    return
            res = self.recognizer.recognize(img, allow_slow=manual)
            cnt = res.get("count", 0)
            if not manual and pc and pc >= 3 and cnt < 2:
                if self.candidates:
                    # a round is already on screen but OCR hiccuped: keep it and retry
                    if self._boxes_no_text_since is None:
                        self._boxes_no_text_since = time.time()
                    self.miss_count = 0
                    self._no_card_since = None
                    if time.time() - self._boxes_no_text_since < 4.0 and cnt == 0:
                        if time.time() - getattr(self, "_boxfail_log_ts", 0.0) > 6.0:
                            self._boxfail_log_ts = time.time()
                            self.log("检测到三选一文字行，但识别未命中强化名，继续重试…")
                        return
                else:
                    self._boxes_no_text_since = None
                    if cnt == 0 and time.time() - getattr(self, "_boxfail_log_ts", 0.0) > 6.0:
                        self._boxfail_log_ts = time.time()
                        self.log("检测到三选一文字行，但未识别出强化名，继续尝试…")
            elif not manual:
                self._boxes_no_text_since = None
            try:
                now_ts = time.time()
                if manual or (pc is not None and pc >= 2 and cnt < 2) or (now_ts - self._last_cap_save >= 15.0):
                    self._last_cap_save = now_ts
                    img.save(os.path.join(paths.log_dir(), "last_capture.png"))
            except Exception:
                pass
            if self.candidates:
                cp = capture.cursor_pos()
                if cp:
                    self._cursor_samples.append((time.time(), float(cp[0]), float(cp[1])))
                    if len(self._cursor_samples) > 30:
                        self._cursor_samples = self._cursor_samples[-30:]
            if manual:
                self.log("识别结果：%d 张（方法 %s，%s）" % (
                    cnt, res.get("method"), res.get("debug")))
            need = 1 if (pc and pc >= 3) else 2
            if cnt >= need:
                self._on_candidates(res["candidates"], manual, src, rect)
            else:
                self._on_no_candidates(manual, src)
        except Exception as e:
            self.log("识别出错：%r" % (e,))
        finally:
            self.scanning = False
            self._scan_lock.release()

    def _on_candidates(self, raw, manual, src, rect=None):
        if not manual and time.time() < self._suppress_until:
            return
        raw = sorted(raw, key=lambda r: r.get("x", 0))[:3]
        ids = [r["id"] for r in raw]
        if not manual and len(ids) < 3 and self.candidates_by_pos:
            cur_ids = {str(c["id"]) for c in self.candidates_by_pos}
            # only ignore when the partial read is a subset of the current round;
            # a refreshed round that shares one card must still update immediately
            if set(ids) <= cur_ids:
                self.miss_count = 0
                return
        sig = ((self.hero or {}).get("slug"), tuple(ids), tuple(self.owned))
        if sig == self._last_sig and not manual:
            self.miss_count = 0
            self._no_card_since = None
            return
        if sig != self._last_sig:
            prev = self.last_round
            same_round = bool(prev and prev.get("by_pos") and
                              sorted(str(c["id"]) for c in prev["by_pos"]) == sorted(str(x) for x in ids))
            if same_round:
                pid = prev.get("picked_id")
                self._round_pick_id = pid if pid in ids else self._round_pick_id
            else:
                # a fresh round right after an auto-record means the previous gap was a refresh
                if (prev and prev.get("auto") and prev.get("auto_id")
                        and time.time() - prev.get("auto_ts", 0) < 3.5):
                    old = prev.get("auto_id")
                    if old in self.owned:
                        self.owned.remove(old)
                        self.log("检测到新一轮三选一，已撤销刚才的自动记录。")
                        self.ui(self.control.set_owned,
                                recommend.build_summary(self.ds, self.hero, self.owned)["owned"])
                self._round_pick_id = None
                self.last_round = None
            self._round_started_ts = time.time()
            if rect:
                self._round_rect = dict(rect)
        self._last_sig = sig
        self._no_card_since = None
        self._boxes_no_text_since = None
        scored = recommend.recommend_candidates(self.ds, self.hero, ids, self.owned)
        raw_by_id = {str(r["id"]): r for r in raw}
        rr = rect or self._round_rect
        rw = float(rr.get("width") or 0) if rr else 0.0
        for c in scored:
            r = raw_by_id.get(str(c["id"]))
            if r and rw > 0:
                frac = float(r.get("x", 0)) / rw
                pos = 0 if frac < 0.39 else (1 if frac < 0.61 else 2)
            else:
                try:
                    pos = ids.index(c["id"])
                except ValueError:
                    pos = 0
            c["pos"] = pos
            c["posLabel"] = ["左", "中", "右"][pos] if 0 <= pos < 3 else ""
            if r and rr:
                c["screen_x"] = rr["left"] + float(r.get("x", 0))
                c["screen_y"] = rr["top"] + float(r.get("y", 0))
        scored.sort(key=lambda c: -c["total"])
        for i, c in enumerate(scored):
            c["rank"] = i + 1
            c["best"] = (i == 0)
        by_pos = sorted(scored, key=lambda c: c.get("pos", 0))
        self.candidates = scored
        self.candidates_by_pos = by_pos
        self.miss_count = 0
        hero_name = self.hero.get("name") if self.hero else "未识别英雄"
        rec_build = self._recommend_build_for_display(scored)
        advice = recommend.refresh_suggestion(scored)
        self.ui(self.control.set_candidates, by_pos)
        self.ui(self.overlay.show_recommend, hero_name, scored, self.owned, rec_build, advice)
        self.ui(self._refresh_overlay_visibility)
        names = "、".join("%s(%s)" % (c["name"], c["posLabel"]) for c in by_pos)
        self.log("识别到 %d 张：%s ｜ 首推：%s %d 分%s" % (
            len(scored), names, scored[0]["name"], scored[0]["total"],
            (" ｜ " + advice["text"]) if advice else ""))
        if not self.hero and not getattr(self, "_warned_no_hero", False):
            self._warned_no_hero = True
            self.log("未识别到当前英雄，暂时无法显示专属出装；请按 %s 打开面板手动指定英雄。" % self.hotkey_labels()["control"])

    def _recommend_build_for_display(self, scored):
        """Build block shown during the 3-choice stage: top pick's bound build, else hero's default."""
        if not self.hero:
            return None
        if scored:
            top = scored[0]
            b = top.get("build") or {}
            if b.get("archetypeCn") and b.get("six"):
                raw = {"archetypeCn": b.get("archetypeCn"), "winRate": b.get("winRate"),
                       "six": b.get("six"), "order": b.get("order") or [], "basedOn": top.get("name")}
                return self._enrich_build(raw)
        return self._enrich_build(self.ds.best_build(self.hero, self.owned))

    def _in_game_foreground(self):
        gw = capture.find_game_window()
        if gw:
            return capture.is_foreground(gw["hwnd"])
        return bool(self.sim_active and self.sim_rect)

    def _infer_clicked_candidate(self, scored):
        """Infer the picked card from recent mouse clicks (or cursor position) in a card column."""
        rect = self._round_rect
        if not rect:
            return None, None
        # allow clicks that happened right after a refresh, even if OCR caught up a moment later
        start_ts = getattr(self, "_round_started_ts", 0.0) - 2.5
        now = time.time()
        orect = None
        try:
            if self.user_overlay_on and self.overlay.visible:
                orect = getattr(self.overlay, "screen_rect", None)
        except Exception:
            orect = None

        def in_overlay(x, y):
            if not orect:
                return False
            ox, oy, ow, oh = orect
            return (ox - 4 <= x <= ox + ow + 4) and (oy - 4 <= y <= oy + oh + 4)

        def match_at(x, y):
            best, best_d = None, 1e9
            for c in scored:
                sx, sy = c.get("screen_x"), c.get("screen_y")
                if sx is None or sy is None:
                    continue
                # card body spans from above the name down to the bottom of the card
                if y < sy - rect["height"] * 0.28 or y > sy + rect["height"] * 0.40:
                    continue
                d = abs(x - sx)
                if d < best_d:
                    best, best_d = c, d
            if best is not None and best_d <= rect["width"] * 0.125:
                return best
            return None

        for item in reversed(list(self._clicks)):
            try:
                ts, x, y = item
            except Exception:
                continue
            if ts < start_ts or now - ts > 8.0:
                continue
            if not (rect["left"] <= x <= rect["left"] + rect["width"]
                    and rect["top"] <= y <= rect["top"] + rect["height"]):
                continue
            if in_overlay(x, y):
                continue
            c = match_at(x, y)
            if c is not None:
                return c, "click"

        # fallback: where the mouse was resting while the cards were visible
        for item in reversed(list(self._cursor_samples)):
            try:
                ts, x, y = item
            except Exception:
                continue
            if ts < start_ts or now - ts > 8.0:
                continue
            if not (rect["left"] <= x <= rect["left"] + rect["width"]
                    and rect["top"] <= y <= rect["top"] + rect["height"]):
                continue
            if in_overlay(x, y):
                continue
            c = match_at(x, y)
            if c is not None:
                return c, "cursor"
        return None, None

    def _on_no_candidates(self, manual, src):
        if not manual and time.time() < self._suppress_until:
            return
        self.miss_count += 1
        if manual:
            self.log("未识别到三选一卡牌（可重试，或在控制面板手动指定英雄）。")
            ready = True
        else:
            if self._no_card_since is None:
                self._no_card_since = time.time()
            ready = self.miss_count >= 2 and (time.time() - self._no_card_since) >= 2.4
        if ready and self.candidates:
            round_by_pos = list(self.candidates_by_pos)
            round_scored = list(self.candidates)
            self.candidates = []
            self.candidates_by_pos = []
            self._last_sig = None
            self._no_card_since = None
            prev_round = self.last_round
            same_round = bool(prev_round and prev_round.get("by_pos") and
                              sorted(str(c["id"]) for c in prev_round["by_pos"]) ==
                              sorted(str(c["id"]) for c in round_by_pos))
            if same_round and (prev_round.get("auto_id") or prev_round.get("picked_id")):
                self.last_round = prev_round
                self.last_round["by_pos"] = round_by_pos
                self.last_round["scored"] = round_scored
            else:
                auto = False
                auto_id = None
                auto_ts = 0.0
                pick = None
                how = None
                if self.hero and round_by_pos and not self._round_pick_id and self._in_game_foreground():
                    pick, how = self._infer_clicked_candidate(round_scored)
                    if pick is not None and str(pick.get("id")) not in self.owned:
                        auto_id = str(pick.get("id"))
                        self.owned.append(auto_id)
                        if len(self.owned) > 5:
                            self.owned = self.owned[-5:]
                        auto = True
                        auto_ts = time.time()
                        self._auto_picked = True
                        pk = (self.hotkey_labels().get("pick") or ["F9", "F10", "F11"])[:3]
                        if how == "cursor":
                            self.log("根据鼠标位置推断选卡，已自动记录：%s（按 %s/%s/%s 可纠正）" % (
                                pick.get("name"), pk[0], pk[1], pk[2]))
                        else:
                            self.log("检测到点击选卡，已自动记录：%s（按 %s/%s/%s 可纠正）" % (
                                pick.get("name"), pk[0], pk[1], pk[2]))
                if pick is None and self.hero and self._in_game_foreground() and not self._round_pick_id:
                    pk = (self.hotkey_labels().get("pick") or ["F9", "F10", "F11"])[:3]
                    detail = ""
                    try:
                        if self._clicks:
                            _t, _x, _y = self._clicks[-1]
                            detail = "（最近点击 %d,%d）" % (int(_x), int(_y))
                        elif self._cursor_samples:
                            _t, _x, _y = self._cursor_samples[-1]
                            detail = "（最近鼠标 %d,%d）" % (int(_x), int(_y))
                    except Exception:
                        pass
                    self.log("三选一界面已消失，未检测到选卡点击%s；按 %s/%s/%s 可记录你选的卡。" % (
                        detail, pk[0], pk[1], pk[2]))
                self.last_round = {"by_pos": round_by_pos, "scored": round_scored, "auto": auto,
                                   "auto_id": auto_id, "auto_ts": auto_ts}
                if auto and self.hero:
                    self.ui(self.control.set_owned,
                            recommend.build_summary(self.ds, self.hero, self.owned)["owned"])
            self.ui(self.control.set_candidates, [])
            self.ui(self.refresh_build_view)
            self.log("三选一界面已消失，切换到当前构筑推荐。")

    def mark_pick(self, pos_idx):
        # correction of the most recent round once the cards are gone
        if (not self.candidates_by_pos) and self.last_round and self.last_round.get("by_pos"):
            cands = self.last_round.get("by_pos") or []
            pick = next((x for x in cands if int(x.get("pos", -1)) == pos_idx), None)
            if pick is not None:
                aid = str(pick.get("id"))
                old = self.last_round.get("auto_id") or self.last_round.get("picked_id")
                if old and old != aid and old in self.owned:
                    self.owned.remove(old)
                if aid not in self.owned:
                    self.owned.append(aid)
                    if len(self.owned) > 5:
                        self.owned = self.owned[-5:]
                self.last_round["auto"] = False
                self.last_round["auto_id"] = None
                self.last_round["picked_id"] = aid
                self._round_pick_id = aid
                self.ui(self.control.set_owned,
                        recommend.build_summary(self.ds, self.hero, self.owned)["owned"])
                self.refresh_build_view()
                if old:
                    self.log("已改为第 %d 张：%s" % (pos_idx + 1, pick.get("name")))
                else:
                    self.log("已记录第 %d 张：%s" % (pos_idx + 1, pick.get("name")))
                return
        c = next((x for x in self.candidates_by_pos if int(x.get("pos", -1)) == pos_idx), None)
        if c is None:
            return
        aid = str(c["id"])
        if self._round_pick_id and self._round_pick_id != aid and self._round_pick_id in self.owned:
            self.owned.remove(self._round_pick_id)
        if aid not in self.owned:
            self.owned.append(aid)
            if len(self.owned) > 5:
                self.owned = self.owned[-5:]
        self._round_pick_id = aid
        self.last_round = {"by_pos": list(self.candidates_by_pos), "scored": list(self.candidates),
                           "auto": False, "auto_id": None, "picked_id": aid, "auto_ts": 0.0}
        self.ui(self.control.set_owned,
                recommend.build_summary(self.ds, self.hero, self.owned)["owned"])
        self.candidates = []
        self.candidates_by_pos = []
        self._last_sig = None
        self._suppress_until = time.time() + 6.0
        self.ui(self.control.set_candidates, [])
        self.refresh_build_view()
        b = self.ds.best_build(self.hero, self.owned) or {}
        self.log("已记录第 %d 张：%s ｜ 当前流派：%s" % (
            pos_idx + 1, c["name"], b.get("archetypeCn") or "—"))

    def clear_owned(self):
        self.owned = []
        self._suppress_until = 0.0
        self._last_sig = None
        self._round_pick_id = None
        self.last_round = None
        self._auto_picked = False
        self._no_card_since = None
        self._boxes_no_text_since = None
        self.ui(self.control.set_owned, [])
        self.refresh_build_view()
        self.log("已清空已选强化。")

    # ---------------- simulator ----------------
    def _demo_finish(self):
        if self.simulator and self.simulator.exists():
            # simulate a real mouse click on the middle card, then blank the screen
            try:
                rect = self.simulator.image_rect()
                x = rect["left"] + int(rect["width"] * 0.5)
                y = rect["top"] + int(rect["height"] * 0.40)
                from pynput.mouse import Controller as MController, Button
                mc = MController()
                mc.position = (x, y)
                time.sleep(0.05)
                mc.click(Button.left)
                self.log("模拟：点击中间卡牌。")
            except Exception as e:
                self.log("模拟点击失败：%r" % (e,))
            self.root.after(350, lambda: self.simulator and self.simulator.exists() and self.simulator.show_done())

    def _demo_refresh(self):
        if self.simulator and self.simulator.exists():
            self.simulator.new_round()
            self.log("模拟：已刷新三选一，等待助手自动更新推荐。")

    def open_simulator(self):
        if self.simulator and self.simulator.exists():
            self.simulator.win.lift()
            self._refresh_overlay_visibility()
            return
        if not self.hero:
            import random
            pool = [c for c in self.ds.champ_list() if c.get("augmentBuilds")]
            if pool:
                self.set_hero(random.choice(pool), source="demo")
        self.simulator = SimulatorWindow(self.root, self.ds)
        if self.hero:
            self.simulator.set_hero(self.hero)
        self.simulator.win.attributes("-topmost", True)
        self.sim_rect = self.simulator.image_rect()
        self.sim_active = True
        self._refresh_overlay_visibility()

    # ---------------- auto scan loop ----------------
    def _auto_loop(self):
        while not self._stop.is_set():
            try:
                if self.auto_scan and not self.scanning:
                    interval = float(self.settings.get("scan_interval", 0.6) or 0.6)
                    interval = max(0.3, interval)
                    if time.time() - self.last_auto_ts >= interval:
                        rect = None
                        gw = capture.find_game_window()
                        if gw and capture.is_foreground(gw["hwnd"]):
                            rect = gw
                        elif self.sim_rect and self.sim_active:
                            rect = dict(self.sim_rect)
                        if rect:
                            self.last_auto_ts = time.time()
                            self._scan_worker(False)
            except Exception as e:
                pass
            self._stop.wait(0.15)

    # ---------------- periodic UI refresh ----------------
    def _tick(self):
        if not self._stop.is_set():
            try:
                # keep cached simulator rect fresh (main thread only)
                if self.simulator:
                    if self.simulator.exists():
                        try:
                            normal = (self.simulator.win.state() == "normal")
                        except Exception:
                            normal = True
                        if normal:
                            self.sim_active = True
                            self.sim_rect = self.simulator.image_rect()
                        else:
                            self.sim_active = False
                    else:
                        self.sim_active = False
                        self.sim_rect = None
                        self.simulator = None
                if self.user_overlay_on:
                    self._refresh_overlay_visibility()
                    gw = capture.find_game_window()
                    target = gw or self.sim_rect
                    if target:
                        old = self.overlay.rect
                        if not old or any(abs(old.get(k, 0) - target[k]) > 2 for k in ("left", "top", "width", "height")):
                            self.overlay.set_game_rect(target)
                            self.overlay.refresh()
                # periodic silent update check (every 30 min)
                if self.settings.get("auto_update", True) and not self._updating:
                    if time.time() - self._last_update_check > 1800:
                        self._last_update_check = time.time()
                        self.check_updates(auto=True)
            except Exception:
                pass
            self.root.after(1000, self._tick)

    # ---------------- hotkeys ----------------
    def _start_hotkeys(self):
        try:
            from pynput import keyboard

            held = set()

            def on_release(key):
                name = getattr(key, "name", None) or ""
                held.discard(name)

            def on_press(key):
                name = getattr(key, "name", None) or ""
                if name and name in held:
                    return
                if name:
                    held.add(name)
                hk = self._hotkeys
                if name and name == hk.get("scan"):
                    self.scan_now()
                elif name and name == hk.get("toggle_auto"):
                    self.ui(self.toggle_auto)
                elif name and name == hk.get("toggle_overlay"):
                    self.ui(self.toggle_overlay)
                elif name and name == hk.get("toggle_fold"):
                    self.ui(self.toggle_fold)
                elif name and name == hk.get("pick1"):
                    self.ui(self.mark_pick, 0)
                elif name and name == hk.get("pick2"):
                    self.ui(self.mark_pick, 1)
                elif name and name == hk.get("pick3"):
                    self.ui(self.mark_pick, 2)
                elif name and name == hk.get("control"):
                    self.ui(self._show_control)

            self._kb_listener = keyboard.Listener(on_press=on_press, on_release=on_release)
            self._kb_listener.daemon = True
            self._kb_listener.start()
        except Exception as e:
            self.log("全局热键不可用：%r" % (e,))

    def _show_control(self):
        try:
            self.root.deiconify()
            self.root.lift()
            self.root.focus_force()
        except Exception:
            pass

    # ---------------- lifecycle ----------------
    def quit(self):
        self._stop.set()
        try:
            self.poller.stop()
        except Exception:
            pass
        try:
            self.overlay.win.destroy()
        except Exception:
            pass
        try:
            self.root.destroy()
        except Exception:
            pass

    def run(self):
        self.root.mainloop()


def main():
    if sys.platform != "win32":
        print("This app targets Windows.")
        return
    app = App()
    app.run()


if __name__ == "__main__":
    main()
