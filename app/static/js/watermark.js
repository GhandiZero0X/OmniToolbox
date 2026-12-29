/* Text / Watermark Remover: interactive ROI drag selector, presets, undo/reset & live readout. */
(() => {
  "use strict";

  const OmniUI = (window.OmniUI = window.OmniUI || {});
  const t = (key, vars, fb) => (OmniUI.t ? OmniUI.t(key, vars, fb) : (fb || key));
  const form = document.getElementById("tool-form");
  const stage = document.getElementById("roi-stage");
  if (!form || !stage) return;

  const hiddenClass = "ot-hidden";

  const image = document.getElementById("roi-image");
  const box = document.getElementById("roi-box");
  const hint = document.getElementById("roi-hint");
  const noPreview = document.getElementById("roi-no-preview");
  const emptyState = document.getElementById("roi-empty");
  const readout = document.getElementById("roi-readout");
  const undoBtn = document.getElementById("roi-undo");
  const resetBtn = document.getElementById("roi-reset");

  const fields = {
    left: document.getElementById("roi-left"),
    top: document.getElementById("roi-top"),
    right: document.getElementById("roi-right"),
    bottom: document.getElementById("roi-bottom"),
  };

  const DEFAULT_ROI = [3, 93, 46, 99];
  const PREVIEWABLE = [".jpg", ".jpeg", ".png", ".webp", ".bmp"];
  let currentUrl = null;
  const history = [];

  const clamp = (value) => Math.max(0, Math.min(100, value));
  const round1 = (value) => Math.round(value * 10) / 10;

  function toggleHidden(el, hide) {
    if (el) el.classList.toggle(hiddenClass, hide);
  }

  function currentRoi() {
    return [
      parseFloat(fields.left.value),
      parseFloat(fields.top.value),
      parseFloat(fields.right.value),
      parseFloat(fields.bottom.value),
    ];
  }

  function pushHistory(snapshot) {
    const prev = history[history.length - 1];
    if (prev && prev.every((v, i) => v === snapshot[i])) return;
    history.push(snapshot);
    if (history.length > 25) history.shift();
    if (undoBtn) undoBtn.disabled = history.length === 0;
  }

  function updateReadout(left, top, right, bottom, valid) {
    if (!readout) return;
    if (!valid) {
      readout.textContent = t("tools.image-watermark.roi_invalid", {}, "Invalid ROI");
      readout.classList.add("ot-badge--err");
      return;
    }
    readout.classList.remove("ot-badge--err");
    readout.textContent = `${left.toFixed(1)}%, ${top.toFixed(1)}% \u2192 ${right.toFixed(1)}%, ${bottom.toFixed(1)}%`;
  }

  function drawBox() {
    const [left, top, right, bottom] = currentRoi();
    const valid = [left, top, right, bottom].every((v) => !Number.isNaN(v)) && right > left && bottom > top;

    updateReadout(left, top, right, bottom, valid);
    toggleHidden(box, !valid);
    if (!valid) return;

    box.style.left = left + "%";
    box.style.top = top + "%";
    box.style.width = (right - left) + "%";
    box.style.height = (bottom - top) + "%";
  }

  function setRoi(left, top, right, bottom, recordHistory = true) {
    if (recordHistory) pushHistory(currentRoi());
    fields.left.value = round1(clamp(left));
    fields.top.value = round1(clamp(top));
    fields.right.value = round1(clamp(right));
    fields.bottom.value = round1(clamp(bottom));
    drawBox();
  }

  /* ---------- Presets, Undo & Reset ---------- */
  document.querySelectorAll("[data-roi]").forEach((button) => {
    button.addEventListener("click", () => {
      const [l, t, r, b] = button.dataset.roi.split(",").map(Number);
      setRoi(l, t, r, b, true);
    });
  });

  if (undoBtn) {
    undoBtn.addEventListener("click", () => {
      if (!history.length) return;
      const [l, t, r, b] = history.pop();
      undoBtn.disabled = history.length === 0;
      setRoi(l, t, r, b, false);
    });
  }

  if (resetBtn) {
    resetBtn.addEventListener("click", () => {
      setRoi(...DEFAULT_ROI, true);
    });
  }

  /* ---------- Manual Numeric Inputs ---------- */
  Object.values(fields).forEach((input) => {
    if (!input) return;
    input.addEventListener("focus", () => {
      input.dataset.prevRoi = JSON.stringify(currentRoi());
    });
    input.addEventListener("change", () => {
      if (input.dataset.prevRoi) {
        try {
          pushHistory(JSON.parse(input.dataset.prevRoi));
        } catch (_e) {}
      }
      drawBox();
    });
    input.addEventListener("input", drawBox);
  });

  /* ---------- Pointer-Capture Drag Drawing ---------- */
  let dragStart = null;

  function pointToPercent(event) {
    const rect = image.getBoundingClientRect();
    if (!rect.width || !rect.height) return { x: 0, y: 0 };
    return {
      x: clamp(((event.clientX - rect.left) / rect.width) * 100),
      y: clamp(((event.clientY - rect.top) / rect.height) * 100),
    };
  }

  stage.addEventListener("pointerdown", (event) => {
    if (!image.src || image.classList.contains(hiddenClass)) return;
    event.preventDefault();
    pushHistory(currentRoi());
    stage.setPointerCapture(event.pointerId);
    dragStart = pointToPercent(event);
  });

  stage.addEventListener("pointermove", (event) => {
    if (!dragStart) return;
    const now = pointToPercent(event);
    setRoi(
      Math.min(dragStart.x, now.x),
      Math.min(dragStart.y, now.y),
      Math.max(dragStart.x, now.x),
      Math.max(dragStart.y, now.y),
      false
    );
  });

  const endDrag = (event) => {
    if (!dragStart) return;
    dragStart = null;
    if (stage.hasPointerCapture(event.pointerId)) stage.releasePointerCapture(event.pointerId);
  };
  stage.addEventListener("pointerup", endDrag);
  stage.addEventListener("pointercancel", endDrag);

  /* ---------- Preview of First Queued Image ---------- */
  function clearPreview() {
    if (currentUrl) URL.revokeObjectURL(currentUrl);
    currentUrl = null;
    image.removeAttribute("src");
    toggleHidden(image, true);
    toggleHidden(stage, true);
    toggleHidden(box, true);
    toggleHidden(hint, true);
    toggleHidden(emptyState, false);
  }

  form.addEventListener("filesChanged", (event) => {
    const first = event.detail.files[0];
    clearPreview();
    toggleHidden(noPreview, true);
    if (!first) return;

    const dot = first.name.lastIndexOf(".");
    const ext = dot >= 0 ? first.name.slice(dot).toLowerCase() : "";
    if (!PREVIEWABLE.includes(ext)) {
      toggleHidden(noPreview, false);
      toggleHidden(emptyState, true);
      return;
    }

    currentUrl = URL.createObjectURL(first);
    image.src = currentUrl;
    toggleHidden(emptyState, true);
    toggleHidden(stage, false);
    toggleHidden(image, false);
    toggleHidden(hint, false);
    drawBox();
  });

  drawBox();
})();
