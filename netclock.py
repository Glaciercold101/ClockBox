"""
Display name: Net-Clock
Code file: netclock.py - code identifiers stay lowercase with underscores.
NetClock for DateTimeBox - standalone file, adjacent to the clock.

Adapted from bmz.py (bandwidth_monitor_daily_v4):
  dark graph, green Down / red Up, daily total box,
  right-click menu with Always on top, opacity, Show Daily.

In the clock it behaves like the other widgets:
  overrideredirect, draggable, rounded corners, starts just
  beside the clock (not at the screen edge), minimise to
  taskbar button in the header, right-click to keep on top.

Run this file on its own to test it without the clock:
  python netclock.py
"""
import os
import sys
import time
import datetime
import tkinter as tk
from collections import deque

try:
    import psutil
except ImportError:
    psutil = None

try:
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
    from matplotlib.figure import Figure
    _HAS_MPL = True
except ImportError:
    _HAS_MPL = False
    FigureCanvasTkAgg = None
    Figure = None

UPDATE_MS = 1000
HISTORY = 180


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
            ctypes.windll.user32.SetWindowRgn(window.winfo_id(), hrgn, True)
    except Exception:
        pass


def _fmt_mb(value):
    return f"{value / 1024 / 1024:.1f}"


class NetClockManager:
    def __init__(self, root, get_topmost=None):
        self.root = root
        self.get_topmost = get_topmost
        self.window = None
        self._drag = (0, 0)
        self._min_map_id = None
        self._after = None
        self._standalone = False
        self._own_topmost = None
        self.show_daily = tk.BooleanVar(master=root, value=True)
        self.always_top_var = tk.BooleanVar(master=root, value=False)
        self.down = deque([0] * HISTORY, maxlen=HISTORY)
        self.up = deque([0] * HISTORY, maxlen=HISTORY)
        self.last = None
        self.last_t = None
        self.day = datetime.date.today()
        self.daily_down = 0
        self.daily_up = 0
        self._canvas = None
        self._ax = None
        self._fig = None
        self._fallback_canvas = None
        self._fallback_down_id = None
        self._fallback_up_id = None
        self._fallback_text_id = None
        self.menu = None
        self._load_daily()

    def _current_topmost(self):
        if self._own_topmost is not None:
            return self._own_topmost
        if self.get_topmost:
            try:
                return bool(self.get_topmost())
            except Exception:
                pass
        return True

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
                    w.attributes("-topmost", self._current_topmost())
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
        if self._after:
            try:
                self.root.after_cancel(self._after)
            except Exception:
                pass
            self._after = None
        self._save_daily()
        if self.window:
            try:
                self.window.destroy()
            except tk.TclError:
                pass
        self.window = None
        self._canvas = None
        self._ax = None
        self._fig = None
        self._fallback_canvas = None
        if self._standalone:
            try:
                self.root.destroy()
            except Exception:
                pass

    def sync_topmost(self):
        if self.window and self.window.winfo_exists():
            try:
                self.window.attributes("-topmost", self._current_topmost())
            except tk.TclError:
                pass

    def _start_drag(self, event):
        if not self.window:
            return
        self._drag = (event.x_root - self.window.winfo_x(), event.y_root - self.window.winfo_y())

    def _do_drag(self, event):
        if not self.window:
            return
        dx, dy = self._drag
        self.window.geometry(f"+{event.x_root - dx}+{event.y_root - dy}")

    def _build_menu(self):
        if self.menu:
            try:
                self.menu.destroy()
            except Exception:
                pass
        self.menu = tk.Menu(self.window, tearoff=0, bg="#2d2d2d", fg="white", activebackground="#444", bd=0)
        op = tk.Menu(self.menu, tearoff=0, bg="#2d2d2d", fg="white")
        for pct in (100, 90, 80, 70, 60, 50, 40):
            op.add_command(label=f"{pct}%", command=lambda v=pct / 100: self.window.attributes("-alpha", v))
        self.menu.add_cascade(label="Opacity", menu=op)
        self.menu.add_checkbutton(label="Show Daily", variable=self.show_daily)
        self.menu.add_checkbutton(label="Always on top", variable=self.always_top_var, command=self._toggle_top_from_menu)
        self.menu.add_command(label="Minimise to taskbar", command=self._minimise_to_taskbar)
        self.menu.add_separator()
        self.menu.add_command(label="Hide", command=self.hide)

    def _toggle_top_from_menu(self):
        self._own_topmost = bool(self.always_top_var.get())
        self.sync_topmost()

    def _popup(self, event):
        try:
            self._build_menu()
            self.menu.tk_popup(event.x_root, event.y_root)
        except Exception:
            pass
        finally:
            try:
                self.menu.grab_release()
            except Exception:
                pass
        return "break"

    def _load_daily(self):
        path = _storage("netclock_daily.txt")
        try:
            with open(path, "r", encoding="utf-8") as handle:
                d, dn, up = handle.read().strip().split(",")
                if d == str(self.day):
                    self.daily_down = int(dn)
                    self.daily_up = int(up)
                    return
        except Exception:
            pass
        try:
            legacy = os.path.join(os.getcwd(), "bmz_daily.txt")
            if os.path.exists(legacy):
                with open(legacy, "r", encoding="utf-8") as handle:
                    d, dn, up = handle.read().strip().split(",")
                    if d == str(self.day):
                        self.daily_down = int(dn)
                        self.daily_up = int(up)
        except Exception:
            pass

    def _save_daily(self):
        try:
            with open(_storage("netclock_daily.txt"), "w", encoding="utf-8") as handle:
                handle.write(f"{self.day},{self.daily_down},{self.daily_up}")
        except OSError:
            pass

    def show(self):
        if self.window and self.window.winfo_exists():
            self.window.lift()
            return
        self.day = datetime.date.today()
        self._load_daily()
        self.window = tk.Toplevel(self.root)
        self.window.overrideredirect(True)
        self.window.configure(bg="#1e1e1e")
        self.window.attributes("-topmost", self._current_topmost())
        self.window.attributes("-alpha", 0.92)
        self.window.geometry(self._near_clock(420, 240, dy=180))
        try:
            self.always_top_var.set(self._current_topmost())
        except Exception:
            pass

        header = tk.Frame(self.window, height=30, bg="#1e1e1e")
        header.pack(fill="x")
        header.bind("<Button-1>", self._start_drag)
        header.bind("<B1-Motion>", self._do_drag)
        header.bind("<Button-3>", self._popup)
        tk.Label(header, text="🌐  Net Clock", font=("Segoe UI", 9, "bold"), bg="#1e1e1e", fg="white").pack(side="left", padx=8)
        min_lbl = tk.Label(header, text="—", font=("Segoe UI", 9, "bold"), bg="#1e1e1e", fg="white", cursor="hand2")
        min_lbl.pack(side="right", padx=2)
        min_lbl.bind("<Button-1>", lambda _e: self._minimise_to_taskbar())
        close_lbl = tk.Label(header, text="✕", font=("Segoe UI", 9, "bold"), bg="#1e1e1e", fg="white", cursor="hand2")
        close_lbl.pack(side="right", padx=8)
        close_lbl.bind("<Button-1>", lambda _e: self.hide())

        if _HAS_MPL:
            self._fig = Figure(figsize=(4.2, 2.1), dpi=100)
            self._fig.patch.set_alpha(0.0)
            self._ax = self._fig.add_subplot(111)
            self._ax.set_facecolor("#1e1e1e")
            self._fig.subplots_adjust(left=0, right=1, top=1, bottom=0)
            self._ax.set_position([0, 0, 1, 1])
            for spine in self._ax.spines.values():
                spine.set_visible(False)
            self._ax.set_xticks([])
            self._ax.tick_params(axis="y", direction="in", length=0, pad=-32, labelsize=7, colors="#666", labelcolor="#9a9a9a")
            self._ax.yaxis.tick_left()
            self._canvas = FigureCanvasTkAgg(self._fig, master=self.window)
            w = self._canvas.get_tk_widget()
            w.pack(fill="both", expand=True)
            w.configure(highlightthickness=0, bd=0, bg="#1e1e1e")
            w.bind("<Button-3>", self._popup)
            w.bind("<Button-1>", self._start_drag)
            w.bind("<B1-Motion>", self._do_drag)
        else:
            self._fallback_canvas = tk.Canvas(self.window, bg="#1e1e1e", highlightthickness=0, height=210)
            self._fallback_canvas.pack(fill="both", expand=True)
            self._fallback_canvas.bind("<Button-3>", self._popup)
            self._fallback_canvas.bind("<Button-1>", self._start_drag)
            self._fallback_canvas.bind("<B1-Motion>", self._do_drag)
            self._fallback_canvas.create_text(10, 10, text="Down — green  •  Up — red", anchor="nw", fill="#9a9a9a", font=("Segoe UI", 7))
            self._fallback_text_id = self._fallback_canvas.create_text(410, 10, text="", anchor="ne", fill="white", font=("Segoe UI", 8))

        if psutil is not None:
            try:
                self.last = psutil.net_io_counters()
                self.last_t = time.time()
            except Exception:
                self.last = None
                self.last_t = None
        self.window.after(30, lambda: apply_rounded_corners(self.window, 16))
        self._tick()

    def _tick(self):
        if self._after:
            try:
                self.root.after_cancel(self._after)
            except Exception:
                pass
            self._after = None
        if not self.window or not self.window.winfo_exists():
            return
        if psutil is None:
            if _HAS_MPL and self._ax is not None:
                self._ax.clear()
                self._ax.set_facecolor("#1e1e1e")
                self._ax.text(0.5, 0.5, "psutil is not installed\npip install psutil", transform=self._ax.transAxes, ha="center", va="center", color="white", fontsize=8)
                try:
                    self._canvas.draw()
                except Exception:
                    pass
            self._after = self.root.after(UPDATE_MS, self._tick)
            return
        try:
            now = psutil.net_io_counters()
            t = time.time()
            dt = max(0.001, t - self.last_t) if self.last_t else 1.0
            dr = (now.bytes_recv - self.last.bytes_recv) / dt if self.last else 0.0
            ur = (now.bytes_sent - self.last.bytes_sent) / dt if self.last else 0.0
            today = datetime.date.today()
            if today != self.day:
                self.day = today
                self.daily_down = 0
                self.daily_up = 0
            if self.last:
                self.daily_down += now.bytes_recv - self.last.bytes_recv
                self.daily_up += now.bytes_sent - self.last.bytes_sent
            self._save_daily()
            self.down.append(dr)
            self.up.append(ur)
            self.last = now
            self.last_t = t
        except Exception:
            dr = ur = 0.0
        if _HAS_MPL and self._ax is not None:
            self._draw_mpl()
        elif self._fallback_canvas is not None:
            self._draw_fallback()
        self._after = self.root.after(UPDATE_MS, self._tick)

    def _draw_mpl(self):
        self._ax.clear()
        self._ax.set_facecolor("#1e1e1e")
        self._ax.set_position([0, 0, 1, 1])
        for spine in self._ax.spines.values():
            spine.set_visible(False)
        self._ax.set_xticks([])
        self._ax.tick_params(axis="y", direction="in", length=0, pad=-32, labelsize=7, colors="#666", labelcolor="#9a9a9a")
        self._ax.yaxis.tick_left()
        self._ax.plot(list(self.down), color="#4caf50", lw=1.2)
        self._ax.plot(list(self.up), color="#e53935", lw=1.2)
        self._ax.text(0.02, 0.92, "— Down", transform=self._ax.transAxes, color="#4caf50", fontsize=7, va="top")
        self._ax.text(0.02, 0.82, "— Up", transform=self._ax.transAxes, color="#e53935", fontsize=7, va="top")
        if self.show_daily.get():
            mb = (self.daily_down + self.daily_up) / 1024 / 1024
            txt = f"Today: {mb:.1f} MB\n↓ {_fmt_mb(self.daily_down)}  ↑ {_fmt_mb(self.daily_up)}"
            self._ax.text(0.99, 0.97, txt, transform=self._ax.transAxes, ha="right", va="top", color="white", fontsize=8, bbox=dict(boxstyle="round,pad=0.3", facecolor="#2a2a2a", edgecolor="none", alpha=0.85))
        try:
            self._canvas.draw()
        except Exception:
            pass

    def _draw_fallback(self):
        c = self._fallback_canvas
        try:
            w = max(10, c.winfo_width())
            h = max(10, c.winfo_height())
            peak = max(max(self.down) if self.down else 0, max(self.up) if self.up else 0, 1.0)
            for tag, data, colour in (("down", self.down, "#4caf50"), ("up", self.up, "#e53935")):
                pts = []
                for i, v in enumerate(data):
                    x = i / max(1, HISTORY - 1) * w
                    y = h - (v / peak) * (h - 24) - 4
                    pts.extend([x, y])
                if tag == "down" and self._fallback_down_id:
                    c.delete(self._fallback_down_id)
                if tag == "up" and self._fallback_up_id:
                    c.delete(self._fallback_up_id)
                line_id = c.create_line(pts, fill=colour, width=1)
                if tag == "down":
                    self._fallback_down_id = line_id
                else:
                    self._fallback_up_id = line_id
            if self._fallback_text_id and self.show_daily.get():
                mb = (self.daily_down + self.daily_up) / 1024 / 1024
                c.itemconfig(self._fallback_text_id, text=f"Today: {mb:.1f} MB\n↓ {_fmt_mb(self.daily_down)}  ↑ {_fmt_mb(self.daily_up)}")
        except Exception:
            pass


if __name__ == "__main__":
    _root = tk.Tk()
    _root.withdraw()
    _manager = NetClockManager(_root)
    _manager._standalone = True
    _manager.show()
    _root.mainloop()
