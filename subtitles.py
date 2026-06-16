"""
subtitles.py - Subtitle handling: SRT→VTT conversion, serving.
Pure stdlib only.
"""

import re
import os
from pathlib import Path


def srt_to_vtt(srt_text: str) -> str:
    """
    Convert SRT subtitle text to WebVTT format.
    Handles multi-line cues and HTML tags.
    """
    lines = srt_text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    vtt_lines = ["WEBVTT", ""]

    i = 0
    while i < len(lines):
        line = lines[i].strip()

        # Skip sequence numbers
        if re.match(r"^\d+$", line):
            i += 1
            continue

        # Timing line: 00:01:23,456 --> 00:01:25,789
        timing_match = re.match(
            r"(\d{2}:\d{2}:\d{2}[,\.]\d{3})\s*-->\s*(\d{2}:\d{2}:\d{2}[,\.]\d{3})",
            line
        )
        if timing_match:
            start = timing_match.group(1).replace(",", ".")
            end   = timing_match.group(2).replace(",", ".")
            vtt_lines.append(f"{start} --> {end}")
            i += 1
            # Collect cue text lines
            while i < len(lines) and lines[i].strip() != "":
                cue_line = lines[i].rstrip()
                # Remove {\\..} SSA-style formatting
                cue_line = re.sub(r"\{\\[^}]+\}", "", cue_line)
                vtt_lines.append(cue_line)
                i += 1
            vtt_lines.append("")
            continue

        i += 1

    return "\n".join(vtt_lines)


def read_subtitle_as_vtt(file_path: str) -> bytes:
    """
    Read a subtitle file and return it as VTT bytes.
    Handles .srt (converted) and .vtt (pass-through) and .ass/.ssa (basic).
    """
    ext = Path(file_path).suffix.lower()

    with open(file_path, "rb") as f:
        raw = f.read()

    # Try UTF-8-BOM first, then UTF-8, then latin-1
    for enc in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = raw.decode("latin-1", errors="replace")

    if ext == ".vtt":
        return text.encode("utf-8")

    if ext == ".srt":
        return srt_to_vtt(text).encode("utf-8")

    if ext in (".ass", ".ssa"):
        # Basic ASS → VTT: strip header, convert dialogue lines
        return _ass_to_vtt(text).encode("utf-8")

    # Fallback: return as-is
    return text.encode("utf-8")


def _ass_to_vtt(ass_text: str) -> str:
    """Very basic ASS/SSA to VTT converter (strips formatting)."""
    lines = ass_text.split("\n")
    vtt_lines = ["WEBVTT", ""]

    in_events = False
    format_fields: list[str] = []

    for line in lines:
        line = line.strip()
        if line.lower() == "[events]":
            in_events = True
            continue
        if in_events:
            if line.startswith("["):
                break
            if line.lower().startswith("format:"):
                format_fields = [f.strip().lower() for f in line[7:].split(",")]
                continue
            if line.lower().startswith("dialogue:") and format_fields:
                parts = line[9:].split(",", len(format_fields) - 1)
                if len(parts) == len(format_fields):
                    data = dict(zip(format_fields, parts))
                    start = _ass_time(data.get("start", "0:00:00.00"))
                    end   = _ass_time(data.get("end", "0:00:00.00"))
                    text  = data.get("text", "").strip()
                    # Strip inline formatting
                    text = re.sub(r"\{[^}]*\}", "", text)
                    text = text.replace("\\N", "\n").replace("\\n", "\n")
                    if text:
                        vtt_lines.append(f"{start} --> {end}")
                        vtt_lines.append(text)
                        vtt_lines.append("")

    return "\n".join(vtt_lines)


def _ass_time(t: str) -> str:
    """Convert ASS time H:MM:SS.cc to WebVTT HH:MM:SS.mmm"""
    try:
        h, m, s = t.strip().split(":")
        sec, cs = s.split(".")
        ms = int(cs) * 10
        return f"{int(h):02d}:{int(m):02d}:{int(sec):02d}.{ms:03d}"
    except Exception:
        return "00:00:00.000"
