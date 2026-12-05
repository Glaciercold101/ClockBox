# Display name: Calendar-Notes
# Code file: calendar_notes.py - code identifiers stay lowercase with underscores.
import json
import os
import re
import sys
import tkinter as tk
from datetime import date, datetime, timedelta
from tkinter import filedialog

CALENDAR_COLORS = [
    {"bg": "#fef3c7", "header": "#fde68a", "fg": "#92400e"},
    {"bg": "#fce7f3", "header": "#f9a8d4", "fg": "#831843"},
    {"bg": "#dcfce7", "header": "#86efac", "fg": "#14532d"},
    {"bg": "#dbeafe", "header": "#93c5fd", "fg": "#1e3a8a"},
    {"bg": "#ffedd5", "header": "#fdba74", "fg": "#7c2d12"},
    {"bg": "#e0e7ff", "header": "#a5b4fc", "fg": "#312e81"},
]
REPEAT_OPTIONS = ["once", "daily", "weekly", "monthly", "yearly"]
REPEAT_LABELS = {"once": "Once","daily": "Daily","weekly": "Weekly","monthly": "Monthly","yearly": "Yearly"}
MONTHS = {"jan":1,"january":1,"feb":2,"february":2,"mar":3,"march":3,"apr":4,"april":4,"may":5,"jun":6,"june":6,"jul":7,"july":7,"aug":8,"august":8,"sep":9,"sept":9,"september":9,"oct":10,"october":10,"nov":11,"november":11,"dec":12,"december":12}

def default_storage_path():
    if sys.platform == "win32" and os.getenv("APPDATA"):
        folder = os.path.join(os.getenv("APPDATA"), "DateTimeBox")
    else:
        folder = os.path.join(os.path.expanduser("~"), ".datetimebox")
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, "calendar_notes.json")

def apply_rounded_corners(window, radius=16):
    if sys.platform != "win32":
        return
    try:
        import ctypes
        window.update_idletasks()
        w = window.winfo_width(); h = window.winfo_height()
        if w < 40 or h < 40:
            return
        hrgn = ctypes.windll.gdi32.CreateRoundRectRgn(0, 0, w+1, h+1, radius, radius)
        if hrgn:
            ctypes.windll.user32.SetWindowRgn(window.winfo_id(), hrgn, True)
    except Exception:
        pass

def parse_date(value, fallback=None):
    try:
        return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return fallback or date.today()

def parse_time(value, fallback="09:00"):
    try:
        raw = str(value).strip().lower()
        is_pm = "pm" in raw; is_am = "am" in raw
        raw = raw.replace("am", "").replace("pm", "").strip()
        for sep in [".", ",", " ", "-", ";", "/"]:
            raw = raw.replace(sep, ":")
        parts = [p for p in raw.split(":") if p != ""]
        if not parts: return fallback
        if len(parts) == 1:
            p = parts[0]
            if len(p) == 4 and p.isdigit(): hour, minute = int(p[:2]), int(p[2:])
            elif len(p) == 3 and p.isdigit(): hour, minute = int(p[:1]), int(p[1:])
            elif p.isdigit(): hour, minute = int(p), 0
            else: return fallback
        else:
            hour = int(parts[0]); minute = int(parts[1]) if len(parts) > 1 else 0
        if is_pm and hour < 12: hour += 12
        if is_am and hour == 12: hour = 0
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            return f"{hour:02d}:{minute:02d}"
    except (ValueError, IndexError):
        pass
    return fallback

def _parse_import_line(line, today=None):
    if today is None: today = date.today()
    raw = str(line).strip()
    if not raw or raw.startswith("#") or raw.startswith("//"): return None
    work = raw; repeat = "once"
    m = re.search(r"\b(daily|weekly|monthly|yearly|once)\b", work, re.IGNORECASE)
    if m:
        repeat = m.group(1).lower(); work = (work[:m.start()] + " " + work[m.end():]).strip()
    found_date = None
    m = re.search(r"\b(today|tomorrow|tonight)\b", work, re.IGNORECASE)
    if m:
        word = m.group(1).lower(); found_date = today if word in ("today", "tonight") else today + timedelta(days=1); work = (work[:m.start()] + " " + work[m.end():]).strip()
    m = re.search(r"\b(\d{4})[-/](\d{1,2})[-/](\d{1,2})\b", work)
    if m and found_date is None:
        try: found_date = date(int(m.group(1)), int(m.group(2)), int(m.group(3))); work = (work[:m.start()] + " " + work[m.end():]).strip()
        except ValueError: pass
    if found_date is None:
        m = re.search(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{4})\b", work)
        if m:
            try: found_date = date(int(m.group(3)), int(m.group(2)), int(m.group(1))); work = (work[:m.start()] + " " + work[m.end():]).strip()
            except ValueError: pass
    if found_date is None:
        m = re.search(r"\b(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})\b", work)
        if m and m.group(2).lower() in MONTHS:
            try: found_date = date(int(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1))); work = (work[:m.start()] + " " + work[m.end():]).strip()
            except ValueError: pass
    if found_date is None:
        m = re.search(r"\b([A-Za-z]+)\s+(\d{1,2}),?\s+(\d{4})\b", work)
        if m and m.group(1).lower() in MONTHS:
            try: found_date = date(int(m.group(3)), MONTHS[m.group(1).lower()], int(m.group(2))); work = (work[:m.start()] + " " + work[m.end():]).strip()
            except ValueError: pass
    if found_date is None:
        m = re.search(r"\b(\d{1,2})\s+([A-Za-z]+)\b", work)
        if m and m.group(2).lower() in MONTHS:
            try: found_date = date(today.year, MONTHS[m.group(2).lower()], int(m.group(1))); work = (work[:m.start()] + " " + work[m.end():]).strip()
            except ValueError: pass
    found_time = None
    m = re.search(r"\b(\d{1,2})[:.](\d{2})\s*([AaPp][Mm])?\b", work)
    if m:
        hh = int(m.group(1)); mm = int(m.group(2)); ap = (m.group(3) or "").lower()
        if ap == "pm" and hh < 12: hh += 12
        if ap == "am" and hh == 12: hh = 0
        if 0 <= hh <= 23 and 0 <= mm <= 59:
            found_time = f"{hh:02d}:{mm:02d}"; work = (work[:m.start()] + " " + work[m.end():]).strip()
    if found_time is None:
        m = re.search(r"\b(\d{1,2})\s*([AaPp][Mm])\b", work)
        if m:
            hh = int(m.group(1)); ap = m.group(2).lower()
            if ap == "pm" and hh < 12: hh += 12
            if ap == "am" and hh == 12: hh = 0
            if 0 <= hh <= 23:
                found_time = f"{hh:02d}:00"; work = (work[:m.start()] + " " + work[m.end():]).strip()
    text = work.strip(" \t|,-;:").strip()
    if not text: text = raw
    if found_date is None: found_date = today
    if found_time is None: found_time = "09:00"
    return {"text": text, "date": found_date.isoformat(), "time": found_time, "repeat": repeat, "enabled": True, "color_idx": 0, "last_fired": ""}

class CalendarNotesManager:
    def __init__(self, root, on_reminder=None, storage_path=None, get_topmost=None):
        self.root = root; self.on_reminder = on_reminder; self.storage_path = storage_path or default_storage_path(); self.get_topmost = get_topmost
        self.notes_list = []; self.current_idx = 0; self.visible = False; self.geom = ""
        self.window = None; self.text_widget = None; self.status_label = None; self.date_button = None; self.time_entry = None; self.repeat_var = None; self.enabled_var = None
        self.calendar_popup = None; self._cal_frame = None; self._quick = None; self._list_frame = None; self._listbox = None; self._list_title = None; self._list_index_map = []; self._list_updating = False
        self._upcoming_frame = None; self._upcoming_listbox = None; self._upcoming_map = []; self._upcoming_updating = False
        self.calendar_visible = False; self.list_visible = False; self.popup_year = date.today().year; self.popup_month = date.today().month; self._drag_offset = (0, 0); self._updating = False; self._min_map_id = None
        self.load()
    def load(self):
        try:
            with open(self.storage_path, "r", encoding="utf-8") as handle: data = json.load(handle)
        except (OSError, ValueError, TypeError): data = {}
        if isinstance(data, list): raw_list = data; meta = {}
        elif isinstance(data, dict): raw_list = data.get("notes", []); meta = data
        else: raw_list = []; meta = {}
        today = date.today().isoformat(); cleaned = []
        for item in raw_list:
            if not isinstance(item, dict): continue
            cleaned.append({"text": str(item.get("text", "")),"date": parse_date(item.get("date", today), date.today()).isoformat(),"time": parse_time(item.get("time", "09:00")),"repeat": item.get("repeat", "once") if item.get("repeat") in REPEAT_OPTIONS else "once","enabled": bool(item.get("enabled", True)),"color_idx": int(item.get("color_idx", 0)) if str(item.get("color_idx", 0)).lstrip("-").isdigit() else 0,"last_fired": str(item.get("last_fired", ""))})
        self.notes_list = cleaned or [{"text": "", "date": today, "time": "09:00","repeat": "once", "enabled": True, "color_idx": 0, "last_fired": ""}]
        self.current_idx = max(0, min(int(meta.get("current_idx", 0)), len(self.notes_list) - 1)) if isinstance(meta, dict) else 0
        self.visible = bool(meta.get("visible", False)) if isinstance(meta, dict) else False
        self.geom = str(meta.get("geom", "")) if isinstance(meta, dict) else ""
    def save(self):
        try:
            data = {"notes": self.notes_list,"current_idx": self.current_idx,"visible": self.visible,"geom": self.geom}
            temporary = self.storage_path + ".tmp"
            with open(temporary, "w", encoding="utf-8") as handle: json.dump(data, handle, indent=2, ensure_ascii=False); handle.flush(); os.fsync(handle.fileno())
            os.replace(temporary, self.storage_path)
        except OSError: pass
    def current_note(self):
        if not self.notes_list: self.notes_list = [{"text": "", "date": date.today().isoformat(), "time": "09:00","repeat": "once", "enabled": True, "color_idx": 0, "last_fired": ""}]
        return self.notes_list[self.current_idx]
    def _near_clock(self, w, h, dy=0, below=False):
        try:
            cx = self.root.winfo_x(); cy = self.root.winfo_y(); cw = self.root.winfo_width(); ch = self.root.winfo_height()
            if cw < 10: cw = 200
            if ch < 10: ch = 150
            sw = self.root.winfo_screenwidth(); sh = self.root.winfo_screenheight()
        except Exception:
            return f"{w}x{h}+100+100"
        if below:
            x = cx; y = cy + ch + 12 + dy
        else:
            x = cx + cw + 12; y = cy + dy
            if x + w > sw - 8: x = cx - w - 12
        x = max(0, min(x, max(0, sw - w - 8))); y = max(0, min(y, max(0, sh - h - 8)))
        return f"{w}x{h}+{x}+{y}"

    def _minimise_to_taskbar(self):
        w = self.window
        if not w: return
        try:
            if not w.winfo_exists(): return
        except Exception: return
        try:
            if self._min_map_id:
                try: w.unbind("<Map>", self._min_map_id)
                except Exception: pass
            def _on_map(_e=None):
                try:
                    w.overrideredirect(True)
                    w.attributes("-topmost", self.get_topmost() if self.get_topmost else True)
                    w.after(30, lambda: apply_rounded_corners(w, 16))
                except Exception: pass
                try: w.unbind("<Map>", self._min_map_id)
                except Exception: pass
            self._min_map_id = w.bind("<Map>", _on_map)
            w.overrideredirect(False)
            try: w.attributes("-topmost", False)
            except Exception: pass
            w.iconify()
        except Exception: pass

    def toggle(self):
        try: is_open = bool(self.window and self.window.winfo_exists())
        except tk.TclError: is_open = False; self.window = None
        if is_open: self.hide()
        else: self.show()
    def show(self):
        if self.window and self.window.winfo_exists(): self.window.lift(); return
        self.window = tk.Toplevel(self.root); self.window.overrideredirect(True); self.window.attributes("-topmost", self.get_topmost() if self.get_topmost else True); self.window.attributes("-alpha", 0.97)
        self.calendar_visible = False; self.list_visible = False
        default_geom = self._near_clock(340, 720, dy=150)
        try: self.window.geometry(self.geom or default_geom)
        except tk.TclError: self.window.geometry(default_geom)
        header = tk.Frame(self.window, height=30); header.pack(fill="x"); header.bind("<Button-1>", self._start_drag); header.bind("<B1-Motion>", self._do_drag); self._header = header
        nav = tk.Frame(header); nav.pack(side="left", padx=4); self._nav = nav
        prev_btn = tk.Label(nav, text="◀", cursor="hand2"); prev_btn.pack(side="left", padx=2); prev_btn.bind("<Button-1>", lambda _e: self.browse(-1)); self.prev_btn = prev_btn
        self.count_label = tk.Label(nav, font=("Segoe UI", 9, "bold")); self.count_label.pack(side="left", padx=4)
        next_btn = tk.Label(nav, text="▶", cursor="hand2"); next_btn.pack(side="left", padx=2); next_btn.bind("<Button-1>", lambda _e: self.browse(1)); self.next_btn = next_btn
        add_btn = tk.Label(nav, text="＋", cursor="hand2"); add_btn.pack(side="left", padx=(6, 2)); add_btn.bind("<Button-1>", lambda _e: self.add_new()); self.add_btn = add_btn
        title = tk.Label(nav, text="📅", cursor="hand2"); title.pack(side="left", padx=(6, 0))
        actions = tk.Frame(header); actions.pack(side="right", padx=4); self._actions = actions
        delete_btn = tk.Label(actions, text="🗑", cursor="hand2"); delete_btn.pack(side="left", padx=4); delete_btn.bind("<Button-1>", lambda _e: self.delete_current()); self.delete_btn = delete_btn
        min_btn = tk.Label(actions, text="—", cursor="hand2"); min_btn.pack(side="left", padx=4); min_btn.bind("<Button-1>", lambda _e: self._minimise_to_taskbar()); self.min_btn = min_btn
        close_btn = tk.Label(actions, text="✕", cursor="hand2"); close_btn.pack(side="left", padx=4); close_btn.bind("<Button-1>", lambda _e: self.hide()); self.close_btn = close_btn
        controls = tk.Frame(self.window); controls.pack(fill="x", padx=6, pady=(6, 2)); self._controls = controls
        self.date_button = tk.Button(controls, text="", font=("Segoe UI", 9, "bold"), cursor="hand2", relief="solid", bd=1, command=self.open_calendar_popup); self.date_button.pack(side="left", padx=(0, 4))
        tk.Label(controls, text="at", font=("Segoe UI", 9)).pack(side="left")
        self.time_entry = tk.Entry(controls, width=6, font=("Segoe UI", 9), justify="center"); self.time_entry.pack(side="left", padx=4)
        self.time_entry.bind("<FocusOut>", lambda _e: self.save_current_and_normalise()); self.time_entry.bind("<Return>", lambda _e: self.save_current_and_normalise()); self.time_entry.bind("<KeyRelease>", lambda _e: self.save_current())
        self.repeat_var = tk.StringVar(value="once")
        repeat_menu = tk.OptionMenu(controls, self.repeat_var, *[REPEAT_LABELS[v] for v in REPEAT_OPTIONS], command=lambda _v: self.save_current()); repeat_menu.config(font=("Segoe UI", 8), bd=1, relief="solid", cursor="hand2"); repeat_menu.pack(side="left", padx=2); self.repeat_menu = repeat_menu
        self.enabled_var = tk.BooleanVar(value=True)
        enabled_check = tk.Checkbutton(controls, text="🔔", variable=self.enabled_var, font=("Segoe UI", 9), cursor="hand2", command=self.save_current); enabled_check.pack(side="left", padx=2); self.enabled_check = enabled_check
        quick = tk.Frame(self.window); quick.pack(fill="x", padx=6, pady=(2, 0)); self._quick = quick
        tk.Button(quick, text="+1 min", font=("Segoe UI", 8, "bold"), cursor="hand2", relief="solid", bd=1, command=self.set_plus_one_min).pack(side="left", padx=(0, 4))
        tk.Button(quick, text="Test bell", font=("Segoe UI", 8, "bold"), cursor="hand2", relief="solid", bd=1, command=self.test_reminder).pack(side="left", padx=(0, 4))
        tk.Button(quick, text="Import txt", font=("Segoe UI", 8, "bold"), cursor="hand2", relief="solid", bd=1, command=self.import_from_text_file).pack(side="left", padx=(0, 4))
        tk.Button(quick, text="List", font=("Segoe UI", 8, "bold"), cursor="hand2", relief="solid", bd=1, command=self.toggle_reminder_list).pack(side="left")
        # --- Upcoming Next 7 days strip ---
        up_frame = tk.Frame(self.window, bg="#0f172a"); up_frame.pack(fill="x", padx=6, pady=(6, 2)); self._upcoming_frame = up_frame
        tk.Label(up_frame, text="Next 7 days — click to open", font=("Segoe UI", 8, "bold"), bg="#0f172a", fg="#fde68a", anchor="w").pack(fill="x", padx=8, pady=(4, 2))
        up_inner = tk.Frame(up_frame, bg="#0f172a"); up_inner.pack(fill="x", padx=6, pady=(0, 6))
        up_sb = tk.Scrollbar(up_inner, orient="vertical"); up_sb.pack(side="right", fill="y")
        self._upcoming_listbox = tk.Listbox(up_inner, bg="#0f172a", fg="white", selectbackground="#1e3a8a", selectforeground="white", font=("Consolas", 8), height=3, yscrollcommand=up_sb.set, bd=0, highlightthickness=0, activestyle="none"); self._upcoming_listbox.pack(side="left", fill="both", expand=True); up_sb.config(command=self._upcoming_listbox.yview)
        self._upcoming_listbox.bind("<<ListboxSelect>>", lambda _e: self._on_upcoming_select())
        # Inline calendar - created but NOT packed. Closed by default.
        self._cal_frame = tk.Frame(self.window, bg="white", bd=1, relief="solid")
        _sel = parse_date(self.current_note().get("date"), date.today()); self.popup_year = _sel.year; self.popup_month = _sel.month
        self.text_widget = tk.Text(self.window, font=("Segoe UI", 10), bd=0, padx=10, pady=8, wrap="word", highlightthickness=0, height=4); self.text_widget.pack(fill="both", expand=True); self.text_widget.bind("<KeyRelease>", lambda _e: self.save_current())
        list_frame = tk.Frame(self.window, bg="#0f172a"); list_frame.pack(fill="x", padx=6, pady=(4, 2)); self._list_frame = list_frame
        self._list_title = tk.Label(list_frame, text="Reminders", font=("Segoe UI", 8, "bold"), bg="#0f172a", fg="#cbd5e1", anchor="w"); self._list_title.pack(fill="x", padx=8, pady=(4, 2))
        list_inner = tk.Frame(list_frame, bg="#0f172a"); list_inner.pack(fill="x", padx=6, pady=(0, 6))
        scrollbar = tk.Scrollbar(list_inner, orient="vertical"); scrollbar.pack(side="right", fill="y")
        self._listbox = tk.Listbox(list_inner, bg="#0f172a", fg="white", selectbackground="#1e3a8a", selectforeground="white", font=("Consolas", 9), height=7, yscrollcommand=scrollbar.set, bd=0, highlightthickness=0, activestyle="none"); self._listbox.pack(side="left", fill="both", expand=True); scrollbar.config(command=self._listbox.yview)
        self._listbox.bind("<<ListboxSelect>>", lambda _e: self._on_list_select()); self._listbox.bind("<Double-Button-1>", lambda _e: self._on_list_select(focus_text=True))
        footer = tk.Frame(self.window, height=26); footer.pack(fill="x", pady=(0, 4)); self._footer = footer
        self.status_label = tk.Label(footer, text="Saved", font=("Segoe UI", 7)); self.status_label.pack(side="right", padx=8)
        tk.Label(footer, text="Color:", font=("Segoe UI", 8)).pack(side="left", padx=8)
        self._color_dots = []
        for index, color in enumerate(CALENDAR_COLORS):
            dot = tk.Label(footer, text="●", fg=color["header"], cursor="hand2", font=("Segoe UI", 14)); dot.pack(side="left", padx=2); dot.bind("<Button-1>", lambda _e, idx=index: self.change_color(idx)); self._color_dots.append(dot)
        self.visible = True; self.refresh_display(); self.text_widget.focus_set(); self.save()
        # List starts OFF / closed by default - Next 7 days + Reminders both hidden until you click List
        if not self.list_visible:
            try:
                if self._upcoming_frame: self._upcoming_frame.pack_forget()
                if self._list_frame: self._list_frame.pack_forget()
            except Exception: pass
        try: self.window.after(30, lambda: apply_rounded_corners(self.window, 16))
        except Exception: pass
    def apply_colors(self):
        if not self.window: return
        note = self.current_note(); color = CALENDAR_COLORS[note.get("color_idx", 0) % len(CALENDAR_COLORS)]
        self.window.configure(bg=color["bg"]); self._header.configure(bg=color["header"]); self._nav.configure(bg=color["header"]); self._actions.configure(bg=color["header"])
        for widget in (self.prev_btn, self.count_label, self.next_btn, self.add_btn, self.delete_btn, getattr(self, "min_btn", None), self.close_btn):
            if widget is not None: widget.configure(bg=color["header"], fg=color["fg"])
        self._controls.configure(bg=color["bg"])
        try:
            if getattr(self, "_quick", None) is not None: self._quick.configure(bg=color["bg"])
        except tk.TclError: pass
        self.date_button.configure(bg="white", fg=color["fg"], activebackground=color["header"])
        self.text_widget.configure(bg=color["bg"], fg=color["fg"], insertbackground=color["fg"])
        self._footer.configure(bg=color["bg"])
        for widget in self._footer.winfo_children():
            if widget.winfo_class() == "Label" and widget.cget("text") != "●": widget.configure(bg=color["bg"], fg=color["fg"])
    def refresh_display(self):
        if not self.window or not self.text_widget: return
        self._updating = True
        try:
            note = self.current_note(); self.apply_colors()
            self.text_widget.delete("1.0", "end"); self.text_widget.insert("1.0", note.get("text", ""))
            shown_date = parse_date(note.get("date"), date.today()); self.date_button.config(text=shown_date.strftime("%a %d %b %Y"))
            self.time_entry.delete(0, "end"); self.time_entry.insert(0, note.get("time", "09:00"))
            label = REPEAT_LABELS.get(note.get("repeat", "once"), "Once"); self.repeat_var.set(label); self.enabled_var.set(bool(note.get("enabled", True))); self.count_label.config(text=f"{self.current_idx + 1} / {len(self.notes_list)}")
            self._update_status()
            if self._cal_frame is not None and self.calendar_visible:
                try: self._build_calendar_grid()
                except Exception as exc: print(f"Calendar grid rebuild failed: {exc}")
            self._refresh_upcoming(); self._refresh_reminder_list()
        finally: self._updating = False
    def save_current(self):
        if not self.text_widget or self._updating: return
        try:
            note = self.current_note(); text = self.text_widget.get("1.0", "end-1c"); time_value = parse_time(self.time_entry.get(), note.get("time", "09:00")); repeat_label_to_value = {v: k for k, v in REPEAT_LABELS.items()}; repeat_value = repeat_label_to_value.get(self.repeat_var.get(), "once")
            changed = (text != note.get("text", "") or time_value != note.get("time", "09:00") or repeat_value != note.get("repeat", "once") or bool(self.enabled_var.get()) != bool(note.get("enabled", True)))
            note["text"] = text; note["time"] = time_value; note["repeat"] = repeat_value; note["enabled"] = bool(self.enabled_var.get())
            if changed: self.save(); self._refresh_upcoming(); self._refresh_reminder_list()
            self._update_status()
        except tk.TclError: pass
    def save_current_and_normalise(self):
        self.save_current()
        try:
            if self.time_entry and self.time_entry.winfo_exists():
                stored = self.current_note().get("time", "09:00")
                if self.time_entry.get() != stored:
                    self._updating = True
                    try: self.time_entry.delete(0, "end"); self.time_entry.insert(0, stored)
                    finally: self._updating = False
        except tk.TclError: pass
    def browse(self, direction):
        self.save_current(); self.current_idx = (self.current_idx + direction) % len(self.notes_list); self.refresh_display(); self.save()
    def add_new(self):
        self.save_current(); color_index = len(self.notes_list) % len(CALENDAR_COLORS); self.notes_list.append({"text": "", "date": date.today().isoformat(), "time": "09:00","repeat": "once", "enabled": True, "color_idx": color_index, "last_fired": ""}); self.current_idx = len(self.notes_list) - 1; self.refresh_display(); self.save()
        if self.text_widget: self.text_widget.focus_set()
    def delete_current(self):
        if len(self.notes_list) <= 1: self.notes_list[0].update({"text": "", "enabled": True, "repeat": "once", "last_fired": ""})
        else: del self.notes_list[self.current_idx]; self.current_idx = min(self.current_idx, len(self.notes_list) - 1)
        self.refresh_display(); self.save()
    def change_color(self, index):
        self.current_note()["color_idx"] = index; self.refresh_display(); self.save()
    def hide(self):
        if self.window:
            try: self.geom = self.window.geometry(); self.save_current(); self.window.destroy()
            except tk.TclError: pass
        self.window = None; self.text_widget = None; self._cal_frame = None; self._quick = None; self._list_frame = None; self._listbox = None; self._list_title = None; self._upcoming_frame = None; self._upcoming_listbox = None; self.visible = False; self.close_calendar_popup(); self.save()
    def sync_topmost(self):
        if self.window and self.window.winfo_exists():
            try: self.window.attributes("-topmost", self.get_topmost() if self.get_topmost else True)
            except tk.TclError: pass
    def _start_drag(self, event):
        if not self.window: return
        self._drag_offset = (event.x_root - self.window.winfo_x(), event.y_root - self.window.winfo_y())
    def _do_drag(self, event):
        if not self.window: return
        dx, dy = self._drag_offset; self.window.geometry(f"+{event.x_root - dx}+{event.y_root - dy}")
    def _update_status(self):
        try:
            if not self.status_label or not self.status_label.winfo_exists(): return
            note = self.current_note(); label = REPEAT_LABELS.get(note.get("repeat", "once"), "Once"); bell = "ON" if note.get("enabled", True) else "OFF"; shown = parse_date(note.get("date"), date.today()).strftime("%a %d %b"); self.status_label.config(text=f"{shown} {note.get('time', '09:00')} {label} Bell {bell}")
        except Exception: pass
    def set_plus_one_min(self):
        self.save_current(); nxt = datetime.now() + timedelta(minutes=1); note = self.current_note(); note["date"] = nxt.date().isoformat(); note["time"] = nxt.strftime("%H:%M"); note["enabled"] = True; self.popup_year = nxt.year; self.popup_month = nxt.month; self.save(); self.refresh_display()
    def test_reminder(self):
        self.save_current()
        if self.on_reminder: self.on_reminder(dict(self.current_note()))
    def open_calendar_popup(self):
        if self._cal_frame is None: return
        try:
            if self.calendar_visible: self._cal_frame.pack_forget(); self.calendar_visible = False
            else: self._cal_frame.pack(fill="x", padx=6, pady=(4, 4), before=self.text_widget); self.calendar_visible = True; _sel = parse_date(self.current_note().get("date"), date.today()); self.popup_year = _sel.year; self.popup_month = _sel.month; self._build_calendar_grid()
        except Exception as exc: print(f"Calendar toggle failed: {exc}")
    def _build_calendar_grid(self):
        frame = self._cal_frame
        if frame is None: return
        try:
            if not frame.winfo_exists(): return
        except tk.TclError: return
        for child in frame.winfo_children(): child.destroy()
        header = tk.Frame(frame, bg="#1e3a8a"); header.pack(fill="x")
        prev_btn = tk.Label(header, text="◀", fg="white", bg="#1e3a8a", cursor="hand2", font=("Segoe UI", 10, "bold")); prev_btn.pack(side="left", padx=8, pady=6); prev_btn.bind("<Button-1>", lambda _e: self._shift_calendar_month(-1))
        title = tk.Label(header, text=datetime(self.popup_year, self.popup_month, 1).strftime("%B %Y"), fg="white", bg="#1e3a8a", font=("Segoe UI", 10, "bold")); title.pack(side="left", expand=True)
        next_btn = tk.Label(header, text="▶", fg="white", bg="#1e3a8a", cursor="hand2", font=("Segoe UI", 10, "bold")); next_btn.pack(side="right", padx=8, pady=6); next_btn.bind("<Button-1>", lambda _e: self._shift_calendar_month(1))
        close_btn = tk.Label(header, text="✕", fg="white", bg="#1e3a8a", cursor="hand2"); close_btn.pack(side="right", padx=4); close_btn.bind("<Button-1>", lambda _e: self.open_calendar_popup())
        weekdays = tk.Frame(frame, bg="white"); weekdays.pack(fill="x", padx=6, pady=(6, 2))
        for idx, name in enumerate(["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]): tk.Label(weekdays, text=name, font=("Segoe UI", 8, "bold"), bg="white", fg="#64748b", width=5).grid(row=0, column=idx)
        grid = tk.Frame(frame, bg="white"); grid.pack(fill="x", padx=6, pady=4)
        first = date(self.popup_year, self.popup_month, 1); start_offset = first.weekday()
        if self.popup_month == 12: next_first = date(self.popup_year + 1, 1, 1)
        else: next_first = date(self.popup_year, self.popup_month + 1, 1)
        days_in_month = (next_first - first).days; selected = parse_date(self.current_note().get("date"), date.today()); today = date.today()
        for cell in range(42):
            row, col = divmod(cell, 7); day_num = cell - start_offset + 1
            if 1 <= day_num <= days_in_month:
                cell_date = date(self.popup_year, self.popup_month, day_num); is_selected = cell_date == selected; is_today = cell_date == today
                btn = tk.Button(grid, text=str(day_num), width=5, font=("Segoe UI", 10, "bold") if is_selected or is_today else ("Segoe UI", 10), bg="#1e3a8a" if is_selected else ("#dbeafe" if is_today else "white"), fg="white" if is_selected else ("#1e3a8a" if is_today else "black"), activebackground="#1e3a8a", activeforeground="white", relief="solid" if is_selected else "flat", bd=1 if is_selected else 0, cursor="hand2", command=lambda d=cell_date: self.set_date(d)); btn.grid(row=row, column=col, padx=1, pady=1, sticky="nsew")
            else: tk.Label(grid, text="", width=5, bg="white").grid(row=row, column=col)
    def _shift_calendar_month(self, delta):
        month = self.popup_month + delta; year = self.popup_year
        if month < 1: month = 12; year -= 1
        elif month > 12: month = 1; year += 1
        self.popup_year = year; self.popup_month = month; self._build_calendar_grid()
    def set_date(self, new_date):
        self.save_current(); self.current_note()["date"] = new_date.isoformat(); self.save(); self.refresh_display()
    def close_calendar_popup(self): self.calendar_popup = None
    def _upcoming_items(self):
        today = date.today(); out = []
        for idx, note in enumerate(self.notes_list):
            if not str(note.get("text", "")).strip(): continue
            if not note.get("enabled", True): continue
            first = None
            for delta in range(7):
                d = today + timedelta(days=delta)
                if self.is_due_today(note, d):
                    first = d; break
            if first is not None:
                out.append((first, note.get("time", "09:00"), idx))
        out.sort(key=lambda x: (x[0], x[1]))
        return out[:5]
    def _refresh_upcoming(self):
        if not self._upcoming_listbox: return
        try:
            if not self._upcoming_listbox.winfo_exists(): return
        except tk.TclError: return
        self._upcoming_updating = True
        try:
            self._upcoming_listbox.delete(0, "end"); self._upcoming_map = []
            items = self._upcoming_items()
            if not items:
                self._upcoming_listbox.insert("end", "Nothing in the next 7 days — enjoy the quiet.")
                return
            for occ, t, idx in items:
                note = self.notes_list[idx]; txt = " ".join(str(note.get("text", "")).split())
                if len(txt) > 32: txt = txt[:31] + "…"
                label = occ.strftime("%a %d %b")
                if occ == date.today(): label = "Today " + occ.strftime("%d %b")
                elif occ == date.today() + timedelta(days=1): label = "Tmrw " + occ.strftime("%d %b")
                self._upcoming_listbox.insert("end", f"{label} | {t} | {txt}"); self._upcoming_map.append(idx)
        finally: self._upcoming_updating = False
    def _on_upcoming_select(self):
        if self._upcoming_updating or not self._upcoming_listbox: return
        try: sel = self._upcoming_listbox.curselection()
        except tk.TclError: return
        if not sel: return
        pos = sel[0]
        if pos >= len(self._upcoming_map): return
        self.save_current(); self.current_idx = self._upcoming_map[pos]; self.refresh_display(); self.save()
    def _refresh_reminder_list(self):
        if not self._listbox or not self._list_title: return
        try:
            if not self._listbox.winfo_exists(): return
        except tk.TclError: return
        self._list_updating = True
        try:
            self._listbox.delete(0, "end"); self._list_index_map = []
            order = sorted(range(len(self.notes_list)), key=lambda i: (self.notes_list[i].get("date", ""), self.notes_list[i].get("time", "09:00")))
            for pos, idx in enumerate(order):
                note = self.notes_list[idx]; text = " ".join(str(note.get("text", "")).split())
                if not text: text = "(empty note)"
                if len(text) > 38: text = text[:37] + "…"
                d = parse_date(note.get("date"), date.today()).strftime("%a %d %b %Y"); repeat = REPEAT_LABELS.get(note.get("repeat", "once"), "Once"); suffix = "" if repeat == "Once" else f" · {repeat}"
                if not note.get("enabled", True): suffix += " · OFF"
                line = f"{d} | {note.get('time', '09:00')}{suffix} | {text}"; self._listbox.insert("end", line); self._list_index_map.append(idx)
                if idx == self.current_idx: self._listbox.selection_clear(0, "end"); self._listbox.selection_set(pos); self._listbox.see(pos)
            count = len([n for n in self.notes_list if str(n.get("text", "")).strip()]); total = len(self.notes_list); self._list_title.config(text=f"Reminders — {total} total, {count} with text — click to open")
        finally: self._list_updating = False
    def _on_list_select(self, focus_text=False):
        if self._list_updating or not self._listbox: return
        try: sel = self._listbox.curselection()
        except tk.TclError: return
        if not sel: return
        pos = sel[0]
        if pos < 0 or pos >= len(self._list_index_map): return
        self.save_current(); self.current_idx = self._list_index_map[pos]; self.refresh_display(); self.save()
        if focus_text and self.text_widget:
            try: self.text_widget.focus_set()
            except tk.TclError: pass
    def toggle_reminder_list(self):
        # List button now toggles BOTH: Next 7 days strip + Reminders list, together.
        if not self._list_frame: return
        try:
            if self.list_visible:
                if self._upcoming_frame:
                    try: self._upcoming_frame.pack_forget()
                    except Exception: pass
                self._list_frame.pack_forget(); self.list_visible = False
            else:
                # Show Upcoming first (above the text box), then Reminders (above footer)
                if self._upcoming_frame:
                    try: self._upcoming_frame.pack(fill="x", padx=6, pady=(6, 2), before=self.text_widget)
                    except Exception:
                        try: self._upcoming_frame.pack(fill="x", padx=6, pady=(6, 2))
                        except Exception: pass
                    self._refresh_upcoming()
                self._list_frame.pack(fill="x", padx=6, pady=(4, 2), before=self._footer); self.list_visible = True; self._refresh_reminder_list()
        except Exception as exc: print(f"Reminders list toggle failed: {exc}")
    def import_from_text_file(self):
        if not self.window: return
        path = filedialog.askopenfilename(title="Import reminders from text file", filetypes=[("Text files", "*.txt"), ("All files", "*.*")])
        if not path: return
        try:
            try:
                with open(path, "r", encoding="utf-8-sig") as handle: lines = handle.read().splitlines()
            except UnicodeDecodeError:
                with open(path, "r", encoding="latin-1") as handle: lines = handle.read().splitlines()
        except OSError as exc:
            print(f"Import failed: {exc}")
            if self.status_label: self.status_label.config(text="Import failed")
            return
        self.save_current()
        if len(self.notes_list) == 1 and not str(self.notes_list[0].get("text", "")).strip(): self.notes_list = []
        imported = 0
        for line in lines:
            note = _parse_import_line(line)
            if note is None: continue
            self.notes_list.append(note); imported += 1
        if imported:
            self.current_idx = len(self.notes_list) - 1; self.save(); self.refresh_display()
            if self.status_label:
                try: self.status_label.config(text=f"Imported {imported} reminders")
                except tk.TclError: pass
        else:
            if self.status_label:
                try: self.status_label.config(text="No reminders found in file")
                except tk.TclError: pass
    def is_due_today(self, note, today):
        start = parse_date(note.get("date"), today)
        if today < start: return False
        repeat = note.get("repeat", "once")
        if repeat == "once": return today == start
        if repeat == "daily": return True
        if repeat == "weekly": return today.weekday() == start.weekday()
        if repeat == "monthly": return today.day == start.day
        if repeat == "yearly": return today.month == start.month and today.day == start.day
        return False
    def check_due(self, now):
        if self.window and self.text_widget:
            try: self.save_current()
            except tk.TclError: pass
        fired = []
        for note in self.notes_list:
            if not note.get("enabled", True): continue
            if not str(note.get("text", "")).strip(): continue
            if now.strftime("%H:%M") != parse_time(note.get("time", "09:00")): continue
            if not self.is_due_today(note, now.date()): continue
            occurrence = f"{now.date().isoformat()} {parse_time(note.get('time', '09:00'))} {note.get('repeat', 'once')}"
            if note.get("last_fired") == occurrence: continue
            note["last_fired"] = occurrence; fired.append(dict(note))
        if fired:
            self.save()
            for note in fired:
                if self.on_reminder: self.on_reminder(note)
        return fired
