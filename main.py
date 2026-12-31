"""
main.py - run this file (F5 in IDLE) to start the system.

Flow:  Login screen  ->  Company dashboard (UEM Edgenta staff)  or  Customer dashboard  ->  Log out -> Login screen
"""
import tkinter as tk
from tkinter import messagebox

import auth
import data_manager as dm
import gui
from auth_gui import LoginScreen
from gui import EnergyApp


class Program:
    """Moves between the login screen and the dashboard inside ONE window."""

    def __init__(self, root):
        self.root = root
        gui.init_scale(root)
        root.minsize(900, 640)
        root.geometry("1200x820")
        self.offer_demo_data()
        try:
            root.state("zoomed")                    # start maximised on Windows
        except tk.TclError:
            pass
        self.show_login()

    def offer_demo_data(self):
        """First run: if there is no data yet, offer to fill the Excel file with the demo data."""
        if dm.search_buildings() or dm.search_users(role="Customer"):
            return
        self.root.withdraw()
        if messagebox.askyesno("No data yet", "The system is empty.\nLoad the demo data (3 customers, 5 buildings, 900 records)?"):
            import sample_data
            sample_data.main()
        self.root.deiconify()

    def clear(self):
        for event in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.root.unbind_all(event)
        for child in self.root.winfo_children():
            child.destroy()

    def show_login(self):
        self.clear()
        LoginScreen(self.root, self.start_app)

    def start_app(self, user):
        self.clear()
        EnergyApp(self.root, user, self.show_login)


def main():
    try:                                            # sharper text on Windows screens
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    dm.init_storage()
    auth.ensure_default_admin()
    root = tk.Tk()
    Program(root)
    root.mainloop()


if __name__ == "__main__":
    main()
