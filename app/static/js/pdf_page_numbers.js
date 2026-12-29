/* Live formatted preview badge for PDF Page Numbers & Header/Footer */
(() => {
  "use strict";

  const OmniUI = (window.OmniUI = window.OmniUI || {});
  const t = (key, vars, fb) => (OmniUI.t ? OmniUI.t(key, vars, fb) : (fb || key));
  const presetSelect = document.getElementById("format_preset");
  const customInput = document.getElementById("custom_format");
  const startInput = document.getElementById("start_number");
  const previewBadge = document.getElementById("pn-preview-badge");
  if (!presetSelect || !previewBadge) return;

  function getTemplate(preset) {
    if (preset === "custom") return (customInput && customInput.value) || "{page}";
    if (preset === "page_of") return t("tools.pdf-page-numbers.tpl_page_of", {}, "Page {page} of {total}");
    if (preset === "number_only") return "{page}";
    return "{page} / {total}";
  }

  function updatePreview() {
    const raw = getTemplate(presetSelect.value);
    const start = Math.max(1, parseInt((startInput && startInput.value) || "1", 10) || 1);
    const sampleTotal = start + 11;
    previewBadge.textContent = raw
      .replaceAll("{page}", String(start))
      .replaceAll("{total}", String(sampleTotal));
  }

  [presetSelect, customInput, startInput].filter(Boolean).forEach((el) => {
    el.addEventListener("input", updatePreview);
    el.addEventListener("change", updatePreview);
  });
  updatePreview();
})();
