"""
scan.py - Recursive media library scanner.
Detects video, subtitle, and poster files using os.walk.
Pure stdlib only.
"""

import os
import time
import threading
from pathlib import Path
import database as db

VIDEO_EXTS    = {".mp4", ".mkv", ".avi", ".webm", ".mov", ".m4v", ".ts", ".flv", ".wmv", ".ogv"}
SUBTITLE_EXTS = {".srt", ".vtt", ".ass", ".ssa", ".sub"}
IMAGE_EXTS    = {".jpg", ".jpeg", ".png", ".webp"}
AUDIO_EXTS    = {".mp3", ".aac", ".flac", ".ogg", ".m4a", ".wav"}

# Language hints parsed from filename suffixes like movie.en.srt
LANG_CODES = {
    "en": "English", "ar": "Arabic", "fr": "French", "de": "German",
    "es": "Spanish", "it": "Italian", "pt": "Portuguese", "ru": "Russian",
    "ja": "Japanese", "ko": "Korean", "zh": "Chinese", "nl": "Dutch",
    "pl": "Polish", "tr": "Turkish", "fa": "Persian", "hi": "Hindi",
    "sv": "Swedish", "no": "Norwegian", "da": "Danish", "fi": "Finnish",
}

_scan_lock    = threading.Lock()
_scan_running = False
_scan_status  = {"running": False, "message": "Idle", "scanned": 0, "total": 0}


def scan_status() -> dict:
    return dict(_scan_status)


def _set_status(running: bool, message: str, scanned: int = 0, total: int = 0):
    global _scan_running
    _scan_running = running
    _scan_status.update(running=running, message=message, scanned=scanned, total=total)


def _clean_title(stem: str) -> str:
    """Best-effort title from a filename stem."""
    import re
    # Remove common quality tags
    title = re.sub(
        r"\b(1080p|720p|480p|4k|uhd|hdr|bluray|blu.ray|dvdrip|webrip|web.dl"
        r"|hevc|x264|x265|h264|h265|aac|ac3|dts|remux|proper)\b",
        "", stem, flags=re.IGNORECASE
    )
    title = re.sub(r"[\._\-]+", " ", title)
    title = re.sub(r"\s+", " ", title).strip()
    # Title-case
    return title.title() if title else stem


def _parse_subtitle_label(path: str) -> tuple[str, str]:
    """
    Return (label, lang_code) for a subtitle file.
    Examples:
        movie.en.srt    -> ("English", "en")
        movie.srt       -> ("Default", "")
        movie.ar.srt    -> ("Arabic", "ar")
    """
    stem = Path(path).stem  # e.g. "movie.en"
    parts = stem.rsplit(".", 1)
    if len(parts) == 2:
        possible_lang = parts[1].lower()
        if possible_lang in LANG_CODES:
            return LANG_CODES[possible_lang], possible_lang
    return "Default", ""


def _find_subtitles_for_video(video_path: str, all_files: list) -> list[dict]:
    """
    Find subtitle files that match a given video file.
    Match rule: subtitle stem starts with video stem.
    """
    video_stem = Path(video_path).stem.lower()
    subs = []
    for fpath in all_files:
        if Path(fpath).suffix.lower() not in SUBTITLE_EXTS:
            continue
        sub_stem = Path(fpath).stem.lower()
        # Check if subtitle belongs to this video
        if sub_stem == video_stem or sub_stem.startswith(video_stem + "."):
            label, lang = _parse_subtitle_label(fpath)
            subs.append({"file_path": fpath, "label": label, "lang_code": lang})
    return subs


def _find_audio_for_video(video_path: str, all_files: list) -> list[dict]:
    """
    Find audio files that match a given video file.
    Match rule: audio stem starts with video stem.
    """
    video_stem = Path(video_path).stem.lower()
    audios = []
    for fpath in all_files:
        if Path(fpath).suffix.lower() not in AUDIO_EXTS:
            continue
        audio_stem = Path(fpath).stem.lower()
        if audio_stem == video_stem or audio_stem.startswith(video_stem + "."):
            label, lang = _parse_subtitle_label(fpath)
            if label == "Default":
                label = "External Audio"
            else:
                label = f"{label} (External)"
            audios.append({"file_path": fpath, "label": label, "lang_code": lang})
    return audios


def _parse_sidecar_json(video_path: str) -> dict:
    """Look for movie.json or movie.mp4.json and load its contents."""
    import json
    paths_to_try = [
        video_path.rsplit(".", 1)[0] + ".json",
        video_path + ".json"
    ]
    for p in paths_to_try:
        if os.path.isfile(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
    return {}



def _find_poster_for_video(video_path: str, all_files: list) -> str:
    """Return poster image path if found beside the video, else ''."""
    video_stem = Path(video_path).stem.lower()
    for fpath in all_files:
        if Path(fpath).suffix.lower() not in IMAGE_EXTS:
            continue
        img_stem = Path(fpath).stem.lower()
        if img_stem == video_stem or img_stem in ("poster", "cover", "thumb", "thumbnail"):
            return fpath
    return ""


def _scan_folder(folder: dict):
    folder_id   = folder["id"]
    folder_path = folder["path"]

    if not os.path.isdir(folder_path):
        _set_status(False, f"Folder not found: {folder_path}")
        return

    # Collect all files first for cross-reference
    all_files: list[str] = []
    for root, dirs, files in os.walk(folder_path):
        # Skip hidden directories
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for fname in files:
            if not fname.startswith("."):
                all_files.append(os.path.join(root, fname))

    video_files = [f for f in all_files if Path(f).suffix.lower() in VIDEO_EXTS]
    _set_status(True, f"Scanning {folder_path}…", 0, len(video_files))

    found_paths: set[str] = set()

    for i, vpath in enumerate(video_files):
        _set_status(True, f"Indexing {os.path.basename(vpath)}", i + 1, len(video_files))

        stem    = Path(vpath).stem
        title   = _clean_title(stem)
        stat    = os.stat(vpath)
        poster  = _find_poster_for_video(vpath, all_files)

        record = {
            "folder_id":  folder_id,
            "file_path":  vpath,
            "file_name":  os.path.basename(vpath),
            "title":      title,
            "media_type": "movie",
            "size":       stat.st_size,
            "mtime":      int(stat.st_mtime),
            "duration":   0.0,
            "poster_path": poster,
        }

        media_id = db.media_upsert(record)
        found_paths.add(vpath)

        # Clear existing subtitles/audio tracks to sync fresh scan state
        db.subtitle_clear_by_media(media_id)
        db.audio_track_clear_by_media(media_id)

        # 1. Link external subtitles
        subs = _find_subtitles_for_video(vpath, all_files)
        for sub in subs:
            db.subtitle_upsert(media_id, sub["file_path"], sub["label"], sub["lang_code"], is_external=1)

        # 2. Link external audio tracks
        audios = _find_audio_for_video(vpath, all_files)
        for audio in audios:
            db.audio_track_upsert(media_id, audio["file_path"], audio["label"], audio["lang_code"], is_external=1)

        # 3. Parse sidecar JSON metadata
        meta = _parse_sidecar_json(vpath)
        if meta:
            # Add embedded audio tracks defined in JSON
            for track in meta.get("audio_tracks", []):
                t_id = track.get("id", "embedded_audio")
                t_lang = track.get("lang", "")
                t_label = track.get("label", "Embedded Audio")
                db.audio_track_upsert(media_id, f"embedded:{t_id}", t_label, t_lang, is_external=0)
            
            # Add embedded subtitles defined in JSON
            for track in meta.get("subtitle_tracks", []):
                t_id = track.get("id", "embedded_sub")
                t_lang = track.get("lang", "")
                t_label = track.get("label", "Embedded Subtitle")
                db.subtitle_upsert(media_id, f"embedded:{t_id}", t_label, t_lang, is_external=0)

    # Remove DB records for deleted files
    db.media_delete_missing(folder_id, found_paths)
    db.folder_touch(folder_id)
    _set_status(False, f"Scan complete: {folder_path}", len(video_files), len(video_files))


def scan_folder_bg(folder: dict):
    """Launch folder scan in background thread."""
    def _run():
        with _scan_lock:
            _scan_folder(folder)
    t = threading.Thread(target=_run, daemon=True)
    t.start()


def scan_all_bg():
    """Scan every enabled folder in background."""
    def _run():
        with _scan_lock:
            folders = db.folder_list()
            for folder in folders:
                if folder["enabled"]:
                    _scan_folder(folder)
            _set_status(False, "All folders scanned.")
    t = threading.Thread(target=_run, daemon=True)
    t.start()
