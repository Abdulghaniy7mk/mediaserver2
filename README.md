# 🎬 Media Server

A **lightweight, self-hosted media server** written in pure Python standard library.
No third-party dependencies. Runs on Linux, macOS, Windows, and Termux.

---

## Features

| Feature | Status |
|---|---|
| Add media folders from the UI | ✅ |
| Recursive subfolder scanning | ✅ |
| Movie/video library grid | ✅ |
| Browser HTML5 video player | ✅ |
| External subtitles (.srt/.vtt/.ass) | ✅ |
| SRT → VTT conversion in Python | ✅ |
| Subtitle language detection | ✅ |
| Resume watching (progress saved) | ✅ |
| Keyboard shortcuts in player | ✅ |
| Search bar | ✅ |
| Continue watching section | ✅ |
| User login with session cookies | ✅ |
| PBKDF2 password hashing | ✅ |
| HTTP range requests for streaming | ✅ |
| Directory traversal protection | ✅ |
| First-run setup wizard | ✅ |
| Dark responsive UI | ✅ |
| Zero dependencies | ✅ |

---

## Quick Start

```bash
# Run the server
python app.py

# Custom port
PORT=9000 python app.py
```

Open **http://localhost:8080** in your browser.

On first run you'll be taken to the **setup page** to create your admin account.

---

## Adding Media

1. Go to **Settings** (`/settings`)
2. Enter the absolute path to your media folder, e.g.:
   - `/home/user/Movies`
   - `/mnt/usb/Videos`
   - `D:\Movies` (Windows)
3. Click **Add & Scan** — all subfolders are scanned recursively

---

## Subtitle Support

Place subtitle files **beside the video** with the same base filename:

```
The.Matrix.1999.1080p.mkv
The.Matrix.1999.1080p.srt          → Default
The.Matrix.1999.1080p.en.srt       → English
The.Matrix.1999.1080p.ar.srt       → Arabic
The.Matrix.1999.1080p.vtt          → (pass-through)
```

Supported formats: `.srt`, `.vtt`, `.ass`, `.ssa`

---

## Player Controls

| Key | Action |
|---|---|
| `Space` | Play / Pause |
| `← →` | Seek ±10 seconds |
| `↑ ↓` | Volume |
| `F` | Fullscreen |
| `M` | Mute |

---

## Supported Video Formats

`.mp4`, `.mkv`, `.avi`, `.webm`, `.mov`, `.m4v`, `.ts`, `.flv`, `.wmv`, `.ogv`

> Playback depends on browser codec support. For best compatibility use **MP4/H.264** or **WebM/VP9**.

---

## Project Structure

```
media_server/
├── app.py          ← Entry point, HTTP server
├── database.py     ← SQLite data layer
├── auth.py         ← Login, sessions, password hashing
├── scan.py         ← Recursive folder scanner
├── subtitles.py    ← SRT/ASS → VTT converter
├── routes.py       ← All URL routing & handlers
├── templates.py    ← Minimal template engine
├── templates/
│   ├── login.html
│   ├── setup.html
│   ├── home.html
│   ├── library.html
│   ├── player.html
│   ├── settings.html
│   └── error.html
└── static/
    ├── style.css
    ├── app.js
    └── icons/
        └── default_poster.svg
```

---

## Environment Variables

| Variable | Default | Description |
|---|---|---|
| `PORT` | `8080` | Server port |
| `HOST` | `0.0.0.0` | Bind address |

---

## Security Notes

- Passwords hashed with **PBKDF2-HMAC-SHA256** (260,000 iterations)
- Session tokens are 64-character random hex strings
- File streaming checks paths are within registered folders
- Directory traversal prevention on all file paths
- Change the default `admin/admin` password immediately in Settings (or create your own account in setup)

---

## Known Limitations

- No transcoding (browser plays natively supported formats only)
- No embedded audio track switching for MKV/MP4 multi-audio containers
- No internet metadata scraping
- No DLNA/Chromecast support
- Single-user sessions (multi-user accounts stored, one session per user)

## Contributing

Contributions are welcome.

If you find a bug, have an idea for a feature, or want to improve the codebase:

1. Fork the repository
2. Create a feature branch
3. Commit your changes
4. Open a pull request

Please keep changes focused and provide a clear description of what was modified.

Before submitting:

* Run basic testing
* Avoid committing generated files
* Do not commit databases, secrets, logs, or media files
* Follow the existing project style

---

## Security

If you discover a security issue, please report it privately before creating a public issue.

Do not publish exploits, credentials, or sensitive information.

Recommended deployment practices:

* Change the default administrator password immediately
* Keep the server behind a trusted network or reverse proxy
* Use HTTPS when exposing the server remotely
* Keep backups of important data

---

## License

MIT License

Copyright (c) 2026

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files, to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software.

See the LICENSE file for full license text.

---

## Acknowledgements

Inspired by lightweight self-hosted media servers such as Jellyfin, Plex, Emby, VLC, and mpv while remaining focused on simplicity and minimal dependencies.

---

## Roadmap

Planned improvements:

* Multi-user session support
* Embedded subtitle metadata support
* Embedded audio-track metadata support
* Poster and thumbnail caching
* Favorites and playlists
* Continue Watching improvements
* Better mobile experience
* Optional FFmpeg integration
* Optional metadata providers
* Backup and restore tools
