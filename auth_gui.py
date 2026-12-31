"""
auth_gui.py
The Login / Create-account screen (Tkinter). It is the first thing the user sees.
  - Company staff and customers both log in here.
  - New customers create their own account here.
After a successful login it calls on_login(user), and main.py opens the right dashboard.
"""
import tkinter as tk
from tkinter import ttk

import auth
from gui import (BLUE, GRAY, GREEN, NAVY, PAGE_BG, PANEL, RED, RoundButton, ScrollPage, draw_skyline, px)
from validators import ValidationError

MAX_ATTEMPTS = 5          # wrong passwords allowed before a short wait
LOCK_SECONDS = 30


class LoginScreen:
    def __init__(self, root, on_login):
        self.root = root
        self.on_login = on_login
        self.failed = 0
        self.locked = False
        self.mode = "login"
        root.title("Smart Building Energy Waste Detection & Optimization System - Log in")
        root.configure(bg=PAGE_BG)
        root.protocol("WM_DELETE_WINDOW", root.destroy)

        self.scroll = ScrollPage(root)                 # scrolls on small windows
        self.scroll.pack(fill="both", expand=True)
        self.page = self.scroll.inner
        for event in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            root.bind_all(event, self.on_wheel)
        self.hero = tk.Canvas(self.page, height=px(330), bg=NAVY, highlightthickness=0)
        self.hero.pack(fill="x")
        self.hero.bind("<Configure>", lambda e: draw_skyline(
            self.hero, "Smart Building Energy Waste\nDetection & Optimization",
            "Log in to see your buildings, your analysis and your savings"))

        self.tab_row = tk.Frame(self.page, bg=PAGE_BG)
        self.tab_row.pack(pady=(px(26), px(8)))
        self.card = tk.Frame(self.page, bg=PANEL, padx=px(34), pady=px(22))
        self.card.pack()
        self.message = tk.StringVar()
        self.message_label = tk.Label(self.page, textvariable=self.message, bg=PAGE_BG, fg=RED,
                                      font=("Segoe UI", 11, "bold"), wraplength=px(620), justify="center")
        self.message_label.pack(pady=px(10))
        self.show_mode("login")

    # ------------------------------------------------------------ helpers
    def on_wheel(self, event):
        step = -1 if getattr(event, "num", None) == 4 or (getattr(event, "delta", 0) > 0) else 1
        self.scroll.canvas.yview_scroll(step * 3, "units")

    def show_mode(self, mode, keep_message=False):
        self.mode = mode
        if not keep_message:
            self.message.set("")
            self.message_label.config(fg=RED)
        for child in self.tab_row.winfo_children() + self.card.winfo_children():
            child.destroy()
        RoundButton(self.tab_row, "Log in", lambda: self.show_mode("login"), width=190, height=40,
                    bg=BLUE if mode == "login" else GRAY).pack(side="left", padx=6)
        RoundButton(self.tab_row, "Create customer account", lambda: self.show_mode("register"), width=250, height=40,
                    bg=BLUE if mode == "register" else GRAY).pack(side="left", padx=6)
        if mode == "login":
            self.build_login()
        else:
            self.build_register()

    def field(self, row, label, secret=False, width=36):
        tk.Label(self.card, text=label, bg=PANEL, fg=NAVY, font=("Segoe UI", 10, "bold")).grid(
            row=row * 2, column=0, sticky="w", pady=(px(8), 0))
        var = tk.StringVar()
        entry = tk.Entry(self.card, textvariable=var, width=width, font=("Segoe UI", 11), relief="solid", bd=1,
                         show="*" if secret else "")
        entry.grid(row=row * 2 + 1, column=0, sticky="we", ipady=4)
        return var, entry

    # ------------------------------------------------------------ log in
    def build_login(self):
        tk.Label(self.card, text="Welcome back", bg=PANEL, fg=BLUE, font=("Segoe UI", 15, "bold")).grid(row=0, column=0, sticky="w")
        self.username, first = self.field(1, "Username")
        self.password, last = self.field(2, "Password", secret=True)
        first.focus_set()
        last.bind("<Return>", lambda e: self.try_login())
        first.bind("<Return>", lambda e: last.focus_set())
        self.login_button = RoundButton(self.card, "Log in", self.try_login, bg=GREEN, width=200, height=42)
        self.login_button.grid(row=8, column=0, pady=(px(18), 0))
        tk.Label(self.card, text="New customer? Choose 'Create customer account' above.", bg=PANEL, fg=GRAY,
                 font=("Segoe UI", 9)).grid(row=9, column=0, pady=(px(10), 0))

    def try_login(self):
        if self.locked:
            return
        try:
            user = auth.login(self.username.get(), self.password.get())
        except ValidationError as error:
            self.failed += 1
            self.message_label.config(fg=RED)
            self.password.set("")
            if "deactivated" not in str(error) and self.failed >= MAX_ATTEMPTS:
                self.lock(LOCK_SECONDS)
            else:
                left = MAX_ATTEMPTS - self.failed
                extra = f"  ({left} attempt(s) left)" if "deactivated" not in str(error) and left <= 2 else ""
                self.message.set(str(error) + extra)
            return
        self.failed = 0
        self.on_login(user)

    def lock(self, seconds):
        """Too many wrong passwords: wait a little before trying again."""
        self.locked = True
        if seconds > 0:
            self.message.set(f"Too many wrong attempts. Please wait {seconds} seconds.")
            self.root.after(1000, lambda: self.lock(seconds - 1))
        else:
            self.locked = False
            self.failed = 0
            self.message.set("You can try again now.")

    # ------------------------------------------------------------ register
    def build_register(self):
        tk.Label(self.card, text="Create your customer account", bg=PANEL, fg=BLUE,
                 font=("Segoe UI", 15, "bold")).grid(row=0, column=0, columnspan=2, sticky="w")
        self.card.columnconfigure(0, weight=1)
        self.r_name, _ = self.field(1, "Full name")
        self.r_org, _ = self.field(2, "Organisation / company name")
        self.r_email, _ = self.field(3, "Email")
        self.r_user, _ = self.field(4, "Choose a username (4-20 letters, digits or _)")
        self.r_pass, _ = self.field(5, "Choose a password (8+ characters, letters and digits)", secret=True)
        self.r_confirm, last = self.field(6, "Confirm password", secret=True)
        last.bind("<Return>", lambda e: self.try_register())
        RoundButton(self.card, "Create account", self.try_register, bg=GREEN, width=220, height=42).grid(
            row=14, column=0, pady=(px(16), 0))

    def try_register(self):
        try:
            user = auth.register_customer(self.r_name.get(), self.r_org.get(), self.r_email.get(),
                                          self.r_user.get(), self.r_pass.get(), self.r_confirm.get())
        except ValidationError as error:
            self.message_label.config(fg=RED)
            self.message.set(str(error))
            return
        self.show_mode("login", keep_message=True)
        self.username.set(user["username"])
        self.message_label.config(fg=GREEN)
        self.message.set("Account created! Now log in with your username and password.")
