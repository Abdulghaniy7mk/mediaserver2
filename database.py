"""
database.py - SQLite database layer for the media server.
All tables: folders, media, users, progress.
"""

import sqlite3
import os
import time
from pathlib import Path

DB_PATH = os.path.join(os.path.dirname(__file__), "database.sqlite3")


def get_conn():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db():
    conn = get_conn()
    c = conn.cursor()

    c.executescript("""
        CREATE TABLE IF NOT EXISTS folders (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            path        TEXT    NOT NULL UNIQUE,
            name        TEXT    NOT NULL,
            enabled     INTEGER NOT NULL DEFAULT 1,
            last_scan   INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS media (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            folder_id       INTEGER NOT NULL,
            file_path       TEXT    NOT NULL UNIQUE,
            file_name       TEXT    NOT NULL,
            title           TEXT    NOT NULL,
            media_type      TEXT    NOT NULL DEFAULT 'movie',
            size            INTEGER NOT NULL DEFAULT 0,
            mtime           INTEGER NOT NULL DEFAULT 0,
            duration        REAL    NOT NULL DEFAULT 0,
            poster_path     TEXT    NOT NULL DEFAULT '',
            added_at        INTEGER NOT NULL DEFAULT 0,
            FOREIGN KEY (folder_id) REFERENCES folders(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS subtitles (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            media_id    INTEGER NOT NULL,
            file_path   TEXT    NOT NULL,
            label       TEXT    NOT NULL DEFAULT 'Unknown',
            lang_code   TEXT    NOT NULL DEFAULT '',
            is_external INTEGER NOT NULL DEFAULT 1,
            FOREIGN KEY (media_id) REFERENCES media(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS audio_tracks (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            media_id    INTEGER NOT NULL,
            file_path   TEXT    NOT NULL,
            label       TEXT    NOT NULL DEFAULT 'Unknown',
            lang_code   TEXT    NOT NULL DEFAULT '',
            is_external INTEGER NOT NULL DEFAULT 1,
            FOREIGN KEY (media_id) REFERENCES media(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS progress (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id     INTEGER NOT NULL,
            media_id    INTEGER NOT NULL,
            position    REAL    NOT NULL DEFAULT 0,
            duration    REAL    NOT NULL DEFAULT 0,
            updated_at  INTEGER NOT NULL DEFAULT 0,
            UNIQUE(user_id, media_id)
        );

        CREATE TABLE IF NOT EXISTS users (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            username        TEXT    NOT NULL UNIQUE,
            password_hash   TEXT    NOT NULL,
            role            TEXT    NOT NULL DEFAULT 'user',
            session_token   TEXT    NOT NULL DEFAULT '',
            created_at      INTEGER NOT NULL DEFAULT 0
        );

        CREATE INDEX IF NOT EXISTS idx_media_folder ON media(folder_id);
        CREATE INDEX IF NOT EXISTS idx_media_type   ON media(media_type);
        CREATE INDEX IF NOT EXISTS idx_subs_media   ON subtitles(media_id);
        CREATE INDEX IF NOT EXISTS idx_audio_media  ON audio_tracks(media_id);
        CREATE INDEX IF NOT EXISTS idx_progress_usr ON progress(user_id);
    """)

    # Check if we need to migrate/recreate (e.g. if audio_tracks doesn't exist)
    try:
        c.execute("SELECT 1 FROM audio_tracks LIMIT 1")
    except sqlite3.OperationalError:
        # Table doesn't exist, drop and re-create schema
        c.executescript("""
            DROP TABLE IF EXISTS progress;
            DROP TABLE IF EXISTS subtitles;
            DROP TABLE IF EXISTS audio_tracks;
            DROP TABLE IF EXISTS media;
            DROP TABLE IF EXISTS folders;
            DROP TABLE IF EXISTS users;
        """)
        # Run init again
        init_db()
        return

    conn.commit()
    conn.close()


# ---------------------------------------------------------------------------
# Folder helpers
# ---------------------------------------------------------------------------

def folder_add(path: str, name: str) -> int:
    conn = get_conn()
    try:
        c = conn.execute(
            "INSERT INTO folders (path, name) VALUES (?, ?)", (path, name)
        )
        conn.commit()
        return c.lastrowid
    finally:
        conn.close()


def folder_remove(folder_id: int):
    conn = get_conn()
    try:
        conn.execute("DELETE FROM folders WHERE id=?", (folder_id,))
        conn.commit()
    finally:
        conn.close()


def folder_list():
    conn = get_conn()
    try:
        rows = conn.execute("SELECT * FROM folders ORDER BY name").fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def folder_get(folder_id: int):
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM folders WHERE id=?", (folder_id,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def folder_touch(folder_id: int):
    conn = get_conn()
    try:
        conn.execute("UPDATE folders SET last_scan=? WHERE id=?", (int(time.time()), folder_id))
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Media helpers
# ---------------------------------------------------------------------------

def media_upsert(record: dict) -> int:
    conn = get_conn()
    try:
        existing = conn.execute(
            "SELECT id FROM media WHERE file_path=?", (record["file_path"],)
        ).fetchone()
        if existing:
            mid = existing["id"]
            conn.execute("""
                UPDATE media SET
                    folder_id=:folder_id, file_name=:file_name, title=:title,
                    media_type=:media_type, size=:size, mtime=:mtime,
                    duration=:duration, poster_path=:poster_path
                WHERE id=:id
            """, {**record, "id": mid})
            conn.commit()
            return mid
        else:
            record.setdefault("added_at", int(time.time()))
            c = conn.execute("""
                INSERT INTO media
                    (folder_id, file_path, file_name, title, media_type, size,
                     mtime, duration, poster_path, added_at)
                VALUES
                    (:folder_id, :file_path, :file_name, :title, :media_type,
                     :size, :mtime, :duration, :poster_path, :added_at)
            """, record)
            conn.commit()
            return c.lastrowid
    finally:
        conn.close()


def media_delete_missing(folder_id: int, found_paths: set):
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT id, file_path FROM media WHERE folder_id=?", (folder_id,)
        ).fetchall()
        for row in rows:
            if row["file_path"] not in found_paths:
                conn.execute("DELETE FROM media WHERE id=?", (row["id"],))
        conn.commit()
    finally:
        conn.close()


def media_list(media_type: str = None, search: str = None, limit: int = 500, offset: int = 0):
    conn = get_conn()
    try:
        where = []
        params = []
        if media_type:
            where.append("m.media_type=?")
            params.append(media_type)
        if search:
            where.append("m.title LIKE ?")
            params.append(f"%{search}%")
        clause = ("WHERE " + " AND ".join(where)) if where else ""
        rows = conn.execute(f"""
            SELECT m.*, f.path AS folder_path
            FROM media m
            JOIN folders f ON f.id = m.folder_id
            {clause}
            ORDER BY m.title
            LIMIT ? OFFSET ?
        """, params + [limit, offset]).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def media_get(media_id: int):
    conn = get_conn()
    try:
        row = conn.execute("""
            SELECT m.*, f.path AS folder_path
            FROM media m
            JOIN folders f ON f.id = m.folder_id
            WHERE m.id=?
        """, (media_id,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def media_recent(limit: int = 20):
    conn = get_conn()
    try:
        rows = conn.execute("""
            SELECT m.*, f.path AS folder_path
            FROM media m
            JOIN folders f ON f.id = m.folder_id
            ORDER BY m.added_at DESC
            LIMIT ?
        """, (limit,)).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Subtitle helpers
# ---------------------------------------------------------------------------

def subtitle_upsert(media_id: int, file_path: str, label: str, lang_code: str, is_external: int = 1):
    conn = get_conn()
    try:
        existing = conn.execute(
            "SELECT id FROM subtitles WHERE media_id=? AND file_path=?",
            (media_id, file_path)
        ).fetchone()
        if not existing:
            conn.execute(
                "INSERT INTO subtitles (media_id, file_path, label, lang_code, is_external) VALUES (?,?,?,?,?)",
                (media_id, file_path, label, lang_code, is_external)
            )
            conn.commit()
    finally:
        conn.close()


def subtitle_list(media_id: int):
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM subtitles WHERE media_id=? ORDER BY label",
            (media_id,)
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def subtitle_get(sub_id: int):
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM subtitles WHERE id=?", (sub_id,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def subtitle_clear_by_media(media_id: int):
    conn = get_conn()
    try:
        conn.execute("DELETE FROM subtitles WHERE media_id=?", (media_id,))
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Audio track helpers
# ---------------------------------------------------------------------------

def audio_track_upsert(media_id: int, file_path: str, label: str, lang_code: str, is_external: int = 1):
    conn = get_conn()
    try:
        existing = conn.execute(
            "SELECT id FROM audio_tracks WHERE media_id=? AND file_path=?",
            (media_id, file_path)
        ).fetchone()
        if not existing:
            conn.execute(
                "INSERT INTO audio_tracks (media_id, file_path, label, lang_code, is_external) VALUES (?,?,?,?,?)",
                (media_id, file_path, label, lang_code, is_external)
            )
            conn.commit()
    finally:
        conn.close()


def audio_track_list(media_id: int):
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM audio_tracks WHERE media_id=? ORDER BY label",
            (media_id,)
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def audio_track_get(track_id: int):
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM audio_tracks WHERE id=?", (track_id,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def audio_track_clear_by_media(media_id: int):
    conn = get_conn()
    try:
        conn.execute("DELETE FROM audio_tracks WHERE media_id=?", (media_id,))
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Progress helpers
# ---------------------------------------------------------------------------

def progress_save(user_id: int, media_id: int, position: float, duration: float):
    conn = get_conn()
    try:
        conn.execute("""
            INSERT INTO progress (user_id, media_id, position, duration, updated_at)
            VALUES (?,?,?,?,?)
            ON CONFLICT(user_id, media_id) DO UPDATE SET
                position=excluded.position,
                duration=excluded.duration,
                updated_at=excluded.updated_at
        """, (user_id, media_id, position, duration, int(time.time())))
        conn.commit()
    finally:
        conn.close()


def progress_get(user_id: int, media_id: int):
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM progress WHERE user_id=? AND media_id=?",
            (user_id, media_id)
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def progress_continue(user_id: int, limit: int = 20):
    """Return media items with partial progress (5%–95% watched)."""
    conn = get_conn()
    try:
        rows = conn.execute("""
            SELECT m.*, p.position, p.duration AS prog_duration, f.path AS folder_path
            FROM progress p
            JOIN media m ON m.id = p.media_id
            JOIN folders f ON f.id = m.folder_id
            WHERE p.user_id=?
              AND p.duration > 0
              AND (p.position / p.duration) BETWEEN 0.05 AND 0.95
            ORDER BY p.updated_at DESC
            LIMIT ?
        """, (user_id, limit)).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# User helpers
# ---------------------------------------------------------------------------

def user_create(username: str, password_hash: str, role: str = "user") -> int:
    conn = get_conn()
    try:
        c = conn.execute(
            "INSERT INTO users (username, password_hash, role, created_at) VALUES (?,?,?,?)",
            (username, password_hash, role, int(time.time()))
        )
        conn.commit()
        return c.lastrowid
    finally:
        conn.close()


def user_get_by_username(username: str):
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def user_get_by_token(token: str):
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM users WHERE session_token=?", (token,)
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def user_set_token(user_id: int, token: str):
    conn = get_conn()
    try:
        conn.execute("UPDATE users SET session_token=? WHERE id=?", (token, user_id))
        conn.commit()
    finally:
        conn.close()


def user_logout(user_id: int):
    conn = get_conn()
    try:
        conn.execute("UPDATE users SET session_token='' WHERE id=?", (user_id,))
        conn.commit()
    finally:
        conn.close()


def user_count():
    conn = get_conn()
    try:
        return conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    finally:
        conn.close()
