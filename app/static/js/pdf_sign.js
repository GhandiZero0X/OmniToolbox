/* Visual PDF Sign / Stamp Controller
 * - Upload PDF -> render page previews (/pdf/sign/upload)
 * - Draggable + resizable normalized overlay directly on PDF preview page
 * - Signature source: inline transparent <canvas> signature pad OR uploaded PNG/WebP
 * - Submit to /pdf/sign/apply/<job_id> with CSRF via OmniUI.http.upload
 */
(() => {
  "use strict";

  const OmniUI = (window.OmniUI = window.OmniUI || {});
  const t = (key, vars, fb) => (OmniUI.t ? OmniUI.t(key, vars, fb) : (fb || key));

  const dropzone = document.getElementById("sign-dropzone");
  const pdfInput = document.getElementById("sign-pdf-input");
  const uploadSection = document.getElementById("sign-upload-section");
  const editorSection = document.getElementById("sign-editor-section");
  const uploadProgressWrap = document.getElementById("sign-upload-progress");
  const uploadStatusText = document.getElementById("sign-upload-status");
  const uploadPercentText = document.getElementById("sign-upload-percent");
  const uploadProgressBar = document.getElementById("sign-upload-bar");

  const prevBtn = document.getElementById("sign-prev-page");
  const nextBtn = document.getElementById("sign-next-page");
  const pageIndicator = document.getElementById("sign-page-indicator");
  const coordReadout = document.getElementById("sign-coord-readout");
  const resetBtn = document.getElementById("sign-reset-btn");

  const stage = document.getElementById("sign-stage");
  const pageImg = document.getElementById("sign-page-img");
  const overlay = document.getElementById("sign-overlay");
  const overlayImg = document.getElementById("sign-overlay-img");
  const overlayPlaceholder = document.getElementById("sign-overlay-placeholder");
  const resizeHandle = document.getElementById("sign-resize-handle");

  const srcDrawRadio = document.getElementById("src-draw");
  const srcUploadRadio = document.getElementById("src-upload");
  const padCanvas = document.getElementById("sign-pad");
  const padClearBtn = document.getElementById("sign-pad-clear");
  const inkButtons = Array.from(document.querySelectorAll("[data-ink-color]"));
  const stampInput = document.getElementById("stamp-file-input");
  const stampMeta = document.getElementById("stamp-file-meta");

  const opacityInput = document.getElementById("sign-opacity");
  const opacityVal = document.getElementById("sign-opacity-val");
  const scopeCurrentRadio = document.getElementById("scope-current");
  const scopeAllRadio = document.getElementById("scope-all");

  const alertBox = document.getElementById("sign-alert");
  const applyBtn = document.getElementById("sign-apply-btn");
  const downloadLink = document.getElementById("sign-download-link");
  const downloadMeta = document.getElementById("sign-download-meta");

  if (!dropzone || !pdfInput || !stage || !overlay || !padCanvas) return;

  let jobId = null;
  let pages = [];
  let currentPage = 0;
  let busy = false;

  // Normalized placement box relative to page (0.0 .. 1.0)
  let box = { x: 0.62, y: 0.78, w: 0.26, h: 0.11 };

  // Signature state
  let inkColor = "#111827";
  let padHasInk = false;
  let uploadedStampFile = null;
  let uploadedStampUrl = null;

  const padCtx = padCanvas.getContext("2d");
  padCanvas.width = 480;
  padCanvas.height = 180;
  padCtx.lineCap = "round";
  padCtx.lineJoin = "round";
  padCtx.lineWidth = 3.2;

  function showError(msg) {
    if (alertBox) {
      alertBox.textContent = msg;
      alertBox.classList.remove("ot-hidden");
    }
    if (OmniUI.toast) OmniUI.toast.error(msg);
  }

  function hideAlert() {
    if (!alertBox) return;
    alertBox.classList.add("ot-hidden");
    alertBox.textContent = "";
  }

  function formatBytes(bytes) {
    const units = ["B", "KB", "MB"];
    let size = Number(bytes) || 0;
    let i = 0;
    while (size >= 1024 && i < units.length - 1) {
      size /= 1024;
      i += 1;
    }
    return (i === 0 ? size.toFixed(0) : size.toFixed(2)) + " " + units[i];
  }

  function activeSource() {
    return srcUploadRadio && srcUploadRadio.checked ? "upload" : "draw";
  }

  function syncOverlayBox() {
    box.w = Math.max(0.05, Math.min(0.95, box.w));
    box.h = Math.max(0.03, Math.min(0.95, box.h));
    box.x = Math.max(0, Math.min(1 - box.w, box.x));
    box.y = Math.max(0, Math.min(1 - box.h, box.y));

    overlay.style.left = `${(box.x * 100).toFixed(2)}%`;
    overlay.style.top = `${(box.y * 100).toFixed(2)}%`;
    overlay.style.width = `${(box.w * 100).toFixed(2)}%`;
    overlay.style.height = `${(box.h * 100).toFixed(2)}%`;

    const op = Math.max(10, Math.min(100, parseInt(opacityInput.value, 10) || 100));
    overlayImg.style.opacity = String(op / 100);
    if (opacityVal) opacityVal.textContent = String(op);

    if (coordReadout) {
      coordReadout.textContent = `x:${(box.x * 100).toFixed(1)}% y:${(box.y * 100).toFixed(1)}% · ${(box.w * 100).toFixed(1)}%×${(box.h * 100).toFixed(1)}%`;
    }
  }

  function syncOverlayImage() {
    const mode = activeSource();
    let src = "";
    if (mode === "upload" && uploadedStampUrl) {
      src = uploadedStampUrl;
    } else if (mode === "draw" && padHasInk) {
      src = padCanvas.toDataURL("image/png");
    }

    if (src) {
      overlayImg.src = src;
      overlayImg.classList.remove("ot-hidden");
      overlayPlaceholder.classList.add("ot-hidden");
    } else {
      overlayImg.removeAttribute("src");
      overlayImg.classList.add("ot-hidden");
      overlayPlaceholder.classList.remove("ot-hidden");
    }
    updateApplyEnabled();
  }

  function updateApplyEnabled() {
    const hasStamp = activeSource() === "upload" ? Boolean(uploadedStampFile) : padHasInk;
    applyBtn.disabled = busy || !jobId || !hasStamp;
  }

  function showPage(index) {
    if (!pages.length) return;
    currentPage = Math.max(0, Math.min(pages.length - 1, index));
    pageImg.src = pages[currentPage].preview_url;
    if (pageIndicator) pageIndicator.textContent = t("tools.pdf-sign.js.page_indicator", { current: currentPage + 1, total: pages.length }, `Page ${currentPage + 1} / ${pages.length}`);
    if (prevBtn) prevBtn.disabled = currentPage === 0;
    if (nextBtn) nextBtn.disabled = currentPage === pages.length - 1;
    syncOverlayBox();
  }

  /* ---------- PDF Upload ---------- */
  async function handlePdfUpload(fileList) {
    if (busy || !fileList || !fileList.length) return;
    const file = fileList[0];
    if (!file.name.toLowerCase().endsWith(".pdf")) {
      showError(t("tools.pdf-sign.js.invalid_pdf", {}, "Please choose a valid .pdf file."));
      return;
    }

    hideAlert();
    busy = true;
    updateApplyEnabled();
    downloadLink.classList.add("ot-hidden");
    if (downloadMeta) downloadMeta.classList.add("ot-hidden");
    uploadProgressWrap.classList.remove("ot-hidden");
    uploadProgressBar.style.width = "0%";
    uploadProgressBar.classList.remove("is-indeterminate");
    uploadStatusText.textContent = t("tools.pdf-sign.js.uploading_pdf", {}, "Uploading PDF...");
    uploadPercentText.textContent = "0%";

    const fd = new FormData();
    fd.append("files", file, file.name);

    const res = await OmniUI.http.upload("/pdf/sign/upload", fd, {
      onProgress: (pct) => {
        if (pct >= 100) {
          uploadProgressBar.style.width = "100%";
          uploadProgressBar.classList.add("is-indeterminate");
          uploadStatusText.textContent = t("tools.pdf-sign.js.rendering_pages", {}, "Rendering PDF pages...");
          uploadPercentText.textContent = "";
        } else {
          uploadProgressBar.style.width = `${pct}%`;
          uploadPercentText.textContent = `${Math.round(pct)}%`;
        }
      },
    });

    busy = false;
    uploadProgressWrap.classList.add("ot-hidden");

    if (!res.ok || !res.data || !Array.isArray(res.data.pages) || !res.data.pages.length) {
      showError(res.error || t("tools.pdf-sign.js.load_failed", {}, "Failed to load PDF pages."));
      updateApplyEnabled();
      return;
    }

    jobId = res.data.job_id;
    pages = res.data.pages;
    uploadSection.classList.add("ot-hidden");
    editorSection.classList.remove("ot-hidden");
    showPage(0);
    syncOverlayImage();
    if (OmniUI.toast) {
      const lKey = pages.length === 1 ? "tools.pdf-sign.js.loaded_one" : "tools.pdf-sign.js.loaded_other";
      OmniUI.toast.success(t(lKey, { count: pages.length }, `Loaded ${pages.length} page${pages.length === 1 ? "" : "s"}. Position your signature and apply.`));
    }
  }

  dropzone.addEventListener("click", () => { if (!busy) pdfInput.click(); });
  dropzone.addEventListener("keydown", (e) => {
    if ((e.key === "Enter" || e.key === " ") && !busy) {
      e.preventDefault();
      pdfInput.click();
    }
  });
  pdfInput.addEventListener("change", () => {
    if (pdfInput.files.length) handlePdfUpload(pdfInput.files);
    pdfInput.value = "";
  });
  ["dragenter", "dragover"].forEach((ev) => {
    dropzone.addEventListener(ev, (e) => {
      e.preventDefault();
      dropzone.classList.add("is-dragover");
    });
  });
  ["dragleave", "drop"].forEach((ev) => {
    dropzone.addEventListener(ev, (e) => {
      e.preventDefault();
      dropzone.classList.remove("is-dragover");
    });
  });
  dropzone.addEventListener("drop", (e) => {
    if (!busy && e.dataTransfer && e.dataTransfer.files.length) handlePdfUpload(e.dataTransfer.files);
  });

  if (prevBtn) prevBtn.addEventListener("click", () => showPage(currentPage - 1));
  if (nextBtn) nextBtn.addEventListener("click", () => showPage(currentPage + 1));

  if (resetBtn) {
    resetBtn.addEventListener("click", () => {
      if (busy) return;
      jobId = null;
      pages = [];
      currentPage = 0;
      pageImg.removeAttribute("src");
      editorSection.classList.add("ot-hidden");
      uploadSection.classList.remove("ot-hidden");
      downloadLink.classList.add("ot-hidden");
      if (downloadMeta) downloadMeta.classList.add("ot-hidden");
      hideAlert();
      updateApplyEnabled();
    });
  }

  /* ---------- Overlay Drag & Corner Resize ---------- */
  let pointerAction = null;

  overlay.addEventListener("pointerdown", (e) => {
    if (e.target === resizeHandle) return;
    e.preventDefault();
    const rect = stage.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    overlay.setPointerCapture(e.pointerId);
    pointerAction = {
      type: "move",
      startX: e.clientX,
      startY: e.clientY,
      origX: box.x,
      origY: box.y,
      stageW: rect.width,
      stageH: rect.height,
    };
  });

  resizeHandle.addEventListener("pointerdown", (e) => {
    e.preventDefault();
    e.stopPropagation();
    const rect = stage.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    resizeHandle.setPointerCapture(e.pointerId);
    pointerAction = {
      type: "resize",
      startX: e.clientX,
      startY: e.clientY,
      origW: box.w,
      origH: box.h,
      stageW: rect.width,
      stageH: rect.height,
    };
  });

  function onPointerMove(e) {
    if (!pointerAction) return;
    const dx = (e.clientX - pointerAction.startX) / pointerAction.stageW;
    const dy = (e.clientY - pointerAction.startY) / pointerAction.stageH;
    if (pointerAction.type === "move") {
      box.x = pointerAction.origX + dx;
      box.y = pointerAction.origY + dy;
    } else {
      box.w = pointerAction.origW + dx;
      box.h = pointerAction.origH + dy;
    }
    syncOverlayBox();
  }

  function onPointerEnd(e) {
    if (!pointerAction) return;
    pointerAction = null;
    if (overlay.hasPointerCapture(e.pointerId)) overlay.releasePointerCapture(e.pointerId);
    if (resizeHandle.hasPointerCapture(e.pointerId)) resizeHandle.releasePointerCapture(e.pointerId);
  }

  overlay.addEventListener("pointermove", onPointerMove);
  overlay.addEventListener("pointerup", onPointerEnd);
  overlay.addEventListener("pointercancel", onPointerEnd);
  resizeHandle.addEventListener("pointermove", onPointerMove);
  resizeHandle.addEventListener("pointerup", onPointerEnd);
  resizeHandle.addEventListener("pointercancel", onPointerEnd);

  /* ---------- Inline Signature Drawing Pad ---------- */
  let drawing = false;

  function padPoint(e) {
    const r = padCanvas.getBoundingClientRect();
    return {
      x: ((e.clientX - r.left) / Math.max(1, r.width)) * padCanvas.width,
      y: ((e.clientY - r.top) / Math.max(1, r.height)) * padCanvas.height,
    };
  }

  padCanvas.addEventListener("pointerdown", (e) => {
    e.preventDefault();
    padCanvas.setPointerCapture(e.pointerId);
    drawing = true;
    const pt = padPoint(e);
    padCtx.strokeStyle = inkColor;
    padCtx.beginPath();
    padCtx.moveTo(pt.x, pt.y);
  });

  padCanvas.addEventListener("pointermove", (e) => {
    if (!drawing) return;
    const pt = padPoint(e);
    padCtx.lineTo(pt.x, pt.y);
    padCtx.stroke();
    padHasInk = true;
  });

  const endPadStroke = (e) => {
    if (!drawing) return;
    drawing = false;
    if (padCanvas.hasPointerCapture(e.pointerId)) padCanvas.releasePointerCapture(e.pointerId);
    syncOverlayImage();
  };
  padCanvas.addEventListener("pointerup", endPadStroke);
  padCanvas.addEventListener("pointercancel", endPadStroke);

  if (padClearBtn) {
    padClearBtn.addEventListener("click", () => {
      padCtx.clearRect(0, 0, padCanvas.width, padCanvas.height);
      padHasInk = false;
      syncOverlayImage();
    });
  }

  inkButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      inkColor = btn.dataset.inkColor || "#111827";
      inkButtons.forEach((b) => b.classList.toggle("is-active", b === btn));
    });
  });

  /* ---------- Uploaded PNG/WebP Stamp ---------- */
  if (stampInput) {
    stampInput.addEventListener("change", () => {
      if (uploadedStampUrl) {
        URL.revokeObjectURL(uploadedStampUrl);
        uploadedStampUrl = null;
      }
      uploadedStampFile = (stampInput.files && stampInput.files[0]) || null;
      if (uploadedStampFile) {
        uploadedStampUrl = URL.createObjectURL(uploadedStampFile);
        if (stampMeta) stampMeta.textContent = `${uploadedStampFile.name} (${formatBytes(uploadedStampFile.size)})`;
      } else if (stampMeta) {
        stampMeta.textContent = t("tools.pdf-sign.no_stamp", {}, "No PNG/WebP stamp selected.");
      }
      syncOverlayImage();
    });
  }

  [srcDrawRadio, srcUploadRadio].filter(Boolean).forEach((r) => {
    r.addEventListener("change", syncOverlayImage);
  });

  if (opacityInput) {
    opacityInput.addEventListener("input", syncOverlayBox);
  }

  /* ---------- Apply Signature & Download ---------- */
  function canvasToBlob() {
    return new Promise((resolve) => padCanvas.toBlob((blob) => resolve(blob), "image/png"));
  }

  applyBtn.addEventListener("click", async () => {
    if (busy || !jobId) return;
    hideAlert();

    let stampBlob = null;
    let stampFilename = "signature.png";
    if (activeSource() === "upload") {
      if (!uploadedStampFile) {
        showError(t("tools.pdf-sign.js.upload_stamp_first", {}, "Upload a PNG or WebP stamp image first."));
        return;
      }
      stampBlob = uploadedStampFile;
      stampFilename = uploadedStampFile.name;
    } else {
      if (!padHasInk) {
        showError(t("tools.pdf-sign.js.draw_first", {}, "Draw your signature on the pad first."));
        return;
      }
      stampBlob = await canvasToBlob();
      if (!stampBlob) {
        showError(t("tools.pdf-sign.js.capture_failed", {}, "Could not capture signature image."));
        return;
      }
    }

    busy = true;
    applyBtn.disabled = true;
    const origText = applyBtn.textContent;
    applyBtn.textContent = t("tools.pdf-sign.js.applying", {}, "Applying...");

    const fd = new FormData();
    fd.append("stamp_file", stampBlob, stampFilename);
    fd.append("page_index", String(currentPage));
    fd.append("apply_all_pages", scopeAllRadio && scopeAllRadio.checked ? "1" : "0");
    fd.append("x", box.x.toFixed(6));
    fd.append("y", box.y.toFixed(6));
    fd.append("width", box.w.toFixed(6));
    fd.append("height", box.h.toFixed(6));
    fd.append("opacity", String(parseInt(opacityInput.value, 10) || 100));

    const res = await OmniUI.http.upload(`/pdf/sign/apply/${jobId}`, fd);
    busy = false;
    applyBtn.textContent = origText;
    updateApplyEnabled();

    if (!res.ok || !res.data || !res.data.download_url) {
      showError(res.error || t("tools.pdf-sign.js.apply_failed", {}, "Failed to apply signature."));
      return;
    }

    downloadLink.href = res.data.download_url;
    downloadLink.classList.remove("ot-hidden");
    if (downloadMeta) {
      const n = res.data.pages_signed || 1;
      const sKey = n === 1 ? "tools.pdf-sign.js.signed_one" : "tools.pdf-sign.js.signed_other";
      downloadMeta.textContent = t(sKey, { count: n, size: formatBytes(res.data.final_size) }, `Signed ${n} page${n === 1 ? "" : "s"} · ${formatBytes(res.data.final_size)}`);
      downloadMeta.classList.remove("ot-hidden");
    }
    window.dispatchEvent(new CustomEvent("omni:jobCompleted", { detail: { job_id: jobId } }));
    if (OmniUI.toast) OmniUI.toast.success(t("tools.pdf-sign.js.signed_toast", {}, "PDF signed successfully."));
  });

  window.addEventListener("beforeunload", () => {
    if (uploadedStampUrl) URL.revokeObjectURL(uploadedStampUrl);
  });

  syncOverlayBox();

  if (OmniUI.chain) {
    OmniUI.chain.consumePending((file) => handlePdfUpload([file]));
  }
})();
