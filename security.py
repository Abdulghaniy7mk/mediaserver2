"""
security.py - Rate limiting, security headers, and redacted logging.
Pure stdlib only.
"""

import time
import threading
import re

# ---------------------------------------------------------------------------
# Redacted logger — never prints sensitive header/field values
# ---------------------------------------------------------------------------

_REDACT_KEYS = re.compile(
    r"(password|passwd|token|secret|key|cookie|authorization|session|auth)",
    re.IGNORECASE,
)


def redact(value: str) -> str:
    """Replace any value whose key looks sensitive with [REDACTED]."""
    return "[REDACTED]"


def log_request(method: str, path: str, status: int, remote: str):
    """Safe request log — never logs query-string values that look sensitive."""
    # Strip sensitive query params from logged path
    safe_path = re.sub(
        r"([?&])(password|token|secret|key|session)=[^&]*",
        r"\1\2=[REDACTED]",
        path,
        flags=re.IGNORECASE,
    )
    ts = time.strftime("%H:%M:%S")
    print(f"  [{ts}] {remote:20s}  {method:4s}  {safe_path}  →  {status}")


def log_info(msg: str):
    ts = time.strftime("%H:%M:%S")
    print(f"  [{ts}] {msg}")


def log_warn(msg: str):
    ts = time.strftime("%H:%M:%S")
    print(f"  [{ts}] WARN  {msg}")


def log_error(msg: str):
    ts = time.strftime("%H:%M:%S")
    print(f"  [{ts}] ERROR {msg}")


# ---------------------------------------------------------------------------
# Security response headers
# ---------------------------------------------------------------------------

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options":        "DENY",
    "Referrer-Policy":        "no-referrer",
    # Minimal CSP: allow self + fonts.googleapis.com for Inter
    "Content-Security-Policy": (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com; "
        "img-src 'self' data:; "
        "media-src 'self'; "
        "connect-src 'self'; "
        "frame-ancestors 'none';"
    ),
}


def apply_security_headers(handler):
    """Call this right before end_headers() on every response."""
    for k, v in SECURITY_HEADERS.items():
        handler.send_header(k, v)


# ---------------------------------------------------------------------------
# Rate limiter — per IP, per action key
# ---------------------------------------------------------------------------

class RateLimiter:
    """
    Token-bucket style rate limiter.
    Each (ip, action) pair is limited to `max_calls` per `window_seconds`.
    """

    def __init__(self, max_calls: int = 10, window_seconds: int = 60):
        self._max   = max_calls
        self._win   = window_seconds
        self._store: dict[str, list[float]] = {}
        self._lock  = threading.Lock()

    def allow(self, ip: str, action: str = "") -> bool:
        key = f"{ip}:{action}"
        now = time.monotonic()
        with self._lock:
            timestamps = self._store.get(key, [])
            # Keep only timestamps within the window
            timestamps = [t for t in timestamps if now - t < self._win]
            if len(timestamps) >= self._max:
                return False
            timestamps.append(now)
            self._store[key] = timestamps
            return True

    def cleanup(self):
        """Remove stale entries — call periodically."""
        now = time.monotonic()
        with self._lock:
            self._store = {
                k: [t for t in v if now - t < self._win]
                for k, v in self._store.items()
                if any(now - t < self._win for t in v)
            }


# Shared rate-limiter instances
login_limiter    = RateLimiter(max_calls=10, window_seconds=60)   # 10 attempts/min
api_limiter      = RateLimiter(max_calls=120, window_seconds=60)  # 120 API calls/min
scan_limiter     = RateLimiter(max_calls=4,  window_seconds=60)   # 4 scans/min
folder_limiter   = RateLimiter(max_calls=20, window_seconds=60)   # 20 folder ops/min


def get_client_ip(handler) -> str:
    """Best-effort client IP extraction."""
    forwarded = handler.headers.get("X-Forwarded-For", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return handler.client_address[0] if handler.client_address else "unknown"
