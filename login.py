"""Log in on Roblox's own page, in a private browser window with a throwaway profile.

The username and password go straight to roblox.com. This app only reads the Roblox
login cookie afterwards, over a private pipe to the browser window it opened itself.
"""
from __future__ import annotations

import atexit
import json
import msvcrt
import os
import queue
import shutil
import subprocess
import tempfile
import threading
import time
import winreg
from pathlib import Path

import core

LOGIN_URL = "https://www.roblox.com/login"
_PREFIX = "roblox-login-"
_active: dict[threading.Event, threading.Thread] = {}


class Cancelled(core.AppError):
    pass


def find_browser() -> str:
    for name in ("msedge.exe", "chrome.exe"):
        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                path = winreg.QueryValue(
                    root, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{name}").strip('"')
            except OSError:
                continue
            if Path(path).is_file():
                return path
    raise core.AppError("Logging in needs Microsoft Edge or Google Chrome. You can paste a cookie instead.")


class Browser:
    def __init__(self, url: str):
        program = find_browser()
        self.profile = Path(tempfile.mkdtemp(prefix=_PREFIX))
        browser_in, our_out = os.pipe()
        our_in, browser_out = os.pipe()
        handles = [msvcrt.get_osfhandle(fd) for fd in (browser_in, browser_out)]
        for handle in handles:
            os.set_handle_inheritable(handle, True)
        startup = subprocess.STARTUPINFO()
        startup.lpAttributeList = {"handle_list": handles}
        private = "--inprivate" if program.lower().endswith("msedge.exe") else "--incognito"
        try:
            self.process = subprocess.Popen([
                program, f"--user-data-dir={self.profile}", private, "--no-first-run",
                "--no-default-browser-check", "--window-size=520,760", "--remote-debugging-pipe",
                f"--remote-debugging-io-pipes={handles[0]},{handles[1]}", f"--app={url}",
            ], startupinfo=startup, close_fds=True)
        except OSError as error:
            os.close(our_out)
            os.close(our_in)
            shutil.rmtree(self.profile, ignore_errors=True)
            raise core.AppError("The login window could not be opened.") from error
        finally:
            os.close(browser_in)
            os.close(browser_out)
        self.out = our_out
        self.replies: queue.Queue = queue.Queue()
        self.next_id = 0
        threading.Thread(target=self._read, args=(our_in,), daemon=True).start()

    def _read(self, source: int) -> None:
        buffer = b""
        with os.fdopen(source, "rb", buffering=0) as stream:
            while chunk := stream.read(65536):
                *messages, buffer = (buffer + chunk).split(b"\0")
                for message in messages:
                    self.replies.put(json.loads(message))
        self.replies.put(None)  # the window was closed

    def call(self, method: str, session: str | None = None, **params) -> dict:
        self.next_id += 1
        message = {"id": self.next_id, "method": method, "params": params}
        if session:
            message["sessionId"] = session
        try:
            os.write(self.out, json.dumps(message).encode() + b"\0")
            deadline = time.monotonic() + 20
            while True:
                reply = self.replies.get(timeout=max(0.01, deadline - time.monotonic()))
                if reply is None:
                    self.replies.put(None)
                    raise Cancelled("The login window was closed before you logged in.")
                if reply.get("id") == self.next_id:
                    return reply.get("result", {})
        except OSError as error:
            raise Cancelled("The login window was closed before you logged in.") from error
        except queue.Empty as error:
            raise core.AppError("The login window stopped responding. Try again.") from error

    def page(self) -> str | None:
        for target in self.call("Target.getTargets").get("targetInfos", []):
            if target["type"] == "page":
                return self.call("Target.attachToTarget", targetId=target["targetId"],
                                 flatten=True).get("sessionId")
        return None

    def roblox_cookie(self, session: str) -> str | None:
        found = self.call("Network.getCookies", session, urls=["https://www.roblox.com/"])
        for cookie in found.get("cookies", []):
            if cookie["name"] == core.COOKIE_NAME and cookie["domain"].lstrip(".").endswith("roblox.com"):
                return cookie["value"]
        return None

    def close(self) -> None:
        try:
            self.call("Browser.close")
        except core.AppError:
            pass
        os.close(self.out)
        try:
            self.process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.process.kill()
        for _ in range(20):  # the browser lets go of its files a moment after closing
            shutil.rmtree(self.profile, ignore_errors=True)
            if not self.profile.exists():
                return
            time.sleep(0.25)


def _remove_leftovers() -> None:
    """Delete profiles left by a crash, so no login stays on disk."""
    for folder in Path(tempfile.gettempdir()).glob(_PREFIX + "*"):
        shutil.rmtree(folder, ignore_errors=True)


def log_in(cancel: threading.Event) -> tuple[dict, str]:
    """Wait for the user to log in. Returns (who they are, their cookie)."""
    _remove_leftovers()
    _active[cancel] = threading.current_thread()
    try:
        browser = Browser(LOGIN_URL)
        try:
            session, last = None, None
            while True:
                if cancel.wait(0.7):
                    raise Cancelled("Login cancelled.")
                session = session or browser.page()
                value = browser.roblox_cookie(session) if session else None
                if not value or value == last:
                    continue
                last = value
                try:
                    client = core.RobloxClient(core.clean_cookie(value))
                    return client.who_am_i(), client.cookie
                except core.ExpiredCookie:
                    continue  # not a finished login yet
        finally:
            browser.close()
    finally:
        _active.pop(cancel, None)


@atexit.register
def stop_all() -> None:
    for cancel, thread in list(_active.items()):
        cancel.set()
        thread.join(timeout=15)
