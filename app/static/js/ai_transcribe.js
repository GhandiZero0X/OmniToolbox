/* Local AI Transcriber & Subtitles UI Enhancements:
 * - Shows copyable monospace Transcript Preview on toolResult (strictly textContent)
 * - Disables Burn Subtitles checkbox when an audio-only file is queued
 */
(() => {
  "use strict";

  const OmniUI = (window.OmniUI = window.OmniUI || {});
  const t = (key, vars, fb) => (OmniUI.t ? OmniUI.t(key, vars, fb) : (fb || key));
  const form = document.getElementById("tool-form");
  const previewCard = document.getElementById("transcript-preview-card");
  const previewPre = document.getElementById("transcript-preview-text");
  const previewMeta = document.getElementById("transcript-preview-meta");
  const copyBtn = document.getElementById("copy-transcript-btn");
  const burnCheck = document.getElementById("burn_subtitles");
  const resetBtn = document.getElementById("reset-btn");
  if (!form) return;

  const VIDEO_EXTS = new Set([".mov", ".mp4", ".m4v", ".avi", ".mkv", ".webm", ".3gp"]);

  form.addEventListener("filesChanged", (event) => {
    const first = ((event.detail && event.detail.files) || [])[0];
    if (!burnCheck) return;
    if (!first) {
      burnCheck.disabled = false;
      return;
    }
    const dot = first.name.lastIndexOf(".");
    const ext = dot >= 0 ? first.name.slice(dot).toLowerCase() : "";
    const isVideo = VIDEO_EXTS.has(ext);
    burnCheck.disabled = !isVideo;
    if (!isVideo) burnCheck.checked = false;
  });

  form.addEventListener("toolResult", (event) => {
    const data = event.detail || {};
    const text = (data.preview_text || "").trim();
    if (!previewCard || !previewPre) return;

    if (!text) {
      previewCard.classList.add("ot-hidden");
      previewPre.textContent = "";
      return;
    }

    previewPre.textContent = text;
    if (previewMeta) {
      const lang = data.detected_language ? t("tools.ai-transcribe.js.meta_lang", { lang: data.detected_language }, `lang: ${data.detected_language}`) : "";
      const segs = data.segment_count ? t("tools.ai-transcribe.js.meta_segments", { count: data.segment_count }, `${data.segment_count} segments`) : "";
      previewMeta.textContent = [lang, segs].filter(Boolean).join(" · ") || t("tools.ai-transcribe.js.transcript_fallback", {}, "Transcript");
    }
    previewCard.classList.remove("ot-hidden");
  });

  if (copyBtn && previewPre) {
    copyBtn.addEventListener("click", async () => {
      if (!previewPre.textContent) return;
      try {
        await navigator.clipboard.writeText(previewPre.textContent);
        if (OmniUI.toast) OmniUI.toast.success(t("tools.ai-transcribe.js.copied_toast", {}, "Transcript copied to clipboard."));
      } catch (_err) {
        if (OmniUI.toast) OmniUI.toast.error(t("common.copy_failed", {}, "Copy failed."));
      }
    });
  }

  if (resetBtn && previewCard && previewPre) {
    resetBtn.addEventListener("click", () => {
      previewCard.classList.add("ot-hidden");
      previewPre.textContent = "";
    });
  }
})();
