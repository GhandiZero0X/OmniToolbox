/* Local Video/Audio Preview Player & Timestamp Sync for Media Suite
 * Uses URL.createObjectURL (permitted under media-src 'self' blob:) and revokes
 * previous object URLs cleanly to prevent memory leaks.
 */
(() => {
  "use strict";

  const OmniUI = (window.OmniUI = window.OmniUI || {});
  const t = (key, vars, fb) => (OmniUI.t ? OmniUI.t(key, vars, fb) : (fb || key));
  const form = document.getElementById("tool-form");
  if (!form) return;

  const previewCard = document.getElementById("media-preview-card");
  const mediaEl = document.getElementById("media-preview-el");
  const durationBadge = document.getElementById("media-duration");
  const currentBadge = document.getElementById("media-current");
  const setStartBtn = document.getElementById("set-start-btn");
  const setEndBtn = document.getElementById("set-end-btn");
  const startInput = document.getElementById("start_time");
  const endInput = document.getElementById("end_time");
  const resetBtn = document.getElementById("reset-btn");

  const audioFileInput = document.getElementById("audio_file");
  const audioFileMeta = document.getElementById("audio-file-meta");

  let objectUrl = null;

  function formatTimecode(seconds) {
    const safe = Math.max(0, Number(seconds) || 0);
    const totalMs = Math.round(safe * 1000);
    const hrs = Math.floor(totalMs / 3600000);
    const mins = Math.floor((totalMs % 3600000) / 60000);
    const secs = Math.floor((totalMs % 60000) / 1000);
    const ms = totalMs % 1000;
    const pad2 = (n) => String(n).padStart(2, "0");
    const pad3 = (n) => String(n).padStart(3, "0");
    return `${pad2(hrs)}:${pad2(mins)}:${pad2(secs)}.${pad3(ms)}`;
  }

  function formatBytes(bytes) {
    const units = ["B", "KB", "MB", "GB"];
    let size = Number(bytes) || 0;
    let idx = 0;
    while (size >= 1024 && idx < units.length - 1) {
      size /= 1024;
      idx += 1;
    }
    return (idx === 0 ? size.toFixed(0) : size.toFixed(2)) + " " + units[idx];
  }

  function clearPreview() {
    if (mediaEl) {
      mediaEl.pause();
      mediaEl.removeAttribute("src");
      mediaEl.load();
    }
    if (objectUrl) {
      URL.revokeObjectURL(objectUrl);
      objectUrl = null;
    }
    if (previewCard) previewCard.classList.add("ot-hidden");
    if (durationBadge) durationBadge.textContent = "--:--:--";
    if (currentBadge) currentBadge.textContent = "00:00:00.000";
  }

  function loadPreview(file) {
    if (!previewCard || !mediaEl) return;
    if (objectUrl) {
      URL.revokeObjectURL(objectUrl);
      objectUrl = null;
    }
    objectUrl = URL.createObjectURL(file);
    mediaEl.src = objectUrl;
    previewCard.classList.remove("ot-hidden");
  }

  if (mediaEl) {
    mediaEl.addEventListener("loadedmetadata", () => {
      const dur = Number(mediaEl.duration);
      if (durationBadge && Number.isFinite(dur) && dur >= 0) {
        durationBadge.textContent = formatTimecode(dur);
      }
      if (endInput && !endInput.value && Number.isFinite(dur) && dur > 0) {
        endInput.placeholder = formatTimecode(dur);
      }
    });

    mediaEl.addEventListener("timeupdate", () => {
      if (currentBadge) currentBadge.textContent = formatTimecode(mediaEl.currentTime);
    });
  }

  if (setStartBtn && mediaEl && startInput) {
    setStartBtn.addEventListener("click", () => {
      startInput.value = formatTimecode(mediaEl.currentTime);
      startInput.dispatchEvent(new Event("input"));
    });
  }

  if (setEndBtn && mediaEl && endInput) {
    setEndBtn.addEventListener("click", () => {
      endInput.value = formatTimecode(mediaEl.currentTime);
      endInput.dispatchEvent(new Event("input"));
    });
  }

  form.addEventListener("filesChanged", (event) => {
    const files = (event.detail && event.detail.files) || [];
    if (files.length === 1) {
      loadPreview(files[0]);
    } else {
      clearPreview();
    }
  });

  if (audioFileInput && audioFileMeta) {
    const syncAudioMeta = () => {
      const file = audioFileInput.files && audioFileInput.files[0];
      if (!file) {
        audioFileMeta.textContent = t("tools.media-audio-track.no_audio_selected", {}, "No replacement audio selected yet.");
      } else {
        audioFileMeta.textContent = `${file.name} (${formatBytes(file.size)})`;
      }
    };
    audioFileInput.addEventListener("change", syncAudioMeta);
    syncAudioMeta();
  }

  if (resetBtn) {
    resetBtn.addEventListener("click", () => {
      clearPreview();
      if (audioFileInput) {
        audioFileInput.value = "";
        audioFileInput.dispatchEvent(new Event("change"));
      }
    });
  }

  window.addEventListener("beforeunload", clearPreview);
})();
