"""
auth.py - Authentication helpers: password hashing, session management.
Uses only hashlib, secrets (stdlib).
"""

import hashlib
import secrets
import database as db


ITERATIONS = 260_000
HASH_NAME   = "sha256"
SALT_BYTES  = 16


def hash_password(password: str) -> str:
    """Return a storable password hash: salt$hash (hex encoded)."""
    salt = secrets.token_bytes(SALT_BYTES)
    dk = hashlib.pbkdf2_hmac(HASH_NAME, password.encode(), salt, ITERATIONS)
    return salt.hex() + "$" + dk.hex()


def verify_password(password: str, stored: str) -> bool:
    """Verify password against stored salt$hash."""
    try:
        salt_hex, dk_hex = stored.split("$", 1)
        salt = bytes.fromhex(salt_hex)
        dk   = bytes.fromhex(dk_hex)
        candidate = hashlib.pbkdf2_hmac(HASH_NAME, password.encode(), salt, ITERATIONS)
        return secrets.compare_digest(candidate, dk)
    except Exception:
        return False


def new_token() -> str:
    return secrets.token_hex(32)


def login(username: str, password: str):
    """
    Returns the user dict with a fresh session_token on success,
    or None on failure.
    """
    user = db.user_get_by_username(username)
    if not user:
        return None
    if not verify_password(password, user["password_hash"]):
        return None
    token = new_token()
    db.user_set_token(user["id"], token)
    user["session_token"] = token
    return user


def get_user_from_request(handler) -> dict | None:
    """
    Extract session token from Cookie header and return user or None.
    """
    cookies = _parse_cookies(handler.headers.get("Cookie", ""))
    token   = cookies.get("session", "")
    if not token:
        return None
    return db.user_get_by_token(token)


def _parse_cookies(cookie_str: str) -> dict:
    result = {}
    for part in cookie_str.split(";"):
        part = part.strip()
        if "=" in part:
            k, v = part.split("=", 1)
            result[k.strip()] = v.strip()
    return result


def ensure_admin_exists():
    """Create a default admin account if no users exist."""
    if db.user_count() == 0:
        db.user_create("admin", hash_password("admin"), role="admin")
        print("[auth] Default admin created: admin / admin  (change this!)")
