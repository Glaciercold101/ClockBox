"""
Display name: Clock-Extras
Code file: clock_extras.py - code identifiers stay lowercase with underscores.
Clock Extras for DateTimeBox - small, fast, offline tools.
One file, five tiny windows, same pattern as Calendar Notes:
  Focus Timer, To-Do checklist, One-line Diary, Snippets (icon + picture),
  World Clock strip + Sun / Moon for Colombo.

All windows are overrideredirect, draggable, with rounded corners on Windows
(via SetWindowRgn - fails silently on other systems).
Each manager has .toggle() / .show() / .hide() / .sync_topmost().
"""
import calendar
import json
import math
import os
import sys
import time
import tkinter as tk
from datetime import date, datetime, timedelta, timezone
from tkinter import filedialog

try:
    from zoneinfo import ZoneInfo
except ImportError:
    ZoneInfo = None

try:
    from PIL import Image, ImageTk
    _HAS_PIL = True
except ImportError:
    _HAS_PIL = False
    Image = None
    ImageTk = None


# Shared visual system for the small utility windows.
UI = {
    "ink": "#10233F",
    "muted": "#64748B",
    "line": "#D9E2EC",
    "paper": "#F8FAFC",
    "white": "#FFFFFF",
    "cyan": "#0E7490",
    "cyan_soft": "#CFFAFE",
    "danger": "#B91C1C",
}

def _style_button(button, bg, fg, hover=None):
    """Apply a restrained, high-contrast button treatment to a Tk button."""
    hover = hover or bg
    button.configure(
        bg=bg, fg=fg, activebackground=hover, activeforeground=fg,
        relief="flat", bd=0, highlightthickness=0,
        padx=10, pady=5, cursor="hand2",
    )
    button.bind("<Enter>", lambda _e: button.configure(bg=hover))
    button.bind("<Leave>", lambda _e: button.configure(bg=bg))
    return button

def _appdata_dir():
    if sys.platform == "win32" and os.getenv("APPDATA"):
        folder = os.path.join(os.getenv("APPDATA"), "DateTimeBox")
    else:
        folder = os.path.join(os.path.expanduser("~"), ".datetimebox")
    os.makedirs(folder, exist_ok=True)
    return folder


def _storage(name):
    return os.path.join(_appdata_dir(), name)


def apply_rounded_corners(window, radius=16):
    """Slightly rounded corners for tiny windows. Windows only, silent fallback."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        window.update_idletasks()
        w = window.winfo_width()
        h = window.winfo_height()
        if w < 40 or h < 40:
            return
        hrgn = ctypes.windll.gdi32.CreateRoundRectRgn(0, 0, w + 1, h + 1, radius, radius)
        if hrgn:
            hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
            # winfo_id is the HWND for a Toplevel on Windows
            ctypes.windll.user32.SetWindowRgn(window.winfo_id(), hrgn, True)
    except Exception:
        pass


def _load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError, TypeError):
        return default


def _save_json(path, data):
    try:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except OSError:
        pass


# ---------- Sun / Moon math (offline, no API) ----------

def sun_times(lat_deg, lon_deg, on_date, tz_offset_hours):
    """Approximate sunrise / sunset using NOAA solar calc. Returns (rise, set) as HH:MM or (None, None)."""
    try:
        n = on_date.timetuple().tm_yday
        # Solar declination
        decl = -23.44 * math.cos(math.radians(360 / 365 * (n + 10)))
        lat = math.radians(lat_deg)
        decl_r = math.radians(decl)
        # Hour angle for sunrise (zenith 90.833 for refraction)
        cos_h = (math.cos(math.radians(90.833)) - math.sin(lat) * math.sin(decl_r)) / (math.cos(lat) * math.cos(decl_r))
        if cos_h < -1 or cos_h > 1:
            return (None, None)
        h = math.degrees(math.acos(cos_h))  # in degrees
        # Solar noon in UTC
        solar_noon_utc = 12 - lon_deg / 15.0
        rise_utc = solar_noon_utc - h / 15.0
        set_utc = solar_noon_utc + h / 15.0
        rise_local = rise_utc + tz_offset_hours
        set_local = set_utc + tz_offset_hours
        def _fmt(hours):
            hours = hours % 24
            hh = int(hours)
            mm = int(round((hours - hh) * 60))
            if mm == 60:
                hh = (hh + 1) % 24
                mm = 0
            return f"{hh:02d}:{mm:02d}"
        return (_fmt(rise_local), _fmt(set_local))
    except Exception:
        return (None, None)


def moon_phase(on_date):
    """Returns (phase_name, illumination 0-1, age_days)."""
    try:
        # Known new moon: 2000-01-06 18:14 UTC
        ref = datetime(2000, 1, 6, 18, 14, tzinfo=timezone.utc)
        now = datetime(on_date.year, on_date.month, on_date.day, 12, 0, tzinfo=timezone.utc)
        synodic = 29.53058867
        age = (now - ref).total_seconds() / 86400.0 % synodic
        illum = (1 - math.cos(2 * math.pi * age / synodic)) / 2
        if age < 1.5:
            name = "New Moon"
        elif age < 6.5:
            name = "Waxing Crescent"
        elif age < 8.5:
            name = "First Quarter"
        elif age < 13.5:
            name = "Waxing Gibbous"
        elif age < 15.5:
            name = "Full Moon"
        elif age < 20.5:
            name = "Waning Gibbous"
        elif age < 22.5:
            name = "Last Quarter"
        elif age < 28:
            name = "Waning Crescent"
        else:
            name = "New Moon"
        return (name, illum, age)
    except Exception:
        return ("Moon", 0.5, 0)


def _get_tz(tz_name, fallback_offset_hours):
    if ZoneInfo is not None:
        try:
            return ZoneInfo(tz_name)
        except Exception:
            pass
    return timezone(timedelta(hours=fallback_offset_hours))


# ---------- Base tiny window ----------

class _Tiny:
    def __init__(self, root, get_topmost=None):
        self.root = root
        self.get_topmost = get_topmost
        self.window = None
        self._drag = (0, 0)
        self._min_map_id = None

    def _near_clock(self, w, h, dy=0, below=False):
        try:
            cx = self.root.winfo_x()
            cy = self.root.winfo_y()
            cw = self.root.winfo_width()
            ch = self.root.winfo_height()
            if cw < 10:
                cw = 200
            if ch < 10:
                ch = 150
            sw = self.root.winfo_screenwidth()
            sh = self.root.winfo_screenheight()
        except Exception:
            return f"{w}x{h}+100+100"
        if below:
            x = cx
            y = cy + ch + 12 + dy
        else:
            x = cx + cw + 12
            y = cy + dy
            if x + w > sw - 8:
                x = cx - w - 12
        x = max(0, min(x, max(0, sw - w - 8)))
        y = max(0, min(y, max(0, sh - h - 8)))
        return f"{w}x{h}+{x}+{y}"

    def _minimise_to_taskbar(self):
        w = self.window
        if not w:
            return
        try:
            if not w.winfo_exists():
                return
        except Exception:
            return
        try:
            if self._min_map_id:
                try:
                    w.unbind("<Map>", self._min_map_id)
                except Exception:
                    pass
            def _on_map(_e=None):
                try:
                    w.overrideredirect(True)
                    w.attributes("-topmost", self.get_topmost() if self.get_topmost else True)
                    w.after(30, lambda: apply_rounded_corners(w, 16))
                except Exception:
                    pass
                try:
                    w.unbind("<Map>", self._min_map_id)
                except Exception:
                    pass
            self._min_map_id = w.bind("<Map>", _on_map)
            w.overrideredirect(False)
            try:
                w.attributes("-topmost", False)
            except Exception:
                pass
            w.iconify()
        except Exception:
            pass

    def _new_window(self, geom_default):
        w = tk.Toplevel(self.root)
        w.overrideredirect(True)
        w.attributes("-topmost", self.get_topmost() if self.get_topmost else True)
        w.attributes("-alpha", 0.97)
        try:
            w.geometry(geom_default)
        except tk.TclError:
            pass
        return w

    def _start_drag(self, event):
        if not self.window:
            return
        self._drag = (event.x_root - self.window.winfo_x(), event.y_root - self.window.winfo_y())

    def _do_drag(self, event):
        if not self.window:
            return
        dx, dy = self._drag
        self.window.geometry(f"+{event.x_root - dx}+{event.y_root - dy}")

    def _header(self, window, title, on_close):
        # Elegant navy + gold - like your Notebook Studio / Salvation Beads guides
        h = tk.Frame(window, height=32, bg="#0A1F5C")
        h.pack(fill="x")
        h.bind("<Button-1>", self._start_drag)
        h.bind("<B1-Motion>", self._do_drag)
        tk.Label(h, text=title, font=("Segoe UI", 9, "bold"), bg="#0A1F5C", fg="#E8C87A").pack(side="left", padx=8)
        _min = tk.Label(h, text="—", font=("Segoe UI", 9, "bold"), bg="#0A1F5C", fg="#E8C87A", cursor="hand2")
        _min.pack(side="right", padx=2)
        _min.bind("<Button-1>", lambda _e: self._minimise_to_taskbar())
        _cx = tk.Label(h, text="✕", font=("Segoe UI", 9, "bold"), bg="#0A1F5C", fg="#E8C87A", cursor="hand2")
        _cx.pack(side="right", padx=8)
        _cx.bind("<Button-1>", lambda _e: on_close())
        # Thin gold line under header
        tk.Frame(window, height=2, bg="#E8C87A").pack(fill="x")
        return h

    def toggle(self):
        try:
            is_open = bool(self.window and self.window.winfo_exists())
        except tk.TclError:
            is_open = False
            self.window = None
        if is_open:
            self.hide()
        else:
            self.show()

    def hide(self):
        if self.window:
            try:
                self.window.destroy()
            except tk.TclError:
                pass
        self.window = None

    def sync_topmost(self):
        if self.window and self.window.winfo_exists():
            try:
                self.window.attributes("-topmost", self.get_topmost() if self.get_topmost else True)
            except tk.TclError:
                pass

    def _clipboard(self, window, header_color, paper_color, title, on_close):
        # Clipboard look like To-Do: coloured border + metal clip + cream paper + round corners
        window.configure(bg=header_color)
        hdr = tk.Frame(window, height=30, bg=header_color)
        hdr.pack(fill="x")
        hdr.bind("<Button-1>", self._start_drag)
        hdr.bind("<B1-Motion>", self._do_drag)
        tk.Label(hdr, text=title, font=("Segoe UI", 9, "bold"), bg=header_color, fg="white").pack(side="left", padx=8)
        _mn = tk.Label(hdr, text="—", font=("Segoe UI", 9, "bold"), bg=header_color, fg="white", cursor="hand2")
        _mn.pack(side="right", padx=2)
        _mn.bind("<Button-1>", lambda _e: self._minimise_to_taskbar())
        _cx = tk.Label(hdr, text="✕", font=("Segoe UI", 9, "bold"), bg=header_color, fg="white", cursor="hand2")
        _cx.pack(side="right", padx=8)
        _cx.bind("<Button-1>", lambda _e: on_close())
        paper = tk.Frame(window, bg=paper_color)
        paper.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        return paper

    def _apply_round(self, radius=16):
        if self.window:
            try:
                self.window.after(30, lambda: apply_rounded_corners(self.window, radius))
            except tk.TclError:
                pass


# ---------- 2. Focus Timer ----------

class FocusTimerManager(_Tiny):
    def __init__(self, root, get_topmost=None, on_finish=None):
        super().__init__(root, get_topmost)
        self.on_finish = on_finish  # callback(mode) -> play bell / speak
        self.mode = "focus"  # focus / break / long
        self.durations = {"focus": 25 * 60, "break": 5 * 60, "long": 15 * 60}
        self.remaining = self.durations["focus"]
        self.running = False
        self.cycles = 0
        self._after = None
        self.time_label = None
        self.mode_label = None
        self.progress = None
        self.start_btn = None
        # Custom time + Stopwatch
        self.custom_entry = None
        self.sw_seconds = 0
        self.sw_running = False
        self.sw_label = None
        self.sw_start_btn = None
        self.sw_laps = []

    def show(self):
        if self.window and self.window.winfo_exists():
            self.window.lift()
            return
        self.window = self._new_window(self._near_clock(316, 470, dy=0))
        paper = self._clipboard(self.window, "#D97706", "#FFFBEB", "⏱  Focus Timer", self.hide)
        body = tk.Frame(paper, bg="#FFFBEB")
        body.pack(fill="both", expand=True, padx=12, pady=8)
        self.mode_label = tk.Label(body, text="FOCUS  •  Cycle 1 of 4", font=("Segoe UI", 8, "bold"), bg="#FFFBEB", fg="#D97706")
        self.mode_label.pack()
        self.time_label = tk.Label(body, text="25:00", font=("Consolas", 42, "bold"), bg="#FFFBEB", fg="#78350F")
        self.time_label.pack(pady=(4, 2))
        bar_bg = tk.Frame(body, bg="#FDE68A", height=8)
        bar_bg.pack(fill="x", pady=(2, 10))
        self.progress = tk.Frame(bar_bg, bg="#D97706", height=8, width=10)
        self.progress.pack(side="left")
        btn_row = tk.Frame(body, bg="#FFFBEB")
        btn_row.pack(fill="x")
        self.start_btn = tk.Button(btn_row, text="▶  Start", font=("Segoe UI", 9, "bold"), bg="#D97706", fg="white", relief="flat", cursor="hand2", command=self.start_pause)
        self.start_btn.pack(side="left", expand=True, fill="x", padx=(0, 4))
        tk.Button(btn_row, text="Reset", font=("Segoe UI", 9), bg="#334155", fg="white", relief="flat", cursor="hand2", command=self.reset).pack(side="left", expand=True, fill="x", padx=(4, 0))
        mode_row = tk.Frame(body, bg="#FFFBEB")
        mode_row.pack(fill="x", pady=(10, 0))
        for key, label in (("focus", "Focus 25"), ("break", "Break 5"), ("long", "Long 15")):
            b = tk.Button(mode_row, text=label, font=("Segoe UI", 8, "bold"), bg="#FDE68A" if key != self.mode else "#D97706", fg="#78350F" if key != self.mode else "white", relief="flat", cursor="hand2", command=lambda k=key: self.set_mode(k))
            b.pack(side="left", expand=True, fill="x", padx=2)
        # --- Custom time: type any minutes ---
        cust = tk.Frame(body, bg="#FFFBEB")
        cust.pack(fill="x", pady=(10, 0))
        tk.Label(cust, text="Set your own mins:", font=("Segoe UI", 8, "bold"), bg="#FFFBEB", fg="#D97706").pack(side="left")
        self.custom_entry = tk.Entry(cust, width=5, font=("Segoe UI", 9, "bold"), justify="center")
        self.custom_entry.pack(side="left", padx=6)
        self.custom_entry.insert(0, "25")
        self.custom_entry.bind("<Return>", lambda _e: self.set_custom_time())
        tk.Button(cust, text="Set", font=("Segoe UI", 8, "bold"), bg="#D97706", fg="white", relief="flat", cursor="hand2", command=self.set_custom_time).pack(side="left")
        tk.Label(body, text="Tip: Focus dings, then auto-switches to Break.", font=("Segoe UI", 7), bg="#FFFBEB", fg="#92400E").pack(pady=(6, 0))
        # --- Divider ---
        tk.Frame(body, height=1, bg="#D97706").pack(fill="x", pady=(12, 8))
        # --- Stopwatch (counts UP) ---
        tk.Label(body, text="◷  STOPWATCH  — counts up", font=("Segoe UI", 8, "bold"), bg="#FFFBEB", fg="#D97706").pack()
        self.sw_label = tk.Label(body, text="00:00", font=("Consolas", 28, "bold"), bg="#FFFBEB", fg="#78350F")
        self.sw_label.pack(pady=(2, 4))
        sw_row = tk.Frame(body, bg="#FFFBEB")
        sw_row.pack(fill="x")
        self.sw_start_btn = tk.Button(sw_row, text="▶  Start", font=("Segoe UI", 9, "bold"), bg="#D97706", fg="white", relief="flat", cursor="hand2", command=self.sw_start_pause)
        self.sw_start_btn.pack(side="left", expand=True, fill="x", padx=(0, 4))
        tk.Button(sw_row, text="Reset", font=("Segoe UI", 9), bg="#334155", fg="white", relief="flat", cursor="hand2", command=self.sw_reset).pack(side="left", expand=True, fill="x", padx=(4, 0))
        self._refresh_label()
        self._refresh_sw()
        self._apply_round(18)
        self._tick()

    def hide(self):
        self.running = False
        self.sw_running = False
        if self._after:
            try:
                self.root.after_cancel(self._after)
            except Exception:
                pass
            self._after = None
        super().hide()

    def set_custom_time(self):
        # Type any minutes - e.g. 10, 40, 90 - and it becomes the Focus time
        try:
            mins = int(str(self.custom_entry.get()).strip()) if self.custom_entry else 25
        except (ValueError, tk.TclError):
            mins = 25
        mins = max(1, min(180, mins))
        self.durations["focus"] = mins * 60
        self.set_mode("focus")
        # Update the Focus button label to show your custom time
        try:
            if self.window:
                for ch in self.window.winfo_children():
                    pass
        except Exception:
            pass
        if self.mode_label:
            self.mode_label.config(text=f"FOCUS {mins} MIN  •  Cycle {min(self.cycles + 1, 4)} of 4")

    def sw_start_pause(self):
        self.sw_running = not self.sw_running
        if self.sw_start_btn:
            self.sw_start_btn.config(text="⏸  Pause" if self.sw_running else "▶  Start")

    def sw_reset(self):
        self.sw_running = False
        self.sw_seconds = 0
        if self.sw_start_btn:
            self.sw_start_btn.config(text="▶  Start")
        self._refresh_sw()

    def _refresh_sw(self):
        if not self.sw_label:
            return
        mm, ss = divmod(max(0, self.sw_seconds), 60)
        # Show HH:MM:SS if over an hour
        if mm >= 60:
            hh, mm2 = divmod(mm, 60)
            self.sw_label.config(text=f"{hh:02d}:{mm2:02d}:{ss:02d}")
        else:
            self.sw_label.config(text=f"{mm:02d}:{ss:02d}")

    def set_mode(self, mode):
        self.mode = mode
        self.remaining = self.durations[mode]
        self.running = False
        if self.start_btn:
            self.start_btn.config(text="▶  Start")
        self._refresh_label()

    def start_pause(self):
        self.running = not self.running
        if self.start_btn:
            self.start_btn.config(text="⏸  Pause" if self.running else "▶  Start")
        if self.running:
            self._tick()

    def reset(self):
        self.running = False
        self.remaining = self.durations[self.mode]
        if self.start_btn:
            self.start_btn.config(text="▶  Start")
        self._refresh_label()

    def _refresh_label(self):
        if not self.time_label:
            return
        mm, ss = divmod(max(0, self.remaining), 60)
        self.time_label.config(text=f"{mm:02d}:{ss:02d}")
        names = {"focus": "FOCUS", "break": "BREAK", "long": "LONG BREAK"}
        if self.mode_label:
            self.mode_label.config(text=f"{names[self.mode]}  •  Cycle {min(self.cycles + 1, 4)} of 4")
        if self.progress:
            total = self.durations[self.mode]
            frac = 1 - (self.remaining / total) if total else 0
            try:
                w = self.progress.master.winfo_width() or 240
                self.progress.config(width=int(max(10, w * frac)))
            except tk.TclError:
                pass

    def _tick(self):
        if self._after:
            try:
                self.root.after_cancel(self._after)
            except Exception:
                pass
            self._after = None
        if not self.window or not self.window.winfo_exists():
            return
        if self.running and self.remaining > 0:
            self.remaining -= 1
            self._refresh_label()
            if self.remaining <= 0:
                self._on_done()
        if self.sw_running:
            self.sw_seconds += 1
            self._refresh_sw()
        self._after = self.root.after(1000, self._tick)

    def _on_done(self):
        self.running = False
        if self.start_btn:
            self.start_btn.config(text="▶  Start")
        # Bell / voice via parent
        if self.on_finish:
            try:
                self.on_finish(self.mode)
            except Exception:
                pass
        else:
            try:
                self.root.bell()
            except Exception:
                pass
        # Auto-switch
        if self.mode == "focus":
            self.cycles += 1
            if self.cycles % 4 == 0:
                self.set_mode("long")
            else:
                self.set_mode("break")
        else:
            self.set_mode("focus")


# ---------- 4. To-Do Checklist ----------

class TodoManager(_Tiny):
    def __init__(self, root, get_topmost=None):
        super().__init__(root, get_topmost)
        self.path = _storage("todo.json")
        self.items = _load_json(self.path, [])
        # items: [{"text": str, "done": bool}]
        if not isinstance(self.items, list):
            self.items = []
        self.filter = "all"  # all / active / done
        self.listbox = None
        self.entry = None
        self.count_label = None

    def _save(self):
        _save_json(self.path, self.items)

    def show(self):
        if self.window and self.window.winfo_exists():
            self.window.lift()
            return
        self.window = self._new_window(self._near_clock(330, 500, dy=30))
        # Clipboard look - red border like your photo, cream paper inside
        self.window.configure(bg="#B91C1C")
        # Custom clipboard header (not the navy one) - drag anywhere on it
        hdr = tk.Frame(self.window, height=30, bg="#B91C1C")
        hdr.pack(fill="x")
        hdr.bind("<Button-1>", self._start_drag)
        hdr.bind("<B1-Motion>", self._do_drag)
        tk.Label(hdr, text="📋  To-Do", font=("Segoe UI", 9, "bold"), bg="#B91C1C", fg="white").pack(side="left", padx=8)
        _mn = tk.Label(hdr, text="—", font=("Segoe UI", 9, "bold"), bg="#B91C1C", fg="white", cursor="hand2")
        _mn.pack(side="right", padx=2)
        _mn.bind("<Button-1>", lambda _e: self._minimise_to_taskbar())
        _cx = tk.Label(hdr, text="✕", font=("Segoe UI", 9, "bold"), bg="#B91C1C", fg="white", cursor="hand2")
        _cx.pack(side="right", padx=8)
        _cx.bind("<Button-1>", lambda _e: self.hide())
        paper = tk.Frame(self.window, bg="#FFFDF5")
        paper.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        tk.Label(paper, text="To do list", font=("Segoe Script", 18, "bold"), bg="#FFFDF5", fg="#111827", anchor="w").pack(fill="x", padx=10, pady=(6, 2))
        top = tk.Frame(paper, bg="#FFFDF5")
        top.pack(fill="x", padx=8, pady=6)
        self.entry = tk.Entry(top, font=("Segoe UI", 10), bg="white", relief="solid", bd=1)
        self.entry.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self.entry.bind("<Return>", lambda _e: self.add_item())
        tk.Button(top, text="+ Add", font=("Segoe UI", 9, "bold"), bg="#B91C1C", fg="white", relief="flat", cursor="hand2", command=self.add_item).pack(side="left")
        filt = tk.Frame(paper, bg="#FFFDF5")
        filt.pack(fill="x", padx=8, pady=(0, 6))
        for key, label in (("all", "All"), ("active", "Active"), ("done", "Done")):
            tk.Button(filt, text=label, font=("Segoe UI", 8, "bold"), bg="#B91C1C" if key == self.filter else "#E5E7EB", fg="white" if key == self.filter else "#111827", relief="flat", cursor="hand2", command=lambda k=key: self.set_filter(k)).pack(side="left", padx=2)
        tk.Button(filt, text="Clear done", font=("Segoe UI", 8), bg="#FFFDF5", relief="flat", cursor="hand2", command=self.clear_done).pack(side="right")
        list_frame = tk.Frame(paper, bg="#FFFDF5")
        list_frame.pack(fill="both", expand=True, padx=8, pady=(0, 6))
        sb = tk.Scrollbar(list_frame, orient="vertical")
        sb.pack(side="right", fill="y")
        self.listbox = tk.Listbox(list_frame, bg="#FFFDF5", fg="#1F2937", selectbackground="#FDE68A", selectforeground="#111827", font=("Segoe UI", 11), yscrollcommand=sb.set, bd=0, highlightthickness=0, activestyle="none")
        self.listbox.pack(side="left", fill="both", expand=True)
        sb.config(command=self.listbox.yview)
        self.listbox.bind("<<ListboxSelect>>", lambda _e: self._on_select())
        self.listbox.bind("<Double-Button-1>", lambda _e: self._on_select())
        self.count_label = tk.Label(paper, text="", font=("Segoe UI", 8), bg="#FFFDF5", fg="#64748b")
        self.count_label.pack(pady=(0, 2))
        tk.Label(paper, text="You're Amazing!  ♥", font=("Segoe UI", 9, "bold"), bg="#FFFDF5", fg="#B91C1C").pack(pady=(0, 8))
        self._refresh()
        if self.entry:
            self.entry.focus_set()
        self._apply_round(18)

    def set_filter(self, f):
        self.filter = f
        # Rebuild filter buttons by re-showing? Simpler: just refresh list, buttons stay
        # To update button colours, close and reopen is heavy, so we just refresh list
        # and rebuild the window header colours via refresh
        self._refresh()
        # Update filter button colours by walking children
        if self.window:
            try:
                # filt frame is second child after header/top - find buttons
                for child in self.window.winfo_children():
                    if child.winfo_class() == "Frame":
                        for b in child.winfo_children():
                            if isinstance(b, tk.Button) and b.cget("text") in ("All", "Active", "Done"):
                                key = {"All": "all", "Active": "active", "Done": "done"}[b.cget("text")]
                                b.config(bg="#B91C1C" if key == self.filter else "#E5E7EB", fg="white" if key == self.filter else "#111827")
            except Exception:
                pass

    def _visible(self):
        out = []
        for idx, it in enumerate(self.items):
            if self.filter == "active" and it.get("done"):
                continue
            if self.filter == "done" and not it.get("done"):
                continue
            out.append((idx, it))
        return out

    def _refresh(self):
        if not self.listbox:
            return
        self.listbox.delete(0, "end")
        for idx, it in self._visible():
            mark = "☑ " if it.get("done") else "☐ "
            txt = str(it.get("text", ""))
            self.listbox.insert("end", mark + txt)
        done = sum(1 for i in self.items if i.get("done"))
        total = len(self.items)
        if self.count_label:
            self.count_label.config(text=f"{total - done} left  •  {done} done  •  {total} total — click to tick")

    def add_item(self):
        if not self.entry:
            return
        txt = self.entry.get().strip()
        if not txt:
            return
        self.items.append({"text": txt, "done": False})
        self.entry.delete(0, "end")
        self._save()
        self._refresh()

    def _on_select(self):
        if not self.listbox:
            return
        sel = self.listbox.curselection()
        if not sel:
            return
        pos = sel[0]
        vis = self._visible()
        if pos >= len(vis):
            return
        real_idx = vis[pos][0]
        self.items[real_idx]["done"] = not self.items[real_idx].get("done")
        self._save()
        self._refresh()
        # Keep selection on same logical item if still visible
        self.listbox.selection_clear(0, "end")

    def clear_done(self):
        self.items = [i for i in self.items if not i.get("done")]
        self._save()
        self._refresh()


# ---------- 5. One-line Diary ----------

class DiaryManager(_Tiny):
    def __init__(self, root, get_topmost=None):
        super().__init__(root, get_topmost)
        self.path = _storage("diary.json")
        self.entries = _load_json(self.path, {})
        if not isinstance(self.entries, dict):
            self.entries = {}
        self.current_date = date.today()
        self.text_widget = None
        self.date_label = None
        self.listbox = None
        self._list_map = []
        self.history_filter = "all"
        self._history_btns = {}
        self.history_count_label = None
        self.month_label = None
        self.year_label = None

    def _save(self):
        _save_json(self.path, self.entries)

    def _save_current(self):
        if not self.text_widget:
            return
        try:
            txt = self.text_widget.get("1.0", "end-1c").strip()
        except tk.TclError:
            return
        key = self.current_date.isoformat()
        if txt:
            self.entries[key] = txt
        else:
            self.entries.pop(key, None)
        self._save()

    def show(self):
        if self.window and self.window.winfo_exists():
            self.window.lift()
            return
        self.window = self._new_window(self._near_clock(356, 500, dy=60))
        paper = self._clipboard(self.window, "#15803D", "#F0FDF4", "📔  One-line Diary", self.hide)
        nav = tk.Frame(paper, bg="#F0FDF4")
        nav.pack(fill="x", padx=8, pady=8)
        tk.Label(nav, text="◀", font=("Segoe UI", 10, "bold"), bg="#F0FDF4", fg="#15803D", cursor="hand2").pack(side="left")
        nav.winfo_children()[-1].bind("<Button-1>", lambda _e: self.browse(-1))
        self.date_label = tk.Label(nav, text="", font=("Segoe UI", 10, "bold"), bg="#F0FDF4", fg="#14532D")
        self.date_label.pack(side="left", expand=True)
        tk.Label(nav, text="▶", font=("Segoe UI", 10, "bold"), bg="#F0FDF4", fg="#15803D", cursor="hand2").pack(side="left")
        nav.winfo_children()[-1].bind("<Button-1>", lambda _e: self.browse(1))
        tk.Button(nav, text="Today", font=("Segoe UI", 8, "bold"), bg="#15803D", fg="white", relief="flat", cursor="hand2", command=lambda: self.goto(date.today())).pack(side="right")
        month_nav = tk.Frame(paper, bg="#F0FDF4")
        month_nav.pack(fill="x", padx=8, pady=(0, 8))
        tk.Label(month_nav, text="Month:", font=("Segoe UI", 8, "bold"), bg="#F0FDF4", fg="#15803D").pack(side="left")
        _month_prev = tk.Label(month_nav, text="◀", font=("Segoe UI", 10, "bold"), bg="#F0FDF4", fg="#15803D", cursor="hand2")
        _month_prev.pack(side="left", padx=4)
        _month_prev.bind("<Button-1>", lambda _e: self.browse_month(-1))
        self.month_label = tk.Label(month_nav, text="", font=("Segoe UI", 9, "bold"), bg="#F0FDF4", fg="#14532D")
        self.month_label.pack(side="left", expand=True)
        _month_next = tk.Label(month_nav, text="▶", font=("Segoe UI", 10, "bold"), bg="#F0FDF4", fg="#15803D", cursor="hand2")
        _month_next.pack(side="left", padx=4)
        _month_next.bind("<Button-1>", lambda _e: self.browse_month(1))
        year_nav = tk.Frame(paper, bg="#F0FDF4")
        year_nav.pack(fill="x", padx=8, pady=(0, 8))
        tk.Label(year_nav, text="Year:", font=("Segoe UI", 8, "bold"), bg="#F0FDF4", fg="#15803D").pack(side="left")
        _year_prev = tk.Label(year_nav, text="◀", font=("Segoe UI", 10, "bold"), bg="#F0FDF4", fg="#15803D", cursor="hand2")
        _year_prev.pack(side="left", padx=4)
        _year_prev.bind("<Button-1>", lambda _e: self.browse_year(-1))
        self.year_label = tk.Label(year_nav, text="", font=("Segoe UI", 9, "bold"), bg="#F0FDF4", fg="#14532D")
        self.year_label.pack(side="left", expand=True)
        _year_next = tk.Label(year_nav, text="▶", font=("Segoe UI", 10, "bold"), bg="#F0FDF4", fg="#15803D", cursor="hand2")
        _year_next.pack(side="left", padx=4)
        _year_next.bind("<Button-1>", lambda _e: self.browse_year(1))
        self.text_widget = tk.Text(paper, font=("Segoe UI", 11), height=3, wrap="word", bd=1, relief="solid", bg="white", padx=8, pady=8)
        self.text_widget.pack(fill="x", padx=8, pady=(0, 6))
        self.text_widget.bind("<KeyRelease>", lambda _e: self._save_current())
        tk.Label(paper, text="History — click to open that day", font=("Segoe UI", 8, "bold"), bg="#F0FDF4", fg="#15803D", anchor="w").pack(fill="x", padx=8)
        _filt = tk.Frame(paper, bg="#F0FDF4")
        _filt.pack(fill="x", padx=8, pady=(2, 0))
        for _key, _label in (("all", "All"), ("week", "This Week"), ("month", "This Month"), ("year", "This Year")):
            _b = tk.Button(_filt, text=_label, font=("Segoe UI", 8, "bold"), bg="#15803D" if _key == "all" else "#E5E7EB", fg="white" if _key == "all" else "#14532D", relief="flat", cursor="hand2", command=lambda k=_key: self.set_history_filter(k))
            _b.pack(side="left", padx=2)
            self._history_btns[_key] = _b
        self.history_count_label = tk.Label(paper, text="", font=("Segoe UI", 7), bg="#F0FDF4", fg="#15803D", anchor="w")
        self.history_count_label.pack(fill="x", padx=8, pady=(0, 2))
        lf = tk.Frame(paper, bg="#F0FDF4")
        lf.pack(fill="both", expand=True, padx=8, pady=(4, 8))
        sb = tk.Scrollbar(lf, orient="vertical")
        sb.pack(side="right", fill="y")
        self.listbox = tk.Listbox(lf, bg="white", fg="#14532D", selectbackground="#BBF7D0", selectforeground="#14532D", font=("Segoe UI", 9), yscrollcommand=sb.set, bd=0, highlightthickness=0, activestyle="none")
        self.listbox.pack(side="left", fill="both", expand=True)
        sb.config(command=self.listbox.yview)
        self.listbox.bind("<<ListboxSelect>>", lambda _e: self._on_list())
        self._refresh()
        self._apply_round(18)

    def set_history_filter(self, f):
        self.history_filter = f
        for _k, _b in self._history_btns.items():
            try:
                _b.config(bg="#15803D" if _k == f else "#E5E7EB", fg="white" if _k == f else "#14532D")
            except Exception:
                pass
        self._refresh()

    def _history_matches(self, d):
        if self.history_filter == "all":
            return True
        if self.history_filter == "week":
            try:
                return d.isocalendar()[:2] == self.current_date.isocalendar()[:2]
            except Exception:
                return False
        if self.history_filter == "month":
            return d.year == self.current_date.year and d.month == self.current_date.month
        if self.history_filter == "year":
            return d.year == self.current_date.year
        return True

    def browse(self, delta):
        self._save_current()
        self.current_date = self.current_date + timedelta(days=delta)
        self._refresh()

    def browse_month(self, delta):
        self._save_current()
        total = self.current_date.year * 12 + (self.current_date.month - 1) + delta
        _y, _m0 = divmod(total, 12)
        _m = _m0 + 1
        _last = calendar.monthrange(_y, _m)[1]
        self.current_date = date(_y, _m, min(self.current_date.day, _last))
        self._refresh()

    def browse_year(self, delta):
        self._save_current()
        _y = self.current_date.year + delta
        _last = calendar.monthrange(_y, self.current_date.month)[1]
        self.current_date = date(_y, self.current_date.month, min(self.current_date.day, _last))
        self._refresh()

    def goto(self, d):
        self._save_current()
        self.current_date = d
        self._refresh()

    def _refresh(self):
        if not self.text_widget or not self.date_label:
            return
        key = self.current_date.isoformat()
        self.date_label.config(text=self.current_date.strftime("%a %d %b %Y"))
        if self.month_label:
            try:
                self.month_label.config(text=self.current_date.strftime("%B %Y"))
            except Exception:
                pass
        if self.year_label:
            try:
                self.year_label.config(text=self.current_date.strftime("%Y"))
            except Exception:
                pass
        self.text_widget.delete("1.0", "end")
        self.text_widget.insert("1.0", self.entries.get(key, ""))
        if self.listbox:
            self.listbox.delete(0, "end")
            self._list_map = []
            for k in sorted(self.entries.keys(), reverse=True):
                try:
                    d = date.fromisoformat(k)
                    label = d.strftime("%a %d %b %Y")
                except ValueError:
                    if self.history_filter != "all":
                        continue
                    d = None
                    label = k
                if d is not None and not self._history_matches(d):
                    continue
                txt = " ".join(str(self.entries[k]).split())
                if len(txt) > 42:
                    txt = txt[:41] + "…"
                self.listbox.insert("end", f"{label} | {txt}")
                self._list_map.append(k)
            if self.history_count_label:
                try:
                    _parsed = []
                    for _k in self.entries.keys():
                        try:
                            _parsed.append(date.fromisoformat(_k))
                        except ValueError:
                            pass
                    _week = sum(1 for _d in _parsed if _d.isocalendar()[:2] == self.current_date.isocalendar()[:2])
                    _month = sum(1 for _d in _parsed if _d.year == self.current_date.year and _d.month == self.current_date.month)
                    _year = sum(1 for _d in _parsed if _d.year == self.current_date.year)
                    self.history_count_label.config(text=f"Showing {len(self._list_map)} of {len(self.entries)}  •  This week {_week}  •  This month {_month}  •  This year {_year}")
                except Exception:
                    pass

    def _on_list(self):
        if not self.listbox:
            return
        sel = self.listbox.curselection()
        if not sel:
            return
        key = self._list_map[sel[0]] if sel[0] < len(self._list_map) else None
        if not key:
            return
        try:
            d = date.fromisoformat(key)
        except ValueError:
            return
        self.goto(d)


# ---------- 6. Snippets / Quick texts (icon + picture) ----------

class SnippetsManager(_Tiny):
    def __init__(self, root, get_topmost=None):
        super().__init__(root, get_topmost)
        self.path = _storage("snippets.json")
        self.items = _load_json(self.path, [])
        if not isinstance(self.items, list):
            self.items = []
        self.current_idx = 0 if self.items else -1
        self.listbox = None
        self.title_entry = None
        self.icon_entry = None
        self.text_widget = None
        self.image_label = None
        self.image_path_label = None
        self._photo = None
        self.status_label = None
        self._updating = False

    def _save(self):
        _save_json(self.path, self.items)

    def show(self):
        if self.window and self.window.winfo_exists():
            self.window.lift()
            return
        self.window = self._new_window(self._near_clock(440, 640, dy=90))
        paper = self._clipboard(self.window, UI["ink"], UI["paper"], "⌘  Clipboard library", self.hide)

        intro = tk.Frame(paper, bg=UI["paper"])
        intro.pack(fill="x", padx=14, pady=(12, 8))
        tk.Label(intro, text="Snippets", font=("Segoe UI", 16, "bold"),
                 bg=UI["paper"], fg=UI["ink"]).pack(anchor="w")
        tk.Label(intro, text="Save reusable text here. Click any item to copy it instantly.",
                 font=("Segoe UI", 9), bg=UI["paper"], fg=UI["muted"]).pack(anchor="w", pady=(2, 8))
        action_row = tk.Frame(intro, bg=UI["paper"])
        action_row.pack(fill="x")
        capture = tk.Button(action_row, text="＋ Capture clipboard", font=("Segoe UI", 9, "bold"),
                             command=self.capture_clipboard)
        _style_button(capture, UI["cyan"], "white", "#0B6078").pack(side="left")
        paste = tk.Button(action_row, text="Paste into editor", font=("Segoe UI", 9),
                           command=self.paste_clipboard)
        _style_button(paste, UI["cyan_soft"], UI["ink"], "#A5F3FC").pack(side="left", padx=(8, 0))
        self.status_label = tk.Label(action_row, text="Click a row to copy", font=("Segoe UI", 8),
                                     bg=UI["paper"], fg=UI["muted"])
        self.status_label.pack(side="right")

        tk.Label(paper, text="YOUR CLIPBOARD CARDS", font=("Segoe UI", 8, "bold"),
                 bg=UI["paper"], fg=UI["cyan"]).pack(fill="x", padx=14, pady=(2, 4))
        strip = tk.Frame(paper, bg=UI["paper"])
        strip.pack(fill="both", expand=True, padx=14, pady=(0, 10))
        sb = tk.Scrollbar(strip, orient="vertical")
        sb.pack(side="right", fill="y")
        self.listbox = tk.Listbox(strip, bg=UI["white"], fg=UI["ink"],
                                   selectbackground=UI["cyan_soft"], selectforeground=UI["ink"],
                                   font=("Segoe UI", 10), height=9, yscrollcommand=sb.set,
                                   bd=0, highlightthickness=1, highlightcolor=UI["line"],
                                   highlightbackground=UI["line"], activestyle="none",
                                   relief="flat", exportselection=False)
        self.listbox.pack(side="left", fill="both", expand=True)
        sb.config(command=self.listbox.yview)
        self.listbox.bind("<<ListboxSelect>>", lambda _e: self._on_list())
        self.listbox.bind("<Return>", lambda _e: self.copy_current())

        ed = tk.Frame(paper, bg=UI["white"], highlightthickness=1, highlightbackground=UI["line"])
        ed.pack(fill="x", padx=14, pady=(0, 10))
        tk.Label(ed, text="EDIT SELECTED CARD", font=("Segoe UI", 8, "bold"),
                 bg=UI["white"], fg=UI["cyan"], anchor="w").pack(fill="x", padx=10, pady=(8, 4))
        row1 = tk.Frame(ed, bg=UI["white"])
        row1.pack(fill="x", padx=10, pady=(0, 6))
        self.icon_entry = tk.Entry(row1, font=("Segoe UI Emoji", 12), width=4, bd=0, relief="flat", bg=UI["paper"])
        self.icon_entry.pack(side="left", padx=(0, 7), ipady=3)
        self.icon_entry.bind("<KeyRelease>", lambda _e: self._save_current())
        self.title_entry = tk.Entry(row1, font=("Segoe UI", 10), bd=0, relief="flat", bg=UI["paper"])
        self.title_entry.pack(side="left", fill="x", expand=True, ipady=4)
        self.title_entry.bind("<KeyRelease>", lambda _e: self._save_current())
        tk.Label(ed, text="Text copied to the system clipboard", font=("Segoe UI", 8, "bold"),
                 bg=UI["white"], fg=UI["muted"], anchor="w").pack(fill="x", padx=10)
        self.text_widget = tk.Text(ed, font=("Segoe UI", 10), height=4, wrap="word", bd=0,
                                   relief="flat", bg=UI["paper"], padx=8, pady=7)
        self.text_widget.pack(fill="x", padx=10, pady=(3, 8))
        self.text_widget.bind("<KeyRelease>", lambda _e: self._save_current())
        # Snippets are intentionally text-only: the window is a quick clipboard,
        # not an image scrapbook.

        bot = tk.Frame(paper, bg=UI["paper"])
        bot.pack(fill="x", padx=14, pady=(0, 12))
        new_btn = tk.Button(bot, text="＋ New card", font=("Segoe UI", 9, "bold"), command=self.add_new)
        _style_button(new_btn, UI["cyan"], "white", "#0B6078").pack(side="left")
        copy_btn = tk.Button(bot, text="Copy again", font=("Segoe UI", 9, "bold"), command=self.copy_current)
        _style_button(copy_btn, UI["white"], UI["ink"], "#E2E8F0").pack(side="left", padx=6)
        delete_btn = tk.Button(bot, text="Delete", font=("Segoe UI", 9), command=self.delete_current)
        _style_button(delete_btn, "#FEE2E2", UI["danger"], "#FECACA").pack(side="right")
        self._refresh_list()
        self._refresh_editor()
        self._apply_round(18)

    def _read_clipboard(self):
        if not self.window:
            return ""
        try:
            return self.window.clipboard_get()
        except tk.TclError:
            return ""

    def capture_clipboard(self):
        text = self._read_clipboard().strip()
        if not text:
            if self.status_label:
                self.status_label.config(text="Clipboard is empty")
            return
        title = " ".join(text.split())[:30] or "Captured text"
        self._save_current()
        self.items.append({"title": title, "icon": "📌", "text": text, "image": ""})
        self.current_idx = len(self.items) - 1
        self._save()
        self._refresh_list()
        self._refresh_editor()
        self.copy_current(show_feedback=False)
        if self.status_label:
            self.status_label.config(text="Captured ✓")

    def paste_clipboard(self):
        text = self._read_clipboard()
        if not text or not self.text_widget:
            if self.status_label:
                self.status_label.config(text="Clipboard is empty")
            return
        self.text_widget.delete("1.0", "end")
        self.text_widget.insert("1.0", text)
        self._save_current()
        if self.status_label:
            self.status_label.config(text="Pasted into editor")

    def _current(self):
        if 0 <= self.current_idx < len(self.items):
            return self.items[self.current_idx]
        return None

    def _refresh_list(self):
        if not self.listbox:
            return
        self._updating = True
        try:
            self.listbox.delete(0, "end")
            for it in self.items:
                icon = str(it.get("icon", "")).strip()
                title = str(it.get("title", "")).strip() or "(no title)"
                txt_preview = " ".join(str(it.get("text", "")).split())
                if len(txt_preview) > 28:
                    txt_preview = txt_preview[:27] + "…"
                prefix = (icon + " ") if icon else ""
                # Strip row: ICON Title — text preview
                line = f"{prefix}{title}  —  {txt_preview}" if txt_preview else f"{prefix}{title}"
                self.listbox.insert("end", line)
            if self.current_idx >= 0 and self.current_idx < len(self.items):
                self.listbox.selection_set(self.current_idx)
                self.listbox.see(self.current_idx)
        finally:
            self._updating = False

    def _refresh_editor(self):
        if not self.title_entry:
            return
        self._updating = True
        try:
            cur = self._current()
            self.title_entry.delete(0, "end")
            self.icon_entry.delete(0, "end")
            self.text_widget.delete("1.0", "end")
            if self.image_path_label:
                self.image_path_label.config(text="")
            if self.image_label:
                self.image_label.config(image="", text="")
                self._photo = None
            if cur is not None:
                self.title_entry.insert(0, cur.get("title", ""))
                self.icon_entry.insert(0, cur.get("icon", ""))
                self.text_widget.insert("1.0", cur.get("text", ""))
        finally:
            self._updating = False

    def _show_image(self, path):
        if not self.image_label:
            return
        try:
            if not os.path.exists(path):
                self.image_path_label.config(text=f"Picture not found: {path}")
                return
            if _HAS_PIL:
                im = Image.open(path)
                im.thumbnail((220, 140))
                self._photo = ImageTk.PhotoImage(im)
                self.image_label.config(image=self._photo, text="")
            else:
                # Tk PhotoImage supports PNG/GIF natively
                if path.lower().endswith((".png", ".gif")):
                    self._photo = tk.PhotoImage(file=path)
                    # Subsample if very large
                    w = self._photo.width()
                    if w > 220:
                        factor = max(1, w // 220)
                        self._photo = self._photo.subsample(factor, factor)
                    self.image_label.config(image=self._photo, text="")
                else:
                    self.image_label.config(image="", text=f"Picture: {os.path.basename(path)}\n(PNG preview needs Pillow)")
        except Exception as e:
            self.image_label.config(image="", text=f"Could not preview picture\n{e}")

    def _save_current(self):
        if self._updating or self.current_idx < 0:
            return
        cur = self._current()
        if cur is None:
            return
        try:
            cur["title"] = self.title_entry.get().strip()
            cur["icon"] = self.icon_entry.get().strip()
            cur["text"] = self.text_widget.get("1.0", "end-1c")
        except tk.TclError:
            return
        self._save()
        # Refresh list titles without losing selection
        pos = self.current_idx
        self._refresh_list()
        if 0 <= pos < len(self.items):
            try:
                self.listbox.selection_set(pos)
            except Exception:
                pass

    def _on_list(self):
        if not self.listbox or self._updating:
            return
        sel = self.listbox.curselection()
        if not sel:
            return
        # Save previous before switching
        self._save_current()
        self.current_idx = sel[0]
        self._refresh_editor()
        # Clipboard behaviour: clicking a row copies it at once
        self.copy_current(show_feedback=True)

    def add_new(self):
        self._save_current()
        self.items.append({"title": "New snippet", "icon": "✨", "text": "", "image": ""})
        self.current_idx = len(self.items) - 1
        self._save()
        self._refresh_list()
        self._refresh_editor()
        if self.title_entry:
            self.title_entry.focus_set()
            self.title_entry.select_range(0, "end")

    def delete_current(self):
        if self.current_idx < 0:
            return
        del self.items[self.current_idx]
        self.current_idx = min(self.current_idx, len(self.items) - 1)
        if not self.items:
            self.current_idx = -1
        self._save()
        self._refresh_list()
        self._refresh_editor()

    def _choose_image(self):
        cur = self._current()
        if cur is None:
            return
        path = filedialog.askopenfilename(title="Choose picture for snippet", filetypes=[("Images", "*.png *.jpg *.jpeg *.gif *.bmp"), ("All files", "*.*")])
        if not path:
            return
        cur["image"] = path
        self._save()
        self.image_path_label.config(text=os.path.basename(path))
        self._show_image(path)
        self._refresh_list()

    def _remove_image(self):
        cur = self._current()
        if cur is None:
            return
        cur["image"] = ""
        self._save()
        self.image_path_label.config(text="No picture")
        if self.image_label:
            self.image_label.config(image="", text="")
            self._photo = None
        self._refresh_list()

    def copy_current(self, show_feedback=True):
        cur = self._current()
        if cur is None or not self.window:
            return
        txt = str(cur.get("text", ""))
        try:
            self.window.clipboard_clear()
            self.window.clipboard_append(txt)
            self.window.update()
            if show_feedback and self.image_path_label:
                old = self.image_path_label.cget("text") if self.image_path_label else ""
                title = str(cur.get("title", "")).strip() or "Snippet"
                if self.image_path_label:
                    self.image_path_label.config(text=f"Copied ✓ — {title}")
                if self.status_label:
                    self.status_label.config(text=f"Copied ✓  {title}")
                self.window.after(1200, lambda: self.image_path_label.config(text=old) if self.image_path_label and self.image_path_label.winfo_exists() else None)
        except tk.TclError:
            pass


# ---------- 8. World Clock strip + Sun / Moon ----------

DEFAULT_CITIES = [
    {"name": "Colombo", "tz": "Asia/Colombo", "offset": 5.5, "lat": 6.93, "lon": 79.85},
    {"name": "London", "tz": "Europe/London", "offset": 0, "lat": 51.5, "lon": -0.12},
    {"name": "Dubai", "tz": "Asia/Dubai", "offset": 4, "lat": 25.2, "lon": 55.27},
    {"name": "Singapore", "tz": "Asia/Singapore", "offset": 8, "lat": 1.35, "lon": 103.82},
    {"name": "Sydney", "tz": "Australia/Sydney", "offset": 10, "lat": -33.86, "lon": 151.2},
    {"name": "New York", "tz": "America/New_York", "offset": -5, "lat": 40.71, "lon": -74.0},
]

COMMON_CITIES = [
    ("Colombo", "Asia/Colombo", 5.5, 6.93, 79.85),
    ("Kandy — same time as Colombo", "Asia/Colombo", 5.5, 7.29, 80.63),
    ("Mumbai", "Asia/Kolkata", 5.5, 19.07, 72.88),
    ("Dubai", "Asia/Dubai", 4, 25.2, 55.27),
    ("Singapore", "Asia/Singapore", 8, 1.35, 103.82),
    ("Hong Kong", "Asia/Hong_Kong", 8, 22.3, 114.17),
    ("Tokyo", "Asia/Tokyo", 9, 35.68, 139.69),
    ("Sydney", "Australia/Sydney", 10, -33.86, 151.2),
    ("Auckland", "Pacific/Auckland", 12, -36.85, 174.76),
    ("London", "Europe/London", 0, 51.5, -0.12),
    ("Paris", "Europe/Paris", 1, 48.85, 2.35),
    ("Berlin", "Europe/Berlin", 1, 52.52, 13.4),
    ("Moscow", "Europe/Moscow", 3, 55.75, 37.61),
    ("New York", "America/New_York", -5, 40.71, -74.0),
    ("Toronto", "America/Toronto", -5, 43.65, -79.38),
    ("Chicago", "America/Chicago", -6, 41.87, -87.62),
    ("Los Angeles", "America/Los_Angeles", -8, 34.05, -118.24),
    ("Vancouver", "America/Vancouver", -8, 49.28, -123.12),
    ("Sao Paulo", "America/Sao_Paulo", -3, -23.55, -46.63),
]

class WorldClockManager(_Tiny):
    def __init__(self, root, get_topmost=None):
        super().__init__(root, get_topmost)
        self.path = _storage("world_clock.json")
        saved = _load_json(self.path, None)
        if isinstance(saved, list) and saved:
            self.cities = saved
        else:
            self.cities = [dict(c) for c in DEFAULT_CITIES]
        self.city_labels = []  # list of (time_label, date_label)
        self.sun_label = None
        self.moon_label = None
        self._after = None
        self._strip = None
        self._name_entry = None
        self._tz_var = None
        self._del_var = None

    def _save_cities(self):
        _save_json(self.path, self.cities)

    def _refresh_strip(self):
        if not self._strip:
            return
        for ch in self._strip.winfo_children():
            ch.destroy()
        self.city_labels = []
        pastels = ["#FEF3C7", "#FCE7F3", "#DCFCE7", "#E0E7FF", "#FFEDD5", "#CFFAFE", "#FDE68A", "#DDD6FE"]
        for _ci, city in enumerate(self.cities):
            _bg = pastels[_ci % len(pastels)]
            cell = tk.Frame(self._strip, bg=_bg, padx=8, pady=6, highlightthickness=1, highlightbackground="#BFDBFE")
            cell.pack(side="left", expand=True, fill="x", padx=3)
            is_home = city["name"] == "Colombo"
            tk.Label(cell, text=city["name"] + ("  • HOME" if is_home else ""), font=("Segoe UI", 8, "bold"), bg=_bg, fg="#92400E" if is_home else "#1E3A8A").pack()
            t_lbl = tk.Label(cell, text="--:--:--", font=("Consolas", 16, "bold"), bg=_bg, fg="#1E293B")
            t_lbl.pack()
            d_lbl = tk.Label(cell, text="---", font=("Segoe UI", 7), bg=_bg, fg="#64748B")
            d_lbl.pack()
            self.city_labels.append((t_lbl, d_lbl))
        # Grow window WIDER if you add many cities - NEVER touch height here.
        # Bug was: winfo_height() is 1 before window draws, so it squashed to a thin line.
        try:
            if self.window:
                w = max(720, len(self.cities) * 118 + 40)
                cur = self.window.geometry()
                # Keep current height, only change width: "WxH+X+Y" -> keep H+X+Y
                try:
                    size_pos = cur.split("+")
                    wh = size_pos[0].split("x")
                    h = wh[1] if len(wh) > 1 else "230"
                    if int(h) < 180:
                        h = "230"
                    rest = "+" + "+".join(size_pos[1:]) if len(size_pos) > 1 else ""
                    self.window.geometry(f"{w}x{h}{rest}")
                except Exception:
                    self.window.geometry(f"{w}x260")
        except Exception:
            pass
        # Refresh delete dropdown - rebuild its menu so new cities appear
        try:
            if self._del_var and self.cities:
                self._del_var.set(self.cities[-1]["name"])
            if getattr(self, "_del_menu", None) is not None:
                menu = self._del_menu["menu"]
                menu.delete(0, "end")
                for c in self.cities:
                    # Use default arg to capture name correctly
                    menu.add_command(label=c["name"], command=lambda n=c["name"]: self._del_var.set(n))
        except Exception:
            pass

    def add_city(self):
        try:
            name = self._name_entry.get().strip() if self._name_entry else ""
        except tk.TclError:
            name = ""
        tz_label = self._tz_var.get() if self._tz_var else ""
        # Find matching common city
        match = None
        for disp, tz, off, lat, lon in COMMON_CITIES:
            if disp == tz_label:
                match = (disp, tz, off, lat, lon)
                break
        if not match:
            return
        disp, tz, off, lat, lon = match
        # If you typed a custom name, use it, else use the list name
        final_name = name if name else disp
        # Avoid duplicates
        for c in self.cities:
            if c["name"].lower() == final_name.lower():
                return
        self.cities.append({"name": final_name, "tz": tz, "offset": off, "lat": lat, "lon": lon})
        self._save_cities()
        self._refresh_strip()
        if self._name_entry:
            try: self._name_entry.delete(0, "end")
            except Exception: pass

    def remove_city(self):
        if not self._del_var:
            return
        name = self._del_var.get()
        if len(self.cities) <= 1:
            return
        # Keep Colombo if you try to delete everything - just remove this one
        self.cities = [c for c in self.cities if c["name"] != name]
        if not self.cities:
            self.cities = [dict(c) for c in DEFAULT_CITIES[:1]]
        self._save_cities()
        self._refresh_strip()

    def show(self):
        if self.window and self.window.winfo_exists():
            self.window.lift()
            return
        w = max(720, len(self.cities) * 118 + 40)
        self.window = self._new_window(self._near_clock(w, 260, dy=0, below=True))
        paper = self._clipboard(self.window, "#1D4ED8", "#EFF6FF", "🌍  World Clock  •  Sun & Moon — Colombo", self.hide)
        self._strip = tk.Frame(paper, bg="#EFF6FF")
        self._strip.pack(fill="x", padx=8, pady=(8, 4))
        self._refresh_strip()
        # --- Editable: Add any city ---
        edit = tk.Frame(paper, bg="#EFF6FF")
        edit.pack(fill="x", padx=8, pady=(2, 4))
        tk.Label(edit, text="Add:", font=("Segoe UI", 8, "bold"), bg="#EFF6FF", fg="#1D4ED8").pack(side="left")
        self._name_entry = tk.Entry(edit, width=14, font=("Segoe UI", 8))
        self._name_entry.pack(side="left", padx=4)
        self._name_entry.insert(0, "")
        self._tz_var = tk.StringVar(value=COMMON_CITIES[0][0])
        tz_menu = tk.OptionMenu(edit, self._tz_var, *[d for d, _, _, _, _ in COMMON_CITIES])
        tz_menu.config(font=("Segoe UI", 8), bg="white", relief="solid", bd=1)
        tz_menu.pack(side="left", padx=2)
        tk.Button(edit, text="+ Add city", font=("Segoe UI", 8, "bold"), bg="#1D4ED8", fg="white", relief="flat", cursor="hand2", command=self.add_city).pack(side="left", padx=4)
        # Remove
        tk.Label(edit, text="Remove:", font=("Segoe UI", 8, "bold"), bg="#EFF6FF", fg="#1D4ED8").pack(side="left", padx=(10, 2))
        self._del_var = tk.StringVar(value=self.cities[-1]["name"] if self.cities else "")
        del_menu = tk.OptionMenu(edit, self._del_var, *[c["name"] for c in self.cities])
        self._del_menu = del_menu
        del_menu.config(font=("Segoe UI", 8), bg="white", relief="solid", bd=1)
        del_menu.pack(side="left", padx=2)
        tk.Button(edit, text="Delete", font=("Segoe UI", 8), bg="#fee2e2", relief="flat", cursor="hand2", command=self.remove_city).pack(side="left", padx=4)
        bottom = tk.Frame(paper, bg="#EFF6FF")
        bottom.pack(fill="x", padx=8, pady=(2, 8))
        self.sun_label = tk.Label(bottom, text="Sun: --:--  •  Sunset: --:--", font=("Segoe UI", 8), bg="#EFF6FF", fg="#1D4ED8", anchor="w")
        self.sun_label.pack(side="left", expand=True, fill="x")
        self.moon_label = tk.Label(bottom, text="Moon: --", font=("Segoe UI", 8), bg="#EFF6FF", fg="#1D4ED8", anchor="e")
        self.moon_label.pack(side="right")
        # Safety: never leave World Clock as a thin line - force a good height
        try:
            self.window.update_idletasks()
            self.window.geometry(f"{max(720, len(self.cities)*118+40)}x260")
        except Exception:
            pass
        self._apply_round(18)
        self._tick()

    def hide(self):
        if self._after:
            try:
                self.root.after_cancel(self._after)
            except Exception:
                pass
            self._after = None
        super().hide()

    def _tick(self):
        if self._after:
            try:
                self.root.after_cancel(self._after)
            except Exception:
                pass
            self._after = None
        if not self.window or not self.window.winfo_exists():
            return
        try:
            now_utc = datetime.now(timezone.utc)
            for city, (t_lbl, d_lbl) in zip(self.cities, self.city_labels):
                tz = _get_tz(city.get("tz", ""), city.get("offset", 0))
                local = now_utc.astimezone(tz)
                t_lbl.config(text=local.strftime("%H:%M:%S"))
                d_lbl.config(text=local.strftime("%a %d %b"))
            # Sun / Moon for Colombo (home)
            today = date.today()
            colombo = self.cities[0] if self.cities and self.cities[0]["name"] == "Colombo" else {"lat": 6.93, "lon": 79.85, "offset": 5.5}
            rise, set_ = sun_times(colombo["lat"], colombo["lon"], today, colombo["offset"])
            if self.sun_label:
                if rise and set_:
                    self.sun_label.config(text=f"☀  Colombo — Sunrise {rise}  •  Sunset {set_}")
                else:
                    self.sun_label.config(text="☀  Colombo — Sun times unavailable")
            if self.moon_label:
                name, illum, age = moon_phase(today)
                self.moon_label.config(text=f"🌙  {name}  •  {int(illum * 100)}% lit")
        except Exception:
            pass
        self._after = self.root.after(1000, self._tick)


# ---------- Tools Hub (one button on the clock opens this) ----------

class ToolsHubManager(_Tiny):
    def __init__(self, root, get_topmost=None, openers=None):
        super().__init__(root, get_topmost)
        # openers: dict name -> callable
        self.openers = openers or {}

    def show(self):
        if self.window and self.window.winfo_exists():
            self.window.lift()
            return
        self.window = self._new_window(self._near_clock(296, 380, dy=120))
        paper = self._clipboard(self.window, "#7C3AED", "#F5F3FF", "✦  Tools", self.hide)
        body = tk.Frame(paper, bg="#F5F3FF")
        body.pack(fill="both", expand=True, padx=12, pady=10)
        tools = [
            ("⏱  Focus Timer + Stopwatch", "Set any mins + stopwatch", "focus"),
            ("📋  To-Do — Clipboard", "Cream paper, tick to done", "todo"),
            ("📔  One-line Diary", "One line per day", "diary"),
            ("📋  Snippets — Clipboard Strip", "Click a row to copy it", "snippets"),
            ("🌍  World Clock — Editable", "Add any city, Sun & Moon", "world"),
            ("🌐  Net Clock — Up / Down", "Live bandwidth + daily total", "net"),
            ("📅  Calendar Notes", "Reminders + Upcoming", "calendar"),
        ]
        row_colors = ["#FFFBEB", "#F0FDF4", "#ECFEFF", "#EFF6FF", "#FDF2F8", "#FFFBEB"]
        for _i, (title, sub, key) in enumerate(tools):
            _rc = row_colors[_i % len(row_colors)]
            row = tk.Frame(body, bg=_rc, highlightthickness=1, highlightbackground="#DDD6FE")
            row.pack(fill="x", pady=3)
            btn = tk.Button(row, text=title, font=("Segoe UI", 10, "bold"), bg=_rc, fg="#1E293B", relief="flat", anchor="w", cursor="hand2", command=lambda k=key: self._open(k))
            btn.pack(fill="x", padx=8, pady=(6, 0))
            tk.Label(row, text=sub, font=("Segoe UI", 7), bg=_rc, fg="#64748B", anchor="w").pack(fill="x", padx=8, pady=(0, 6))
        tk.Label(body, text="All offline. All saved locally.", font=("Segoe UI", 7), bg="#F5F3FF", fg="#7C3AED").pack(pady=(8, 0))
        self._apply_round(18)

    def _open(self, key):
        fn = self.openers.get(key)
        if fn:
            try:
                fn()
            except Exception as e:
                print(f"Tools open failed ({key}): {e}")
        # Keep hub open so you can open another tool quickly
