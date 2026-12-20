"""Encrypted storage, clipboard handling and Roblox web calls. No UI code here."""
from __future__ import annotations

import ctypes
import hashlib
import hmac
import json
import os
import random
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from ctypes import wintypes
from dataclasses import asdict, dataclass, field
from pathlib import Path

COOKIE_NAME = ".ROBLOSECURITY"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AccountManager/1.0"
TIMEOUT = 15


class AppError(Exception):
    """Something went wrong; the message is safe to show to the user."""


class NeedsBrowser(AppError):
    """Roblox will only refresh this from a real login window (captcha or 2-step)."""


class NeedsCode(AppError):
    """Roblox wants this account's 2-step code to finish signing in."""

    def __init__(self, message: str, username: str = "", user_id: int = 0,
                 ticket: str = "", media: str = "Authenticator"):
        super().__init__(message)
        self.username, self.user_id, self.ticket, self.media = username, user_id, ticket, media


class ExpiredCookie(AppError):
    """Roblox no longer accepts this cookie."""


# --------------------------------------------------------------------------
# Windows encryption (DPAPI): only this Windows user on this PC can decrypt.
# --------------------------------------------------------------------------

class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


_crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_user32 = ctypes.WinDLL("user32", use_last_error=True)

_crypt_args = [
    ctypes.POINTER(_Blob), ctypes.c_void_p, ctypes.POINTER(_Blob),
    ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_Blob),
]
for _fn in (_crypt32.CryptProtectData, _crypt32.CryptUnprotectData):
    _fn.argtypes = _crypt_args
    _fn.restype = wintypes.BOOL
_kernel32.LocalFree.argtypes = [ctypes.c_void_p]
_kernel32.LocalFree.restype = ctypes.c_void_p

_ENTROPY = b"roblox-account-manager-v1"
_UI_FORBIDDEN = 0x1


def _dpapi(function, data: bytes, key: bytes) -> bytes:
    data_buffer = ctypes.create_string_buffer(data, len(data))
    extra = _ENTROPY + key  # Windows mixes this in, so the same key is needed to decrypt
    salt_buffer = ctypes.create_string_buffer(extra, len(extra))
    source = _Blob(len(data), ctypes.cast(data_buffer, ctypes.POINTER(ctypes.c_char)))
    salt = _Blob(len(extra), ctypes.cast(salt_buffer, ctypes.POINTER(ctypes.c_char)))
    result = _Blob()
    if not function(ctypes.byref(source), None, ctypes.byref(salt), None, None,
                    _UI_FORBIDDEN, ctypes.byref(result)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(result.pbData, result.cbData)
    finally:
        _kernel32.LocalFree(result.pbData)


def encrypt(data: bytes, key: bytes = b"") -> bytes:
    return _dpapi(_crypt32.CryptProtectData, data, key)


def decrypt(data: bytes, key: bytes = b"") -> bytes:
    return _dpapi(_crypt32.CryptUnprotectData, data, key)


# --------------------------------------------------------------------------
# Account storage
# --------------------------------------------------------------------------

@dataclass
class Account:
    user_id: int
    username: str
    display_name: str
    cookie: str = field(repr=False)  # keep it out of tracebacks and logs
    note: str = ""
    status: str = "Not checked"
    robux: int | None = None  # from the last check
    last_played: float = 0  # when the app last launched it (seconds since 1970)
    group: str = ""
    password: str = field(default="", repr=False)  # only set if you chose to save it
    last_checked: float = 0  # when its cookie was last confirmed or refreshed


def default_data_file() -> Path:
    override = os.environ.get("ACCOUNT_MANAGER_DATA")
    if override:
        return Path(override)
    return Path.home() / ".roblox-account-manager" / "accounts.dat"


_MAGIC = b"RBXAM2\0\0"  # marks a file that is locked with a password
_SALT_SIZE = 16
DEFAULT_SETTINGS = {"multi_roblox": False, "launcher": "", "auto_update": False,
                    "auto_lock_minutes": 10, "theme": "dark",
                    "keep_alive": False, "check_on_start": False}


def _hash_password(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1)


def _write_file(target: Path, blob: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    # Write beside the real file, then swap, so a crash cannot leave half a file.
    temporary = target.with_name(target.name + ".tmp")
    temporary.write_bytes(blob)
    os.replace(temporary, target)


# Backups that open on any PC. Python has no built-in AES, so this uses HMAC-SHA256 as a
# keystream (counter mode) with a separate HMAC-SHA256 tag over everything (encrypt-then-MAC).
# The key comes from the password through a slow scrypt, so guessing passwords is costly.
_PORTABLE = b"RBXAMB1\0"


def _portable_keys(password: str, salt: bytes) -> tuple[bytes, bytes]:
    key = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**17, r=8, p=1,
                         maxmem=256 * 1024 * 1024, dklen=64)
    return key[:32], key[32:]


def _keystream_xor(key: bytes, nonce: bytes, data: bytes) -> bytes:
    out = bytearray()
    for block in range(0, len(data), 32):
        pad = hmac.new(key, nonce + (block // 32).to_bytes(8, "big"), "sha256").digest()
        out += bytes(a ^ b for a, b in zip(data[block:block + 32], pad))
    return bytes(out)


def portable_encrypt(data: bytes, password: str) -> bytes:
    salt, nonce = os.urandom(16), os.urandom(16)
    cipher_key, mac_key = _portable_keys(password, salt)
    body = _PORTABLE + salt + nonce + _keystream_xor(cipher_key, nonce, data)
    return body + hmac.new(mac_key, body, "sha256").digest()


def portable_decrypt(blob: bytes, password: str) -> bytes | None:
    """The data, or None if the password is wrong or the file was changed."""
    if not blob.startswith(_PORTABLE) or len(blob) < len(_PORTABLE) + 64:
        raise AppError("This is not a backup from this app.")
    salt = blob[len(_PORTABLE):len(_PORTABLE) + 16]
    nonce = blob[len(_PORTABLE) + 16:len(_PORTABLE) + 32]
    body, tag = blob[:-32], blob[-32:]
    cipher_key, mac_key = _portable_keys(password, salt)
    if not hmac.compare_digest(hmac.new(mac_key, body, "sha256").digest(), tag):
        return None
    return _keystream_xor(cipher_key, nonce, body[len(_PORTABLE) + 32:])


def open_backup(path: Path, password: str) -> "Store | None":
    """Read any backup: portable ones, or older ones tied to this PC. None if the password is wrong."""
    path = Path(path)
    try:
        raw = path.read_bytes()
    except OSError as error:
        raise AppError(f"The backup could not be read. {error}") from error
    backup = Store(path)
    if raw.startswith(_PORTABLE):
        data = portable_decrypt(raw, password)
        if data is None:
            return None
        backup._read(data)
    elif raw.startswith(_MAGIC):
        if not backup.unlock(password):
            return None
    else:
        backup.load()
    return backup


class Store:
    """The account list, saved to one encrypted file."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.accounts: list[Account] = []
        self.last_place = ""
        self.favorites: list[dict] = []  # {"name": ..., "link": ...}
        self.settings = dict(DEFAULT_SETTINGS)
        self.password: dict | None = None  # salt and hash only, never the password
        self._salt = b""
        self._key: bytes | None = None  # unlocks the file; kept in memory only

    @property
    def locked(self) -> bool:
        """True if the saved file needs the password before it can be read."""
        try:
            with self.path.open("rb") as file:
                return file.read(len(_MAGIC)) == _MAGIC
        except FileNotFoundError:
            return False
        except OSError as error:
            raise self._unreadable() from error

    def _unreadable(self) -> AppError:
        return AppError(
            "Your saved accounts could not be opened. The file may be damaged, or it "
            "was made by another Windows user or PC.\n\n"
            f"It has not been changed:\n{self.path}")

    def load(self) -> None:
        """Read a file saved before the app had an opening password, if there is one."""
        if self.path.exists():
            try:
                self._read(decrypt(self.path.read_bytes()))
            except OSError as error:
                raise self._unreadable() from error

    def unlock(self, password: str) -> bool:
        """Open the password-locked file. False if Windows could not decrypt it with this."""
        try:
            raw = self.path.read_bytes()
        except OSError as error:
            raise self._unreadable() from error
        start = len(_MAGIC) + _SALT_SIZE
        salt = raw[len(_MAGIC):start]
        key = _hash_password(password, salt)
        try:
            data = decrypt(raw[start:], key)
        except OSError:
            return False
        self._read(data)
        self._salt, self._key = salt, key
        return True

    def _read(self, data: bytes) -> None:
        try:
            content = json.loads(data)
            accounts = [Account(**item) for item in content["accounts"]]
        except (ValueError, KeyError, TypeError) as error:
            raise self._unreadable() from error
        for account in accounts:
            account.status = "Not checked"
        self.accounts = accounts
        self.last_place = content.get("last_place", "")
        self.favorites = [
            {"name": str(f["name"]), "link": str(f["link"])} for f in content.get("favorites", [])
            if isinstance(f, dict) and f.get("name") and f.get("link")]
        self.settings = {**DEFAULT_SETTINGS, **content.get("settings", {})}
        self.password = content.get("password")

    def save(self) -> None:
        self._write(self.path)

    def backup(self, destination: Path, password: str) -> None:
        """Save a copy that opens on any PC with this password, and nothing else."""
        destination = Path(destination)
        if destination.resolve() == self.path.resolve():
            raise AppError("Choose a different place from the app's own file.")
        if not self.check_password(password):
            raise AppError("That password is not right.")
        _write_file(destination, portable_encrypt(self._payload(), password))

    def _payload(self) -> bytes:
        return json.dumps({
            "version": 2,
            "last_place": self.last_place,
            "favorites": self.favorites,
            "settings": self.settings,
            "password": self.password,
            "accounts": [asdict(account) for account in self.accounts],
        }).encode("utf-8")

    def _write(self, target: Path) -> None:
        if self._key is None:
            raise AppError("Set a password before saving.")
        _write_file(target, _MAGIC + self._salt + encrypt(self._payload(), self._key))

    def merge(self, accounts: list[Account], favorites: list[dict] = ()) -> tuple[int, int]:
        """Add restored accounts and favorites. Returns (accounts new, accounts updated)."""
        links = {f["link"] for f in self.favorites}
        self.favorites += [f for f in favorites if f["link"] not in links]
        added = updated = 0
        for account in accounts:
            if self.upsert(account):
                added += 1
            else:
                updated += 1
        return added, updated


    def set_password(self, password: str) -> None:
        if len(password) < 8:
            raise AppError("Use at least 8 characters.")
        self.use_password(password)
        salt = os.urandom(16)
        self.password = {"salt": salt.hex(), "hash": _hash_password(password, salt).hex()}

    def use_password(self, password: str) -> None:
        """Lock the file with this password from the next save on."""
        self._salt = os.urandom(_SALT_SIZE)
        self._key = _hash_password(password, self._salt)

    def check_password(self, password: str) -> bool:
        if not self.password:
            return False
        actual = _hash_password(password, bytes.fromhex(self.password["salt"]))
        return hmac.compare_digest(actual, bytes.fromhex(self.password["hash"]))

    def get(self, user_id: int) -> Account | None:
        return next((a for a in self.accounts if a.user_id == user_id), None)

    def upsert(self, account: Account) -> bool:
        """Add an account, or refresh it if it is already saved. True if it was new."""
        existing = self.get(account.user_id)
        if existing is None:
            self.accounts.append(account)
            return True
        existing.username = account.username
        existing.display_name = account.display_name
        existing.cookie = account.cookie
        existing.status = account.status
        if account.password:
            existing.password = account.password
        if account.note:
            existing.note = account.note
        return False

    def remove(self, user_id: int) -> None:
        self.accounts = [a for a in self.accounts if a.user_id != user_id]


# --------------------------------------------------------------------------
# Roblox web calls
# --------------------------------------------------------------------------

_WARNING = ("_|WARNING:-DO-NOT-SHARE-THIS.--Sharing-this-will-allow-someone-to-log-in-as-you-"
            "and-to-steal-your-ROBUX-and-items.|_")
_INCOMPLETE = ("That does not look like a full .ROBLOSECURITY cookie. Copy the whole value, "
               "including the warning text at the start.")


def clean_cookie(text: str) -> str:
    """Pick the cookie value out of whatever was pasted around it."""
    text = text.strip()
    if "%7c" in text.lower():  # some browsers copy it URL-encoded
        text = urllib.parse.unquote(text)
    if not text:
        raise AppError("Paste a cookie first.")
    match = re.search(r"_\|WARNING:[^|\s;]*\|_[\w.~+/=%-]+", text)
    if match:
        value = match.group()
        if text[match.end():match.end() + 1].isspace():
            raise AppError("That cookie has a space or line break in it. Copy it again as one piece.")
    else:
        named = re.search(r"\.ROBLOSECURITY[\s=:\"']+([^\s;\"']+)", text, re.I)
        value = named.group(1) if named else text.strip("\"'; \t")
    if len(value) < 100 or not re.fullmatch(r"[\x21-\x3a\x3c-\x7e]+", value):
        raise AppError(_INCOMPLETE)
    return value


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    # Following a redirect would resend the cookie to wherever it points.
    def redirect_request(self, *args, **kwargs):
        return None


_opener = urllib.request.build_opener(_NoRedirect)


def _send(method: str, url: str, headers: dict | None = None, body: bytes | None = None):
    """Return (status, headers, body). HTTP error codes are returned, not raised."""
    request = urllib.request.Request(url, data=body, method=method)
    request.add_header("User-Agent", USER_AGENT)
    for name, value in (headers or {}).items():
        request.add_header(name, value)
    try:
        with _opener.open(request, timeout=TIMEOUT) as response:
            return response.status, response.headers, response.read()
    except urllib.error.HTTPError as error:
        with error:
            return error.code, error.headers, error.read()
    except OSError as error:
        raise AppError("Could not reach Roblox. Check your internet connection.") from error


def _version(text: str) -> tuple[int, ...]:
    numbers = re.findall(r"\d+", text)
    return tuple(int(n) for n in numbers[:4])


def check_for_app_update(repo: str, current: str) -> tuple[str, str] | None:
    """(new version, its download page) if GitHub has a newer release, else None.

    Only reads the release page. Nothing is downloaded or run automatically."""
    if not re.fullmatch(r"[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}", repo):
        return None
    status, _, reply = _send("GET", f"https://api.github.com/repos/{repo}/releases/latest",
                             {"Accept": "application/vnd.github+json"})
    if status != 200:
        return None
    try:
        data = json.loads(reply)
        tag, page = str(data["tag_name"]), str(data["html_url"])
    except (ValueError, KeyError, TypeError):
        return None
    if not page.lower().startswith(f"https://github.com/{repo.lower()}/releases/"):
        return None
    if not _version(tag) or _version(tag) <= _version(current):
        return None
    return tag.lstrip("vV"), page


class RobloxClient:
    """Makes requests as one account. Roblox may replace the cookie, so re-read .cookie after."""

    def __init__(self, cookie: str):
        self.cookie = cookie

    def _call(self, method: str, url: str, headers: dict | None = None, body: bytes | None = None):
        parts = urllib.parse.urlsplit(url)
        if parts.scheme != "https" or not (parts.hostname or "").endswith(".roblox.com"):
            raise AppError("Refused to send a cookie anywhere except roblox.com.")
        all_headers = {"Cookie": f"{COOKIE_NAME}={self.cookie}", **(headers or {})}
        status, reply_headers, reply = _send(method, url, all_headers, body)
        self._take_new_cookie(reply_headers)
        if status == 401:
            raise ExpiredCookie("Roblox says this cookie is logged out. It was signed out, or "
                                "replaced when someone signed in to the account.")
        if status == 429:
            raise AppError("Roblox is limiting requests. Wait a minute and try again.")
        return status, reply_headers, reply

    def _take_new_cookie(self, headers) -> None:
        for line in headers.get_all("Set-Cookie") or []:
            if line.lower().startswith(COOKIE_NAME.lower() + "="):
                try:
                    self.cookie = clean_cookie(line.split(";", 1)[0])
                except AppError:
                    pass  # an empty value just means "logged out"; keep what we have

    def who_am_i(self) -> dict:
        status, _, reply = self._call("GET", "https://users.roblox.com/v1/users/authenticated")
        if status == 403:
            raise AppError("Roblox blocked the check (403). It may be protecting the account or "
                           "rate-limiting; wait a minute and try again.")
        if status != 200:
            raise AppError(f"Roblox gave an answer this app did not expect (code {status}).")
        try:
            data = json.loads(reply)
            return {
                "user_id": int(data["id"]),
                "username": str(data["name"]),
                "display_name": str(data["displayName"]),
            }
        except (ValueError, KeyError, TypeError) as error:
            raise AppError("Roblox returned an answer this app does not understand.") from error

    def resolve_share_link(self, code: str) -> tuple[int, str]:
        """Turn a roblox.com/share?code=... server link into (place ID, private server code)."""
        url = "https://apis.roblox.com/sharelinks/v1/resolve-link"
        headers = {"Content-Type": "application/json", "Referer": "https://www.roblox.com/",
                   "Origin": "https://www.roblox.com"}
        body = json.dumps({"linkId": code, "linkType": "Server"}).encode()
        status, reply_headers, reply = self._call("POST", url, headers, body)
        token = reply_headers.get("x-csrf-token")
        if status == 403 and token:
            headers["X-CSRF-TOKEN"] = token
            status, _, reply = self._call("POST", url, headers, body)
        try:
            data = json.loads(reply)["privateServerInviteData"]
            if status == 200 and data.get("status", "Valid") == "Valid":
                return int(data["placeId"]), str(data["linkCode"])
        except (ValueError, KeyError, TypeError):
            pass
        raise AppError("Roblox did not accept this private server link. It may have expired, "
                       "or this account may not be allowed to join it.")

    def _post_json(self, url: str, payload: dict):
        headers = {"Content-Type": "application/json", "Referer": "https://www.roblox.com/",
                   "Origin": "https://www.roblox.com"}
        body = json.dumps(payload).encode()
        status, reply_headers, reply = self._call("POST", url, headers, body)
        token = reply_headers.get("x-csrf-token")
        if status == 403 and token:
            headers["X-CSRF-TOKEN"] = token
            status, _, reply = self._call("POST", url, headers, body)
        try:
            return status, json.loads(reply)
        except ValueError:
            return status, None

    def find_player(self, game: "Game") -> tuple[int, str]:
        """For join a player: (user ID, name). Raises if they are not in a game you can see."""
        user_id, name = game.follow_user_id, game.follow_name
        if user_id is None:
            status, data = self._post_json("https://users.roblox.com/v1/usernames/users",
                                           {"usernames": [name], "excludeBannedUsers": True})
            try:
                user_id, name = int(data["data"][0]["id"]), str(data["data"][0]["name"])
            except (KeyError, IndexError, TypeError, ValueError):
                raise AppError(f"No Roblox player is called {name}.") from None
        status, data = self._post_json("https://presence.roblox.com/v1/presence/users",
                                       {"userIds": [user_id]})
        try:
            presence = data["userPresences"][0]
        except (KeyError, IndexError, TypeError):
            return user_id, name or str(user_id)  # unknown: let Roblox decide
        if presence.get("userPresenceType") != 2:
            raise AppError(f"{name or 'That player'} is not in a game right now, or their "
                           "privacy settings hide it from this account.")
        return user_id, name or str(user_id)

    def robux(self, user_id: int) -> int | None:
        """This account's Robux, or None if Roblox would not say."""
        try:
            status, _, reply = self._call(
                "GET", f"https://economy.roblox.com/v1/users/{int(user_id)}/currency")
        except AppError:  # includes ExpiredCookie: a Robux refusal must never mark the cookie dead
            return None
        try:
            return int(json.loads(reply)["robux"]) if status == 200 else None
        except (ValueError, KeyError, TypeError):
            return None

    def login_ticket(self) -> str:
        """A one-time ticket that logs the Roblox player in as this account."""
        try:
            return self._login_ticket()
        except ExpiredCookie:
            self.who_am_i()  # raises ExpiredCookie again if the cookie really is dead
            raise AppError("The cookie works, but Roblox refused to launch this account. Try again.")

    def _login_ticket(self) -> str:
        url = "https://auth.roblox.com/v1/authentication-ticket"
        headers = {
            "Content-Type": "application/json",
            "Referer": "https://www.roblox.com/",
            "Origin": "https://www.roblox.com",
            "RBXAuthenticationNegotiation": "1",
        }
        status, reply_headers, _ = self._call("POST", url, headers, b"{}")
        token = reply_headers.get("x-csrf-token")
        if status == 403 and token:  # Roblox hands out the token on the first try
            headers["X-CSRF-TOKEN"] = token
            status, reply_headers, _ = self._call("POST", url, headers, b"{}")
        ticket = reply_headers.get("rbx-authentication-ticket")
        if status != 200 or not ticket:
            raise AppError(f"Roblox did not allow this account to launch (code {status}).")
        return ticket


def parse_combo(text: str) -> list[dict]:
    """Read lines of username:password:cookie (either half optional) into dicts.

    A line that is only a cookie is kept as the cookie. A real username (3-20 letters,
    digits or _) before the first colon is what tells the two apart, so a cookie that
    still carries its WARNING prefix is never mistaken for a username."""
    out = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        first = line.split(":", 1)[0]
        if ":" in line and re.fullmatch(r"[A-Za-z0-9_]{3,20}", first):
            parts = line.split(":")
            out.append({"username": parts[0], "password": parts[1],
                        "cookie": ":".join(parts[2:]).strip()})
        else:
            out.append({"username": "", "password": "", "cookie": line})
    return out


def _cookie_from_headers(headers) -> str | None:
    for line in headers.get_all("Set-Cookie") or []:
        if line.startswith(COOKIE_NAME + "="):
            value = line.split(";", 1)[0][len(COOKIE_NAME) + 1:]
            if value and value.lower() != "delete":
                return value
    return None


def password_login(username: str, password: str, code: str = "") -> tuple[dict, str]:
    """Log in with a username and password to get a fresh cookie. Returns (who, cookie).

    Raises NeedsBrowser when Roblox wants a captcha (only the real login window can answer),
    and NeedsCode when it wants a 2-step code that was not supplied."""
    url = "https://auth.roblox.com/v2/login"
    headers = {"Content-Type": "application/json", "Referer": "https://www.roblox.com/",
               "Origin": "https://www.roblox.com", "User-Agent": USER_AGENT}
    body = json.dumps({"ctype": "Username", "cvalue": username, "password": password}).encode()
    status, reply_headers, reply = _send("POST", url, headers, body)
    csrf = reply_headers.get("x-csrf-token")
    if status == 403 and csrf:  # Roblox hands out the token on the first try
        headers["X-CSRF-TOKEN"] = csrf
        status, reply_headers, reply = _send("POST", url, headers, body)
    if reply_headers.get("rblx-challenge-id"):
        raise NeedsBrowser(f"Roblox asked for a captcha for {username}. "
                           "Add this account with Log in with Roblox instead.")
    if status == 200:
        data = _json_or_empty(reply)
        two_step = data.get("twoStepVerificationData")
        if two_step:
            user_id = int((data.get("user") or {}).get("id") or 0)
            ticket = str(two_step.get("ticket", ""))
            media = str(two_step.get("mediaType", "Authenticator"))
            if not code:
                raise NeedsCode(f"{username} uses 2-step verification. Enter its 6-digit code.",
                                username, user_id, ticket, media)
            return _finish_two_step(username, password, user_id, ticket, media, headers, code)
        cookie = _cookie_from_headers(reply_headers)
        if cookie:
            client = RobloxClient(clean_cookie(cookie))
            return client.who_am_i(), client.cookie
        raise NeedsBrowser(f"Roblox needs an extra step to finish signing in {username}. "
                           "Add this account with Log in with Roblox instead.")
    message = f"Roblox would not sign in {username}."
    errors = _json_or_empty(reply).get("errors")
    if errors:
        try:
            message = f"{username}: {errors[0].get('message', message)}"
        except (AttributeError, TypeError, IndexError):
            pass
    raise AppError(message)


def _json_or_empty(reply: bytes) -> dict:
    try:
        value = json.loads(reply)
        return value if isinstance(value, dict) else {}
    except ValueError:
        return {}


def _finish_two_step(username, password, user_id, ticket, media, headers, code) -> tuple[dict, str]:
    """Verify a 2-step code and finish the login. Experimental: falls back to the browser."""
    try:
        verify = (f"https://twostepverification.roblox.com/v1/users/{user_id}"
                  f"/challenges/{media.lower()}/verify")
        payload = json.dumps({"challengeId": ticket, "actionType": "Login", "code": code}).encode()
        status, _, reply = _send("POST", verify, headers, payload)
        verification = _json_or_empty(reply).get("verificationToken")
        if status != 200 or not verification:
            raise NeedsBrowser("")  # handled below
        done = json.dumps({"ctype": "Username", "cvalue": username, "password": password,
                           "secureAuthenticationIntent": None, "challengeId": ticket,
                           "verificationToken": verification}).encode()
        status, reply_headers, _ = _send("POST", "https://auth.roblox.com/v2/login", headers, done)
        cookie = _cookie_from_headers(reply_headers)
        if status == 200 and cookie:
            client = RobloxClient(clean_cookie(cookie))
            return client.who_am_i(), client.cookie
    except AppError:
        pass
    raise NeedsBrowser(f"The 2-step sign-in for {username} did not finish. The code may be wrong or "
                       "expired, or Roblox changed this step. Use Log in with Roblox instead.")


def identify(text: str) -> tuple[dict, str]:
    """Check a pasted cookie with Roblox. Returns (who it belongs to, the cookie to save)."""
    cookie = clean_cookie(text)
    candidates = [cookie]
    if "WARNING:" not in cookie:  # copied without its first part, so try it whole as well
        candidates.append(_WARNING + cookie)
    for candidate in candidates:
        client = RobloxClient(candidate)
        try:
            return client.who_am_i(), client.cookie
        except ExpiredCookie:
            continue
    raise ExpiredCookie(
        f"Roblox did not accept this cookie ({len(cookie)} characters). Either part of it is missing, "
        "or it was logged out or replaced. Copy it again from your browser, or use Log in with Roblox.")


def fetch_avatar(user_id: int) -> bytes | None:
    """PNG headshot, or None. Public data, so no cookie is sent."""
    query = urllib.parse.urlencode(
        {"userIds": user_id, "size": "48x48", "format": "Png", "isCircular": "true"})
    try:
        status, _, reply = _send(
            "GET", f"https://thumbnails.roblox.com/v1/users/avatar-headshot?{query}")
        if status != 200:
            return None
        image_url = json.loads(reply)["data"][0]["imageUrl"]
        if not image_url.startswith("https://"):
            return None
        status, _, image = _send("GET", image_url)
        return image if status == 200 else None
    except (AppError, ValueError, KeyError, IndexError, TypeError, AttributeError):
        return None


def parse_place_id(text: str) -> int:
    """Accept a place ID or a link to the game's page."""
    text = text.strip()
    match = (re.fullmatch(r"(\d{1,19})", text)
             or re.search(r"roblox\.com/(?:[a-z]{2}(?:-[a-z]{2})?/)?games/(\d{1,19})", text, re.I)
             or re.search(r"[?&]placeId=(\d{1,19})", text, re.I))
    if not match or int(match.group(1)) == 0:
        raise AppError("Enter a place ID or paste the game's link from roblox.com.")
    return int(match.group(1))


@dataclass
class Game:
    """Where to launch. A private server has a link_code, or a share_code still to look up."""
    place_id: int | None = None
    link_code: str = ""
    share_code: str = ""
    follow_user_id: int | None = None
    follow_name: str = ""  # a username still to look up


def parse_game(text: str) -> Game:
    """Accept a place ID, a game link, or a private server link."""
    text = text.strip()
    profile = re.search(r"roblox\.com/(?:[a-z]{2}(?:-[a-z]{2})?/)?users/(\d{1,19})", text, re.I)
    if profile:
        return Game(follow_user_id=int(profile.group(1)))
    if text.startswith("@"):
        if not re.fullmatch(r"@[A-Za-z0-9_]{3,20}", text):
            raise AppError("Type @ and then the player's username, like @Builderman.")
        return Game(follow_name=text[1:])
    share = re.search(r"roblox\.com/share\?[^\s]*", text, re.I)
    if share:
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(share.group(0)).query)
        code = (query.get("code") or [""])[0]
        kind = (query.get("type") or [""])[0]
        if kind.lower() != "server" or not re.fullmatch(r"[A-Za-z0-9_-]{4,100}", code):
            raise AppError("That share link is not a private server link.")
        return Game(share_code=code)
    place_id = parse_place_id(text)
    link = re.search(r"[?&]privateServerLinkCode=([A-Za-z0-9_-]{4,100})", text, re.I)
    return Game(place_id=place_id, link_code=link.group(1) if link else "")


def build_launch_uri(ticket: str, place_id: int | None = None, link_code: str = "",
                     follow_user_id: int | None = None) -> str:
    """Link that opens the Roblox player in a game, or at its home screen with no place."""
    tracker = random.randint(10**10, 10**11 - 1)
    if place_id is None and follow_user_id is None:
        return "+".join([
            "roblox-player:1",
            "launchmode:app",
            f"gameinfo:{ticket}",
            f"launchtime:{int(time.time() * 1000)}",
            f"browsertrackerid:{tracker}",
            "robloxLocale:en_us",
            "gameLocale:en_us",
            "channel:",
            "LaunchExp:InApp",
        ])
    if follow_user_id is not None:
        query = {"request": "RequestFollowUser", "browserTrackerId": tracker,
                 "userId": follow_user_id}
    else:
        query = {
        "request": "RequestPrivateGame" if link_code else "RequestGame",
        "browserTrackerId": tracker,
        "placeId": place_id,
        "isPlayTogetherGame": "false",
        }
    if link_code:
        query["linkCode"] = link_code
    launcher = "https://www.roblox.com/Game/PlaceLauncher.ashx?" + urllib.parse.urlencode(query)
    return "+".join([
        "roblox-player:1",
        "launchmode:play",
        f"gameinfo:{ticket}",
        f"launchtime:{int(time.time() * 1000)}",
        f"placelauncherurl:{urllib.parse.quote(launcher, safe='')}",
        f"browsertrackerid:{tracker}",
        "robloxLocale:en_us",
        "gameLocale:en_us",
        "channel:",
        "LaunchExp:InApp",
    ])


# --------------------------------------------------------------------------
# Clipboard: copies are kept out of Windows clipboard history and cloud sync.
# --------------------------------------------------------------------------

_CF_UNICODETEXT = 13
_GMEM_MOVEABLE = 0x0002

_kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
_kernel32.GlobalAlloc.restype = ctypes.c_void_p
_kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
_kernel32.GlobalLock.restype = ctypes.c_void_p
_kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
_kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
_kernel32.GlobalFree.restype = ctypes.c_void_p
_user32.OpenClipboard.argtypes = [wintypes.HWND]
_user32.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]
_user32.SetClipboardData.restype = ctypes.c_void_p
_user32.GetClipboardData.argtypes = [wintypes.UINT]
_user32.GetClipboardData.restype = ctypes.c_void_p
_user32.RegisterClipboardFormatW.argtypes = [wintypes.LPCWSTR]
_user32.RegisterClipboardFormatW.restype = wintypes.UINT


class _Clipboard:
    def __init__(self, window: int):
        self.window = window

    def __enter__(self):
        for _ in range(10):  # another program may be holding it for a moment
            if _user32.OpenClipboard(self.window):
                return self
            time.sleep(0.02)
        raise AppError("Another program is using the clipboard. Try again.")

    def __exit__(self, *_):
        _user32.CloseClipboard()

    @staticmethod
    def put(format_id: int, data: bytes) -> None:
        handle = _kernel32.GlobalAlloc(_GMEM_MOVEABLE, len(data))
        if not handle:
            raise AppError("Windows could not copy the cookie.")
        ctypes.memmove(_kernel32.GlobalLock(handle), data, len(data))
        _kernel32.GlobalUnlock(handle)
        if not _user32.SetClipboardData(format_id, handle):
            _kernel32.GlobalFree(handle)
            raise AppError("Windows could not copy the cookie.")

    @staticmethod
    def text() -> str | None:
        handle = _user32.GetClipboardData(_CF_UNICODETEXT)
        if not handle:
            return None
        pointer = _kernel32.GlobalLock(handle)
        if not pointer:
            return None
        try:
            return ctypes.wstring_at(pointer)
        finally:
            _kernel32.GlobalUnlock(handle)


def copy_secret(text: str, window: int) -> None:
    with _Clipboard(window) as clipboard:
        _user32.EmptyClipboard()
        # The privacy markers go first so clipboard tools never see the text without them.
        for name in ("ExcludeClipboardContentFromMonitorProcessing",
                     "CanIncludeInClipboardHistory", "CanUploadToCloudClipboard"):
            clipboard.put(_user32.RegisterClipboardFormatW(name), bytes(4))
        clipboard.put(_CF_UNICODETEXT, text.encode("utf-16-le") + b"\0\0")


def clear_secret(text: str, window: int) -> bool:
    """Empty the clipboard, but only if it still holds this text."""
    with _Clipboard(window) as clipboard:
        if clipboard.text() != text:
            return False
        _user32.EmptyClipboard()
        return True
