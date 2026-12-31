"""
gui.py
All the Tkinter screens.

The system is ONE scrolling page. You start on the Home page (big picture, feature
buttons, dashboard charts). Each feature button opens its own screen, and every
screen has a "Back to home" button. The program keeps running until you press Exit.

Look and feel:
  - clickable things (feature cards, buttons) are rounded "pills"
  - information (the Energy at a glance cards, charts) are plain square boxes
"""
import os
import random
import re
import tkinter as tk
from datetime import date, timedelta
from tkinter import messagebox, ttk

import analytics
import auth
import data_manager as dm
import reports
from validators import (METER_TYPES, ValidationError, validate_date_range,
                        validate_record_id)

# ---------------------------------------------------------------- colours
PAGE_BG = "#eef2f7"
NAVY = "#1e3a5f"
PANEL = "#dbe7f5"
CHART_BG = "#dde7f3"
BLUE = "#185FA5"
TEAL = "#0F6E56"
PURPLE = "#534AB7"
AMBER = "#854F0B"
CORAL = "#993C1D"
GRAY = "#5F5E5A"
GREEN = "#3B6D11"
RED = "#A32D2D"
LIGHT_RED = "#fbe4e4"
FONT = ("Segoe UI", 10)
BOLD = ("Segoe UI", 10, "bold")
ALL_BUILDINGS = "All buildings"
ALL_METERS = "All meters"

SYSTEM_NAME = "EnerSight"            # <- the system name shown on the home page. Change it here.
SYSTEM_TAGLINE = "Smart Building Energy Waste Detection & Optimization"

SCALE = 1.0          # screen scaling (1.0 = normal, 1.5 = a 150% laptop screen). Set when the app starts.


def px(n):
    """Turns a design size into real screen pixels so everything looks the same on every screen."""
    return int(n * SCALE)


def init_scale(root):
    """Finds the screen scaling (100%, 125%, 150%...) so the layout looks the same on every screen."""
    global SCALE
    SCALE = max(1.0, root.winfo_fpixels("1i") / 96.0)


def shade(color, amount=0.2):
    """Makes a hex colour lighter (used for the hover effect)."""
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    r, g, b = (int(c + (255 - c) * amount) for c in (r, g, b))
    return f"#{r:02x}{g:02x}{b:02x}"


def round_rect(canvas, x1, y1, x2, y2, radius, **options):
    radius = min(radius, (x2 - x1) / 2, (y2 - y1) / 2)
    points = [x1 + radius, y1, x2 - radius, y1, x2, y1, x2, y1 + radius,
              x2, y2 - radius, x2, y2, x2 - radius, y2, x1 + radius, y2,
              x1, y2, x1, y2 - radius, x1, y1 + radius, x1, y1]
    return canvas.create_polygon(points, smooth=True, **options)


def guarded(method):
    """Wraps a button action so a bad input shows a message box instead of crashing."""
    def wrapper(self, *args, **kwargs):
        try:
            return method(self, *args, **kwargs)
        except ValidationError as error:
            messagebox.showwarning("Please check your input", str(error))
        except Exception as error:
            messagebox.showerror("Something went wrong", f"{type(error).__name__}: {error}")
    return wrapper


# ================================================================
# Custom widgets
# ================================================================
class RoundButton(tk.Canvas):
    """A rounded (pill-shaped) clickable button. With `subtitle` it becomes a big feature card."""

    def __init__(self, parent, text, command, bg=BLUE, fg="white", width=140, height=36,
                 surround=PAGE_BG, outline=None, icon=None, subtitle=None, radius=None, font=BOLD,
                 exact=False):
        if not exact:                       # sizes given in design pixels are scaled to the screen
            width, height = px(width), px(height)
        super().__init__(parent, width=width, height=height, bg=surround,
                         highlightthickness=0, cursor="hand2")
        self.action = command
        self.base_color = bg
        self.hover_color = shade(bg, 0.18)
        self.shape = round_rect(self, 1, 1, width - 1, height - 1, radius or height // 2,
                                fill=bg, outline=outline or bg)
        if subtitle:
            if icon:
                self.create_text(width / 2, height * 0.27, text=icon, fill=fg, font=("Segoe UI Symbol", 26))
            self.create_text(width / 2, height * 0.62, text=text, fill=fg, font=("Segoe UI", 15, "bold"))
            self.create_text(width / 2, height * 0.82, text=subtitle, fill=fg, font=("Segoe UI", 10))
        else:
            self.create_text(width / 2, height / 2, text=text, fill=fg, font=font)
        self.bind("<Enter>", lambda e: self.itemconfig(self.shape, fill=self.hover_color))
        self.bind("<Leave>", lambda e: self.itemconfig(self.shape, fill=self.base_color))
        self.bind("<ButtonRelease-1>", self.clicked)

    def clicked(self, event):
        if 0 <= event.x <= self.winfo_width() and 0 <= event.y <= self.winfo_height():
            self.action()


class ScrollPage(tk.Frame):
    """A frame that scrolls up and down. Put everything inside `.inner`."""

    def __init__(self, parent, on_resize=None):
        super().__init__(parent, bg=PAGE_BG)
        self.on_resize = on_resize
        self.canvas = tk.Canvas(self, bg=PAGE_BG, highlightthickness=0)
        self.bar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.bar.set)
        self.bar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner = tk.Frame(self.canvas, bg=PAGE_BG)
        self.window = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", self.resized)

    def resized(self, event):
        self.canvas.itemconfig(self.window, width=event.width)
        if self.on_resize:
            self.on_resize(event.width)

    def to_top(self):
        self.canvas.yview_moveto(0)


def make_table(parent, columns, height=10):
    """columns = [(heading, width), ...]. Returns (frame, tree)."""
    frame = tk.Frame(parent, bg=PAGE_BG)
    tree = ttk.Treeview(frame, columns=[c[0] for c in columns], show="headings", height=height)
    for name, width in columns:
        tree.heading(name, text=name)
        tree.column(name, width=px(width), anchor="w")
    vscroll = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
    hscroll = ttk.Scrollbar(frame, orient="horizontal", command=tree.xview)
    tree.configure(yscrollcommand=vscroll.set, xscrollcommand=hscroll.set)
    tree.grid(row=0, column=0, sticky="nsew")
    vscroll.grid(row=0, column=1, sticky="ns")
    hscroll.grid(row=1, column=0, sticky="ew")
    frame.rowconfigure(0, weight=1)
    frame.columnconfigure(0, weight=1)
    tree.tag_configure("High waste", background="#fbd5d5")
    tree.tag_configure("Watch", background="#fdeccb")
    tree.tag_configure("Normal", background="#e1f0d5")
    tree.tag_configure("Inactive", foreground="#9ca3af")
    tree.tag_configure("Archived", foreground="#9ca3af")
    tree.tag_configure("High", background="#fbd5d5")
    tree.tag_configure("Medium", background="#fdeccb")
    return frame, tree


def fill_table(tree, rows):
    """rows = list of (values, tag)."""
    tree.delete(*tree.get_children())
    for values, tag in rows:
        tree.insert("", "end", values=values, tags=(tag,) if tag else ())


def selected_values(tree):
    chosen = tree.selection()
    return tree.item(chosen[0])["values"] if chosen else None


# ================================================================
# Shared drawing
# ================================================================
def draw_city(c, w, h, tallest=105):
    """Night skyline with a moon: lit office buildings along the bottom of a canvas."""
    rng = random.Random(11)                      # same skyline every time
    c.create_oval(w - px(200), px(40), w - px(130), px(110), fill="#FAC775", outline="")
    x = 0
    colors = ["#2f5385", "#3a65a0", "#274a78"]
    while x < w:
        bw = rng.randint(px(36), px(70))
        bh = rng.randint(px(40), px(tallest))
        top = h - bh
        c.create_rectangle(x, top, x + bw, h, fill=rng.choice(colors), outline="")
        for wy in range(top + px(8), h - px(4), px(12)):
            for wx in range(x + px(6), x + bw - px(8), px(11)):
                if rng.random() > 0.45:
                    c.create_rectangle(wx, wy, wx + px(4), wy + px(6), fill="#FAC775", outline="")
        x += bw + px(2)


def draw_skyline(c, title_text, subtitle_text):
    """Skyline, lightning bolt and title (used by the login page)."""
    c.delete("all")
    w, h = c.winfo_width(), c.winfo_height()
    if w < 200 or h < 100:
        return
    draw_city(c, w, h)
    cx = w / 2
    u = SCALE
    c.create_polygon(cx - 14 * u, 22 * u, cx - 32 * u, 72 * u, cx - 14 * u, 72 * u, cx - 26 * u, 112 * u,
                     cx + 12 * u, 58 * u, cx - 6 * u, 58 * u, cx + 4 * u, 22 * u, fill="#EF9F27", outline="")
    title = c.create_text(cx, px(140), anchor="n", justify="center", fill="white",
                          text=title_text,
                          font=("Segoe UI", 26, "bold"))
    box = c.bbox(title)
    c.create_text(cx, box[3] + px(14), anchor="n", fill="#cbd5e1",
                  text=subtitle_text, font=("Segoe UI", 13))


def draw_logo(c, cx, cy, r):
    """The system logo: a navy badge with an amber ring, a lightning bolt above a skyline of four lit buildings."""
    c.create_oval(cx - r, cy - r, cx + r, cy + r, fill="#14304f", outline="#FAC775", width=max(2, px(4)))
    base = cy + r * 0.72
    for x1, top, colour in ((-0.58, 0.20, "#3a65a0"), (-0.28, 0.00, "#5b8bd0"), (0.02, 0.12, "#3a65a0"), (0.32, 0.28, "#5b8bd0")):
        c.create_rectangle(cx + r * x1, cy + r * top, cx + r * (x1 + 0.24), base, fill=colour, outline="")
        wy = cy + r * top + r * 0.07
        while wy < base - r * 0.10:                      # little lit windows
            for wx in (cx + r * (x1 + 0.04), cx + r * (x1 + 0.14)):
                c.create_rectangle(wx, wy, wx + r * 0.06, wy + r * 0.07, fill="#FAC775", outline="")
            wy += r * 0.14
    c.create_line(cx - r * 0.66, base, cx + r * 0.66, base, fill="#FAC775", width=max(2, px(2)))
    s = r / 62 * 0.8
    bolt = [(-14, -45), (-32, 5), (-14, 5), (-26, 45), (12, -9), (-6, -9), (4, -45)]
    points = []
    for dx, dy in bolt:
        points += [cx + (dx + 8) * s, cy + (dy - 18) * s]
    c.create_polygon(points, fill="#EF9F27", outline="#14304f", width=max(1, px(2)))


def draw_brand_hero(c, name, tagline, subtitle):
    """Home page banner: skyline, the logo, the system name, the tagline and a welcome line."""
    c.delete("all")
    w, h = c.winfo_width(), c.winfo_height()
    if w < 200 or h < 100:
        return
    draw_city(c, w, h, tallest=90)
    cx = w / 2
    r = px(62)
    top = px(26)
    draw_logo(c, cx, top + r, r)
    # the name is drawn in two colours: first word part in white, the rest in amber (EnerSight = Ener + Sight)
    parts = re.findall(r"[A-Z][a-z0-9]*|[a-z0-9]+", name) or [name]
    first, rest = parts[0], "".join(parts[1:])
    y = top + 2 * r + px(10)
    t1 = c.create_text(0, y, anchor="nw", text=first, fill="white", font=("Segoe UI", 34, "bold"))
    t2 = c.create_text(0, y, anchor="nw", text=rest, fill="#FAC775", font=("Segoe UI", 34, "bold"))
    b1, b2 = c.bbox(t1), c.bbox(t2)
    w1 = b1[2] - b1[0]
    w2 = (b2[2] - b2[0]) if rest else 0
    left = cx - (w1 + w2) / 2
    c.move(t1, left - b1[0], 0)
    if rest:
        c.move(t2, left + w1 - b2[0], 0)
    tag = c.create_text(cx, b1[3] + px(4), anchor="n", fill="#cbd5e1", text=tagline, font=("Segoe UI", 13))
    box = c.bbox(tag)
    c.create_text(cx, box[3] + px(10), anchor="n", fill="#e2e8f0", text=subtitle, font=("Segoe UI", 12, "italic"))


# ================================================================
# The application
# ================================================================
class EnergyApp:
    def __init__(self, root, user, on_logout):
        init_scale(root)
        self.user = user                                   # the signed-in account (no password in it)
        self.on_logout = on_logout
        self.is_company = user["role"] == "Company"        # company staff see everything
        self.owner_id = None if self.is_company else user["user_id"]     # customers only see their own data
        if self.is_company:
            self.hero_subtitle = "Find where electricity is wasted, and how much you can save"
        else:
            first = user["full_name"].split()[0]
            self.hero_subtitle = f"Welcome, {first}  -  {user['organisation']}: see how your buildings use electricity and how much you can save"
        self.root = root
        self.page_width = 1100                 # real width of the scrolling page (updated when the window changes)
        self.built_width = 0
        self._resize_job = None
        root.title("Smart Building Energy Waste Detection & Optimization System - UEM Edgenta" if self.is_company
                   else f"Energy Dashboard - {user['organisation']}")
        root.minsize(900, 620)
        root.configure(bg=PAGE_BG)
        self.setup_styles()

        topbar = tk.Frame(root, bg="#14304f")
        topbar.pack(fill="x", side="top")
        self.user_text = tk.StringVar()
        self.update_user_text()
        tk.Label(topbar, textvariable=self.user_text, bg="#14304f", fg="#cbd5e1",
                 font=("Segoe UI", 10)).pack(side="left", padx=px(18), pady=px(8))
        RoundButton(topbar, "Log out", self.logout, bg=RED, width=100, height=30,
                    surround="#14304f").pack(side="right", padx=px(18), pady=px(5))

        self.status_var = tk.StringVar(value="Ready")
        tk.Label(root, textvariable=self.status_var, anchor="w", bg="#d5dde8", fg="#374151",
                 font=("Segoe UI", 9)).pack(fill="x", side="bottom")
        self.page = ScrollPage(root, on_resize=self.on_page_resize)
        self.page.pack(fill="both", expand=True)
        root.bind_all("<MouseWheel>", self.on_wheel)
        root.bind_all("<Button-4>", self.on_wheel)
        root.bind_all("<Button-5>", self.on_wheel)

        self.screens = {}
        self.current = None
        self.rec_id = None
        self.b_id = None
        self.m_id = None
        self.build_home()
        self.build_buildings()
        self.build_meters()
        self.build_records()
        self.build_recs()
        self.build_reports()
        self.build_account()
        if self.is_company:
            self.build_customers()
            self.build_settings()

        root.protocol("WM_DELETE_WINDOW", self.exit_app)
        self.refresh_all()
        self.show("home")

    # ------------------------------------------------------------ basics
    def setup_styles(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(".", font=FONT)
        style.configure("Treeview", rowheight=px(28), font=FONT, background="white", fieldbackground="white")
        style.configure("Treeview.Heading", background=NAVY, foreground="white", font=BOLD, relief="flat")
        style.map("Treeview.Heading", background=[("active", "#2f5385")])
        # small fix so row colours show correctly on some Windows Python versions
        for option in ("foreground", "background"):
            style.map("Treeview", **{option: [e for e in style.map("Treeview", query_opt=option)
                                              if e[:2] != ("!disabled", "!selected")]})

    def on_page_resize(self, width):
        """Called when the window changes size. The home page is rebuilt to use the new width."""
        if width < 300:
            return
        self.page_width = width
        if self._resize_job:
            self.root.after_cancel(self._resize_job)
        self._resize_job = self.root.after(250, self.apply_resize)

    def apply_resize(self):
        self._resize_job = None
        if self.current == "home" and abs(self.page_width - self.built_width) > px(30):
            self.build_home_body()
            self.paint_home()

    def on_wheel(self, event):
        if isinstance(event.widget, (ttk.Treeview, tk.Text)):
            return
        if getattr(event, "num", None) == 4:
            step = -1
        elif getattr(event, "num", None) == 5:
            step = 1
        else:
            step = -1 if event.delta > 0 else 1
        self.page.canvas.yview_scroll(step * 3, "units")

    def new_screen(self, name):
        frame = tk.Frame(self.page.inner, bg=PAGE_BG)
        self.screens[name] = frame
        return frame

    def show(self, name):
        if self.current:
            self.screens[self.current].pack_forget()
        if name == "home" and abs(self.page_width - self.built_width) > px(30):
            self.build_home_body()
        self.screens[name].pack(fill="x")
        self.current = name
        self.page.to_top()
        self.refresh_current()

    def refresh_current(self):
        refreshers = {"home": self.refresh_home, "buildings": self.refresh_buildings,
                      "meters": self.refresh_meters, "records": self.refresh_records,
                      "recs": self.refresh_recs, "account": self.refresh_account,
                      "customers": self.refresh_customers if self.is_company else None}
        action = refreshers.get(self.current)
        if action:
            action()

    def refresh_all(self):
        try:
            self.refresh_combos()
            self.refresh_home()
            self.refresh_buildings()
            self.refresh_meters()
            self.refresh_records()
            self.refresh_recs()
            self.refresh_account()
            if self.is_company:
                self.refresh_customers()
        except Exception as error:
            messagebox.showerror("Refresh failed", f"{type(error).__name__}: {error}")

    def exit_app(self):
        if messagebox.askyesno("Exit", "Are you sure you want to exit the system?"):
            self.root.destroy()

    def set_status(self, text):
        self.status_var.set(text)

    def screen_header(self, frame, title, subtitle):
        """Navy title bar with a 'Back to home' button. Returns the body frame below it."""
        bar = tk.Frame(frame, bg=NAVY)
        bar.pack(fill="x")
        left = tk.Frame(bar, bg=NAVY)
        left.pack(side="left", padx=24, pady=14)
        tk.Label(left, text=title, bg=NAVY, fg="white", font=("Segoe UI", 20, "bold")).pack(anchor="w")
        tk.Label(left, text=subtitle, bg=NAVY, fg="#cbd5e1", font=FONT).pack(anchor="w")
        RoundButton(bar, "Back to home", lambda: self.show("home"), bg=NAVY, outline="#cbd5e1",
                    width=140, height=34, surround=NAVY).pack(side="right", padx=24)
        body = tk.Frame(frame, bg=PAGE_BG)
        body.pack(fill="x", padx=26, pady=16)
        return body

    def panel(self, parent, title):
        box = tk.Frame(parent, bg=PANEL, padx=18, pady=12)
        box.pack(fill="x")
        tk.Label(box, text=title, bg=PANEL, fg=BLUE, font=("Segoe UI", 13, "bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", padx=8, pady=(0, 4))
        box.columnconfigure(0, weight=1)
        box.columnconfigure(1, weight=1)
        return box

    def form_field(self, box, row, col, label, kind="entry", readonly=False, secret=False):
        """Label + input inside a panel. Returns (StringVar, widget)."""
        tk.Label(box, text=label, bg=PANEL, fg=NAVY, font=("Segoe UI", 9, "bold")).grid(
            row=row * 2, column=col, sticky="w", padx=8, pady=(6, 0))
        var = tk.StringVar()
        if kind == "combo":
            widget = ttk.Combobox(box, textvariable=var, values=[], state="readonly", font=FONT)
        else:
            widget = tk.Entry(box, textvariable=var, font=FONT, relief="solid", bd=1, show="*" if secret else "")
            if readonly:
                widget.config(state="readonly", readonlybackground="#e5e7eb")
        widget.grid(row=row * 2 + 1, column=col, sticky="we", padx=8, pady=(0, 4), ipady=3)
        return var, widget

    def button_row(self, parent, buttons):
        row = tk.Frame(parent, bg=PAGE_BG)
        row.pack(fill="x", pady=8)
        for text, command, color, width in buttons:
            RoundButton(row, text, command, bg=color, width=width, height=36).pack(side="left", padx=(0, 8))
        return row

    def search_row(self, parent):
        row = tk.Frame(parent, bg=PAGE_BG)
        row.pack(fill="x", pady=(10, 2))
        return row

    # ------------------------------------------------------------ choices
    def building_choices(self, with_all=True, active_only=False):
        status = "Active" if active_only else None
        items = [f"{b['building_id']} - {b['name']}" for b in dm.search_buildings(status=status, owner_id=self.owner_id)]
        return ([ALL_BUILDINGS] if with_all else []) + items

    def meter_choices_for(self, building_id):
        if not building_id:
            return []
        return [self.meter_label(m) for m in dm.search_meters(building_id=building_id, status="Active", owner_id=self.owner_id)]

    @staticmethod
    def meter_label(meter):
        return f"{meter['meter_id']} - {meter['zone_name']} ({meter['meter_type']})"

    @staticmethod
    def pick_id(text):
        """'B001 - Menara Cempaka' -> 'B001'; 'All buildings' -> None."""
        if not text or text in (ALL_BUILDINGS, ALL_METERS):
            return None
        return text.split(" - ")[0]

    @staticmethod
    def record_label(reading_id):
        return f"ER-{int(reading_id):04d}"

    @staticmethod
    def yesterday():
        return (date.today() - timedelta(days=1)).isoformat()

    def refresh_combos(self):
        everything = self.building_choices()
        active = self.building_choices(with_all=False, active_only=True)
        self.meter_building_box["values"] = active
        self.meter_filter_box["values"] = everything
        self.rec_building_box["values"] = active
        self.rec_filter_box["values"] = everything
        self.recs_building_box["values"] = everything
        self.rep_building_box["values"] = everything
        for var in (self.meter_filter, self.rec_filter, self.recs_building, self.rep_building):
            if not var.get():
                var.set(ALL_BUILDINGS)
        self.rec_tariff.set(f"{dm.get_settings()['tariff_rate']:.2f}")
        if self.is_company:
            owners = self.owner_choices()
            self.b_owner_box["values"] = ["Company-owned (no customer)"] + owners
            self.rep_customer_box["values"] = ["All customers"] + owners
            if not self.rep_customer.get():
                self.rep_customer.set("All customers")
            self.update_report_buildings()

    # ================================================================
    # HOME  (picture + features + dashboard)
    # ================================================================
    def build_home(self):
        self.home_frame = self.new_screen("home")
        self.hero = tk.Canvas(self.home_frame, height=px(400), bg=NAVY, highlightthickness=0)
        self.hero.pack(fill="x")
        self.hero.bind("<Configure>", lambda e: self.draw_hero())
        self.home_holder = None
        self.home_data = None
        self.build_home_body()

    def content_width(self):
        """The home content uses about 90% of the window width (never too narrow, never too stretched)."""
        return max(px(860), min(int(self.page_width * 0.90), px(1700)))

    def build_home_body(self):
        """Builds (or rebuilds) the feature buttons, boxes and chart areas for the current window width."""
        if self.home_holder is not None:
            self.home_holder.destroy()
        width = self.content_width()
        gap = px(18)
        self.built_width = self.page_width
        holder = tk.Frame(self.home_frame, bg=PAGE_BG)
        holder.pack(anchor="n", pady=(0, px(40)))
        self.home_holder = holder

        # --- feature buttons (rounded = clickable) ---
        self.section_title(holder, "What would you like to do?")
        grid = tk.Frame(holder, bg=PAGE_BG)
        grid.pack()
        if self.is_company:
            cards = [("Buildings", "Add and manage", "\u25A6", BLUE, "buildings"),
                     ("Meters", "Zones and types", "\u26A1", TEAL, "meters"),
                     ("Energy Records", "Daily kWh entries", "\u2630", PURPLE, "records"),
                     ("Recommendations", "Schedules and savings", "\u2726", AMBER, "recs"),
                     ("Reports", "View and export", "\u25A4", CORAL, "reports"),
                     ("Customers", "Accounts and support", "\u263A", "#0B5D7A", "customers"),
                     ("Settings", "Tariff and rules", "\u2699", GRAY, "settings"),
                     ("My Account", "Profile and password", "\u2605", "#6B4E9B", "account")]
            columns = 4
        else:
            cards = [("My Buildings", "Add and manage", "\u25A6", BLUE, "buildings"),
                     ("My Meters", "Zones and types", "\u26A1", TEAL, "meters"),
                     ("Energy Records", "Daily kWh entries", "\u2630", PURPLE, "records"),
                     ("Recommendations", "Schedules and savings", "\u2726", AMBER, "recs"),
                     ("Reports", "View, copy and export", "\u25A4", CORAL, "reports"),
                     ("My Account", "Profile and password", "\u2605", "#6B4E9B", "account")]
            columns = 3
        card_w = (width - (columns - 1) * gap) // columns
        for start in range(0, len(cards), columns):                 # one frame per row keeps every row centred
            line = tk.Frame(grid, bg=PAGE_BG)
            line.pack(pady=gap // 2)
            for title, sub, icon, color, target in cards[start:start + columns]:
                RoundButton(line, title, lambda t=target: self.show(t), bg=color, width=card_w, height=px(150),
                            icon=icon, subtitle=sub, radius=px(34), exact=True).pack(side="left", padx=gap // 2)

        # --- Energy at a glance (plain square boxes = not clickable) ---
        self.section_title(holder, "Energy at a glance")
        kpis = tk.Frame(holder, bg=PAGE_BG)
        kpis.pack()
        box_w = (width - 3 * gap) // 4
        value_font = ("Segoe UI", 22 if box_w > px(260) else 17, "bold")
        self.kpi_vars = {}
        for i, (key, title, color) in enumerate([("kwh", "Consumption (30 days)", BLUE),
                                                 ("cost", "Electricity cost", TEAL),
                                                 ("waste", "Energy wasted", AMBER),
                                                 ("waste_rm", "Cost of waste", RED)]):
            box = tk.Frame(kpis, bg=color, width=box_w, height=px(116))
            box.pack_propagate(False)
            box.grid(row=0, column=i, padx=gap // 2)
            tk.Label(box, text=title, bg=color, fg="#e5e7eb", font=("Segoe UI", 11)).pack(anchor="w", padx=px(18), pady=(px(20), 0))
            var = tk.StringVar(value="-")
            tk.Label(box, textvariable=var, bg=color, fg="white", font=value_font).pack(anchor="w", padx=px(18), pady=(px(4), 0))
            self.kpi_vars[key] = var

        # --- Analytics: 2 x 2 grid of charts ---
        self.section_title(holder, "Analytics")
        charts = tk.Frame(holder, bg=PAGE_BG)
        charts.pack()
        chart_w = (width - 2 * gap) // 2
        chart_h = px(310)

        def new_chart(row, column):
            canvas = tk.Canvas(charts, width=chart_w, height=chart_h, bg=CHART_BG, highlightthickness=0)
            canvas.w, canvas.h = chart_w, chart_h
            canvas.grid(row=row, column=column, padx=gap // 2, pady=gap // 2)
            return canvas
        self.donut_type = new_chart(0, 0)
        self.donut_status = new_chart(0, 1)
        self.hist_canvas = new_chart(1, 0)
        self.trend_canvas = new_chart(1, 1)
        self.compare_canvas = tk.Canvas(charts, width=chart_w * 2 + gap, height=px(340), bg=CHART_BG, highlightthickness=0)
        self.compare_canvas.w, self.compare_canvas.h = chart_w * 2 + gap, px(340)
        self.compare_canvas.grid(row=2, column=0, columnspan=2, padx=gap // 2, pady=gap // 2)

        # --- needs attention ---
        self.section_title(holder, "Needs attention")
        self.attention_box = tk.Frame(holder, bg=PAGE_BG)
        self.attention_box.pack(fill="x", padx=gap // 2)
        self.attention_wrap = width - px(260)

        RoundButton(holder, "Exit system", self.exit_app, bg=RED, width=200, height=46).pack(pady=(px(48), px(8)))

    @staticmethod
    def section_title(parent, text):
        tk.Label(parent, text=text, bg=PAGE_BG, fg=NAVY, font=("Segoe UI", 18, "bold")).pack(pady=(px(46), px(16)))

    def draw_hero(self):
        draw_brand_hero(self.hero, SYSTEM_NAME, SYSTEM_TAGLINE, self.hero_subtitle)

    @guarded
    def refresh_home(self, *_):
        self.home_data = analytics.dashboard_data(30, owner_id=self.owner_id)
        self.paint_home()

    def paint_home(self):
        """Fills the boxes, charts and attention cards from the latest dashboard data."""
        data = self.home_data
        if not data or self.home_holder is None:
            return
        k = data["kpis"]
        self.kpi_vars["kwh"].set(f"{k['total_kwh']:,.0f} kWh")
        self.kpi_vars["cost"].set(f"RM {k['cost']:,.0f}")
        self.kpi_vars["waste"].set(f"{k['wasted_kwh']:,.0f} kWh")
        self.kpi_vars["waste_rm"].set(f"RM {k['wasted_cost']:,.0f}")

        colors = {"Air-Con": "#378ADD", "Lighting": "#EF9F27", "General": "#1D9E75"}
        parts = [(name, value, colors.get(name, "#888780")) for name, value in data["by_type"].items()]
        self.draw_donut(self.donut_type, "Energy use by meter type", parts, f"{k['total_kwh'] / 1000:,.0f}k\nkWh")
        status_colors = {"Normal": "#639922", "Watch": "#EF9F27", "High waste": "#E24B4A"}
        parts = [(name, value, status_colors[name]) for name, value in data["status"].items()]
        self.draw_donut(self.donut_status, "Reading status share", parts, f"{k['readings']}\nrecords")
        self.draw_histogram(data["histogram"])
        self.draw_trend(data["daily"], data["high_dates"])
        self.draw_compare(data["compare"])

        for child in self.attention_box.winfo_children():
            child.destroy()
        if not data["attention"]:
            tk.Label(self.attention_box, text="No high-waste days in the last 30 days. Nice work.",
                     bg=PAGE_BG, fg=GREEN, font=("Segoe UI", 12)).pack()
        for text in data["attention"]:
            card = tk.Frame(self.attention_box, bg=LIGHT_RED, highlightbackground="#e5a5a5", highlightthickness=1)
            card.pack(fill="x", pady=px(7))
            tk.Label(card, text="\u26A0  " + text, bg=LIGHT_RED, fg="#7f1d1d", font=("Segoe UI", 11),
                     wraplength=self.attention_wrap, justify="left").pack(side="left", padx=px(18), pady=px(16))
            RoundButton(card, "See fix", lambda: self.show("recs"), bg=RED, surround=LIGHT_RED,
                        width=110, height=36).pack(side="right", padx=px(18))
        self.set_status(f"Home updated - {k['readings']} records analysed ({data['start']} to {data['end']})")

    # ---------------------------------------------------------------- charts
    def draw_donut(self, c, title, parts, center_text):
        c.delete("all")
        w, h = c.w, c.h
        c.create_text(px(22), px(18), anchor="nw", text=title, font=("Segoe UI", 12, "bold"), fill=NAVY)
        parts = [p for p in parts if p[1] > 0]
        total = sum(p[1] for p in parts)
        if total <= 0:
            c.create_text(w / 2, h / 2, text="No data", fill=GRAY)
            return
        r = min(h * 0.29, w * 0.17)
        cx, cy = w * 0.27, h * 0.57
        start = 90
        for name, value, color in parts:
            extent = -min(value / total * 360, 359.9)
            c.create_arc(cx - r, cy - r, cx + r, cy + r, start=start, extent=extent,
                         style="arc", outline=color, width=r * 0.42)
            start += extent
        c.create_text(cx, cy, text=center_text, font=("Segoe UI", 11, "bold"), fill=NAVY, justify="center")
        spacing = px(40)
        y = cy - spacing * (len(parts) - 1) / 2
        for name, value, color in parts:
            c.create_rectangle(w * 0.55, y - px(9), w * 0.55 + px(18), y + px(9), fill=color, outline="")
            c.create_text(w * 0.55 + px(30), y, anchor="w", text=f"{name}   {value / total * 100:.0f}%",
                          font=("Segoe UI", 12), fill=NAVY)
            y += spacing

    def draw_histogram(self, counts):
        c = self.hist_canvas
        c.delete("all")
        w, h = c.w, c.h
        c.create_text(px(22), px(18), anchor="nw", text="Waste-score histogram (records per score range)",
                      font=("Segoe UI", 12, "bold"), fill=NAVY)
        left, right, top, bottom = px(40), px(30), px(80), h - px(64)
        slot = (w - left - right) / 10
        biggest = max(counts) or 1
        for i, count in enumerate(counts):
            height = max(2, (count / biggest) ** 0.5 * (bottom - top))     # square-root scale keeps small bars visible
            x0 = left + i * slot + slot * 0.12
            x1 = left + (i + 1) * slot - slot * 0.12
            low = i * 10
            color = "#639922" if low < analytics.WATCH_MIN else ("#EF9F27" if low < analytics.HIGH_MIN else "#E24B4A")
            c.create_rectangle(x0, bottom - height, x1, bottom, fill=color, outline="")
            c.create_text((x0 + x1) / 2, bottom - height - px(10), text=str(count), font=("Segoe UI", 10), fill=NAVY)
            c.create_text((x0 + x1) / 2, bottom + px(14), text=f"{low}-{100 if i == 9 else low + 9}",
                          font=("Segoe UI", 10), fill=GRAY)
        c.create_text(w / 2, h - px(16), text="waste score  (green = normal, amber = watch, red = high waste)",
                      font=("Segoe UI", 10), fill=GRAY)

    def draw_trend(self, daily, high_dates):
        c = self.trend_canvas
        c.delete("all")
        w, h = c.w, c.h
        c.create_text(px(22), px(18), anchor="nw", text="Daily consumption trend (red dots = high-waste days)",
                      font=("Segoe UI", 12, "bold"), fill=NAVY)
        if not daily:
            c.create_text(w / 2, h / 2, text="No data", fill=GRAY)
            return
        left, right, top, bottom = px(74), px(34), px(80), h - px(64)
        totals = [d["operating"] + d["after"] for d in daily]
        biggest = max(totals) or 1
        step = (w - left - right) / max(len(daily) - 1, 1)
        for i in range(4):
            y = bottom - (bottom - top) * i / 3
            c.create_line(left, y, w - right, y, fill="#c3d0e0")
            c.create_text(left - px(10), y, anchor="e", text=f"{biggest * i / 3:,.0f}", font=("Segoe UI", 10), fill=GRAY)
        points = [(left + i * step, bottom - value / biggest * (bottom - top)) for i, value in enumerate(totals)]
        if len(points) > 1:
            c.create_line([p for pt in points for p in pt], fill="#185FA5", width=max(2, px(2)))
        for (x, y), d in zip(points, daily):
            if d["date"] in high_dates:
                r = px(6)
                c.create_oval(x - r, y - r, x + r, y + r, fill="#E24B4A", outline="white")
        c.create_text(left, bottom + px(16), anchor="w", text=daily[0]["date"], font=("Segoe UI", 10), fill=GRAY)
        c.create_text(w - right, bottom + px(16), anchor="e", text=daily[-1]["date"], font=("Segoe UI", 10), fill=GRAY)
        c.create_text(w / 2, h - px(16), text="kWh per day, all buildings", font=("Segoe UI", 10), fill=GRAY)

    # ================================================================
    # BUILDINGS
    # ================================================================
    def build_buildings(self):
        frame = self.new_screen("buildings")
        body = self.screen_header(frame, self.t("Buildings"), "Add, search, update and deactivate the buildings " + ("you manage" if self.is_company else "of your company"))
        box = self.panel(body, "Building information")
        self.b_name, _ = self.form_field(box, 1, 0, "Building name")
        self.b_loc, _ = self.form_field(box, 1, 1, "Location")
        self.b_area, _ = self.form_field(box, 2, 0, "Floor area (sqm)")
        self.b_start, _ = self.form_field(box, 2, 1, "Opens (HH:MM)")
        self.b_end, _ = self.form_field(box, 3, 0, "Closes (HH:MM)")
        if self.is_company:                       # company staff can assign a building to a customer account
            self.b_owner, self.b_owner_box = self.form_field(box, 3, 1, "Owner (customer account)", kind="combo")
        self.clear_building_form()

        row = self.search_row(body)
        tk.Label(row, text="Search:", bg=PAGE_BG, font=BOLD, fg=NAVY).pack(side="left")
        self.b_search = tk.StringVar()
        entry = tk.Entry(row, textvariable=self.b_search, width=26, font=FONT, relief="solid", bd=1)
        entry.pack(side="left", padx=8, ipady=3)
        entry.bind("<Return>", lambda e: self.refresh_buildings())
        self.b_status = tk.StringVar(value="All")
        ttk.Combobox(row, textvariable=self.b_status, values=["All", "Active", "Inactive"], width=9,
                     state="readonly").pack(side="left")
        RoundButton(row, "Search", self.refresh_buildings, bg=BLUE, width=100, height=32).pack(side="left", padx=8)
        RoundButton(row, "Show all", self.show_all_buildings, bg=GRAY, width=100, height=32).pack(side="left")

        self.button_row(body, [("Add building", self.add_building, GREEN, 140),
                               ("Update selected", self.update_building, BLUE, 150),
                               ("Deactivate selected", self.deactivate_building, RED, 160),
                               ("Reactivate selected", self.reactivate_building, TEAL, 160),
                               ("Clear form", self.clear_building_form, GRAY, 120)])
        columns = [("ID", 70), ("Name", 250), ("Location", 160), ("Area (sqm)", 100), ("Opens", 70), ("Closes", 70)]
        if self.is_company:
            columns.append(("Owner", 200))
        columns.append(("Status", 90))
        table, self.b_tree = make_table(body, columns, height=9)
        table.pack(fill="x")
        self.b_tree.bind("<<TreeviewSelect>>", self.pick_building)

    def clear_building_form(self):
        for var, value in [(self.b_name, ""), (self.b_loc, ""), (self.b_area, ""),
                           (self.b_start, "08:00"), (self.b_end, "18:00")]:
            var.set(value)
        if self.is_company:
            self.b_owner.set("")
        self.b_id = None

    def show_all_buildings(self):
        self.b_search.set("")
        self.b_status.set("All")
        self.refresh_buildings()

    @guarded
    def refresh_buildings(self, *_):
        status = None if self.b_status.get() == "All" else self.b_status.get()
        rows = dm.search_buildings(self.b_search.get(), status, owner_id=self.owner_id)
        names = {u["user_id"]: u["organisation"] for u in dm.search_users(role="Customer")} if self.is_company else {}
        table = []
        for b in rows:
            values = [b["building_id"], b["name"], b["location"], f"{b['floor_area_sqm']:,.0f}",
                      b["operating_start"], b["operating_end"]]
            if self.is_company:
                values.append(names.get(b["owner_id"], "Company-owned"))
            values.append(b["status"])
            table.append((tuple(values), "Inactive" if b["status"] == "Inactive" else ""))
        fill_table(self.b_tree, table)
        self.set_status(f"{len(rows)} building(s) found")

    def pick_building(self, event=None):
        values = selected_values(self.b_tree)
        if values:
            b = dm.get_building(values[0])
            self.b_id = b["building_id"]
            self.b_name.set(b["name"])
            self.b_loc.set(b["location"])
            self.b_area.set(b["floor_area_sqm"])
            self.b_start.set(b["operating_start"])
            self.b_end.set(b["operating_end"])
            if self.is_company:
                self.b_owner.set(self.owner_label(b["owner_id"]))

    @guarded
    def add_building(self):
        owner = self.owner_id if not self.is_company else (self.chosen_owner() or "")
        new_id = dm.add_building(self.b_name.get(), self.b_loc.get(), self.b_area.get(),
                                 self.b_start.get(), self.b_end.get(), owner_id=owner)
        messagebox.showinfo("Saved", f"Building added with ID {new_id}.")
        self.clear_building_form()
        self.refresh_all()

    @guarded
    def update_building(self):
        if not self.b_id:
            raise ValidationError("Select a building from the table first.")
        dm.require_building_owner(self.b_id, self.owner_id)
        dm.update_building(self.b_id, self.b_name.get(), self.b_loc.get(), self.b_area.get(),
                           self.b_start.get(), self.b_end.get(),
                           owner_id=self.chosen_owner() if self.is_company else None)
        messagebox.showinfo("Saved", f"Building {self.b_id} updated.")
        self.refresh_all()

    @guarded
    def deactivate_building(self):
        if not self.b_id:
            raise ValidationError("Select a building from the table first.")
        if messagebox.askyesno("Confirm", f"Deactivate {self.b_id}?\nAll its meters will be deactivated too.\n"
                                          "Past records are kept for reports."):
            dm.require_building_owner(self.b_id, self.owner_id)
            count = dm.deactivate_building(self.b_id)
            messagebox.showinfo("Done", f"Building deactivated ({count} meter(s) also deactivated).")
            self.refresh_all()

    @guarded
    def reactivate_building(self):
        if not self.b_id:
            raise ValidationError("Select a building from the table first.")
        dm.require_building_owner(self.b_id, self.owner_id)
        dm.reactivate_building(self.b_id)
        messagebox.showinfo("Done", "Building reactivated. Its meters stay inactive until you reactivate them.")
        self.refresh_all()

    # ================================================================
    # METERS
    # ================================================================
    def build_meters(self):
        frame = self.new_screen("meters")
        body = self.screen_header(frame, self.t("Meters"), "Each meter measures one zone of a building (air-con, lighting or general)")
        box = self.panel(body, "Meter information")
        self.meter_building, self.meter_building_box = self.form_field(box, 1, 0, "Building", kind="combo")
        self.m_zone, _ = self.form_field(box, 1, 1, "Zone name")
        self.m_type, self.m_type_box = self.form_field(box, 2, 0, "Meter type", kind="combo")
        self.m_type_box["values"] = list(METER_TYPES)

        row = self.search_row(body)
        tk.Label(row, text="Search:", bg=PAGE_BG, font=BOLD, fg=NAVY).pack(side="left")
        self.m_search = tk.StringVar()
        entry = tk.Entry(row, textvariable=self.m_search, width=22, font=FONT, relief="solid", bd=1)
        entry.pack(side="left", padx=8, ipady=3)
        entry.bind("<Return>", lambda e: self.refresh_meters())
        self.meter_filter = tk.StringVar()
        self.meter_filter_box = ttk.Combobox(row, textvariable=self.meter_filter, width=32, state="readonly")
        self.meter_filter_box.pack(side="left", padx=4)
        self.m_status = tk.StringVar(value="All")
        ttk.Combobox(row, textvariable=self.m_status, values=["All", "Active", "Inactive"], width=9,
                     state="readonly").pack(side="left", padx=4)
        RoundButton(row, "Search", self.refresh_meters, bg=BLUE, width=100, height=32).pack(side="left", padx=8)
        RoundButton(row, "Show all", self.show_all_meters, bg=GRAY, width=100, height=32).pack(side="left")

        self.button_row(body, [("Add meter", self.add_meter, GREEN, 130),
                               ("Update selected", self.update_meter, BLUE, 150),
                               ("Deactivate selected", self.deactivate_meter, RED, 160),
                               ("Reactivate selected", self.reactivate_meter, TEAL, 160),
                               ("Clear form", self.clear_meter_form, GRAY, 120)])
        table, self.m_tree = make_table(body, [("ID", 70), ("Building", 260), ("Zone", 180), ("Type", 110),
                                               ("Status", 90)], height=9)
        table.pack(fill="x")
        self.m_tree.bind("<<TreeviewSelect>>", self.pick_meter)

    def clear_meter_form(self):
        self.meter_building.set("")
        self.m_zone.set("")
        self.m_type.set("")
        self.m_id = None

    def show_all_meters(self):
        self.m_search.set("")
        self.meter_filter.set(ALL_BUILDINGS)
        self.m_status.set("All")
        self.refresh_meters()

    @guarded
    def refresh_meters(self, *_):
        status = None if self.m_status.get() == "All" else self.m_status.get()
        rows = dm.search_meters(self.m_search.get(), self.pick_id(self.meter_filter.get()), status, owner_id=self.owner_id)
        fill_table(self.m_tree, [((m["meter_id"], m["building_name"], m["zone_name"], m["meter_type"], m["status"]),
                                  "Inactive" if m["status"] == "Inactive" else "") for m in rows])
        self.set_status(f"{len(rows)} meter(s) found")

    def pick_meter(self, event=None):
        values = selected_values(self.m_tree)
        if values:
            m = dm.get_meter(values[0])
            self.m_id = m["meter_id"]
            self.meter_building.set(f"{m['building_id']} - {m['building_name']}")
            self.m_zone.set(m["zone_name"])
            self.m_type.set(m["meter_type"])

    @guarded
    def add_meter(self):
        building = self.pick_id(self.meter_building.get())
        if not building:
            raise ValidationError("Please choose a building.")
        dm.require_building_owner(building, self.owner_id)
        new_id = dm.add_meter(building, self.m_zone.get(), self.m_type.get())
        messagebox.showinfo("Saved", f"Meter added with ID {new_id}.")
        self.clear_meter_form()
        self.refresh_all()

    @guarded
    def update_meter(self):
        if not self.m_id:
            raise ValidationError("Select a meter from the table first.")
        dm.require_meter_owner(self.m_id, self.owner_id)
        dm.update_meter(self.m_id, self.m_zone.get(), self.m_type.get())
        messagebox.showinfo("Saved", f"Meter {self.m_id} updated.")
        self.refresh_all()

    @guarded
    def deactivate_meter(self):
        if not self.m_id:
            raise ValidationError("Select a meter from the table first.")
        if messagebox.askyesno("Confirm", f"Deactivate meter {self.m_id}? Its records are kept."):
            dm.require_meter_owner(self.m_id, self.owner_id)
            dm.deactivate_meter(self.m_id)
            self.refresh_all()

    @guarded
    def reactivate_meter(self):
        if not self.m_id:
            raise ValidationError("Select a meter from the table first.")
        dm.require_meter_owner(self.m_id, self.owner_id)
        dm.reactivate_meter(self.m_id)
        self.refresh_all()

    # ================================================================
    # ENERGY RECORDS
    # ================================================================
    def build_records(self):
        frame = self.new_screen("records")
        body = self.screen_header(frame, "Energy Records", "Insert, search, update and archive daily energy records")
        box = self.panel(body, "Record information")
        self.rec_id_var, _ = self.form_field(box, 1, 0, "Record ID", readonly=True)
        self.rec_building, self.rec_building_box = self.form_field(box, 1, 1, "Building", kind="combo")
        self.rec_meter, self.rec_meter_box = self.form_field(box, 2, 0, "Meter / zone", kind="combo")
        self.rec_date, _ = self.form_field(box, 2, 1, "Date (YYYY-MM-DD)")
        self.rec_op, _ = self.form_field(box, 3, 0, "Operating-hours consumption (kWh)")
        self.rec_after, _ = self.form_field(box, 3, 1, "After-hours consumption (kWh)")
        self.rec_expected, _ = self.form_field(box, 4, 0, "Expected consumption (kWh) - from baseline", readonly=True)
        self.rec_tariff, _ = self.form_field(box, 4, 1, "Electricity tariff (RM/kWh) - from settings", readonly=True)
        self.rec_building_box.bind("<<ComboboxSelected>>", self.on_record_building)

        # live preview
        self.preview_frame = tk.Frame(box, bg="#e5e7eb")
        self.preview_frame.grid(row=10, column=0, columnspan=2, sticky="we", padx=8, pady=(10, 2))
        self.preview_score = tk.Label(self.preview_frame, text="-", font=("Segoe UI", 22, "bold"),
                                      bg="#e5e7eb", fg=GRAY, width=6)
        self.preview_score.pack(side="left", padx=10, pady=8)
        self.preview_right = tk.Frame(self.preview_frame, bg="#e5e7eb")
        self.preview_right.pack(side="left", fill="x", expand=True)
        right = self.preview_right
        self.preview_hint = tk.Label(right, text="Live waste score", bg="#e5e7eb", fg=GRAY, font=("Segoe UI", 9))
        self.preview_hint.pack(anchor="w")
        self.preview_text = tk.Label(right, text="Choose a meter and enter the readings to see the score.",
                                     bg="#e5e7eb", fg=NAVY, font=FONT, anchor="w", justify="left", wraplength=px(560))
        self.preview_text.pack(anchor="w")
        self.preview_bar = tk.Canvas(right, width=px(420), height=px(10), bg="#cbd5e1", highlightthickness=0)
        self.preview_bar.pack(anchor="w", pady=(4, 0))
        for var in (self.rec_meter, self.rec_date, self.rec_op, self.rec_after):
            var.trace_add("write", self.update_preview)

        row = self.search_row(body)
        tk.Label(row, text="Search Record ID:", bg=PAGE_BG, font=BOLD, fg=NAVY).pack(side="left")
        self.rec_search = tk.StringVar()
        entry = tk.Entry(row, textvariable=self.rec_search, width=14, font=FONT, relief="solid", bd=1)
        entry.pack(side="left", padx=8, ipady=3)
        entry.bind("<Return>", lambda e: self.refresh_records())
        RoundButton(row, "Search", self.refresh_records, bg=BLUE, width=100, height=32).pack(side="left", padx=4)
        RoundButton(row, "Show all", self.show_all_records, bg=GRAY, width=100, height=32).pack(side="left", padx=4)
        self.rec_filter = tk.StringVar()
        self.rec_filter_box = ttk.Combobox(row, textvariable=self.rec_filter, width=30, state="readonly")
        self.rec_filter_box.pack(side="left", padx=(14, 4))
        self.rec_status = tk.StringVar(value="Active")
        ttk.Combobox(row, textvariable=self.rec_status, values=["Active", "Archived", "All"], width=9,
                     state="readonly").pack(side="left")

        self.button_row(body, [("Add record", self.add_record, GREEN, 130),
                               ("Update selected", self.update_record, BLUE, 150),
                               ("Archive selected", self.archive_record, RED, 150),
                               ("Restore selected", self.restore_record, TEAL, 150),
                               ("Clear form", self.clear_record_form, GRAY, 120)])
        table, self.rec_tree = make_table(body, [("Record ID", 85), ("Building / zone", 270), ("Date", 90),
                                                 ("Actual kWh", 90), ("Expected kWh", 100), ("Variance", 80),
                                                 ("Cost RM", 85), ("Score", 60), ("Status", 100)], height=11)
        table.pack(fill="x")
        self.rec_tree.bind("<<TreeviewSelect>>", self.pick_record)
        self.clear_record_form()

    def on_record_building(self, event=None):
        self.rec_meter_box["values"] = self.meter_choices_for(self.pick_id(self.rec_building.get()))
        self.rec_meter.set("")

    def clear_record_form(self):
        self.rec_id = None
        self.rec_id_var.set("(new record)")
        self.rec_building.set("")
        self.rec_meter.set("")
        self.rec_meter_box["values"] = []
        self.rec_date.set(self.yesterday())
        self.rec_op.set("")
        self.rec_after.set("")
        self.rec_expected.set("")

    def show_all_records(self):
        self.rec_search.set("")
        self.rec_filter.set(ALL_BUILDINGS)
        self.rec_status.set("All")
        self.refresh_records()

    def update_preview(self, *_):
        """Recalculates the live score every time the meter, date or kWh fields change."""
        def show(score, message, bg, fg, bar=0):
            for widget in (self.preview_frame, self.preview_right, self.preview_hint,
                           self.preview_score, self.preview_text):
                widget.config(bg=bg)
            self.preview_score.config(text=score, fg=fg)
            self.preview_text.config(text=message)
            self.preview_bar.delete("all")
            if bar:
                color = "#E24B4A" if bar >= analytics.HIGH_MIN else ("#EF9F27" if bar >= analytics.WATCH_MIN else "#639922")
                self.preview_bar.create_rectangle(0, 0, px(420) * bar / 100, px(10), fill=color, outline="")
        try:
            meter = self.pick_id(self.rec_meter.get())
            if not meter:
                raise ValidationError("no meter")
            result = analytics.preview_score(meter, self.rec_date.get(), self.rec_op.get(), self.rec_after.get())
        except Exception:
            self.rec_expected.set("")
            show("-", "Choose a meter and enter valid readings to see the score.", "#e5e7eb", GRAY)
            return
        self.rec_expected.set("not enough history" if result["baseline"] is None else f"{result['baseline']:,.1f}")
        if result["status"] == analytics.NO_DATA:
            show("-", f"Total {result['total_kwh']:,.1f} kWh, cost RM {result['cost']:,.2f}. "
                      "Not enough earlier records to judge this day yet.", "#e5e7eb", GRAY)
            return
        message = (f"{result['status']}: {result['total_kwh']:,.1f} kWh used vs {result['baseline']:,.1f} expected, "
                   f"{result['after_ratio'] * 100:.0f}% after hours. Cost RM {result['cost']:,.2f}")
        if result["status"] == "High waste":
            show(f"{result['score']:.1f}", message, LIGHT_RED, RED, result["score"])
        elif result["status"] == "Watch":
            show(f"{result['score']:.1f}", message, "#fdeccb", AMBER, result["score"])
        else:
            show(f"{result['score']:.1f}", message, "#e1f0d5", GREEN, result["score"])

    @guarded
    def refresh_records(self, *_):
        status = None if self.rec_status.get() == "All" else self.rec_status.get()
        building = self.pick_id(self.rec_filter.get())
        text = self.rec_search.get().strip()
        reading_id = validate_record_id(text) if text else None
        rows = dm.search_readings(building_id=building, status=status, reading_id=reading_id, limit=500, owner_id=self.owner_id)
        scores = {r["reading_id"]: r for r in analytics.scored_readings(building_id=building, active_only=False, owner_id=self.owner_id)}
        table = []
        for r in rows:
            s = scores.get(r["reading_id"])
            total = r["kwh_operating"] + r["kwh_after_hours"]
            if r["status"] == "Archived" or s is None:
                label, tag, expected, variance, score, cost = "Archived", "Archived", "-", "-", "-", f"{total * dm.get_settings()['tariff_rate']:,.2f}"
            else:
                label = s["status"]
                tag = label if label in ("High waste", "Watch", "Normal") else ""
                expected = "-" if s["baseline"] is None else f"{s['baseline']:,.1f}"
                variance = "-" if s["baseline"] is None else f"{s['spike_pct']:+.0f}%"
                score = s["score"] if s["baseline"] is not None else "-"
                cost = f"{s['cost']:,.2f}"
            table.append(((self.record_label(r["reading_id"]), f"{r['building_name']} / {r['zone_name']}",
                           r["reading_date"], f"{total:,.1f}", expected, variance, cost, score, label), tag))
        fill_table(self.rec_tree, table)
        self.set_status(f"{len(rows)} energy record(s) shown (max 500, newest first)")

    def pick_record(self, event=None):
        values = selected_values(self.rec_tree)
        if not values:
            return
        reading = dm.get_reading(validate_record_id(values[0]))
        meter = dm.get_meter(reading["meter_id"])
        self.rec_id = reading["reading_id"]
        self.rec_id_var.set(self.record_label(self.rec_id))
        self.rec_building.set(f"{meter['building_id']} - {meter['building_name']}")
        self.rec_meter_box["values"] = self.meter_choices_for(meter["building_id"])
        self.rec_meter.set(self.meter_label(meter))
        self.rec_date.set(reading["reading_date"])
        self.rec_op.set(reading["kwh_operating"])
        self.rec_after.set(reading["kwh_after_hours"])

    @guarded
    def add_record(self):
        meter = self.pick_id(self.rec_meter.get())
        if not meter:
            raise ValidationError("Please choose a building and a meter.")
        dm.require_meter_owner(meter, self.owner_id)
        new_id = dm.add_reading(meter, self.rec_date.get(), self.rec_op.get(), self.rec_after.get())
        result = analytics.score_for_reading(new_id)
        name = self.record_label(new_id)
        if result and result["status"] == "High waste":
            messagebox.showwarning("High waste detected",
                                   f"{name} saved, but this day looks wasteful!\n\nWaste score: {result['score']} / 100\n"
                                   f"Expected: {result['baseline']} kWh, actual: {result['total_kwh']} kWh\n"
                                   f"After-hours share: {result['after_ratio'] * 100:.0f}%\n"
                                   f"Estimated waste: RM {result['wasted_cost']:.2f}")
        elif result and result["status"] == "Watch":
            messagebox.showinfo("Saved - keep an eye on it", f"{name} saved. Waste score: {result['score']} (Watch).")
        else:
            extra = f" Waste score: {result['score']} ({result['status']})." if result else ""
            messagebox.showinfo("Saved", f"{name} saved.{extra}")
        self.clear_record_form()
        self.refresh_all()

    @guarded
    def update_record(self):
        if not self.rec_id:
            raise ValidationError("Select a record from the table first.")
        dm.require_reading_owner(self.rec_id, self.owner_id)
        dm.update_reading(self.rec_id, self.rec_date.get(), self.rec_op.get(), self.rec_after.get())
        messagebox.showinfo("Saved", f"{self.record_label(self.rec_id)} updated.")
        self.refresh_all()

    @guarded
    def archive_record(self):
        if not self.rec_id:
            raise ValidationError("Select a record from the table first.")
        if messagebox.askyesno("Confirm", f"Archive {self.record_label(self.rec_id)}?\n"
                                          "It stays in the database but is ignored by the analytics.\n"
                                          "You can restore it later."):
            dm.require_reading_owner(self.rec_id, self.owner_id)
            dm.archive_reading(self.rec_id)
            self.clear_record_form()
            self.refresh_all()

    @guarded
    def restore_record(self):
        if not self.rec_id:
            raise ValidationError("Select a record from the table first (choose Archived in the status filter).")
        dm.require_reading_owner(self.rec_id, self.owner_id)
        dm.restore_reading(self.rec_id)
        messagebox.showinfo("Done", f"{self.record_label(self.rec_id)} restored.")
        self.clear_record_form()
        self.refresh_all()

    # ================================================================
    # RECOMMENDATIONS
    # ================================================================
    def build_recs(self):
        frame = self.new_screen("recs")
        body = self.screen_header(frame, "Recommendations", "Energy-saving schedules with an estimated saving for every meter")
        row = self.search_row(body)
        tk.Label(row, text="Building:", bg=PAGE_BG, font=BOLD, fg=NAVY).pack(side="left")
        self.recs_building = tk.StringVar()
        self.recs_building_box = ttk.Combobox(row, textvariable=self.recs_building, width=34, state="readonly")
        self.recs_building_box.pack(side="left", padx=8)
        tk.Label(row, text="Analyse last", bg=PAGE_BG, font=FONT, fg=NAVY).pack(side="left", padx=(10, 4))
        self.recs_days = tk.StringVar(value="30")
        ttk.Combobox(row, textvariable=self.recs_days, values=["7", "14", "30", "60"], width=4,
                     state="readonly").pack(side="left")
        tk.Label(row, text="days", bg=PAGE_BG, font=FONT, fg=NAVY).pack(side="left", padx=4)
        RoundButton(row, "Generate", self.refresh_recs, bg=AMBER, width=110, height=32).pack(side="left", padx=10)

        self.recs_total = tk.StringVar()
        tk.Label(body, textvariable=self.recs_total, bg=PAGE_BG, fg=GREEN, font=("Segoe UI", 14, "bold")).pack(anchor="w", pady=10)
        table, self.recs_tree = make_table(body, [("Priority", 70), ("Building / zone", 250), ("Type", 80),
                                                  ("Finding", 360), ("Suggested schedule", 190),
                                                  ("Saving kWh/mo", 105), ("Saving RM/mo", 100),
                                                  ("Recommended action", 560)], height=13)
        table.pack(fill="x")
        tk.Label(body, bg=PAGE_BG, fg=GRAY, wraplength=px(900), justify="left", text=(
            f"Estimate = {analytics.SAVING_REALISM:.0%} of detected waste (scaled to 30 days) + for air-con, switching off "
            f"{analytics.AC_EARLY_OFF_MINUTES} min before closing at {analytics.AC_EARLY_OFF_EFFECT:.0%} effectiveness. "
            "Priority: High = 3+ abnormal days, Medium = 1-2, Low = none.")).pack(anchor="w", pady=8)

    @guarded
    def refresh_recs(self, *_):
        start, end = analytics.default_period(int(self.recs_days.get() or 30))
        recs = analytics.recommendations(start, end, self.pick_id(self.recs_building.get()), owner_id=self.owner_id)
        fill_table(self.recs_tree, [((r["priority"], f"{r['building_name']} / {r['zone_name']}", r["meter_type"],
                                      r["finding"], r["schedule"], f"{r['saving_kwh']:,.0f}", f"{r['saving_rm']:,.2f}",
                                      r["action"]), r["priority"] if r["priority"] != "Low" else "") for r in recs])
        total = analytics.total_savings(recs)
        self.recs_total.set(f"Estimated total saving: {total['kwh']:,.0f} kWh = RM {total['rm']:,.2f} per month")

    # ================================================================
    # REPORTS
    # ================================================================
    def build_reports(self):
        frame = self.new_screen("reports")
        body = self.screen_header(frame, "Reports", "View the energy performance report on screen, save it, or export it to Excel")
        row = self.search_row(body)
        if self.is_company:                       # company staff can make a report for one customer and send it
            tk.Label(row, text="Customer:", bg=PAGE_BG, font=BOLD, fg=NAVY).pack(side="left")
            self.rep_customer = tk.StringVar()
            self.rep_customer_box = ttk.Combobox(row, textvariable=self.rep_customer, width=30, state="readonly")
            self.rep_customer_box.pack(side="left", padx=(8, 16))
            self.rep_customer_box.bind("<<ComboboxSelected>>", lambda e: self.update_report_buildings(reset=True))
        tk.Label(row, text="Building:", bg=PAGE_BG, font=BOLD, fg=NAVY).pack(side="left")
        self.rep_building = tk.StringVar()
        self.rep_building_box = ttk.Combobox(row, textvariable=self.rep_building, width=34, state="readonly")
        self.rep_building_box.pack(side="left", padx=8)
        start, end = analytics.default_period(30)
        tk.Label(row, text="From", bg=PAGE_BG, font=FONT, fg=NAVY).pack(side="left", padx=(10, 4))
        self.rep_from = tk.StringVar(value=start)
        tk.Entry(row, textvariable=self.rep_from, width=12, font=FONT, relief="solid", bd=1).pack(side="left", ipady=3)
        tk.Label(row, text="To", bg=PAGE_BG, font=FONT, fg=NAVY).pack(side="left", padx=(10, 4))
        self.rep_to = tk.StringVar(value=end)
        tk.Entry(row, textvariable=self.rep_to, width=12, font=FONT, relief="solid", bd=1).pack(side="left", ipady=3)

        self.button_row(body, [("Show report on screen", self.preview_report, BLUE, 200),
                               ("Save report (.txt)", self.save_report, GREEN, 170),
                               ("Export to Excel (.xlsx)", self.export_excel, TEAL, 190),
                               ("Copy report", self.copy_report, PURPLE, 150),
                               ("Open reports folder", self.open_folder, GRAY, 180)])
        box = tk.Frame(body, bg=PAGE_BG)
        box.pack(fill="x")
        self.report_text = tk.Text(box, font=("Consolas", 9), wrap="none", bg="#f4f6f9", height=26, relief="solid", bd=1)
        vs = ttk.Scrollbar(box, orient="vertical", command=self.report_text.yview)
        hs = ttk.Scrollbar(box, orient="horizontal", command=self.report_text.xview)
        self.report_text.configure(yscrollcommand=vs.set, xscrollcommand=hs.set)
        self.report_text.grid(row=0, column=0, sticky="nsew")
        vs.grid(row=0, column=1, sticky="ns")
        hs.grid(row=1, column=0, sticky="ew")
        box.rowconfigure(0, weight=1)
        box.columnconfigure(0, weight=1)

    def current_report(self):
        start, end = validate_date_range(self.rep_from.get(), self.rep_to.get())
        if not start or not end:
            raise ValidationError("Please enter both a start date and an end date (YYYY-MM-DD).")
        owner, prepared_for = self.report_scope()
        building = self.pick_id(self.rep_building.get())
        if building:
            dm.require_building_owner(building, owner)
        return reports.build_report(start, end, building, owner_id=owner, prepared_for=prepared_for), start, end

    @guarded
    def preview_report(self):
        text, start, end = self.current_report()
        self.report_text.delete("1.0", "end")
        self.report_text.insert("1.0", text)
        self.set_status(f"Report shown for {start} to {end}")

    @guarded
    def save_report(self):
        text, start, end = self.current_report()
        self.report_text.delete("1.0", "end")
        self.report_text.insert("1.0", text)
        path = reports.save_report(text)
        messagebox.showinfo("Report saved", f"Report saved to:\n{path}")

    @guarded
    def export_excel(self):
        text, start, end = self.current_report()
        path, count = reports.export_excel(start, end, self.pick_id(self.rep_building.get()), owner_id=self.report_scope()[0])
        messagebox.showinfo("Export complete", f"Excel report with {count} records saved to:\n{path}")

    def open_folder(self):
        os.makedirs(reports.REPORT_DIR, exist_ok=True)
        try:
            os.startfile(reports.REPORT_DIR)       # Windows
        except AttributeError:
            messagebox.showinfo("Reports folder", reports.REPORT_DIR)

    # ================================================================
    # SETTINGS
    # ================================================================
    def build_settings(self):
        frame = self.new_screen("settings")
        body = self.screen_header(frame, "Settings", "The tariff and the rules used to detect waste")
        box = self.panel(body, "Analysis settings")
        current = dm.get_settings()
        self.set_vars = {}
        rows = [("tariff_rate", "Electricity tariff (RM per kWh)", "Use the current TNB commercial tariff."),
                ("baseline_days", "Baseline days (7-60)", "How many earlier days define a meter's normal usage."),
                ("spike_threshold_pct", "Spike threshold (%)", "Usage this far above normal earns the full 50 spike points."),
                ("allowed_after_hours_ratio", "Allowed after-hours share (0-0.5)", "0.10 means 10% of daily kWh after hours is acceptable.")]
        for i, (key, label, hint) in enumerate(rows):
            var, widget = self.form_field(box, i + 1, 0, label)
            var.set(str(current[key]))
            tk.Label(box, text=hint, bg=PANEL, fg=GRAY, font=("Segoe UI", 9)).grid(row=(i + 1) * 2 + 1, column=1, sticky="w", padx=8)
            self.set_vars[key] = var
        RoundButton(body, "Save settings", self.save_settings, bg=GREEN, width=160, height=38).pack(anchor="w", pady=14)

    @guarded
    def save_settings(self):
        dm.update_settings(**{key: var.get() for key, var in self.set_vars.items()})
        messagebox.showinfo("Saved", "Settings saved. All scores and costs now use the new values.")
        self.refresh_all()


    # ================================================================
    # ROLE HELPERS
    # ================================================================
    def t(self, text):
        """Customers see 'My Buildings', company staff see 'Buildings'."""
        return text if self.is_company else f"My {text}"

    def update_user_text(self):
        role = "Company account" if self.is_company else "Customer account"
        self.user_text.set(f"Signed in as {self.user['full_name']}   |   {self.user['organisation']}   |   {role}")

    def logout(self):
        if messagebox.askyesno("Log out", "Do you want to log out?"):
            self.on_logout()

    def owner_choices(self):
        return [f"{u['user_id']} - {u['organisation']}" for u in dm.search_users(role="Customer")]

    def owner_label(self, owner_id):
        if not owner_id:
            return "Company-owned (no customer)"
        for choice in self.owner_choices():
            if choice.startswith(owner_id + " "):
                return choice
        return "Company-owned (no customer)"

    def chosen_owner(self):
        """'' = company-owned, a user ID = that customer, None = nothing chosen (leave unchanged)."""
        text = self.b_owner.get()
        if not text:
            return None
        return "" if text.startswith("Company-owned") else self.pick_id(text)

    def report_scope(self):
        """Who the report is for: (owner_id, name on the report). Customers always get their own."""
        if not self.is_company:
            return self.owner_id, self.user["organisation"]
        choice = self.rep_customer.get()
        if not choice or choice == "All customers":
            return None, None
        user_id = self.pick_id(choice)
        return user_id, dm.get_user(user_id)["organisation"]

    def update_report_buildings(self, reset=False):
        owner, _ = self.report_scope()
        items = [f"{b['building_id']} - {b['name']}" for b in dm.search_buildings(owner_id=owner)]
        self.rep_building_box["values"] = [ALL_BUILDINGS] + items
        if reset or not self.rep_building.get():
            self.rep_building.set(ALL_BUILDINGS)

    @guarded
    def copy_report(self):
        text, start, end = self.current_report()
        self.report_text.delete("1.0", "end")
        self.report_text.insert("1.0", text)
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        messagebox.showinfo("Report copied", "The report has been copied.\nPaste it into an email or a message to send it.")

    def draw_compare(self, rows):
        """Grouped bars: expected vs actual kWh for every building."""
        c = self.compare_canvas
        c.delete("all")
        w, h = c.w, c.h
        c.create_text(px(22), px(18), anchor="nw", text="Actual vs expected consumption by building (last 30 days, kWh)",
                      font=("Segoe UI", 12, "bold"), fill=NAVY)
        if not rows:
            c.create_text(w / 2, h / 2, text="No data yet. Add some energy records first.", fill=GRAY)
            return
        c.create_rectangle(w - px(330), px(22), w - px(314), px(36), fill="#9aa5b1", outline="")
        c.create_text(w - px(306), px(29), anchor="w", text="Expected", font=("Segoe UI", 10), fill=NAVY)
        c.create_rectangle(w - px(230), px(22), w - px(214), px(36), fill="#185FA5", outline="")
        c.create_text(w - px(206), px(29), anchor="w", text="Actual", font=("Segoe UI", 10), fill=NAVY)
        c.create_rectangle(w - px(150), px(22), w - px(134), px(36), fill="#E24B4A", outline="")
        c.create_text(w - px(126), px(29), anchor="w", text="Actual > expected +10%", font=("Segoe UI", 10), fill=NAVY)
        left, right, top, bottom = px(80), px(30), px(80), h - px(60)
        biggest = max(max(r["actual"], r["expected"]) for r in rows) or 1
        for i in range(4):
            y = bottom - (bottom - top) * i / 3
            c.create_line(left, y, w - right, y, fill="#c3d0e0")
            c.create_text(left - px(10), y, anchor="e", text=f"{biggest * i / 3:,.0f}", font=("Segoe UI", 10), fill=GRAY)
        slot = (w - left - right) / len(rows)
        bar = min(slot * 0.28, px(80))
        for i, r in enumerate(rows):
            cx = left + slot * (i + 0.5)
            for offset, value, color in ((-bar - px(3), r["expected"], "#9aa5b1"),
                                         (px(3), r["actual"], "#E24B4A" if r["actual"] > r["expected"] * 1.1 else "#185FA5")):
                top_y = bottom - value / biggest * (bottom - top)
                c.create_rectangle(cx + offset, top_y, cx + offset + bar, bottom, fill=color, outline="")
                c.create_text(cx + offset + bar / 2, top_y - px(10), text=f"{value:,.0f}", font=("Segoe UI", 9), fill=NAVY)
            c.create_text(cx, bottom + px(16), text=r["name"][:26], font=("Segoe UI", 10), fill=NAVY)

    # ================================================================
    # MY ACCOUNT  (customers and company staff)
    # ================================================================
    def build_account(self):
        frame = self.new_screen("account")
        body = self.screen_header(frame, "My Account", "Your profile and password")
        box = self.panel(body, "Profile")
        self.acc_name, _ = self.form_field(box, 1, 0, "Full name")
        self.acc_org, _ = self.form_field(box, 1, 1, "Organisation / company name")
        self.acc_email, _ = self.form_field(box, 2, 0, "Email")
        self.acc_user, _ = self.form_field(box, 2, 1, "Username (cannot be changed)", readonly=True)
        self.button_row(body, [("Save profile", self.save_profile, GREEN, 160)])

        pwd = self.panel(body, "Change password")
        pwd.pack_configure(pady=(px(10), 0))
        self.pw_old, _ = self.form_field(pwd, 1, 0, "Current password", secret=True)
        self.pw_new, _ = self.form_field(pwd, 2, 0, "New password (8+ characters, letters and digits)", secret=True)
        self.pw_confirm, _ = self.form_field(pwd, 2, 1, "Confirm new password", secret=True)
        self.button_row(body, [("Change password", self.change_password, BLUE, 180)])
        self.account_info = tk.StringVar()
        tk.Label(body, textvariable=self.account_info, bg=PAGE_BG, fg=GRAY, font=FONT, justify="left").pack(anchor="w", pady=8)

    @guarded
    def refresh_account(self, *_):
        user = dm.get_user(self.user["user_id"])
        self.acc_name.set(user["full_name"])
        self.acc_org.set(user["organisation"])
        self.acc_email.set(user["email"])
        self.acc_user.set(user["username"])
        if self.is_company:
            self.account_info.set("Company account: you can see all customers and all buildings.")
        else:
            tariff = dm.get_settings()["tariff_rate"]
            self.account_info.set(f"Customer account. Only your own buildings are shown to you.\n"
                                  f"Electricity tariff used for your costs: RM {tariff:.2f} per kWh (set by UEM Edgenta).")

    @guarded
    def save_profile(self):
        self.user = auth.update_profile(self.user["user_id"], self.acc_name.get(), self.acc_org.get(), self.acc_email.get())
        self.update_user_text()
        messagebox.showinfo("Saved", "Your profile has been updated.")

    @guarded
    def change_password(self):
        auth.change_password(self.user["user_id"], self.pw_old.get(), self.pw_new.get(), self.pw_confirm.get())
        for var in (self.pw_old, self.pw_new, self.pw_confirm):
            var.set("")
        messagebox.showinfo("Saved", "Your password has been changed.")

    # ================================================================
    # CUSTOMERS  (company staff only)
    # ================================================================
    def build_customers(self):
        frame = self.new_screen("customers")
        body = self.screen_header(frame, "Customers", "Customer accounts, how many buildings they own, and password support")
        self.cust_id = None
        row = self.search_row(body)
        tk.Label(row, text="Search:", bg=PAGE_BG, font=BOLD, fg=NAVY).pack(side="left")
        self.cust_search = tk.StringVar()
        entry = tk.Entry(row, textvariable=self.cust_search, width=26, font=FONT, relief="solid", bd=1)
        entry.pack(side="left", padx=8, ipady=3)
        entry.bind("<Return>", lambda e: self.refresh_customers())
        self.cust_status = tk.StringVar(value="All")
        ttk.Combobox(row, textvariable=self.cust_status, values=["All", "Active", "Inactive"], width=9,
                     state="readonly").pack(side="left")
        RoundButton(row, "Search", self.refresh_customers, bg=BLUE, width=100, height=32).pack(side="left", padx=8)
        RoundButton(row, "Show all", self.show_all_customers, bg=GRAY, width=100, height=32).pack(side="left")
        self.button_row(body, [("Deactivate account", self.deactivate_customer, RED, 180),
                               ("Reactivate account", self.reactivate_customer, TEAL, 180),
                               ("Reset password", self.reset_customer_password, AMBER, 170)])
        table, self.cust_tree = make_table(body, [("ID", 60), ("Full name", 170), ("Organisation", 230), ("Email", 230),
                                                  ("Username", 110), ("Buildings", 80), ("Status", 80),
                                                  ("Registered", 130)], height=12)
        table.pack(fill="x")
        self.cust_tree.bind("<<TreeviewSelect>>", self.pick_customer)
        tk.Label(body, bg=PAGE_BG, fg=GRAY, font=FONT, justify="left", text=(
            "Customers register themselves on the login screen. To give a customer their buildings, open Buildings and "
            "choose the customer in the Owner box.\nDeactivating an account stops the customer from logging in; their data is kept.")
                 ).pack(anchor="w", pady=10)

    def show_all_customers(self):
        self.cust_search.set("")
        self.cust_status.set("All")
        self.refresh_customers()

    @guarded
    def refresh_customers(self, *_):
        status = None if self.cust_status.get() == "All" else self.cust_status.get()
        users = dm.search_users(self.cust_search.get(), role="Customer", status=status)
        table = []
        for u in users:
            count = len(dm.search_buildings(owner_id=u["user_id"]))
            table.append(((u["user_id"], u["full_name"], u["organisation"], u["email"], u["username"], count,
                           u["status"], u["created_at"]), "Inactive" if u["status"] == "Inactive" else ""))
        fill_table(self.cust_tree, table)
        self.set_status(f"{len(users)} customer account(s) found")

    def pick_customer(self, event=None):
        values = selected_values(self.cust_tree)
        self.cust_id = values[0] if values else None

    def need_customer(self):
        if not self.cust_id:
            raise ValidationError("Select a customer from the table first.")
        return self.cust_id

    @guarded
    def deactivate_customer(self):
        user_id = self.need_customer()
        if messagebox.askyesno("Confirm", f"Deactivate account {user_id}?\nThe customer will not be able to log in. Their data is kept."):
            auth.set_status(user_id, "Inactive")
            self.refresh_customers()

    @guarded
    def reactivate_customer(self):
        auth.set_status(self.need_customer(), "Active")
        self.refresh_customers()

    @guarded
    def reset_customer_password(self):
        user_id = self.need_customer()
        if messagebox.askyesno("Confirm", f"Create a new temporary password for {user_id}?\nThe old password will stop working."):
            temp = auth.reset_password(user_id)
            messagebox.showinfo("Temporary password", f"New temporary password:\n\n{temp}\n\nGive it to the customer. "
                                                      "They should change it in My Account after logging in.")
