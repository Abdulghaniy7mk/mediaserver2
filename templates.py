"""
templates.py - Minimal template engine using str.format_map.
Loads HTML files from templates/ directory and fills in context variables.
Pure stdlib.
"""

import os
import html
import json
from pathlib import Path

TEMPLATES_DIR = os.path.join(os.path.dirname(__file__), "templates")


class _SafeDict(dict):
    """Return empty string for missing keys (prevents KeyError)."""
    def __missing__(self, key):
        return ""


def _escape(val) -> str:
    if isinstance(val, str):
        return html.escape(val)
    if isinstance(val, (int, float)):
        return str(val)
    if isinstance(val, (dict, list)):
        return html.escape(json.dumps(val, ensure_ascii=False))
    return str(val)


def render(template_name: str, context: dict) -> str:
    path = os.path.join(TEMPLATES_DIR, template_name)
    with open(path, encoding="utf-8") as f:
        tpl = f.read()

    # Simple {{var}} replacement with auto-escaping
    import re

    def replacer(m):
        key = m.group(1).strip()
        # raw: prefix skips escaping
        if key.startswith("raw:"):
            raw_key = key[4:].strip()
            val = context.get(raw_key, "")
            if isinstance(val, (dict, list)):
                return json.dumps(val, ensure_ascii=False)
            return str(val) if val is not None else ""
        # json: prefix outputs JSON
        if key.startswith("json:"):
            json_key = key[5:].strip()
            val = context.get(json_key, None)
            return json.dumps(val, ensure_ascii=False)
        # Normal escaped
        val = context.get(key, "")
        return _escape(val)

    result = re.sub(r"\{\{(.*?)\}\}", replacer, tpl)
    return result
