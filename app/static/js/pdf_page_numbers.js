/* Live formatted preview badge for PDF Page Numbers & Header/Footer */
(() => {
  "use strict";

  const presetSelect = document.getElementById("format_preset");
  const customInput = document.getElementById("custom_format");
  const startInput = document.getElementById("start_number");
  const previewBadge = document.getElementById("pn-preview-badge");
  if (!presetSelect || !previewBadge) return;

  const PRESETS = {
    slash: "{page} / {total}",
    page_of: "Page {page} of {total}",
    number_only: "{page}",
  };

  function updatePreview() {
    const preset = presetSelect.value;
    const raw = preset === "custom" ? ((customInput && customInput.value) || "{page}") : (PRESETS[preset] || "{page} / {total}");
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
