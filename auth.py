"""Halo sign-in: PINs, sessions and wrong-PIN protection, all checked on the Pi.

Stored in halo_auth.json (owner-only file, never committed):
  admin / guest      salted PBKDF2-SHA256 hashes of the PINs (the PINs themselves are never stored);
                     guest may instead be {"open": true}: Guest signs in without a PIN
  sessions           SHA-256 of each session token -> role, device, created, last seen
  integration_token  for other programs/devices (ESPHome, a remote Homebridge)
  action_key         signs the Close Door / Keep Open links in alerts
  status_key         encrypts the door status Halo posts to ntfy for remote use
  sessions[*].rkey   per-device key that signs remote commands sent through ntfy
"""
import hashlib
import hmac
import json
import os
import secrets
import threading
import time

PBKDF2_ITERATIONS = 200_000
PIN_DIGITS = 6
MAX_SESSIONS = 50
SESSION_DAYS = 365
FAILS_BEFORE_LOCK = 5
LOCK_BASE_SEC = 30
LOCK_MAX_SEC = 15 * 60
ACTION_LINK_SEC = 6 * 3600          # alert buttons work for 6 hours
REQUEST_SEC = 600                   # a sign-in request from outside waits 10 minutes for approval
MAX_REQUESTS = 20


class AuthError(Exception):
    def __init__(self, message, code="auth_error", status=400, retry_after=None):
        super().__init__(message)
        self.code, self.status, self.retry_after = code, status, retry_after


def _hash_pin(pin: str, salt: bytes = None, iterations: int = PBKDF2_ITERATIONS) -> dict:
    salt = salt or secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, iterations)
    return {"salt": salt.hex(), "hash": dk.hex(), "iterations": iterations, "digits": len(pin)}


def _pin_matches(pin: str, rec: dict) -> bool:
    if not rec:
        return False
    try:
        dk = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), bytes.fromhex(rec["salt"]),
                                 int(rec["iterations"]))
        return hmac.compare_digest(dk.hex(), rec["hash"])
    except (KeyError, ValueError, TypeError):
        return False


def _token_id(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def check_pin_format(pin) -> str:
    if not isinstance(pin, str):
        raise AuthError("Enter a PIN", "bad_pin")
    pin = pin.strip()
    if len(pin) != PIN_DIGITS or not pin.isdigit():
        raise AuthError(f"PIN must be {PIN_DIGITS} digits", "bad_pin")
    if len(set(pin)) == 1 or pin in ("123456", "654321", "012345", "123123"):
        raise AuthError("That PIN is too easy to guess; choose another", "weak_pin")
    return pin


class AuthStore:
    def __init__(self, path: str):
        self.path = path
        self.lock = threading.RLock()
        self.data = {}
        self.fails = {}          # client -> {"count", "locks", "until"}
        self.requests = {}       # sign-ins from outside (a public tunnel) waiting for an Admin: id -> request
        self.load()

    # ── storage ──────────────────────────────────────────────────────────────
    def load(self):
        with self.lock:
            try:
                with open(self.path, encoding="utf-8") as f:
                    self.data = json.load(f)
                if not isinstance(self.data, dict):
                    self.data = {}
            except (OSError, ValueError):
                self.data = {}
            changed = False
            for key in ("integration_token", "action_key"):
                if not self.data.get(key):
                    self.data[key] = secrets.token_urlsafe(32)
                    changed = True
            if not self.data.get("status_key"):
                self.data["status_key"] = secrets.token_hex(32)
                changed = True
            if not isinstance(self.data.get("sessions"), dict):
                self.data["sessions"] = {}
                changed = True
            if changed:
                self._save()

    def _save(self):
        tmp = self.path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=2)
        os.replace(tmp, self.path)
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass

    # ── state ────────────────────────────────────────────────────────────────
    @property
    def setup_required(self) -> bool:
        return not self.data.get("admin")

    @property
    def guest_enabled(self) -> bool:
        return bool(self.data.get("guest"))

    @property
    def guest_open(self) -> bool:
        return bool((self.data.get("guest") or {}).get("open"))

    def public(self, client: str = None) -> dict:
        return {"setup_required": self.setup_required, "guest_enabled": self.guest_enabled,
                "guest_open": self.guest_open,
                # PINs set before 6-digit PINs: the keypad shows an OK key instead of auto-submitting
                "pin6": {r: (self.data.get(r) or {}).get("digits") == PIN_DIGITS for r in ("admin", "guest")},
                "locked_for": self.locked_for(client) if client else 0}

    def admin_info(self) -> dict:
        with self.lock:
            sess = self.data["sessions"].values()
            return {"guest_enabled": self.guest_enabled, "guest_open": self.guest_open,
                    "sessions": {"admin": sum(1 for s in sess if s.get("role") == "admin"),
                                 "guest": sum(1 for s in sess if s.get("role") == "guest")}}

    # ── wrong-PIN protection ─────────────────────────────────────────────────
    def locked_for(self, client: str) -> int:
        f = self.fails.get(client)
        return max(0, int(f["until"] - time.time() + 0.999)) if f else 0

    def _fail(self, client: str):
        f = self.fails.setdefault(client, {"count": 0, "locks": 0, "until": 0})
        f["count"] += 1
        if f["count"] >= FAILS_BEFORE_LOCK:
            f["count"] = 0
            f["until"] = time.time() + min(LOCK_MAX_SEC, LOCK_BASE_SEC * (2 ** f["locks"]))
            f["locks"] += 1

    def _check_locked(self, client: str):
        wait = self.locked_for(client)
        if wait:
            raise AuthError(f"Too many wrong PINs. Try again in {wait} s.", "locked", 429, wait)

    # ── sessions ─────────────────────────────────────────────────────────────
    def _new_session(self, role: str, device: str) -> str:
        token = secrets.token_urlsafe(32)
        now = int(time.time())
        sessions = self.data["sessions"]
        sessions[_token_id(token)] = {"role": role, "device": (device or "Device")[:40],
                                      "created": now, "last": now, "rkey": secrets.token_hex(32)}
        if len(sessions) > MAX_SESSIONS:         # drop the least recently used
            for k, _ in sorted(sessions.items(), key=lambda kv: kv[1].get("last", 0))[:len(sessions) - MAX_SESSIONS]:
                sessions.pop(k, None)
        self._save()
        return token

    def session_role(self, token: str):
        """Role for a session cookie, or None."""
        if not token or len(token) > 100:
            return None
        sid = _token_id(token)
        with self.lock:
            s = self.data["sessions"].get(sid)
            if not s:
                return None
            now = int(time.time())
            if now - s.get("last", 0) > SESSION_DAYS * 86400:
                self.data["sessions"].pop(sid, None)
                self._save()
                return None
            if now - s.get("last", 0) > 86400:          # write at most once a day per session
                s["last"] = now
                self._save()
            return s["role"]

    def logout(self, token: str):
        with self.lock:
            if token and self.data["sessions"].pop(_token_id(token), None):
                self._save()

    def logout_all(self, keep_token: str = None, role: str = None):
        """End sessions (all, or only one role), optionally keeping the caller's."""
        keep = _token_id(keep_token) if keep_token else None
        with self.lock:
            self.data["sessions"] = {k: v for k, v in self.data["sessions"].items()
                                     if k == keep or (role and v.get("role") != role)}
            self.data["status_key"] = secrets.token_hex(32)     # signed-out phones can't read status either
            self._save()

    # ── remote use through ntfy ──────────────────────────────────────────────
    def remote_keys(self, token: str):
        """(session id, this device's command key, status key) for a signed-in session, or None."""
        sid = _token_id(token or "")
        with self.lock:
            s = self.data["sessions"].get(sid)
            if not s:
                return None
            if not s.get("rkey"):                       # session from before remote use
                s["rkey"] = secrets.token_hex(32)
                self._save()
            return sid, s["rkey"], self.data["status_key"]

    def remote_keys_status(self) -> str:
        return self.data["status_key"]

    def remote_session(self, sid: str):
        """The session a remote command claims to come from (a copy), or None if it's gone."""
        with self.lock:
            s = self.data["sessions"].get(str(sid))
            if not s or time.time() - s.get("last", 0) > SESSION_DAYS * 86400:
                return None
            return dict(s)

    # ── actions ──────────────────────────────────────────────────────────────
    def setup(self, pin, device: str) -> str:
        if not self.setup_required:
            raise AuthError("An Admin PIN is already set", "already_set", 409)
        pin = check_pin_format(pin)
        with self.lock:
            if not self.setup_required:
                raise AuthError("An Admin PIN is already set", "already_set", 409)
            self.data["admin"] = _hash_pin(pin)
            self.data["sessions"] = {}
            return self._new_session("admin", device)

    def login(self, role: str, pin, client: str, device: str) -> str:
        self.verify_login(role, pin, client)
        with self.lock:
            return self._new_session(role, device)

    def verify_login(self, role: str, pin, client: str):
        """Check a sign-in (PIN, lockout) without starting a session. Raises AuthError."""
        if role not in ("admin", "guest"):
            raise AuthError("Choose Admin or Guest", "bad_role")
        self._check_locked(client)
        if self.setup_required:
            raise AuthError("Set an Admin PIN first", "setup_required", 409)
        rec = self.data.get(role)
        if role == "guest" and not rec:
            raise AuthError("Guest access is turned off", "guest_disabled", 403)
        if role == "guest" and rec.get("open"):
            return
        if not isinstance(pin, str) or not _pin_matches(pin.strip(), rec):
            self._fail(client)
            left = self.locked_for(client)
            msg = (f"Too many wrong PINs. Try again in {left} s." if left else "Incorrect PIN. Please try again.")
            raise AuthError(msg, "locked" if left else "wrong_pin", 429 if left else 401, left or None)
        self.fails.pop(client, None)

    # ── sign-in requests from outside, approved by an Admin ──────────────────
    def _prune_requests(self):
        now = time.time()
        for rid in [k for k, r in self.requests.items() if now - r["created"] > REQUEST_SEC]:
            self.requests.pop(rid, None)

    def request_access(self, role: str, device: str, ip: str):
        """After a correct PIN from outside: (request id, secret for the waiting device)."""
        with self.lock:
            self._prune_requests()
            if sum(1 for r in self.requests.values() if r["state"] == "pending") >= MAX_REQUESTS:
                raise AuthError("Too many sign-in requests are waiting. Try again later.", "busy", 429)
            rid, secret = secrets.token_hex(4), secrets.token_urlsafe(24)
            self.requests[rid] = {"role": role, "device": (device or "Device")[:40], "ip": str(ip)[:45],
                                  "created": time.time(), "secret": _token_id(secret), "state": "pending"}
            return rid, secret

    def requests_public(self) -> list:
        with self.lock:
            self._prune_requests()
            return [{"id": k, "role": r["role"], "device": r["device"], "ip": r["ip"], "created": r["created"]}
                    for k, r in self.requests.items() if r["state"] == "pending"]

    def decide_request(self, rid: str, approve: bool):
        with self.lock:
            self._prune_requests()
            r = self.requests.get(str(rid))
            if not r or r["state"] != "pending":
                raise AuthError("That request has expired", "no_request", 404)
            r["state"] = "approved" if approve else "denied"
            return dict(r)

    def claim_request(self, rid: str, secret: str) -> str:
        """The waiting device asks again: a session token once approved. Raises AuthError otherwise."""
        with self.lock:
            self._prune_requests()
            r = self.requests.get(str(rid))
            if not r or not hmac.compare_digest(_token_id(str(secret or "")), r["secret"]):
                raise AuthError("This sign-in request expired. Sign in again.", "request_expired", 410)
            if r["state"] == "pending":
                raise AuthError("Waiting for approval", "pending", 202)
            self.requests.pop(str(rid), None)
            if r["state"] == "denied":
                raise AuthError("Sign-in was declined", "request_denied", 403)
            return self._new_session(r["role"], r["device"])

    def change_admin_pin(self, current, new, keep_token: str, client: str):
        self._check_locked(client)
        if not isinstance(current, str) or not _pin_matches(current.strip(), self.data.get("admin")):
            self._fail(client)
            raise AuthError("Current PIN is incorrect", "wrong_pin", 401)
        new = check_pin_format(new)
        if _pin_matches(new, self.data.get("guest")):
            raise AuthError("Admin and Guest PINs must be different", "same_pin")
        with self.lock:
            self.data["admin"] = _hash_pin(new)
            self._save()
        self.logout_all(keep_token=keep_token, role="admin")   # other admin devices sign in again

    def set_guest_pin(self, pin, open_access: bool = False):
        """pin=None turns Guest off and signs out every guest. open_access=True: Guest needs no PIN."""
        with self.lock:
            if open_access:
                self.data["guest"] = {"open": True}
                self._save()
                return
            if pin in (None, ""):
                self.data["guest"] = None
                self._save()
                self.logout_all(role="guest")
                return
            pin = check_pin_format(pin)
            if _pin_matches(pin, self.data.get("admin")):
                raise AuthError("Guest PIN must be different from the Admin PIN", "same_pin")
            self.data["guest"] = _hash_pin(pin)
            self._save()
            self.logout_all(role="guest")

    # ── tokens for programs and alert buttons ────────────────────────────────
    def integration_ok(self, token: str) -> bool:
        return bool(token) and hmac.compare_digest(token.encode(), self.data["integration_token"].encode())

    def integration_token(self) -> str:
        return self.data["integration_token"]

    def regenerate_integration_token(self) -> str:
        with self.lock:
            self.data["integration_token"] = secrets.token_urlsafe(32)
            self._save()
            return self.data["integration_token"]

    def sign_action(self, path: str, now: float = None) -> str:
        """Query string that lets this one alert button work without signing in."""
        exp = int((now or time.time()) + ACTION_LINK_SEC)
        sig = hmac.new(self.data["action_key"].encode(), f"{path}|{exp}".encode(), hashlib.sha256).hexdigest()[:32]
        return f"exp={exp}&sig={sig}"

    def action_ok(self, path: str, exp, sig) -> bool:
        try:
            exp = int(exp)
        except (TypeError, ValueError):
            return False
        if not sig or exp < time.time() or exp > time.time() + ACTION_LINK_SEC + 60:
            return False
        good = hmac.new(self.data["action_key"].encode(), f"{path}|{exp}".encode(), hashlib.sha256).hexdigest()[:32]
        return hmac.compare_digest(good.encode(), str(sig).encode())

    def reset(self):
        """Forget every PIN and session (run from the Pi's shell when a PIN is forgotten)."""
        with self.lock:
            self.data["admin"] = None
            self.data["guest"] = None
            self.data["sessions"] = {}
            self._save()
