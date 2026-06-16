"""
routes.py - All HTTP request routing and handling for the media server.
Uses only http.server, urllib.parse, json, mimetypes (stdlib).
"""

import json
import os
import mimetypes
import urllib.parse
import time
from pathlib import Path

import database as db
import auth
import scan as scanner
import subtitles as sub_module
from templates import render
import security


def _end_headers(handler):
    security.apply_security_headers(handler)
    handler.end_headers()


def _rate_limited(handler, limiter, action_name="") -> bool:
    ip = security.get_client_ip(handler)
    if not limiter.allow(ip, action_name):
        handler.send_response(429)
        handler.send_header("Content-Type", "text/plain")
        _end_headers(handler)
        handler.wfile.write(b"429 Too Many Requests: Rate limit exceeded.")
        return True
    return False



# ---------------------------------------------------------------------------
# Security helper: validate that path is under an allowed folder
# ---------------------------------------------------------------------------

def _allowed_path(file_path: str) -> bool:
    folders = db.folder_list()
    real    = os.path.realpath(file_path)
    for folder in folders:
        base = os.path.realpath(folder["path"])
        if real.startswith(base + os.sep) or real == base:
            return True
    return False


# ---------------------------------------------------------------------------
# Response helpers
# ---------------------------------------------------------------------------

def _json(handler, data, status=200):
    body = json.dumps(data, ensure_ascii=False).encode()
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    _end_headers(handler)
    handler.wfile.write(body)


def _html(handler, html: str, status=200):
    body = html.encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "text/html; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    _end_headers(handler)
    handler.wfile.write(body)


def _redirect(handler, location: str, status=302):
    handler.send_response(status)
    handler.send_header("Location", location)
    _end_headers(handler)


def _error(handler, message: str, status=400):
    _json(handler, {"error": message}, status)


def _read_body(handler) -> bytes:
    length = int(handler.headers.get("Content-Length", 0))
    return handler.rfile.read(length) if length else b""


def _parse_qs(qs: str) -> dict:
    parsed = urllib.parse.parse_qs(qs)
    return {k: v[0] for k, v in parsed.items()}


def _parse_json_body(handler) -> dict:
    body = _read_body(handler)
    try:
        return json.loads(body)
    except Exception:
        return {}


def _parse_form_body(handler) -> dict:
    body = _read_body(handler).decode("utf-8", errors="replace")
    return _parse_qs(body)


# ---------------------------------------------------------------------------
# Stream file with range support
# ---------------------------------------------------------------------------

def _stream_file(handler, file_path: str):
    if not os.path.isfile(file_path):
        handler.send_response(404)
        _end_headers(handler)
        return

    mime, _ = mimetypes.guess_type(file_path)
    mime = mime or "application/octet-stream"
    size = os.path.getsize(file_path)

    range_header = handler.headers.get("Range", "")
    start = 0
    end   = size - 1

    if range_header.startswith("bytes="):
        parts = range_header[6:].split("-")
        try:
            if parts[0]:
                start = int(parts[0])
            if parts[1]:
                end = int(parts[1])
        except (IndexError, ValueError):
            pass

    chunk = end - start + 1

    handler.send_response(206 if range_header else 200)
    handler.send_header("Content-Type", mime)
    handler.send_header("Accept-Ranges", "bytes")
    handler.send_header("Content-Length", str(chunk))
    handler.send_header("Content-Range", f"bytes {start}-{end}/{size}")
    handler.send_header("Cache-Control", "no-store")
    _end_headers(handler)

    with open(file_path, "rb") as f:
        f.seek(start)
        remaining = chunk
        buf_size  = 64 * 1024
        while remaining > 0:
            data = f.read(min(buf_size, remaining))
            if not data:
                break
            handler.wfile.write(data)
            remaining -= len(data)


# ---------------------------------------------------------------------------
# Static file serving
# ---------------------------------------------------------------------------

STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")


def _fmt_size(b: int) -> str:
    if not b:
        return ""
    gb = b / 1_073_741_824
    if gb >= 1:
        return f"{gb:.2f} GB"
    return f"{b / 1_048_576:.1f} MB"


def _serve_static(handler, rel_path: str):
    safe = rel_path.lstrip("/")
    full = os.path.realpath(os.path.join(STATIC_DIR, safe))
    if not full.startswith(os.path.realpath(STATIC_DIR)):
        handler.send_response(403)
        _end_headers(handler)
        return
    if not os.path.isfile(full):
        handler.send_response(404)
        _end_headers(handler)
        return
    mime, _ = mimetypes.guess_type(full)
    mime = mime or "application/octet-stream"
    with open(full, "rb") as f:
        body = f.read()
    handler.send_response(200)
    handler.send_header("Content-Type", mime)
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "public, max-age=3600")
    _end_headers(handler)
    handler.wfile.write(body)


# ---------------------------------------------------------------------------
# Route dispatcher
# ---------------------------------------------------------------------------

def dispatch_get(handler, path: str, qs: dict, user):
    # Static files
    if path.startswith("/static/"):
        _serve_static(handler, path[7:])
        return

    # Rate limiting
    if path in ("/login", "/setup"):
        if _rate_limited(handler, security.login_limiter, "login_get"):
            return
    elif path.startswith("/api/"):
        if _rate_limited(handler, security.api_limiter, "api_get"):
            return

    # --- Public routes ---
    if path == "/login":
        _html(handler, render("login.html", {}))
        return

    if path == "/setup":
        if db.user_count() > 0:
            _redirect(handler, "/login")
            return
        _html(handler, render("setup.html", {}))
        return

    # --- Auth-required routes ---
    if not user:
        if path.startswith("/api/"):
            _error(handler, "Unauthorized", 401)
        else:
            _redirect(handler, "/login")
        return

    if path == "/" or path == "/home":
        recent   = db.media_recent(12)
        cont     = db.progress_continue(user["id"], 12)
        folders  = db.folder_list()
        _html(handler, render("home.html", {
            "user": user["username"],
            "recent": recent,
            "continue_watching": cont,
            "folders": folders,
        }))
        return

    if path == "/library":
        mtype  = qs.get("type", "")
        search = qs.get("q", "")
        items  = db.media_list(media_type=mtype or None, search=search or None, limit=200)
        _html(handler, render("library.html", {
            "user": user["username"],
            "items": items,
            "search": search,
            "mtype": mtype,
        }))
        return

    if path == "/watch":
        media_id = int(qs.get("id", 0))
        item     = db.media_get(media_id)
        if not item:
            _html(handler, render("error.html", {"message": "Media not found"}), 404)
            return
        subs     = db.subtitle_list(media_id)
        audios   = db.audio_track_list(media_id)
        prog     = db.progress_get(user["id"], media_id)
        resume   = prog["position"] if prog else 0
        mime, _  = mimetypes.guess_type(item["file_path"])
        size_str = _fmt_size(item["size"])
        _html(handler, render("player.html", {
            "user":        user["username"],
            "item_title":  item["title"],
            "item_id":     str(item["id"]),
            "item_mime":   mime or "video/mp4",
            "item_size":   size_str,
            "resume_pos":  str(resume),
            "subtitles":   subs,
            "audio_tracks": audios,
        }))
        return

    if path == "/settings":
        if user.get("role") != "admin":
            _redirect(handler, "/")
            return
        folders = db.folder_list()
        _html(handler, render("settings.html", {
            "user": user["username"],
            "folders": folders,
        }))
        return

    # --- API ---
    if path == "/api/folders":
        _json(handler, db.folder_list())
        return

    if path == "/api/library":
        mtype  = qs.get("type")
        search = qs.get("q")
        limit  = int(qs.get("limit", 200))
        offset = int(qs.get("offset", 0))
        _json(handler, db.media_list(mtype, search, limit, offset))
        return

    if path == "/api/search":
        q = qs.get("q", "")
        _json(handler, db.media_list(search=q, limit=50))
        return

    if path == "/api/recent":
        _json(handler, db.media_recent(20))
        return

    if path == "/api/continue":
        _json(handler, db.progress_continue(user["id"], 20))
        return

    if path == "/api/scan/status":
        _json(handler, scanner.scan_status())
        return

    if path == "/api/media":
        media_id = int(qs.get("id", 0))
        item     = db.media_get(media_id)
        if not item:
            _error(handler, "Not found", 404)
            return
        subs = db.subtitle_list(media_id)
        audios = db.audio_track_list(media_id)
        _json(handler, {**item, "subtitles": subs, "audio_tracks": audios})
        return

    if path == "/stream":
        media_id = int(qs.get("id", 0))
        item     = db.media_get(media_id)
        if not item:
            handler.send_response(404)
            _end_headers(handler)
            return
        if not _allowed_path(item["file_path"]):
            handler.send_response(403)
            _end_headers(handler)
            return
        _stream_file(handler, item["file_path"])
        return

    if path == "/stream_audio":
        track_id = int(qs.get("id", 0))
        track    = db.audio_track_get(track_id)
        if not track or not track["is_external"]:
            handler.send_response(404)
            _end_headers(handler)
            return
        if not _allowed_path(track["file_path"]):
            handler.send_response(403)
            _end_headers(handler)
            return
        _stream_file(handler, track["file_path"])
        return

    if path == "/subtitles":
        sub_id = int(qs.get("id", 0))
        sub    = db.subtitle_get(sub_id)
        if not sub:
            handler.send_response(404)
            _end_headers(handler)
            return
        if not _allowed_path(sub["file_path"]):
            handler.send_response(403)
            _end_headers(handler)
            return
        try:
            vtt_data = sub_module.read_subtitle_as_vtt(sub["file_path"])
        except Exception as e:
            _error(handler, str(e))
            return
        handler.send_response(200)
        handler.send_header("Content-Type", "text/vtt; charset=utf-8")
        handler.send_header("Content-Length", str(len(vtt_data)))
        handler.send_header("Cache-Control", "no-store")
        _end_headers(handler)
        handler.wfile.write(vtt_data)
        return

    if path == "/poster":
        media_id = int(qs.get("id", 0))
        item     = db.media_get(media_id)
        if item and item.get("poster_path") and os.path.isfile(item["poster_path"]):
            if _allowed_path(item["poster_path"]):
                _stream_file(handler, item["poster_path"])
                return
        # Fallback: serve default poster from static
        _serve_static(handler, "icons/default_poster.svg")
        return

    handler.send_response(404)
    handler.end_headers()


def dispatch_post(handler, path: str, qs: dict, user):
    # Rate limiting
    if path in ("/login", "/setup"):
        if _rate_limited(handler, security.login_limiter, "login_post"):
            return
    elif path.startswith("/api/"):
        if _rate_limited(handler, security.api_limiter, "api_post"):
            return

    if path == "/login":
        data     = _parse_form_body(handler)
        username = data.get("username", "")
        password = data.get("password", "")
        logged   = auth.login(username, password)
        if logged:
            handler.send_response(302)
            handler.send_header("Location", "/")
            handler.send_header(
                "Set-Cookie",
                f"session={logged['session_token']}; Path=/; HttpOnly; SameSite=Lax"
            )
            _end_headers(handler)
        else:
            _html(handler, render("login.html", {"error": "Invalid username or password"}))
        return

    if path == "/setup":
        if db.user_count() > 0:
            _redirect(handler, "/login")
            return
        data     = _parse_form_body(handler)
        username = data.get("username", "").strip()
        password = data.get("password", "").strip()
        if not username or not password:
            _html(handler, render("setup.html", {"error": "Username and password required"}))
            return
        db.user_create(username, auth.hash_password(password), role="admin")
        logged = auth.login(username, password)
        handler.send_response(302)
        handler.send_header("Location", "/")
        handler.send_header(
            "Set-Cookie",
            f"session={logged['session_token']}; Path=/; HttpOnly; SameSite=Lax"
        )
        _end_headers(handler)
        return

    if path == "/logout":
        if user:
            db.user_logout(user["id"])
        handler.send_response(302)
        handler.send_header("Location", "/login")
        handler.send_header("Set-Cookie", "session=; Path=/; Expires=Thu, 01 Jan 1970 00:00:00 GMT")
        _end_headers(handler)
        return

    # Auth-required POST routes
    if not user:
        _error(handler, "Unauthorized", 401)
        return

    if path == "/api/folders/add":
        if user.get("role") != "admin":
            _error(handler, "Forbidden: Admin only", 403)
            return
        if _rate_limited(handler, security.folder_limiter, "folder_add"):
            return
        data = _parse_json_body(handler)
        fpath = data.get("path", "").strip()
        fname = data.get("name", "").strip() or os.path.basename(fpath.rstrip("/\\"))
        if not fpath:
            _error(handler, "Path required")
            return
        if not os.path.isdir(fpath):
            _error(handler, f"Directory not found: {fpath}")
            return
        try:
            fid = db.folder_add(fpath, fname)
            folder = db.folder_get(fid)
            scanner.scan_folder_bg(folder)
            _json(handler, {"ok": True, "folder": folder})
        except Exception as e:
            _error(handler, str(e))
        return

    if path == "/api/folders/remove":
        if user.get("role") != "admin":
            _error(handler, "Forbidden: Admin only", 403)
            return
        if _rate_limited(handler, security.folder_limiter, "folder_remove"):
            return
        data = _parse_json_body(handler)
        fid  = int(data.get("id", 0))
        if not fid:
            _error(handler, "id required")
            return
        db.folder_remove(fid)
        _json(handler, {"ok": True})
        return

    if path == "/api/scan":
        if user.get("role") != "admin":
            _error(handler, "Forbidden: Admin only", 403)
            return
        if _rate_limited(handler, security.scan_limiter, "scan"):
            return
        data = _parse_json_body(handler)
        fid  = data.get("folder_id")
        if fid:
            folder = db.folder_get(int(fid))
            if not folder:
                _error(handler, "Folder not found")
                return
            scanner.scan_folder_bg(folder)
            _json(handler, {"ok": True, "message": "Scan started"})
        else:
            scanner.scan_all_bg()
            _json(handler, {"ok": True, "message": "Full scan started"})
        return

    if path == "/api/progress":
        data     = _parse_json_body(handler)
        media_id = int(data.get("media_id", 0))
        position = float(data.get("position", 0))
        duration = float(data.get("duration", 0))
        if media_id:
            db.progress_save(user["id"], media_id, position, duration)
            _json(handler, {"ok": True})
        else:
            _error(handler, "media_id required")
        return

    handler.send_response(404)
    _end_headers(handler)
