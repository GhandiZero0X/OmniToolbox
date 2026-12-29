/* Local AI OCR UI Enhancements:
 * - Dynamically adds installed Tesseract languages from /api/system-status
 * - Renders copyable Extracted Text Preview cleanly via textContent
 */
(() => {
  "use strict";

  const OmniUI = (window.OmniUI = window.OmniUI || {});
  const t = (key, vars, fb) => (OmniUI.t ? OmniUI.t(key, vars, fb) : (fb || key));
  const form = document.getElementById("tool-form");
  const langSelect = document.getElementById("ocr-language");
  const previewCard = document.getElementById("ocr-preview-card");
  const previewPre = document.getElementById("ocr-preview-text");
  const copyBtn = document.getElementById("copy-ocr-btn");
  const resetBtn = document.getElementById("reset-btn");
  if (!form) return;

  function hydrateLanguages(statusPayload) {
    if (!langSelect || !statusPayload || !statusPayload.dependencies || !statusPayload.dependencies.ocr) return;
    const installed = statusPayload.dependencies.ocr.languages || [];
    if (!installed.length) return;

    const existing = new Set(Array.from(langSelect.options).map((o) => o.value));
    installed.forEach((code) => {
      if (existing.has(code)) return;
      const opt = document.createElement("option");
      opt.value = code;
      opt.textContent = `${code.toUpperCase()}${t("tools.ai-ocr.js.installed_suffix", {}, " (installed)")}`;
      langSelect.append(opt);
      existing.add(code);
    });
  }

  if (OmniUI.systemStatus) hydrateLanguages(OmniUI.systemStatus);
  window.addEventListener("omni:systemStatus", (e) => hydrateLanguages(e.detail));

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
    previewCard.classList.remove("ot-hidden");
  });

  if (copyBtn && previewPre) {
    copyBtn.addEventListener("click", async () => {
      if (!previewPre.textContent) return;
      try {
        await navigator.clipboard.writeText(previewPre.textContent);
        if (OmniUI.toast) OmniUI.toast.success(t("tools.ai-ocr.js.copied_toast", {}, "Extracted text copied to clipboard."));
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
