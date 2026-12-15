"""Halo sign-in: PINs, sessions and wrong-PIN protection, all checked on the Pi.

Stored in halo_auth.json (owner-only file, never committed):
  admin / guest      salted PBKDF2-SHA256 hashes of the PINs (the PINs themselves are never stored);
                     guest may instead be {"open": true}: Guest signs in without a PIN
  sessions           SHA-256 of each session token -> role, device, created, last seen
  integration_token  for other programs/devices (ESPHome, a remote Homebridge)
  action_key         signs the Close Door / Keep Open links in alerts
"""
import base64
import hashlib
import hmac
import json
import os
import secrets
import threading
import time

try:
    import webauthn
    from webauthn.helpers import base64url_to_bytes, bytes_to_base64url, options_to_json
    from webauthn.helpers.structs import (
        AuthenticatorSelectionCriteria,
        PublicKeyCredentialDescriptor,
        ResidentKeyRequirement,
        UserVerificationRequirement,
    )
    WEBAUTHN_OK = True
except ImportError:
    webauthn = None
    WEBAUTHN_OK = False

PASSKEY_CHALLENGE_TTL = 120         # 2-minute single-use WebAuthn challenges

PBKDF2_ITERATIONS = 200_000
PIN_DIGITS = 6
ALLOWED_PIN_LENGTHS = (4, 6)
MAX_SESSIONS = 50
SESSION_DAYS = 365
FAILS_BEFORE_LOCK = 5
LOCK_BASE_SEC = 30
LOCK_MAX_SEC = 15 * 60
ACTION_LINK_SEC = 6 * 3600          # alert buttons work for 6 hours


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
    if len(pin) not in ALLOWED_PIN_LENGTHS or not pin.isdigit():
        raise AuthError("PIN must be 4 or 6 digits", "bad_pin")
    if len(set(pin)) == 1 or pin in ("1234", "4321", "0000", "123456", "654321", "012345", "123123"):
        raise AuthError("That PIN is too easy to guess; choose another", "weak_pin")
    return pin


class AuthStore:
    def __init__(self, path: str):
        self.path = path
        self.lock = threading.RLock()
        self.data = {}
        self.fails = {}          # client -> {"count", "locks", "until"}
        self.challenges = {}     # challenge_b64 -> {"kind", "rp_id", "expires"}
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
            if not isinstance(self.data.get("sessions"), dict):
                self.data["sessions"] = {}
                changed = True
            if not isinstance(self.data.get("passkeys"), list):
                self.data["passkeys"] = []
                changed = True
            if not isinstance(self.data.get("guide_seen"), dict):
                self.data["guide_seen"] = {"admin": False, "guest": False}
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

    @property
    def has_passkeys(self) -> bool:
        return bool(self.data.get("passkeys"))

    def passkey_list(self) -> list:
        with self.lock:
            return [
                {
                    "id": p["id"],
                    "device": p.get("device") or "Device",
                    "created_at": p.get("created_at"),
                    "sign_count": p.get("sign_count", 0),
                }
                for p in self.data.get("passkeys", [])
                if isinstance(p, dict) and p.get("id")
            ]

    def public(self, client: str = None) -> dict:
        return {"setup_required": self.setup_required, "guest_enabled": self.guest_enabled,
                "guest_open": self.guest_open,
                "has_passkeys": self.has_passkeys,
                "passkeys_available": WEBAUTHN_OK,
                "guide_seen_map": dict(self.data.get("guide_seen") or {"admin": False, "guest": False}),
                "pin_length": {r: (self.data.get(r) or {}).get("digits") for r in ("admin", "guest")},
                # PINs set before 4/6-digit lengths: the keypad shows an OK key instead of auto-submitting
                "pin6": {r: (self.data.get(r) or {}).get("digits") in ALLOWED_PIN_LENGTHS for r in ("admin", "guest")},
                "locked_for": self.locked_for(client) if client else 0}

    def set_guide_seen(self, role: str, seen: bool = True):
        if role not in ("admin", "guest"):
            return
        with self.lock:
            gs = self.data.setdefault("guide_seen", {"admin": False, "guest": False})
            gs[role] = bool(seen)
            self._save()

    def admin_info(self) -> dict:
        with self.lock:
            sess = self.data["sessions"].values()
            return {"guest_enabled": self.guest_enabled, "guest_open": self.guest_open,
                    "passkeys_available": WEBAUTHN_OK, "passkeys": self.passkey_list(),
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
                                      "created": now, "last": now}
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
            self._save()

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
        if role not in ("admin", "guest"):
            raise AuthError("Choose Admin or Guest", "bad_role")
        self._check_locked(client)
        if self.setup_required:
            raise AuthError("Set an Admin PIN first", "setup_required", 409)
        rec = self.data.get(role)
        if role == "guest" and not rec:
            raise AuthError("Guest access is turned off", "guest_disabled", 403)
        if role == "guest" and rec.get("open"):
            with self.lock:
                return self._new_session("guest", device)
        if not isinstance(pin, str) or not _pin_matches(pin.strip(), rec):
            self._fail(client)
            left = self.locked_for(client)
            msg = (f"Too many wrong PINs. Try again in {left} s." if left else "Incorrect PIN. Please try again.")
            raise AuthError(msg, "locked" if left else "wrong_pin", 429 if left else 401, left or None)
        self.fails.pop(client, None)
        with self.lock:
            return self._new_session(role, device)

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
        """Forget every PIN, passkey, and session (run from the Pi's shell when a PIN is forgotten)."""
        with self.lock:
            self.data["admin"] = None
            self.data["guest"] = None
            self.data["sessions"] = {}
            self.data["passkeys"] = []
            self._save()

    # ── WebAuthn / Passkeys (Admin only) ────────────────────────────────────
    def _prune_challenges(self):
        now = time.time()
        for k in [k for k, v in self.challenges.items() if v["expires"] <= now]:
            self.challenges.pop(k, None)

    @staticmethod
    def _extract_challenge(credential: dict) -> str:
        try:
            cd_raw = credential["response"]["clientDataJSON"]
            pad = "=" * (-len(cd_raw) % 4)
            cd = json.loads(base64.urlsafe_b64decode(cd_raw + pad).decode("utf-8"))
            return cd["challenge"]
        except (KeyError, ValueError, TypeError):
            raise AuthError("Invalid passkey response", "bad_credential")

    def _pop_challenge(self, credential: dict, kind: str) -> bytes:
        chal_b64 = self._extract_challenge(credential)
        with self.lock:
            self._prune_challenges()
            rec = self.challenges.pop(chal_b64, None)
        if not rec or rec["kind"] != kind or rec["expires"] <= time.time():
            raise AuthError("Passkey challenge expired; try again", "challenge_expired")
        return base64url_to_bytes(chal_b64)

    def passkey_register_options(self, rp_id: str, rp_name: str = "Halo Garage") -> dict:
        if not WEBAUTHN_OK:
            raise AuthError("Passkey support is not installed (pip install webauthn)", "webauthn_missing", 503)
        with self.lock:
            self._prune_challenges()
            exclude = [PublicKeyCredentialDescriptor(id=base64url_to_bytes(p["id"]))
                       for p in self.data.get("passkeys", []) if p.get("id")]
            opts = webauthn.generate_registration_options(
                rp_id=rp_id,
                rp_name=rp_name,
                user_id=b"halo-admin",
                user_name="admin",
                user_display_name="Halo Admin",
                exclude_credentials=exclude,
                authenticator_selection=AuthenticatorSelectionCriteria(
                    resident_key=ResidentKeyRequirement.REQUIRED,
                    user_verification=UserVerificationRequirement.REQUIRED,
                ),
            )
            chal_b64 = bytes_to_base64url(opts.challenge)
            self.challenges[chal_b64] = {"kind": "register", "rp_id": rp_id,
                                         "expires": time.time() + PASSKEY_CHALLENGE_TTL}
        return json.loads(options_to_json(opts))

    def passkey_register_verify(self, credential: dict, expected_rp_id: str, expected_origin: str,
                                device: str) -> dict:
        if not WEBAUTHN_OK:
            raise AuthError("Passkey support is not installed", "webauthn_missing", 503)
        expected_challenge = self._pop_challenge(credential, "register")
        try:
            ver = webauthn.verify_registration_response(
                credential=credential,
                expected_challenge=expected_challenge,
                expected_rp_id=expected_rp_id,
                expected_origin=expected_origin,
                require_user_verification=True,
            )
        except Exception as e:
            raise AuthError(f"Passkey registration failed: {e}", "webauthn_failed")
        cred_id = bytes_to_base64url(ver.credential_id)
        entry = {
            "id": cred_id,
            "public_key": bytes_to_base64url(ver.credential_public_key),
            "sign_count": int(ver.sign_count),
            "device": (device or "Device")[:40],
            "created_at": int(time.time()),
        }
        with self.lock:
            self.data["passkeys"] = [p for p in self.data.get("passkeys", []) if p.get("id") != cred_id]
            self.data["passkeys"].append(entry)
            self._save()
        return {"id": cred_id, "device": entry["device"], "created_at": entry["created_at"],
                "sign_count": entry["sign_count"]}

    def passkey_login_options(self, rp_id: str) -> dict:
        if not WEBAUTHN_OK:
            raise AuthError("Passkey support is not installed", "webauthn_missing", 503)
        with self.lock:
            if not self.has_passkeys:
                raise AuthError("No passkeys registered", "no_passkeys", 400)
            self._prune_challenges()
            allow = [PublicKeyCredentialDescriptor(id=base64url_to_bytes(p["id"]))
                     for p in self.data.get("passkeys", []) if p.get("id")]
            opts = webauthn.generate_authentication_options(
                rp_id=rp_id,
                allow_credentials=allow,
                user_verification=UserVerificationRequirement.REQUIRED,
            )
            chal_b64 = bytes_to_base64url(opts.challenge)
            self.challenges[chal_b64] = {"kind": "login", "rp_id": rp_id,
                                         "expires": time.time() + PASSKEY_CHALLENGE_TTL}
        return json.loads(options_to_json(opts))

    def passkey_login_verify(self, credential: dict, expected_rp_id: str, expected_origin: str,
                             client: str, device: str) -> str:
        if not WEBAUTHN_OK:
            raise AuthError("Passkey support is not installed", "webauthn_missing", 503)
        self._check_locked(client)
        expected_challenge = self._pop_challenge(credential, "login")
        cred_id = str(credential.get("id") or credential.get("rawId") or "")
        with self.lock:
            rec = next((p for p in self.data.get("passkeys", []) if p.get("id") == cred_id), None)
        if not rec:
            self._fail(client)
            raise AuthError("Unrecognized passkey", "unknown_passkey", 401)
        try:
            ver = webauthn.verify_authentication_response(
                credential=credential,
                expected_challenge=expected_challenge,
                expected_rp_id=expected_rp_id,
                expected_origin=expected_origin,
                credential_public_key=base64url_to_bytes(rec["public_key"]),
                credential_current_sign_count=int(rec.get("sign_count", 0)),
                require_user_verification=True,
            )
        except Exception as e:
            self._fail(client)
            raise AuthError(f"Passkey verification failed: {e}", "webauthn_failed", 401)
        self.fails.pop(client, None)
        with self.lock:
            rec["sign_count"] = int(ver.new_sign_count)
            self._save()
            return self._new_session("admin", device or rec.get("device") or "Passkey")

    def passkey_delete(self, cred_id: str):
        with self.lock:
            before = len(self.data.get("passkeys", []))
            self.data["passkeys"] = [p for p in self.data.get("passkeys", []) if p.get("id") != cred_id]
            if len(self.data["passkeys"]) == before:
                raise AuthError("Passkey not found", "not_found", 404)
            self._save()
