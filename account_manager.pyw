"""Roblox account manager window. Double-click this file to start it."""
from __future__ import annotations

import ctypes
import gc
import queue
import threading
import time
import webbrowser
from datetime import datetime
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

import core
import login
import player

APP_NAME = "Roblox Account Manager"
APP_VERSION = "1.8.0"
# GitHub repository ("owner/name") whose releases announce new versions. Empty turns the check off.
UPDATE_REPO = "Sukiiiiza/roblox-account-manager"
CLEAR_AFTER_SECONDS = 30
LAUNCH_GAP_SECONDS = 8  # lets one Roblox window start before the next

THEMES = {
    "dark": dict(BACKGROUND="#17181c", SURFACE="#212329", RAISED="#2d3038", HOVER="#3b3f49",
                 TEXT="#eceef2", MUTED="#a0a6b2", DIM="#6b707b", ACCENT="#2f6fed",
                 ACCENT_HOVER="#4a83f2", BAD="#ff8a8a", SELECTED="#2b4373",
                 SELECTED_TEXT="#ffffff", DARK_MODE=True),
    "light": dict(BACKGROUND="#f3f4f7", SURFACE="#ffffff", RAISED="#e2e5eb", HOVER="#d3d8e0",
                  TEXT="#1b1d22", MUTED="#5a6170", DIM="#a3a8b3", ACCENT="#2f6fed",
                  ACCENT_HOVER="#1f5bd6", BAD="#c62828", SELECTED="#cddcfb",
                  SELECTED_TEXT="#10131a", DARK_MODE=False),
}
THEME_NAMES = {"Dark": "dark", "Light": "light", "Match Windows": "system"}


def windows_uses_light() -> bool:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            return winreg.QueryValueEx(key, "AppsUseLightTheme")[0] == 1
    except OSError:
        return False


def set_theme(name: str) -> None:
    """Switch the colors used by every window made from now on."""
    if name == "system":
        name = "light" if windows_uses_light() else "dark"
    globals().update(THEMES.get(name, THEMES["dark"]))


set_theme("dark")
FONT = "Segoe UI"


def dark_title_bar(window) -> None:
    window.update_idletasks()
    handle = ctypes.windll.user32.GetParent(window.winfo_id())
    on = ctypes.c_int(1 if DARK_MODE else 0)
    ctypes.windll.dwmapi.DwmSetWindowAttribute(handle, 20, ctypes.byref(on), 4)


def apply_style(root: tk.Tk, scale: float) -> None:
    root.configure(bg=BACKGROUND)
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", background=BACKGROUND, foreground=TEXT, font=(FONT, 10),
                    bordercolor=RAISED, lightcolor=RAISED, darkcolor=RAISED)
    style.configure("Title.TLabel", font=(FONT, 16, "bold"))
    style.configure("Muted.TLabel", foreground=MUTED)
    style.configure("Bad.TLabel", foreground=BAD)
    style.configure("Empty.TLabel", background=SURFACE, foreground=MUTED, font=(FONT, 11))

    style.configure("TButton", background=RAISED, foreground=TEXT, borderwidth=0,
                    focuscolor=ACCENT_HOVER, padding=(14, 7))
    style.map("TButton", background=[("disabled", SURFACE), ("active", HOVER)],
              foreground=[("disabled", DIM)])
    style.configure("Accent.TButton", background=ACCENT, foreground="#ffffff", focuscolor="#ffffff")
    style.map("Accent.TButton", background=[("disabled", SURFACE), ("active", ACCENT_HOVER)],
              foreground=[("disabled", DIM)])
    style.configure("TMenubutton", background=RAISED, foreground=TEXT, padding=(14, 7),
                    arrowcolor=TEXT)
    style.map("TMenubutton", background=[("active", HOVER), ("disabled", SURFACE)],
              foreground=[("disabled", DIM)])
    style.configure("Nav.TButton", background=BACKGROUND, foreground=MUTED, anchor="w",
                    padding=(12, 8))
    style.map("Nav.TButton", background=[("active", SURFACE)], foreground=[("active", TEXT)])
    style.configure("NavOn.TButton", background=RAISED, foreground=TEXT, anchor="w", padding=(12, 8))
    style.map("NavOn.TButton", background=[("active", RAISED)])
    style.configure("TEntry", fieldbackground=SURFACE, foreground=TEXT, insertcolor=TEXT, padding=7)
    style.map("TEntry", bordercolor=[("focus", ACCENT)], lightcolor=[("focus", ACCENT)],
              darkcolor=[("focus", ACCENT)])
    style.configure("TCombobox", fieldbackground=SURFACE, foreground=TEXT, background=RAISED,
                    arrowcolor=TEXT, insertcolor=TEXT, padding=7)
    style.map("TCombobox", fieldbackground=[("readonly", SURFACE)], bordercolor=[("focus", ACCENT)],
              lightcolor=[("focus", ACCENT)], darkcolor=[("focus", ACCENT)],
              selectbackground=[("focus", SELECTED)], selectforeground=[("focus", SELECTED_TEXT)])
    root.option_add("*TCombobox*Listbox.background", SURFACE)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", SELECTED)
    root.option_add("*TCombobox*Listbox.selectForeground", SELECTED_TEXT)
    root.option_add("*TCombobox*Listbox.font", (FONT, 10))
    style.configure("TCheckbutton", background=BACKGROUND, foreground=MUTED,
                    indicatorbackground=SURFACE, indicatorforeground=TEXT)
    style.map("TCheckbutton", background=[("active", BACKGROUND)],
              indicatorbackground=[("selected", ACCENT)])

    style.configure("Treeview", background=SURFACE, fieldbackground=SURFACE, foreground=TEXT,
                    rowheight=int(58 * scale), borderwidth=0)
    style.map("Treeview", background=[("selected", SELECTED)], foreground=[("selected", SELECTED_TEXT)])
    style.configure("Treeview.Heading", background=BACKGROUND, foreground=MUTED, relief="flat",
                    padding=(8, 6))
    style.map("Treeview.Heading", background=[("active", BACKGROUND)])
    style.configure("Vertical.TScrollbar", background=RAISED, troughcolor=SURFACE, borderwidth=0,
                    arrowcolor=MUTED)
    style.map("Vertical.TScrollbar", background=[("disabled", SURFACE), ("active", HOVER)],
              arrowcolor=[("disabled", SURFACE)], bordercolor=[("disabled", SURFACE)],
              lightcolor=[("disabled", SURFACE)], darkcolor=[("disabled", SURFACE)])


class AddDialog(tk.Toplevel):
    """Adds one account, by logging in on Roblox's page or by pasting a cookie."""

    def __init__(self, app: "App"):
        super().__init__(app.root, bg=BACKGROUND, padx=22, pady=18)
        self.app = app
        self.cancel_login = threading.Event()
        self.title("Add account")
        self.transient(app.root)
        self.resizable(False, False)

        ttk.Label(self, text="Add one of your accounts", style="Title.TLabel").pack(anchor="w")
        ttk.Label(self, text="Username and password", font=(FONT, 11, "bold")).pack(
            anchor="w", pady=(14, 0))
        ttk.Label(
            self, style="Muted.TLabel", justify="left", wraplength=int(460 * app.scale),
            text="Opens Roblox's own login page. Your password goes only to Roblox, and this app "
                 "never sees it.").pack(anchor="w", pady=(2, 8))
        self.login_button = ttk.Button(self, text="Log in with Roblox", style="Accent.TButton",
                                       command=self._log_in)
        self.login_button.pack(anchor="w")

        ttk.Label(self, text="Or paste a cookie", font=(FONT, 11, "bold")).pack(anchor="w", pady=(18, 0))
        ttk.Label(
            self, style="Muted.TLabel", justify="left", wraplength=int(460 * app.scale),
            text="1.  Log in at roblox.com in your browser.\n"
                 "2.  Press F12 and open Application (Storage in Firefox), then Cookies, "
                 "then www.roblox.com.\n"
                 "3.  Copy the value of .ROBLOSECURITY and paste it here.",
        ).pack(anchor="w", pady=(2, 10))

        ttk.Label(self, text="Cookie").pack(anchor="w")
        self.cookie = ttk.Entry(self, show="•", width=62)
        self.cookie.pack(fill="x", pady=(4, 6))
        self.visible = tk.BooleanVar(value=False)
        ttk.Checkbutton(self, text="Show cookie", variable=self.visible,
                        command=self._toggle).pack(anchor="w")

        ttk.Label(self, text="Note (optional)").pack(anchor="w", pady=(12, 0))
        self.note = ttk.Entry(self)
        self.note.pack(fill="x", pady=(4, 0))

        self.message = ttk.Label(self, style="Bad.TLabel", wraplength=int(460 * app.scale))
        self.message.pack(anchor="w", pady=(10, 0))

        buttons = ttk.Frame(self)
        buttons.pack(fill="x", pady=(10, 0))
        self.add_button = ttk.Button(buttons, text="Add cookie", command=self._submit)
        self.add_button.pack(side="right")
        ttk.Button(buttons, text="Cancel", command=self.destroy).pack(side="right", padx=(0, 8))

        self.bind("<Return>", lambda _: self._submit())
        self.bind("<Escape>", lambda _: self.destroy())
        self.geometry(f"+{app.root.winfo_rootx() + 60}+{app.root.winfo_rooty() + 40}")
        dark_title_bar(self)
        self.grab_set()
        self.cookie.focus_set()

    def _toggle(self) -> None:
        self.cookie.configure(show="" if self.visible.get() else "•")

    def _submit(self) -> None:
        if self.add_button.instate(["disabled"]):
            return
        try:
            pasted = self.cookie.get()
            core.clean_cookie(pasted)
        except core.AppError as error:
            self._show(str(error), bad=True)
            return

        self._add("Checking with Roblox…", lambda: core.identify(pasted))

    def _log_in(self) -> None:
        self._add("Log in using the Roblox window that just opened. It closes by itself when "
                  "you are done.", lambda: login.log_in(self.cancel_login))

    def destroy(self) -> None:
        self.cancel_login.set()  # also closes the Roblox login window
        super().destroy()

    def _add(self, message: str, work) -> None:
        for button in (self.add_button, self.login_button):
            button.state(["disabled"])
        self._show(message)

        def done(result):
            person, fresh_cookie = result
            note = self.note.get().strip() if self.winfo_exists() else ""
            self.app.account_added(
                core.Account(cookie=fresh_cookie, note=note, status="Active", **person))
            if self.winfo_exists():
                self.destroy()

        def failed(error):
            if self.winfo_exists():
                for button in (self.add_button, self.login_button):
                    button.state(["!disabled"])
                self._show(str(error), bad=True)

        self.app.run_task(work, done, failed)

    def _show(self, text: str, bad: bool = False) -> None:
        self.message.configure(text=text, style="Bad.TLabel" if bad else "Muted.TLabel")


class ImportDialog(tk.Toplevel):
    """Paste many accounts as username:password:cookie lines."""

    def __init__(self, app: "App"):
        super().__init__(app.root, bg=BACKGROUND, padx=22, pady=18)
        self.app = app
        self.title("Import a list")
        self.transient(app.root)
        self.resizable(False, False)
        wrap = int(520 * app.scale)
        ttk.Label(self, text="Import a list of accounts", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            self, style="Muted.TLabel", justify="left", wraplength=wrap,
            text="One account per line, as username:password:cookie. You can leave out either "
                 "the cookie or the password, but a line with only a username and password works "
                 "only if Roblox does not ask for a captcha. Saving the password lets the app "
                 "refresh the cookie by itself when it stops working. Everything is stored "
                 "encrypted on this PC.").pack(anchor="w", pady=(6, 10))

        holder = tk.Frame(self, bg=RAISED, highlightthickness=0)
        holder.pack(fill="both", expand=True)
        self.text = tk.Text(holder, height=9, width=64, bg=SURFACE, fg=TEXT, insertbackground=TEXT,
                            relief="flat", padx=8, pady=8, wrap="none", font=(FONT, 10))
        scroll = ttk.Scrollbar(holder, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)

        code_row = ttk.Frame(self)
        code_row.pack(fill="x", pady=(10, 0))
        ttk.Label(code_row, text="2-step code (only if an account asks for one)").pack(side="left")
        self.code = ttk.Entry(code_row, width=10)
        self.code.pack(side="left", padx=(8, 0))

        self.message = ttk.Label(self, style="Muted.TLabel", wraplength=wrap)
        self.message.pack(anchor="w", pady=(10, 0))
        self.problems = ttk.Label(self, style="Bad.TLabel", wraplength=wrap, justify="left")

        buttons = ttk.Frame(self)
        buttons.pack(fill="x", pady=(10, 0))
        self.import_button = ttk.Button(buttons, text="Import", style="Accent.TButton",
                                        command=self._import)
        self.import_button.pack(side="right")
        self.close_button = ttk.Button(buttons, text="Cancel", command=self.destroy)
        self.close_button.pack(side="right", padx=(0, 8))
        self.bind("<Escape>", lambda _: self.destroy())
        self.geometry(f"+{app.root.winfo_rootx() + 50}+{app.root.winfo_rooty() + 30}")
        dark_title_bar(self)
        self.grab_set()
        self.text.focus_set()

    def _import(self) -> None:
        entries = core.parse_combo(self.text.get("1.0", "end"))
        if not entries:
            self._report("Paste at least one account first.", [], finished=True)
            return
        self.import_button.state(["disabled"])
        self.close_button.configure(text="Close")
        self.app.import_combo(entries, self._report, self._finished, self.code.get().strip())

    def _report(self, text: str, problems: list, finished: bool) -> None:
        if not self.winfo_exists():
            return
        self.message.configure(text=text)
        if problems:
            self.problems.configure(text="Could not add:\n" + "\n".join(problems[:12]))
            self.problems.pack(anchor="w", pady=(8, 0))

    def _finished(self) -> None:
        if self.winfo_exists():
            self.import_button.state(["!disabled"])


class PasswordDialog(tk.Toplevel):
    """Asks for the password, or sets a new one. .accepted is True on success."""

    def __init__(self, root: tk.Tk, store: core.Store, title: str, text: str,
                 button: str, new: bool = False, check=None):
        super().__init__(root, bg=BACKGROUND, padx=22, pady=18)
        self.store = store
        self.check = check or store.check_password
        self.accepted = False
        self.title(title)
        self.resizable(False, False)
        wrap = int(380 * root.winfo_fpixels("1i") / 96)
        ttk.Label(self, text=title, style="Title.TLabel").pack(anchor="w")
        ttk.Label(self, text=text, style="Muted.TLabel", wraplength=wrap,
                  justify="left").pack(anchor="w", pady=(8, 4))

        self.current = self.new = self.repeat = None
        if store.password or not new:
            self.current = self._field("Current password" if new else "Password")
        if new:
            self.new = self._field("New password")
            self.repeat = self._field("Repeat new password")
        self.message = ttk.Label(self, style="Bad.TLabel", wraplength=wrap)
        self.message.pack(anchor="w", pady=(10, 0))

        buttons = ttk.Frame(self)
        buttons.pack(fill="x", pady=(10, 0))
        ttk.Button(buttons, text=button,
                   style="Accent.TButton", command=self._submit).pack(side="right")
        ttk.Button(buttons, text="Cancel", command=self.destroy).pack(side="right", padx=(0, 8))
        self.bind("<Return>", lambda _: self._submit())
        self.bind("<Escape>", lambda _: self.destroy())
        self.update_idletasks()
        if root.winfo_viewable():
            self.transient(root)
            x, y = root.winfo_rootx() + 60, root.winfo_rooty() + 40
        else:  # starting up: there is no main window yet
            x = (self.winfo_screenwidth() - self.winfo_reqwidth()) // 2
            y = (self.winfo_screenheight() - self.winfo_reqheight()) // 3
        self.geometry(f"+{x}+{y}")
        dark_title_bar(self)
        self.grab_set()
        self.lift()
        self.focus_force()
        (self.current or self.new).focus_set()

    def _field(self, label: str) -> ttk.Entry:
        ttk.Label(self, text=label).pack(anchor="w", pady=(10, 0))
        entry = ttk.Entry(self, show="•", width=46)
        entry.pack(fill="x", pady=(4, 0))
        return entry

    def _submit(self) -> None:
        try:
            right = self.current is None or self.check(self.current.get())
        except core.AppError as error:
            self.message.configure(text=str(error))
            return
        if not right:
            self.message.configure(text="That password is not right.")
            self.current.delete(0, "end")
            self.current.focus_set()
            return
        if self.new:
            if self.new.get() != self.repeat.get():
                self.message.configure(text="The new passwords do not match.")
                return
            try:
                self.store.set_password(self.new.get())
            except core.AppError as error:
                self.message.configure(text=str(error))
                return
        self.accepted = True
        self.destroy()


class SettingsDialog(tk.Toplevel):
    PAGES = ("Playing", "Cookies", "Roblox updates", "Appearance", "Security", "Backup")

    def __init__(self, app: "App"):
        super().__init__(app.root, bg=BACKGROUND, padx=22, pady=18)
        self.app = app
        settings = app.store.settings
        self.wrap = int(430 * app.scale)
        self.title("Settings")
        self.transient(app.root)
        self.resizable(False, False)
        ttk.Label(self, text="Settings", style="Title.TLabel").pack(anchor="w")

        body = ttk.Frame(self)
        body.pack(fill="both", expand=True, pady=(12, 0))
        sidebar = ttk.Frame(body)
        sidebar.pack(side="left", fill="y", padx=(0, 18))
        content = ttk.Frame(body)
        content.pack(side="left", fill="both", expand=True)
        self.pages: dict[str, ttk.Frame] = {}
        self.nav: dict[str, ttk.Button] = {}
        for name in self.PAGES:
            page = ttk.Frame(content)
            page.grid(row=0, column=0, sticky="nsew")  # all in one cell: the window fits the biggest
            self.pages[name] = page
            button = ttk.Button(sidebar, text=name, style="Nav.TButton", width=16,
                                command=lambda n=name: self.show_page(n))
            button.pack(fill="x", pady=(0, 4))
            self.nav[name] = button

        # Playing
        page = self.pages["Playing"]
        self.multi = tk.BooleanVar(value=settings["multi_roblox"])
        self._section(page, "Multi Roblox", "Keeps several Roblox windows open at once. Close Roblox "
                      "before turning this on, and leave this app open while you play. Roblox does "
                      "not officially support it.", first=True)
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(6, 0))
        ttk.Checkbutton(row, text="Allow more than one Roblox window",
                        variable=self.multi).pack(side="left")
        ttk.Button(row, text="Close all Roblox", command=self._close_roblox).pack(side="right")
        self._section(page, "Custom launcher", "Opens Roblox through another program, such as "
                      "Bloxstrap. Leave it empty for normal Roblox. The program can log in as your "
                      "account, so only choose one you trust.")
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(6, 0))
        self.launcher = ttk.Entry(row)
        self.launcher.insert(0, settings["launcher"])
        self.launcher.pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="Browse…", command=self._browse).pack(side="left", padx=(8, 0))
        ttk.Button(row, text="Clear", command=lambda: self.launcher.delete(0, "end")).pack(
            side="left", padx=(8, 0))

        # Cookies
        page = self.pages["Cookies"]
        self.keep_alive = tk.BooleanVar(value=settings["keep_alive"])
        self._section(page, "Keep cookies signed in", "While the app is open, it quietly uses each "
                      "cookie every 25 minutes so Roblox keeps it alive. This stops cookies from "
                      "going stale when you are not playing.", first=True)
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(6, 0))
        ttk.Checkbutton(row, text="Refresh my cookies every 25 minutes",
                        variable=self.keep_alive).pack(side="left")
        self.check_start = tk.BooleanVar(value=settings["check_on_start"])
        self._section(page, "Check on open", "Checks every cookie in the background when the app "
                      "opens, so you see which accounts are logged out before you try to play.")
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(6, 0))
        ttk.Checkbutton(row, text="Check all cookies when the app opens",
                        variable=self.check_start).pack(side="left")

        # Roblox updates
        page = self.pages["Roblox updates"]
        self.auto = tk.BooleanVar(value=settings["auto_update"])
        self._section(page, "Roblox updates", "Checks each time you open this app, and installs the "
                      "official update if Roblox is closed.", first=True)
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(6, 0))
        ttk.Checkbutton(row, text="Update Roblox automatically", variable=self.auto).pack(side="left")
        self.update_button = ttk.Button(row, text="Update now", command=self._update)
        self.update_button.pack(side="right")
        if app.updating:
            self.update_button.state(["disabled"])
        self._section(page, "This app", f"You have version {APP_VERSION}. When a newer version is "
                      "out, a blue button appears at the top of the main window.")

        # Appearance
        page = self.pages["Appearance"]
        self._section(page, "Theme", "Choose light or dark, or follow your Windows setting.", first=True)
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(6, 0))
        self.theme = ttk.Combobox(row, values=list(THEME_NAMES), state="readonly", width=16)
        self.theme.set(next(k for k, v in THEME_NAMES.items() if v == settings["theme"]))
        self.theme.pack(side="left")

        # Security
        page = self.pages["Security"]
        self._section(page, "Auto-lock", "Locks the app after you leave it alone for a while. You "
                      "need your password to open it again. Games keep running.", first=True)
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(6, 0))
        ttk.Label(row, text="Lock after").pack(side="left")
        self.lock_choices = {"Never": 0, "2 minutes": 2, "5 minutes": 5, "10 minutes": 10,
                             "15 minutes": 15, "30 minutes": 30, "1 hour": 60}
        current = next((k for k, v in self.lock_choices.items()
                        if v == settings["auto_lock_minutes"]), "10 minutes")
        self.lock_after = ttk.Combobox(row, values=list(self.lock_choices), state="readonly", width=12)
        self.lock_after.set(current)
        self.lock_after.pack(side="left", padx=(8, 0))
        ttk.Button(row, text="Lock now", command=lambda: (self.destroy(), app.lock())).pack(side="right")
        self._section(page, "Password", "You enter it to open the app, copy a cookie and make a "
                      "backup. It cannot be recovered if you forget it.")
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(6, 0))
        ttk.Button(row, text="Change password", command=self._password).pack(side="left")

        # Backup
        page = self.pages["Backup"]
        self._section(page, "Backup", "Saves an encrypted copy of your accounts and favorites, for "
                      "example on a USB drive. It opens on any PC with your app password, so keep "
                      "the file somewhere safe.", first=True)
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(6, 0))
        ttk.Button(row, text="Back up…", command=self._backup).pack(side="left")
        self._section(page, "Restore", "Adds the accounts in a backup to your list. Accounts you "
                      "already have are updated, and nothing is deleted.")
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(6, 0))
        ttk.Button(row, text="Restore…", command=self._restore).pack(side="left")

        self.message = ttk.Label(self, style="Muted.TLabel", wraplength=int(600 * app.scale))
        self.message.pack(anchor="w", pady=(14, 0))
        buttons = ttk.Frame(self)
        buttons.pack(fill="x", pady=(10, 0))
        ttk.Button(buttons, text="Save", style="Accent.TButton", command=self._save).pack(side="right")
        ttk.Button(buttons, text="Cancel", command=self.destroy).pack(side="right", padx=(0, 8))
        self.bind("<Escape>", lambda _: self.destroy())
        self.show_page(getattr(app, "settings_page", self.PAGES[0]))
        self.geometry(f"+{app.root.winfo_rootx() + 60}+{app.root.winfo_rooty() + 10}")
        dark_title_bar(self)
        self.grab_set()
        self.focus_set()

    def show_page(self, name: str) -> None:
        self.pages[name].tkraise()
        for page, button in self.nav.items():
            button.configure(style="NavOn.TButton" if page == name else "Nav.TButton")
        self.app.settings_page = name  # opens here next time

    def _section(self, parent, title: str, text: str, first: bool = False) -> None:
        ttk.Label(parent, text=title, font=(FONT, 11, "bold")).pack(
            anchor="w", pady=(0 if first else 18, 0))
        ttk.Label(parent, text=text, style="Muted.TLabel", wraplength=self.wrap,
                  justify="left").pack(anchor="w", pady=(2, 0))

    def _browse(self) -> None:
        path = filedialog.askopenfilename(parent=self, title="Choose a Roblox launcher",
                                          filetypes=[("Programs", "*.exe")])
        if path:
            self.launcher.delete(0, "end")
            self.launcher.insert(0, str(Path(path)))

    def _close_roblox(self) -> None:
        if not messagebox.askyesno(
                "Close all Roblox", "Close every Roblox window now? You will leave any game you are in.",
                icon="warning", default="no", parent=self):
            return
        self.app.watched.clear()  # closing on purpose must not trigger auto-rejoin

        def done(result) -> None:
            self.app.say(str(result))
            self.app.apply_multi()
            if self.winfo_exists():
                self.message.configure(text=str(result), style="Muted.TLabel")
        self.app.run_task(player.close_all, done, done)

    def _update(self) -> None:
        self.update_button.state(["disabled"])

        def report(text: str, finished: bool) -> None:
            if self.winfo_exists():
                self.message.configure(text=text, style="Muted.TLabel")
                if finished:
                    self.update_button.state(["!disabled"])
        self.app.update_roblox(report)

    def _show(self, text: str, bad: bool = False) -> None:
        if self.winfo_exists():
            self.message.configure(text=text, style="Bad.TLabel" if bad else "Muted.TLabel")

    def _backup(self) -> None:
        path = filedialog.asksaveasfilename(
            parent=self, title="Back up accounts", defaultextension=".dat",
            initialfile="roblox-accounts-backup.dat", filetypes=[("Account backup", "*.dat")])
        if not path:
            return
        store = self.app.store

        def check(password: str) -> bool:
            if not store.check_password(password):
                return False
            self.configure(cursor="watch")
            self.update_idletasks()
            try:
                store.backup(Path(path), password)
            except OSError as error:
                raise core.AppError(f"The backup was not saved. {error}") from error
            finally:
                self.configure(cursor="")
            return True

        dialog = PasswordDialog(
            self.app.root, store, "Back up accounts",
            "Enter your app password. The backup opens with this password on any PC.",
            "Back up", check=check)
        self.wait_window(dialog)
        if self.winfo_exists():
            self.grab_set()
        if not dialog.accepted:
            return
        self._show(f"Backed up {len(self.app.store.accounts)} accounts to {Path(path).name}.")

    def _restore(self) -> None:
        path = filedialog.askopenfilename(parent=self, title="Restore accounts",
                                          filetypes=[("Account backup", "*.dat"), ("All files", "*.*")])
        if not path:
            return
        opened: list[core.Store] = []

        def check(password: str) -> bool:
            backup = core.open_backup(Path(path), password)
            if backup is not None:
                opened.append(backup)
            return backup is not None

        dialog = PasswordDialog(
            self.app.root, self.app.store, "Restore backup",
            "Enter the password the app had when this backup was made.", "Restore", check=check)
        self.wait_window(dialog)
        if self.winfo_exists():
            self.grab_set()
        if not dialog.accepted or not opened:
            return
        backup = opened[0]
        added, updated = self.app.store.merge(backup.accounts, backup.favorites)
        self.app._update_favorites()
        self.app.save()
        self.app.refresh()
        for account in backup.accounts:
            self.app._load_avatar(account.user_id)
        text = f"Restored {added} new account{'s' if added != 1 else ''}"
        text += f" and updated {updated}." if updated else "."
        self._show(text)
        self.app.say(text)

    def _password(self) -> None:
        self.app.change_password()
        if self.winfo_exists():
            self.grab_set()

    def _save(self) -> None:
        try:
            launcher = player.check_launcher(self.launcher.get())
        except core.AppError as error:
            self.message.configure(text=str(error), style="Bad.TLabel")
            return
        self.app.store.settings.update(
            multi_roblox=self.multi.get(), launcher=launcher, auto_update=self.auto.get(),
            auto_lock_minutes=self.lock_choices[self.lock_after.get()],
            theme=THEME_NAMES[self.theme.get()],
            keep_alive=self.keep_alive.get(), check_on_start=self.check_start.get())
        self.app.save()
        self.app.say("Settings saved.")
        self.app.apply_theme()
        self.app.apply_multi()
        self.destroy()


def when(stamp: float) -> str:
    """A short, friendly time for the Last played column."""
    if not stamp:
        return "Never"
    then = datetime.fromtimestamp(stamp)
    days = (datetime.now().date() - then.date()).days
    clock = then.strftime("%I:%M %p").lstrip("0")
    if days == 0:
        return f"Today {clock}"
    if days == 1:
        return f"Yesterday {clock}"
    return then.strftime("%b %d").replace(" 0", " ") if days < 300 else then.strftime("%b %Y")


def ago(stamp: float) -> str:
    seconds = max(0.0, time.time() - stamp)
    if seconds < 90:
        return "just now"
    if seconds < 3600:
        return f"{int(seconds / 60)}m ago"
    if seconds < 86400:
        return f"{int(seconds / 3600)}h ago"
    return f"{int(seconds / 86400)}d ago"


def status_text(account: core.Account) -> str:
    if account.last_checked and account.status in ("Active", "Expired"):
        return f"{account.status} · {ago(account.last_checked)}"
    return account.status


def unlock(root: tk.Tk, store: core.Store) -> bool:
    """Ask for the password before anything is shown. False if the user backed out."""
    if store.locked:
        dialog = PasswordDialog(root, store, APP_NAME, "Enter your password to unlock your accounts.",
                                "Unlock", check=store.unlock)
        root.wait_window(dialog)
        return dialog.accepted

    store.load()
    if store.password:  # saved by the version that only asked when copying
        def check(password: str) -> bool:
            if not store.check_password(password):
                return False
            store.use_password(password)
            return True
        dialog = PasswordDialog(
            root, store, APP_NAME, "Enter the password you made for copying cookies. "
            "From now on it also unlocks the app.", "Unlock", check=check)
    else:
        dialog = PasswordDialog(
            root, store, "Create your password",
            "You enter this every time you open the app and every time you copy a cookie. It "
            "encrypts your saved accounts. Do not reuse your Roblox password. It cannot be "
            "recovered if you forget it.", "Save password", new=True)
    root.wait_window(dialog)
    if dialog.accepted:
        store.save()
    return dialog.accepted


class App:
    def __init__(self, root: tk.Tk, store: core.Store):
        self.root = root
        self.store = store
        self.scale = root.winfo_fpixels("1i") / 96
        self.results: queue.Queue = queue.Queue()
        self.avatars: dict[int, tk.PhotoImage] = {}
        self.copied: str | None = None
        self.clear_timer: str | None = None
        self.busy: set[int] = set()
        self.multi = player.MultiRoblox()
        self.updating = False
        self.launching = False
        self.last_selection: set[str] = set()
        self.watched: dict[int, tuple[int, core.Game]] = {}  # Roblox process -> (account, game)
        self.rejoins: dict[int, list[float]] = {}
        self.pending_rejoin: list[tuple[int, core.Game]] = []
        self.drag_item: str | None = None
        self.dragged = False

        root.title(APP_NAME)
        root.geometry(f"{int(900 * self.scale)}x{int(580 * self.scale)}")
        root.minsize(int(800 * self.scale), int(440 * self.scale))
        set_theme(store.settings["theme"])
        apply_style(root, self.scale)
        self._build()
        dark_title_bar(root)

        root.bind("<Control-n>", lambda _: AddDialog(self))
        root.bind_all("<Control-l>", lambda _: self.lock())
        self.locked = False
        self.last_activity = time.monotonic()
        for event in ("<KeyPress>", "<ButtonPress>", "<Motion>", "<MouseWheel>"):
            root.bind_all(event, self._active, add="+")
        self.root.after(5000, self._lock_timer)
        self.root.after(10000, self._watch)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.refresh()
        for account in store.accounts:
            self._load_avatar(account.user_id)
        self.apply_multi()
        if store.settings["auto_update"]:
            self.update_roblox()
        self.check_app_update()
        self.root.after(25 * 60 * 1000, self._keep_alive_timer)
        if store.settings["check_on_start"] and store.accounts:
            self.root.after(1500, self.check_all)
        # Window objects may only be freed on this thread, so collect garbage here, not
        # whenever a background thread happens to trigger it.
        gc.disable()
        self._collect_garbage()
        self._pump()

    # ---- layout ----------------------------------------------------------

    def _build(self) -> None:
        page = ttk.Frame(self.root, padding=20)
        page.pack(fill="both", expand=True)

        top = ttk.Frame(page)
        top.pack(fill="x")
        ttk.Label(top, text="Accounts", style="Title.TLabel").pack(side="left")
        self.group_filter = ttk.Combobox(top, state="readonly", width=16)
        self.group_filter.pack(side="left", padx=(16, 0))
        self.group_filter.bind("<<ComboboxSelected>>", lambda _: self._pick_group())
        ttk.Button(top, text="Add account", style="Accent.TButton",
                   command=lambda: AddDialog(self)).pack(side="right")
        ttk.Button(top, text="Import list", command=lambda: ImportDialog(self)).pack(
            side="right", padx=(0, 8))
        ttk.Button(top, text="Settings", command=lambda: SettingsDialog(self)).pack(
            side="right", padx=(0, 8))
        self.check_all_button = ttk.Menubutton(top, text="Cookies")
        menu = tk.Menu(self.check_all_button, tearoff=0, bg=SURFACE, fg=TEXT,
                       activebackground=SELECTED, activeforeground=SELECTED_TEXT, borderwidth=0)
        menu.add_command(label="Check all now", command=self.check_all)
        menu.add_command(label="Refresh expired cookies", command=self.refresh_expired)
        menu.add_separator()
        menu.add_command(label="Open Roblox security settings", command=self.open_security)
        self.check_all_button["menu"] = menu
        self.cookie_menu = menu
        self.check_all_button.pack(side="right", padx=(0, 8))
        self.top = top
        self.update_page = ""
        self.app_update_button = ttk.Button(top, style="Accent.TButton", command=self.get_app_update)
        self.search = tk.StringVar()
        self.search.trace_add("write", lambda *_: self.refresh())
        ttk.Entry(top, textvariable=self.search, width=18).pack(side="right", padx=(6, 12))
        self.search_label = ttk.Label(top, text="Search", style="Muted.TLabel")
        self.search_label.pack(side="right")

        # Packed from the bottom up, so the list gives way first in a small window.
        self.status = ttk.Label(page, style="Muted.TLabel")
        self.status.pack(side="bottom", anchor="w", pady=(14, 0))

        play = ttk.Frame(page)
        play.pack(side="bottom", fill="x", pady=(12, 0))
        ttk.Label(play, text="Game, server link or @player").pack(side="left")
        self.place = tk.StringVar(value=self.store.last_place)
        self.place_box = ttk.Combobox(play, textvariable=self.place, height=12)
        self.place_box.pack(side="left", fill="x", expand=True, padx=(10, 6))
        self.place_box.bind("<Return>", lambda _: self.launch())
        self.place_box.bind("<<ComboboxSelected>>", lambda _: self._pick_favorite())
        self.favorite_button = ttk.Button(play, text="★ Save", width=9, command=self.toggle_favorite)
        self.favorite_button.pack(side="left", padx=(0, 10))
        self.place.trace_add("write", lambda *_: self._update_favorite_button())
        self._update_favorites()
        self.launch_button = ttk.Button(play, text="Launch game", command=self.launch)
        self.launch_button.pack(side="right")
        self.rejoin = tk.BooleanVar(value=False)
        self.rejoin.trace_add("write", lambda *_: self._rejoin_changed())
        ttk.Checkbutton(play, text="Auto-rejoin", variable=self.rejoin).pack(side="right", padx=(0, 10))
        self.home_button = ttk.Button(play, text="Open Roblox home", command=self.open_home)
        self.home_button.pack(side="right", padx=(0, 8))

        actions = ttk.Frame(page)
        actions.pack(side="bottom", fill="x", pady=(14, 0))
        self.single_buttons: list[ttk.Button] = []  # these need exactly one account
        self.account_buttons = [self.launch_button, self.home_button]
        for text, command in (("Copy cookie", self.copy_cookie), ("Check cookie", self.check),
                              ("Edit note", self.edit_note), ("Set group", self.set_group),
                              ("Remove", self.remove)):
            button = ttk.Button(actions, text=text, command=command)
            button.pack(side="right" if text == "Remove" else "left", padx=(0, 0 if text == "Remove" else 8))
            self.account_buttons.append(button)
            if text in ("Copy cookie", "Edit note"):
                self.single_buttons.append(button)

        holder = self.holder = tk.Frame(page, bg=SURFACE)
        holder.pack(fill="both", expand=True, pady=(16, 0))
        self.tree = ttk.Treeview(holder, columns=("name", "note", "robux", "played", "status"),
                                 selectmode="extended")
        self.tree.heading("#0", text="")
        self.tree.column("#0", width=int(76 * self.scale), stretch=False, anchor="center")
        for column, title, width in (("name", "Account", 230), ("note", "Note", 150),
                                     ("robux", "Robux", 90), ("played", "Last played", 110),
                                     ("status", "Cookie", 100)):
            self.tree.heading(column, text=title, anchor="w")
            self.tree.column(column, width=int(width * self.scale), anchor="w",
                             stretch=column in ("name", "note"))
        self.tree.tag_configure("expired", foreground=BAD)
        scrollbar = ttk.Scrollbar(holder, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", lambda _: self._selection_changed())
        self.tree.bind("<ButtonPress-1>", self._drag_start, add="+")
        self.tree.bind("<B1-Motion>", self._drag_move)
        self.tree.bind("<ButtonRelease-1>", self._drag_end, add="+")
        self.tree.bind("<Control-a>", lambda _: self.tree.selection_set(self.tree.get_children()))
        self.empty = ttk.Label(holder, style="Empty.TLabel", justify="center")

    def refresh(self) -> None:
        selected = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        wanted = self.search.get().strip().lower()
        group = self._current_group()
        groups = sorted({a.group for a in self.store.accounts if a.group}, key=str.lower)
        self.group_filter.configure(values=["All accounts", *groups])
        if group and group not in groups:
            group = None
        self.group_filter.set(group or "All accounts")
        for account in self.store.accounts:
            haystack = f"{account.display_name} {account.username} {account.note} {account.group}".lower()
            if wanted not in haystack or (group and account.group != group):
                continue
            self.tree.insert(
                "", "end", iid=str(account.user_id),
                image=self.avatars.get(account.user_id, ""),
                values=(f"{account.display_name}\n@{account.username}"
                        + (f"  ·  {account.group}" if account.group else ""), account.note,
                        "–" if account.robux is None else f"R$ {account.robux:,}",
                        when(account.last_played), status_text(account)),
                tags=("expired",) if account.status == "Expired" else ())
        self.tree.selection_set([item for item in selected if self.tree.exists(item)])
        if self.tree.get_children():
            self.empty.place_forget()
        else:
            self.empty.configure(text="No accounts match your search or group." if self.store.accounts
                                 else "No accounts yet.\nChoose Add account to import your first cookie.")
            self.empty.place(relx=0.5, rely=0.5, anchor="center")
        self._update_buttons()

    def _selection_changed(self) -> None:
        self._update_buttons()
        chosen = set(self.tree.selection())
        # Redrawing the list also fires this event, so only speak up on a real change.
        if chosen != self.last_selection and len(chosen) > 1:
            self.say(f"{len(chosen)} accounts selected.")
        self.last_selection = chosen

    def _update_buttons(self) -> None:
        accounts = self.selected_all()
        free = bool(accounts) and not any(a.user_id in self.busy for a in accounts)
        for button in self.account_buttons:
            usable = free
            if button in self.single_buttons:
                usable = free and len(accounts) == 1
            elif button in (self.launch_button, self.home_button):
                usable = free and not self.launching
            button.state(["!disabled" if usable else "disabled"])

    def selected_all(self) -> list[core.Account]:
        accounts = (self.store.get(int(item)) for item in self.tree.selection())
        return [account for account in accounts if account]

    def selected(self) -> core.Account | None:
        """The selected account, for actions that only make sense on one."""
        accounts = self.selected_all()
        return accounts[0] if len(accounts) == 1 else None

    def say(self, text: str) -> None:
        self.status.configure(text=text)

    def save(self) -> None:
        try:
            self.store.save()
        except OSError as error:
            messagebox.showerror(APP_NAME, f"Your changes could not be saved.\n\n{error}")

    # ---- background work -------------------------------------------------

    def run_task(self, work, done, failed) -> None:
        """Run work() off the UI thread, then done(result) or failed(error) back on it."""
        def runner():
            try:
                result = work()
            except core.AppError as error:
                self.results.put((failed, error))
            except Exception as error:  # show unexpected faults instead of hanging
                self.results.put((failed, core.AppError(f"Unexpected problem: {type(error).__name__}")))
            else:
                self.results.put((done, result))
        threading.Thread(target=runner, daemon=True).start()

    def _collect_garbage(self) -> None:
        gc.collect()
        self.root.after(10_000, self._collect_garbage)

    def _pump(self) -> None:
        try:
            while True:
                callback, value = self.results.get_nowait()
                callback(value)
        except queue.Empty:
            pass
        finally:
            self.root.after(50, self._pump)

    def _run_for(self, account: core.Account, work, done, on_error=None) -> None:
        """run_task for a saved account: blocks its buttons and keeps its cookie current."""
        client = core.RobloxClient(account.cookie)
        starting_cookie = account.cookie
        self.busy.add(account.user_id)
        self._update_buttons()

        def finish(error=None):
            self.busy.discard(account.user_id)
            # Skip if the account was re-added with another cookie in the meantime.
            if account.cookie == starting_cookie:
                account.cookie = client.cookie
                if error is None:
                    account.status = "Active"
                elif isinstance(error, (core.ExpiredCookie, core.NeedsBrowser, core.NeedsCode)):
                    account.status = "Expired"
            self.save()
            self.refresh()

        def succeeded(result):
            finish()
            done(result)

        def failed(error):
            finish(error)
            self.say(f"{account.display_name}: {error}")
            if on_error:
                on_error(error)

        def attempt():
            try:
                return work(client)
            except core.ExpiredCookie:
                if not account.password:
                    raise
                self.results.put((self.say, f"{account.display_name}'s cookie stopped working. "
                                  "Refreshing it from the saved password…"))
                _, new_cookie = core.password_login(account.username, account.password)
                client.cookie = new_cookie
                return work(client)  # the refreshed cookie retries the original action

        self.run_task(attempt, succeeded, failed)

    def _load_avatar(self, user_id: int) -> None:
        def done(png):
            if not png:
                return
            try:
                image = tk.PhotoImage(data=png)
            except tk.TclError:
                return
            self.avatars[user_id] = image
            if self.tree.exists(str(user_id)):
                self.tree.item(str(user_id), image=image)
        self.run_task(lambda: core.fetch_avatar(user_id), done, lambda _: None)

    # ---- actions ---------------------------------------------------------

    def import_combo(self, entries: list, report, when_done, code: str = "") -> None:
        """Add many accounts from parsed username:password:cookie lines, one after another."""
        entries = list(entries)
        total = len(entries)
        added = updated = 0
        problems: list[str] = []

        def nxt() -> None:
            nonlocal added, updated
            if not entries:
                if added or updated:
                    self.save()
                    self.refresh()
                report(f"Done. {added} added, {updated} updated"
                       + (f", {len(problems)} could not be added." if problems else "."),
                       problems, finished=True)
                when_done()
                return
            entry = entries.pop(0)
            label = entry["username"] or "a cookie"
            report(f"Importing {label} ({total - len(entries)} of {total})…", problems, finished=False)

            def work():
                person = cookie = None
                if entry["cookie"]:
                    try:
                        person, cookie = core.identify(entry["cookie"])
                    except core.ExpiredCookie:
                        person = None
                if person is None:
                    if entry["username"] and entry["password"]:
                        person, cookie = core.password_login(entry["username"], entry["password"], code)
                    else:
                        raise core.ExpiredCookie("the cookie did not work and there is no password "
                                                 "to sign in with")
                return person, cookie

            def done(result) -> None:
                nonlocal added, updated
                person, cookie = result
                account = core.Account(cookie=cookie, status="Active",
                                       password=entry["password"], **person)
                if self.store.upsert(account):
                    added += 1
                else:
                    updated += 1
                self._load_avatar(person["user_id"])
                nxt()

            def failed(error) -> None:
                problems.append(f"{label}: {error}")
                nxt()

            self.run_task(work, done, failed)

        nxt()

    def account_added(self, account: core.Account) -> None:
        is_new = self.store.upsert(account)
        self.save()
        self.search.set("")
        self.refresh()
        self.tree.selection_set(str(account.user_id))
        self.tree.see(str(account.user_id))
        self._load_avatar(account.user_id)
        self.say(f"Added {account.display_name}." if is_new
                 else f"{account.display_name} was already saved, so its cookie was updated.")

    def copy_cookie(self) -> None:
        account = self.selected()
        if not account:
            return
        dialog = PasswordDialog(
            self.root, self.store, "Copy cookie",
            f"Enter your password to copy the cookie for {account.display_name}. Anyone who "
            "has this cookie can use the account, so never send it to anyone.", "Copy cookie")
        self.root.wait_window(dialog)
        if not dialog.accepted:
            return
        try:
            core.copy_secret(account.cookie, self.root.winfo_id())
        except core.AppError as error:
            self.say(str(error))
            return
        self.copied = account.cookie
        if self.clear_timer:
            self.root.after_cancel(self.clear_timer)
        self.clear_timer = self.root.after(CLEAR_AFTER_SECONDS * 1000, self._clear_clipboard)
        self.say(f"Copied the cookie for {account.display_name}. "
                 f"The clipboard clears in {CLEAR_AFTER_SECONDS} seconds.")

    def change_password(self) -> None:
        dialog = PasswordDialog(
            self.root, self.store, "Change password",
            "You enter this to open the app and to copy a cookie. Do not reuse your Roblox "
            "password. It cannot be recovered if you forget it.", "Save password", new=True)
        self.root.wait_window(dialog)
        if dialog.accepted:
            self.say("Password changed.")
            self.save()

    def _clear_clipboard(self) -> None:
        self.clear_timer = None
        if self.copied is None:
            return
        try:
            if core.clear_secret(self.copied, self.root.winfo_id()):
                self.say("Cookie cleared from the clipboard.")
            self.copied = None
        except core.AppError:
            self.clear_timer = self.root.after(1000, self._clear_clipboard)

    def check_all(self) -> None:
        """Cookie health check: tests every saved account, one after another."""
        accounts = [a for a in self.store.accounts if a.user_id not in self.busy]
        if not accounts:
            self.say("There are no accounts to check." if not self.store.accounts
                     else "Wait for the accounts that are busy, then try again.")
            return
        self.check(accounts)

    def check(self, accounts: list[core.Account] | None = None, quiet: bool = False) -> None:
        accounts = list(accounts if accounts is not None else self.selected_all())
        if not accounts:
            return
        total = len(accounts)
        problems: list[str] = []
        expired: list[str] = []
        if not quiet:
            self.check_all_button.state(["disabled"])

        def next_account() -> None:
            if not accounts:
                if not quiet:
                    self.check_all_button.state(["!disabled"])
                if total > 1 and not quiet:
                    text = f"{total - len(problems) - len(expired)} of {total} cookies work."
                    if expired:
                        text += f" Expired: {', '.join(expired)}."
                    if problems:
                        text += f" Could not check: {', '.join(problems)}."
                    self.say(text)
                return
            account = accounts.pop(0)
            if self.store.get(account.user_id) is None or account.user_id in self.busy:
                problems.append(account.display_name)
                next_account()
                return
            if not quiet:
                self.say(f"Checking {account.display_name}" + (
                    f" ({total - len(accounts)} of {total})…" if total > 1 else "…"))

            def done(person):
                account.username = person["username"]
                account.display_name = person["display_name"]
                if person.get("robux") is not None:
                    account.robux = person["robux"]
                account.last_checked = time.time()
                self.save()
                self.refresh()
                if not quiet:
                    self.say(f"The cookie for {account.display_name} works.")
                self.root.after(300 if accounts else 0, next_account)

            def failed(error):
                account.last_checked = time.time()
                (expired if isinstance(error, (core.ExpiredCookie, core.NeedsBrowser,
                                               core.NeedsCode)) else problems).append(
                    account.display_name)
                if total > 1:
                    self.root.after(300, next_account)
                elif not quiet:
                    self.check_all_button.state(["!disabled"])

            def work(client):
                person = client.who_am_i()
                person["robux"] = client.robux(person["user_id"])
                return person

            self._run_for(account, work, done, failed)

        next_account()

    def refresh_expired(self) -> None:
        """Sign in again, from the saved password, for every Expired account that has one."""
        targets = [a for a in self.store.accounts
                   if a.status == "Expired" and a.password and a.user_id not in self.busy]
        if not targets:
            self.say("No expired accounts have a saved password to refresh from.")
            return
        total = len(targets)
        fixed = [0]
        problems: list[str] = []
        self.check_all_button.state(["disabled"])

        def nxt() -> None:
            if not targets:
                self.check_all_button.state(["!disabled"])
                self.save()
                self.refresh()
                self.say(f"Refreshed {fixed[0]} of {total} expired cookies."
                         + (f" Still stuck: {', '.join(problems)}." if problems else ""))
                return
            account = targets.pop(0)
            self.say(f"Signing in {account.display_name} again ({total - len(targets)} of {total})…")

            def done(result) -> None:
                person, cookie = result
                account.cookie = cookie
                account.username = person["username"]
                account.display_name = person["display_name"]
                account.status = "Active"
                account.last_checked = time.time()
                fixed[0] += 1
                self.save()
                self.refresh()
                self._load_avatar(account.user_id)
                self.root.after(300, nxt)

            def failed(error) -> None:
                problems.append(f"{account.display_name} ({error})")
                self.root.after(300, nxt)

            self.run_task(lambda: core.password_login(account.username, account.password),
                          done, failed)

        nxt()

    def open_security(self) -> None:
        webbrowser.open("https://www.roblox.com/my/account#!/security")
        self.say("Opened Roblox security settings in your browser. Sign in as the account you want "
                 "to protect, then turn on 2-step verification and use Log out of all other sessions.")

    def _keep_alive_timer(self) -> None:
        if (self.store.settings["keep_alive"] and not self.locked and not self.launching
                and not self.updating and not self.busy and self.store.accounts):
            # only refresh cookies that still work; dead ones are left for Refresh expired
            self.check([a for a in self.store.accounts if a.status != "Expired"], quiet=True)
        if self.root.winfo_exists():
            self.root.after(25 * 60 * 1000, self._keep_alive_timer)

    def apply_multi(self) -> None:
        if not self.store.settings["multi_roblox"]:
            self.multi.disable()
        elif not self.multi.enable():
            self.say("Multi Roblox is waiting. Use Close all Roblox in Settings, and close any other multi-Roblox tool.")

    def update_roblox(self, report=lambda text, finished: None) -> None:
        if self.updating:
            return
        self.updating = True

        def progress(text: str, finished: bool = False) -> None:
            self.say(text)
            report(text, finished)

        def finish(result) -> None:
            self.updating = False
            progress(str(result), True)

        progress("Checking for a Roblox update…")
        self.run_task(
            lambda: player.update(lambda text: self.results.put((progress, text))), finish, finish)

    # ---- favorites -------------------------------------------------------

    def _favorite_for(self, text: str) -> dict | None:
        text = text.strip()
        return next((f for f in self.store.favorites
                     if text in (f["link"], f"★ {f['name']}")), None)

    def _update_favorites(self) -> None:
        self.place_box.configure(values=[f"★ {f['name']}" for f in self.store.favorites])
        self._update_favorite_button()

    def _update_favorite_button(self) -> None:
        self.favorite_button.configure(
            text="Unsave" if self._favorite_for(self.place.get()) else "★ Save")

    def _pick_favorite(self) -> None:
        favorite = self._favorite_for(self.place.get())
        if favorite:
            self.place.set(favorite["link"])
            self.place_box.icursor("end")
            self.say(f"Picked {favorite['name']}. Select accounts and choose Launch game.")

    def toggle_favorite(self) -> None:
        favorite = self._favorite_for(self.place.get())
        if favorite:
            self.store.favorites.remove(favorite)
            self.save()
            self._update_favorites()
            self.say(f"Removed {favorite['name']} from favorites.")
            return
        link = self.place.get().strip()
        try:
            core.parse_game(link)
        except core.AppError as error:
            self.say("Paste a game link first, then choose Save. " + str(error))
            return
        name = simpledialog.askstring("Save favorite", "Name for this favorite:", parent=self.root)
        name = (name or "").strip()[:60]
        if not name:
            return
        if any(f["name"].lower() == name.lower() for f in self.store.favorites):
            self.say(f"You already have a favorite called {name}. Pick another name.")
            return
        self.store.favorites.append({"name": name, "link": link})
        self.save()
        self._update_favorites()
        self.say(f"Saved {name}. Pick it from the list next to the game box.")

    # ---- app updates -----------------------------------------------------

    def check_app_update(self) -> None:
        if not UPDATE_REPO:
            return

        def done(found) -> None:
            if not found:
                return
            version, self.update_page = found
            self.app_update_button.configure(text=f"Get v{version}")
            self.app_update_button.pack(side="left", padx=(16, 0), before=self.group_filter)
            self.search_label.pack_forget()  # makes room in a narrow window
            self.say(f"Version {version} of the account manager is out. You have {APP_VERSION}.")
        self.run_task(lambda: core.check_for_app_update(UPDATE_REPO, APP_VERSION), done, lambda _: None)

    def get_app_update(self) -> None:
        if self.update_page:
            webbrowser.open(self.update_page)
            self.say("Download the new zip from the page that opened, close this app, then unzip it "
                     "over this folder. Your accounts are kept.")

    def open_home(self) -> None:
        self._open_roblox(None)

    def launch(self) -> None:
        self._pick_favorite()
        try:
            game = core.parse_game(self.place.get())
        except core.AppError as error:
            self.say(str(error))
            return
        self.store.last_place = self.place.get().strip()
        self._open_roblox(game)

    def _open_roblox(self, game: core.Game | None, accounts: list | None = None) -> None:
        accounts = list(accounts) if accounts else self.selected_all()
        if not accounts:
            self.say("Select an account first.")
            return
        if self.launching or any(a.user_id in self.busy for a in accounts):
            return
        if self.updating:
            self.say("Roblox is updating. Try again when it finishes.")
            return
        multi = self.store.settings["multi_roblox"]
        multi_ready = not multi or self.multi.enable()
        total = len(accounts)
        if total > 1 and not (multi and multi_ready):
            self.say("To launch several accounts, turn on Multi Roblox in Settings." if not multi else
                     "Multi Roblox is not ready. Use Close all Roblox in Settings first.")
            return
        self.launching = True
        problems: list[str] = []
        track = game is not None and self.rejoin.get()

        def work(client):
            place_id, link_code = (game.place_id, game.link_code) if game else (None, "")
            follow = None
            if game and game.share_code:
                place_id, link_code = client.resolve_share_link(game.share_code)
            if game and (game.follow_user_id or game.follow_name):
                follow, name = client.find_player(game)
                self.results.put((self.say, f"Joining {name}…"))
            if multi:
                player.prepare_for_multi(lambda text: self.results.put((self.say, text)))
            before = player.roblox_pids() if track else None
            return core.build_launch_uri(client.login_ticket(), place_id, link_code, follow), before

        def finish(text: str) -> None:
            self.launching = False
            self._update_buttons()
            self.say(text)

        def next_account() -> None:
            if not accounts:
                finish(f"Opened {total - len(problems)} of {total} accounts." + (
                    f" Not opened: {', '.join(problems)}." if problems else ""))
                return
            account = accounts[0]
            if self.store.get(account.user_id) is None:  # removed while waiting its turn
                accounts.pop(0)
                problems.append(account.display_name)
                next_account()
                return
            if account.user_id in self.busy:
                self.root.after(500, next_account)
                return
            accounts.pop(0)
            count = f" ({total - len(accounts)} of {total})" if total > 1 else ""
            self.say(f"Launching as {account.display_name}{count}…")

            def done(result):
                link, before = result
                try:
                    player.open_link(link, self.store.settings["launcher"])
                except core.AppError as error:
                    finish(str(error))
                    return
                if before is not None:
                    self._find_new_window(account.user_id, game, before)
                account.last_played = time.time()
                self.save()
                self.refresh()
                message = f"Roblox is opening as {account.display_name}{count}."
                if total == 1:
                    finish(message + ("" if multi_ready else
                                      " Multi Roblox is off until you close every Roblox window."))
                elif accounts:
                    self.say(message + " The next one starts in a few seconds.")
                    self.root.after(LAUNCH_GAP_SECONDS * 1000, next_account)
                else:
                    next_account()

            def failed(error):
                if total > 1 and isinstance(error, core.ExpiredCookie):
                    problems.append(account.display_name)
                    next_account()  # the other accounts can still open
                else:
                    finish(f"{account.display_name}: {error}")

            self._run_for(account, work, done, failed)

        self._update_buttons()
        next_account()

    # ---- themes ----------------------------------------------------------

    def apply_theme(self) -> None:
        set_theme(self.store.settings["theme"])
        apply_style(self.root, self.scale)
        self.holder.configure(bg=SURFACE)
        self.tree.tag_configure("expired", foreground=BAD)
        dark_title_bar(self.root)
        for box in (self.place_box, self.group_filter):  # their lists may already exist
            try:
                listbox = self.root.tk.eval(f"ttk::combobox::PopdownWindow {box}") + ".f.l"
                self.root.tk.call(listbox, "configure", "-background", SURFACE, "-foreground", TEXT,
                                  "-selectbackground", SELECTED, "-selectforeground", SELECTED_TEXT)
            except tk.TclError:
                pass

    # ---- groups ----------------------------------------------------------

    def _current_group(self) -> str | None:
        value = self.group_filter.get()
        return None if value in ("", "All accounts") else value

    def _pick_group(self) -> None:
        self.refresh()
        if self._current_group():
            self.tree.selection_set(self.tree.get_children())
            self.say(f"Showing {self._current_group()}. All {len(self.tree.get_children())} are selected.")

    def set_group(self) -> None:
        accounts = self.selected_all()
        if not accounts:
            return
        groups = sorted({a.group for a in self.store.accounts if a.group}, key=str.lower)
        hint = f"\nYour groups: {', '.join(groups)}" if groups else ""
        name = simpledialog.askstring(
            "Set group", f"Group for {len(accounts)} account{'s' if len(accounts) > 1 else ''}. "
            f"Leave it empty to remove the group.{hint}",
            initialvalue=accounts[0].group if len(accounts) == 1 else "", parent=self.root)
        if name is None:
            return
        name = name.strip()[:30]
        match = next((g for g in groups if g.lower() == name.lower()), name)  # reuse existing spelling
        for account in accounts:
            account.group = match
        self.save()
        self.refresh()
        self.say(f"Put {len(accounts)} in {match}." if match else "Removed from the group.")

    # ---- drag to reorder -------------------------------------------------

    def _drag_start(self, event) -> None:
        self.dragged = False
        self.drag_item = None if event.state & 0x0005 else (self.tree.identify_row(event.y) or None)

    def _drag_move(self, event):
        if not self.drag_item:
            return None
        target = self.tree.identify_row(event.y)
        if target and target != self.drag_item:
            if self.search.get().strip() or self._current_group():
                self.say("Clear the search and show All accounts to change the order.")
                self.drag_item = None
                return "break"
            self.tree.move(self.drag_item, "", self.tree.index(target))
            self.dragged = True
        return "break"  # dragging moves the account instead of selecting a range

    def _drag_end(self, _event) -> None:
        if self.dragged:
            order = {int(item): i for i, item in enumerate(self.tree.get_children())}
            self.store.accounts.sort(key=lambda a: order.get(a.user_id, len(order)))
            self.save()
            self.say("New order saved.")
        self.drag_item, self.dragged = None, False

    # ---- auto-rejoin -----------------------------------------------------

    def _rejoin_changed(self) -> None:
        if self.rejoin.get():
            self.say("Auto-rejoin is on for games you launch from now on. If one of those Roblox "
                     "windows closes or crashes, that account joins the same game again.")
        else:
            self.watched.clear()
            self.pending_rejoin.clear()
            self.say("Auto-rejoin is off.")

    def _find_new_window(self, user_id: int, game: core.Game, before: set, tries: int = 20) -> None:
        """Remember which new Roblox process belongs to this launch."""
        def done(pids: set) -> None:
            new = pids - before - set(self.watched)
            if new:
                self.watched[min(new)] = (user_id, game)
            elif tries > 1 and self.rejoin.get():
                self.root.after(3000, lambda: self._find_new_window(user_id, game, before, tries - 1))
        self.run_task(player.roblox_pids, done, lambda _: None)

    def _watch(self) -> None:
        def done(pids: set) -> None:
            for pid, (user_id, game) in list(self.watched.items()):
                if pid not in pids:
                    del self.watched[pid]
                    if self.rejoin.get():
                        self.pending_rejoin.append((user_id, game))
            self._next_rejoin()
            self.root.after(10000, self._watch)

        if self.watched or self.pending_rejoin:
            self.run_task(player.roblox_pids, done, lambda _: self.root.after(10000, self._watch))
        else:
            self.root.after(10000, self._watch)

    def _next_rejoin(self) -> None:
        if not self.pending_rejoin or self.launching or self.updating or self.locked:
            return  # tried again on the next tick
        user_id, game = self.pending_rejoin.pop(0)
        account = self.store.get(user_id)
        if account is None or not self.rejoin.get():
            return
        recent = [t for t in self.rejoins.get(user_id, []) if time.time() - t < 3600]
        if len(recent) >= 5:
            self.say(f"{account.display_name} closed 5 times this hour, so auto-rejoin stopped for it.")
            return
        self.rejoins[user_id] = recent + [time.time()]
        self.say(f"{account.display_name}'s Roblox closed. Rejoining…")
        self._open_roblox(game, [account])

    def edit_note(self) -> None:
        account = self.selected()
        if not account:
            return
        note = simpledialog.askstring("Edit note", f"Note for {account.display_name}:",
                                      initialvalue=account.note, parent=self.root)
        if note is not None:
            account.note = note.strip()
            self.save()
            self.refresh()

    def remove(self) -> None:
        accounts = self.selected_all()
        if not accounts:
            return
        one = len(accounts) == 1
        who = (f"{accounts[0].display_name} (@{accounts[0].username})" if one
               else f"these {len(accounts)} accounts")
        names = "" if one else "\n".join(f"@{a.username}" for a in accounts[:10]) + (
            f"\nand {len(accounts) - 10} more" if len(accounts) > 10 else "") + "\n\n"
        if messagebox.askyesno(
                "Remove account" if one else "Remove accounts",
                f"Remove {who} from this app?\n\n{names}"
                "The saved cookies are deleted from this PC. The Roblox accounts themselves are not "
                "affected, and the cookies keep working until you log out.",
                icon="warning", default="no", parent=self.root):
            for account in accounts:
                self.store.remove(account.user_id)
                self.avatars.pop(account.user_id, None)
            self.save()
            self.refresh()
            self.say(f"Removed {accounts[0].display_name}." if one else f"Removed {len(accounts)} accounts.")

    # ---- auto-lock -------------------------------------------------------

    def _active(self, _=None) -> None:
        self.last_activity = time.monotonic()

    def _lock_timer(self) -> None:
        minutes = self.store.settings["auto_lock_minutes"]
        if minutes and not self.locked and time.monotonic() - self.last_activity > minutes * 60:
            self.lock()
        if self.root.winfo_exists():
            self.root.after(5000, self._lock_timer)

    def lock(self) -> None:
        """Hide everything until the password is entered. Cancel closes the app."""
        if self.locked:
            return
        self.locked = True
        if self.copied is not None:
            self._clear_clipboard()
        for window in self.root.winfo_children():
            if isinstance(window, tk.Toplevel):
                window.destroy()
        self.root.withdraw()
        self.say("Locked.")
        while True:
            dialog = PasswordDialog(
                self.root, self.store, "Locked",
                f"{APP_NAME} is locked. Enter your password to open it. Cancel closes the app.",
                "Unlock")
            dialog.protocol("WM_DELETE_WINDOW", dialog.destroy)
            self.root.wait_window(dialog)
            if dialog.accepted:
                break
            if not self.root.winfo_exists():
                return
            self.close()
            return
        self.locked = False
        self._active()
        self.root.deiconify()
        self.say("Unlocked.")

    def close(self) -> None:
        if self.copied is not None:
            try:
                core.clear_secret(self.copied, self.root.winfo_id())
            except core.AppError:
                pass
        self.save()
        self.root.destroy()


def main() -> None:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        pass
    # Gives the app its own taskbar button instead of sharing Python's.
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("RobloxAccountManager")
    root = tk.Tk()
    root.withdraw()
    try:
        root.iconbitmap(default=str(Path(__file__).with_name("icon.ico")))
    except tk.TclError:
        pass  # a missing icon should not stop the app

    # Two copies open at once would overwrite each other's saved accounts.
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    main.lock = kernel32.CreateMutexW(None, False, "RobloxAccountManagerSingleInstance")
    if ctypes.get_last_error() == 183:
        messagebox.showinfo(APP_NAME, "The account manager is already open.")
        return

    store = core.Store(core.default_data_file())
    set_theme("system")  # the real choice is saved encrypted, so it is read after unlocking
    apply_style(root, root.winfo_fpixels("1i") / 96)
    try:
        if not unlock(root, store):
            return
    except (core.AppError, OSError) as error:
        messagebox.showerror(APP_NAME, str(error))
        return
    App(root, store)
    root.deiconify()
    root.mainloop()


if __name__ == "__main__":
    main()
