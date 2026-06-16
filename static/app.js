/* app.js - Media Server frontend logic */
"use strict";

// ── Toast ─────────────────────────────────────────────────────────────
function toast(msg, type = "success", ms = 3000) {
  let container = document.getElementById("toast-container");
  if (!container) {
    container = document.createElement("div");
    container.id = "toast-container";
    document.body.appendChild(container);
  }
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = msg;
  container.appendChild(el);
  setTimeout(() => el.remove(), ms);
}

// ── API helpers ────────────────────────────────────────────────────────
async function api(method, path, data) {
  const opts = { method, headers: {} };
  if (data) {
    opts.body = JSON.stringify(data);
    opts.headers["Content-Type"] = "application/json";
  }
  const res = await fetch(path, opts);
  const json = await res.json().catch(() => ({}));
  return { ok: res.ok, status: res.status, data: json };
}

// ── Search bar ────────────────────────────────────────────────────────
const searchInput = document.getElementById("search-input");
if (searchInput) {
  let timer;
  searchInput.addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      const q = searchInput.value.trim();
      if (q) {
        window.location.href = `/library?q=${encodeURIComponent(q)}`;
      }
    }, 500);
  });
  searchInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      clearTimeout(timer);
      const q = searchInput.value.trim();
      window.location.href = `/library?q=${encodeURIComponent(q)}`;
    }
  });
}

// ── Scan status polling ───────────────────────────────────────────────
function initScanBadge() {
  const badge = document.getElementById("scan-badge");
  if (!badge) return;
  let interval;
  const poll = async () => {
    const r = await fetch("/api/scan/status");
    if (!r.ok) return;
    const d = await r.json();
    if (d.running) {
      badge.classList.remove("hidden");
      badge.querySelector(".scan-msg").textContent =
        d.total ? `${d.scanned}/${d.total}` : d.message;
    } else {
      badge.classList.add("hidden");
      clearInterval(interval);
    }
  };
  poll();
  interval = setInterval(poll, 1500);
}
initScanBadge();

// ── Settings page ─────────────────────────────────────────────────────
const addFolderForm = document.getElementById("add-folder-form");
if (addFolderForm) {
  addFolderForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const path = document.getElementById("folder-path").value.trim();
    const name = document.getElementById("folder-name").value.trim();
    if (!path) { toast("Enter a folder path", "error"); return; }
    const r = await api("POST", "/api/folders/add", { path, name });
    if (r.ok) {
      toast("Folder added and scan started!");
      setTimeout(() => location.reload(), 800);
    } else {
      toast(r.data.error || "Error adding folder", "error");
    }
  });
}

function removeFolder(id, name) {
  if (!confirm(`Remove folder "${name}"?\nMedia items inside will be removed from the library.`)) return;
  api("POST", "/api/folders/remove", { id }).then(r => {
    if (r.ok) { toast("Folder removed"); setTimeout(() => location.reload(), 600); }
    else       { toast(r.data.error || "Error", "error"); }
  });
}

function rescanFolder(id) {
  api("POST", "/api/scan", { folder_id: id }).then(r => {
    if (r.ok) { toast("Scan started…"); initScanBadge(); }
    else       { toast(r.data.error || "Error", "error"); }
  });
}

function rescanAll() {
  api("POST", "/api/scan", {}).then(r => {
    if (r.ok) { toast("Full scan started…"); initScanBadge(); }
    else       { toast(r.data.error || "Error", "error"); }
  });
}

// ── Video Player ──────────────────────────────────────────────────────
const video = document.getElementById("player");
if (video) {
  const mediaId     = parseInt(video.dataset.mediaId || "0");
  const resumePos   = parseFloat(video.dataset.resumePos || "0");

  const playBtn     = document.getElementById("ctrl-play");
  const seekBar     = document.getElementById("seek-bar");
  const seekFill    = document.getElementById("seek-fill");
  const seekThumb   = document.getElementById("seek-thumb");
  const timeDisplay = document.getElementById("time-display");
  const volSlider   = document.getElementById("vol-slider");
  const volBtn      = document.getElementById("ctrl-vol");
  const fullBtn     = document.getElementById("ctrl-full");
  const subSelect   = document.getElementById("sub-select");
  const speedSelect = document.getElementById("speed-select");
  const videoWrap   = document.getElementById("video-wrap");

  const subtitles   = window.subtitles || [];
  const audioTracks = window.audioTracks || [];

  // Populate subtitles options
  if (subSelect) {
    if (subtitles && subtitles.length) {
      subtitles.forEach(s => {
        const opt = document.createElement("option");
        opt.value = s.id;
        opt.textContent = s.label || "Track";
        subSelect.appendChild(opt);
      });
    } else {
      const subPanel = document.getElementById("sub-panel");
      if (subPanel) subPanel.style.display = "none";
    }
  }

  // Populate audio tracks options
  const audioSelect = document.getElementById("audio-select");
  const audioWarning = document.getElementById("audio-warning");
  if (audioSelect) {
    if (audioTracks && audioTracks.length) {
      audioTracks.forEach(t => {
        const opt = document.createElement("option");
        opt.value = t.id;
        opt.dataset.external = t.is_external ? "1" : "0";
        opt.textContent = `${t.label || 'Track'} [${t.language || 'und'}]` + (t.is_external ? " (External)" : " (Embedded)");
        audioSelect.appendChild(opt);
      });
    } else {
      const audioPanel = document.getElementById("audio-panel");
      if (audioPanel) audioPanel.style.display = "none";
    }
  }

  // Resume playback
  if (resumePos > 5) {
    video.addEventListener("loadedmetadata", () => {
      video.currentTime = resumePos;
    }, { once: true });
  }

  // External audio synchronization state
  let externalAudio = null;
  let userMuted = false;

  function updateMuteState() {
    if (externalAudio) {
      video.muted = true;
      externalAudio.muted = userMuted;
    } else {
      video.muted = userMuted;
    }
    updateVolIcon();
  }

  function switchToDefaultAudio() {
    if (externalAudio) {
      externalAudio.pause();
      externalAudio.remove();
      externalAudio = null;
    }
    updateMuteState();
  }

  function switchToExternalAudio(trackId) {
    if (externalAudio) {
      externalAudio.pause();
      externalAudio.remove();
    }
    externalAudio = document.createElement("audio");
    externalAudio.src = `/stream_audio?id=${trackId}`;
    externalAudio.volume = video.volume;
    externalAudio.playbackRate = video.playbackRate;
    externalAudio.currentTime = video.currentTime;
    document.body.appendChild(externalAudio);

    updateMuteState();

    if (!video.paused) {
      externalAudio.play().catch(err => console.error("External audio autoplay blocked:", err));
    }

    // Sync buffering/play events
    externalAudio.addEventListener("waiting", () => {
      video.pause();
    });
    externalAudio.addEventListener("playing", () => {
      if (!video.paused) video.play();
    });
  }

  if (audioSelect) {
    audioSelect.addEventListener("change", () => {
      const opt = audioSelect.options[audioSelect.selectedIndex];
      if (opt.value === "default") {
        if (audioWarning) audioWarning.classList.add("hidden");
        switchToDefaultAudio();
      } else if (opt.dataset.external === "0") {
        if (audioWarning) audioWarning.classList.remove("hidden");
        switchToDefaultAudio();
      } else {
        if (audioWarning) audioWarning.classList.add("hidden");
        switchToExternalAudio(opt.value);
      }
    });
  }

  // Play / Pause
  function togglePlay() {
    if (video.paused) { video.play(); } else { video.pause(); }
  }
  video.addEventListener("click", togglePlay);
  if (playBtn) playBtn.addEventListener("click", togglePlay);

  video.addEventListener("play",  () => {
    if (playBtn) playBtn.innerHTML = pauseIcon();
    videoWrap.classList.remove("paused");
    if (externalAudio && externalAudio.paused) {
      externalAudio.play().catch(err => console.error(err));
    }
    resetIdleTimer();
  });
  video.addEventListener("pause", () => {
    if (playBtn) playBtn.innerHTML = playIcon();
    videoWrap.classList.add("paused");
    if (externalAudio && !externalAudio.paused) {
      externalAudio.pause();
    }
  });
  videoWrap.classList.add("paused");

  // Seek
  function fmtTime(s) {
    s = Math.floor(s || 0);
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    const sec = s % 60;
    return h > 0
      ? `${h}:${String(m).padStart(2,"0")}:${String(sec).padStart(2,"0")}`
      : `${m}:${String(sec).padStart(2,"0")}`;
  }

  video.addEventListener("timeupdate", () => {
    const pct = video.duration ? (video.currentTime / video.duration) * 100 : 0;
    if (seekFill)  seekFill.style.width  = pct + "%";
    if (seekThumb) seekThumb.style.left  = pct + "%";
    if (timeDisplay) {
      timeDisplay.textContent = `${fmtTime(video.currentTime)} / ${fmtTime(video.duration)}`;
    }
  });

  video.addEventListener("seeking", () => {
    if (externalAudio) {
      externalAudio.currentTime = video.currentTime;
    }
  });

  video.addEventListener("seeked", () => {
    if (externalAudio) {
      externalAudio.currentTime = video.currentTime;
    }
  });

  if (seekBar) {
    const doSeek = (e) => {
      const rect = seekBar.getBoundingClientRect();
      const pct  = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
      video.currentTime = pct * (video.duration || 0);
    };
    let seeking = false;
    seekBar.addEventListener("mousedown", (e) => { seeking = true; doSeek(e); });
    document.addEventListener("mousemove", (e) => { if (seeking) doSeek(e); });
    document.addEventListener("mouseup",   () => { seeking = false; });
    seekBar.addEventListener("touchstart", (e) => doSeek(e.touches[0]), { passive: true });
    seekBar.addEventListener("touchmove",  (e) => doSeek(e.touches[0]), { passive: true });
  }

  // Volume
  if (volSlider) {
    volSlider.addEventListener("input", () => {
      video.volume = volSlider.value / 100;
      if (externalAudio) {
        externalAudio.volume = video.volume;
      }
      userMuted = (video.volume === 0);
      updateMuteState();
    });
  }
  if (volBtn) {
    volBtn.addEventListener("click", () => {
      userMuted = !userMuted;
      updateMuteState();
    });
  }
  function updateVolIcon() {
    if (!volBtn) return;
    const muted = userMuted || video.volume === 0;
    volBtn.innerHTML = muted ? mutedIcon() : volumeIcon();
  }

  // Fullscreen
  if (fullBtn) {
    fullBtn.addEventListener("click", () => {
      if (document.fullscreenElement) {
        document.exitFullscreen();
      } else {
        videoWrap.requestFullscreen();
      }
    });
  }

  // Subtitle track switching
  if (subSelect) {
    subSelect.addEventListener("change", () => {
      const existingTrack = document.getElementById("sub-track");
      if (existingTrack) existingTrack.remove();

      const val = subSelect.value;
      if (val === "off") {
        for (const t of video.textTracks) t.mode = "disabled";
        return;
      }

      const track = document.createElement("track");
      track.id   = "sub-track";
      track.kind = "subtitles";
      track.src  = `/subtitles?id=${val}`;
      track.label = subSelect.options[subSelect.selectedIndex].text;
      track.default = true;
      video.appendChild(track);

      setTimeout(() => {
        for (const t of video.textTracks) {
          t.mode = t.label === track.label ? "showing" : "disabled";
        }
      }, 150);
    });
  }

  // Speed
  if (speedSelect) {
    speedSelect.addEventListener("change", () => {
      const rate = parseFloat(speedSelect.value);
      video.playbackRate = rate;
      if (externalAudio) {
        externalAudio.playbackRate = rate;
      }
    });
  }

  // Keyboard shortcuts
  document.addEventListener("keydown", (e) => {
    if (e.target.tagName === "INPUT" || e.target.tagName === "SELECT") return;
    switch (e.code) {
      case "Space":        e.preventDefault(); togglePlay(); break;
      case "ArrowRight":   e.preventDefault(); video.currentTime += 10; break;
      case "ArrowLeft":    e.preventDefault(); video.currentTime -= 10; break;
      case "ArrowUp":      e.preventDefault(); video.volume = Math.min(1, video.volume + .1); if (externalAudio) externalAudio.volume = video.volume; break;
      case "ArrowDown":    e.preventDefault(); video.volume = Math.max(0, video.volume - .1); if (externalAudio) externalAudio.volume = video.volume; break;
      case "KeyF":         fullBtn && fullBtn.click(); break;
      case "KeyM":         userMuted = !userMuted; updateMuteState(); break;
    }
  });

  // Progress saving
  let lastSave = 0;
  video.addEventListener("timeupdate", () => {
    const now = Date.now();
    if (now - lastSave > 5000 && mediaId && video.currentTime > 3) {
      lastSave = now;
      fetch("/api/progress", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          media_id: mediaId,
          position: video.currentTime,
          duration: video.duration || 0
        })
      }).catch(() => {});
    }
  });

  // Also save on page unload
  window.addEventListener("beforeunload", () => {
    if (mediaId && video.currentTime > 3) {
      navigator.sendBeacon("/api/progress", JSON.stringify({
        media_id: mediaId,
        position: video.currentTime,
        duration: video.duration || 0
      }));
    }
  });

  // Control transparency (idle detection)
  let idleTimer;
  function resetIdleTimer() {
    videoWrap.classList.remove("idle");
    clearTimeout(idleTimer);
    if (!video.paused) {
      idleTimer = setTimeout(() => {
        videoWrap.classList.add("idle");
      }, 5000);
    }
  }

  videoWrap.addEventListener("mousemove", resetIdleTimer);
  videoWrap.addEventListener("click", resetIdleTimer);
}

// ── SVG Icon helpers ──────────────────────────────────────────────────
function playIcon() {
  return `<svg width="20" height="20" fill="currentColor" viewBox="0 0 24 24">
    <polygon points="5,3 19,12 5,21"/></svg>`;
}
function pauseIcon() {
  return `<svg width="20" height="20" fill="currentColor" viewBox="0 0 24 24">
    <rect x="6" y="4" width="4" height="16"/><rect x="14" y="4" width="4" height="16"/></svg>`;
}
function volumeIcon() {
  return `<svg width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24">
    <polygon points="11,5 6,9 2,9 2,15 6,15 11,19"/>
    <path d="M19.07 4.93a10 10 0 0 1 0 14.14M15.54 8.46a5 5 0 0 1 0 7.07"/></svg>`;
}
function mutedIcon() {
  return `<svg width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24">
    <polygon points="11,5 6,9 2,9 2,15 6,15 11,19"/>
    <line x1="23" y1="9" x2="17" y2="15"/><line x1="17" y1="9" x2="23" y2="15"/></svg>`;
}
