/* Organize PDF: drag-and-drop upload, SortableJS grid, per-page rotate/delete/zoom & native modal. */
(() => {
  "use strict";

  const OmniUI = (window.OmniUI = window.OmniUI || {});
  const t = (key, vars, fb) => (OmniUI.t ? OmniUI.t(key, vars, fb) : (fb || key));
  const SRC_COLORS = ["#2563eb", "#059669", "#d97706", "#e11d48", "#7c3aed", "#0891b2"];

  const dropzone = document.getElementById("dropzone");
  const fileInput = document.getElementById("file-input");
  const uploadSection = document.getElementById("upload-section");
  const editorSection = document.getElementById("editor-section");
  const pageGrid = document.getElementById("page-grid");
  const sourceLegend = document.getElementById("source-legend");
  const saveBtn = document.getElementById("save-btn");
  const downloadReady = document.getElementById("download-ready");
  const resetBtn = document.getElementById("reset-btn");
  const alertBox = document.getElementById("alert-box");

  const pageCountEl = document.getElementById("page-count");
  const sourceCountEl = document.getElementById("source-count");
  const rotatedCountEl = document.getElementById("rotated-count");

  const loadingUpload = document.getElementById("loading-upload");
  const uploadStatusText = document.getElementById("upload-status-text");
  const uploadPercentText = document.getElementById("upload-percent-text");
  const uploadProgressBar = document.getElementById("upload-progress-bar");
  const loadingSave = document.getElementById("loading-save");

  const zoomModal = document.getElementById("zoomModal");
  const zoomClose = document.getElementById("zoom-close");
  const zoomTitle = document.getElementById("zoom-title");
  const zoomImage = document.getElementById("zoom-image");

  if (!dropzone || !fileInput || !pageGrid) return;

  let currentJobId = null;
  let sortableInstance = null;
  let busy = false;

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

  function openZoom(src, label, rotation) {
    if (!zoomModal || !zoomImage) return;
    zoomImage.src = src;
    zoomImage.style.transform = rotation ? `rotate(${rotation}deg)` : "";
    if (zoomTitle) zoomTitle.textContent = label || t("tools.pdf-organize.modal_title", {}, "Page Preview");
    zoomModal.classList.remove("ot-hidden");
  }

  function closeZoom() {
    if (!zoomModal) return;
    zoomModal.classList.add("ot-hidden");
    if (zoomImage) zoomImage.removeAttribute("src");
  }

  if (zoomClose) zoomClose.addEventListener("click", closeZoom);
  if (zoomModal) {
    zoomModal.addEventListener("click", (e) => {
      if (e.target === zoomModal) closeZoom();
    });
  }
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && zoomModal && !zoomModal.classList.contains("ot-hidden")) {
      closeZoom();
    }
  });

  function updateStats() {
    const cards = Array.from(pageGrid.children);
    const sources = new Set(cards.map((c) => c.dataset.fileId));
    const rotated = cards.filter((c) => (parseInt(c.dataset.rotation, 10) || 0) !== 0).length;

    if (pageCountEl) pageCountEl.textContent = String(cards.length);
    if (sourceCountEl) sourceCountEl.textContent = String(sources.size);
    if (rotatedCountEl) rotatedCountEl.textContent = String(rotated);

    cards.forEach((card, index) => {
      const badge = card.querySelector(".page-badge");
      if (badge) badge.textContent = String(index + 1);
    });
  }

  function buildLegend(thumbnails) {
    if (!sourceLegend) return;
    sourceLegend.replaceChildren();
    const ids = Array.from(new Set(thumbnails.map((t) => t.file_id))).sort((a, b) => a - b);
    ids.forEach((id) => {
      const item = document.createElement("span");
      item.className = "ot-org-legend-item";
      const dot = document.createElement("span");
      dot.className = "ot-org-dot";
      dot.style.backgroundColor = SRC_COLORS[id % SRC_COLORS.length];
      item.append(dot, document.createTextNode(`PDF ${id + 1}`));
      sourceLegend.appendChild(item);
    });
  }

  function resetToUpload() {
    currentJobId = null;
    if (sortableInstance) {
      sortableInstance.destroy();
      sortableInstance = null;
    }
    pageGrid.replaceChildren();
    if (sourceLegend) sourceLegend.replaceChildren();
    editorSection.classList.add("ot-hidden");
    uploadSection.classList.remove("ot-hidden");
    if (loadingUpload) loadingUpload.classList.add("ot-hidden");
    if (loadingSave) loadingSave.classList.add("ot-hidden");
    if (downloadReady) downloadReady.classList.add("ot-hidden");
    if (saveBtn) saveBtn.disabled = true;
    fileInput.value = "";
    hideAlert();
    updateStats();
  }

  if (resetBtn) resetBtn.addEventListener("click", resetToUpload);

  async function uploadFiles(fileListObj) {
    if (busy || !fileListObj || !fileListObj.length) return;
    const files = Array.from(fileListObj);

    if (files.length > 10) {
      showError(t("tools.pdf-organize.js.max_files_err", {}, "Maximum 10 PDF files per session."));
      return;
    }
    for (const file of files) {
      if (!file.name.toLowerCase().endsWith(".pdf")) {
        showError(t("tools.pdf-organize.js.not_pdf_err", { name: file.name }, `"${file.name}" is not a PDF file.`));
        return;
      }
    }

    hideAlert();
    if (downloadReady) downloadReady.classList.add("ot-hidden");
    if (loadingUpload) loadingUpload.classList.remove("ot-hidden");
    if (uploadProgressBar) {
      uploadProgressBar.style.width = "0%";
      uploadProgressBar.classList.remove("is-indeterminate");
    }
    if (uploadStatusText) uploadStatusText.textContent = t("tools.pdf-organize.js.uploading_pdfs", {}, "Uploading PDFs...");
    if (uploadPercentText) uploadPercentText.textContent = "0%";
    busy = true;

    const formData = new FormData();
    files.forEach((f) => formData.append("files", f));

    const res = await OmniUI.http.upload("/pdf/organize/upload", formData, {
      onProgress: (percent) => {
        if (!uploadProgressBar) return;
        if (percent >= 100) {
          uploadProgressBar.style.width = "100%";
          uploadProgressBar.classList.add("is-indeterminate");
          if (uploadStatusText) uploadStatusText.textContent = t("tools.pdf-organize.js.rendering_thumbs", {}, "Rendering page thumbnails...");
          if (uploadPercentText) uploadPercentText.textContent = "";
        } else {
          uploadProgressBar.style.width = `${Math.round(percent)}%`;
          if (uploadPercentText) uploadPercentText.textContent = `${Math.round(percent)}%`;
        }
      },
    });

    busy = false;
    if (loadingUpload) loadingUpload.classList.add("ot-hidden");

    if (!res.ok || !res.data || !res.data.thumbnails) {
      showError(res.error || t("tools.pdf-organize.js.upload_failed", {}, "Failed to upload PDFs."));
      return;
    }

    currentJobId = res.data.job_id;
    buildEditor(res.data.thumbnails);
    if (OmniUI.toast) OmniUI.toast.success(t("tools.pdf-organize.js.loaded_pages", { count: res.data.thumbnails.length }, `Loaded ${res.data.thumbnails.length} pages.`));
  }

  function buildEditor(thumbnails) {
    uploadSection.classList.add("ot-hidden");
    editorSection.classList.remove("ot-hidden");
    if (saveBtn) saveBtn.disabled = false;
    pageGrid.replaceChildren();
    buildLegend(thumbnails);

    thumbnails.forEach((item) => {
      const card = document.createElement("div");
      card.className = `ot-org-card ot-pdf-src-${item.file_id % 6}`;
      card.dataset.fileId = String(item.file_id);
      card.dataset.pageIndex = String(item.page_index);
      card.dataset.rotation = "0";

      const thumbWrap = document.createElement("div");
      thumbWrap.className = "ot-org-thumb-wrap";
      const img = document.createElement("img");
      img.src = item.url;
      img.className = "ot-org-thumb";
      img.alt = t("tools.pdf-organize.js.page_alt", { pdf: item.file_id + 1, page: item.page_index + 1 }, `PDF ${item.file_id + 1} page ${item.page_index + 1}`);
      img.draggable = false;
      img.loading = "lazy";
      thumbWrap.appendChild(img);

      const foot = document.createElement("div");
      foot.className = "ot-org-card-foot";

      const badge = document.createElement("span");
      badge.className = "ot-badge ot-badge--mono page-badge";

      const actions = document.createElement("div");
      actions.className = "ot-org-actions";

      const zoomBtn = document.createElement("button");
      zoomBtn.type = "button";
      zoomBtn.className = "ot-icon-btn";
      zoomBtn.title = t("tools.pdf-organize.js.zoom_title", {}, "Zoom preview");
      zoomBtn.setAttribute("aria-label", t("tools.pdf-organize.js.zoom_aria", {}, "Zoom page preview"));
      if (OmniUI.icon) zoomBtn.appendChild(OmniUI.icon("zoom-in", 13));
      zoomBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        const rot = parseInt(card.dataset.rotation, 10) || 0;
        openZoom(img.src, t("tools.pdf-organize.js.zoom_heading", { page: badge.textContent, pdf: item.file_id + 1, rot }, `Page ${badge.textContent} · PDF ${item.file_id + 1} (${rot}°)`), rot);
      });

      const rotateBtn = document.createElement("button");
      rotateBtn.type = "button";
      rotateBtn.className = "ot-icon-btn";
      rotateBtn.title = t("tools.pdf-organize.js.rotate_title", {}, "Rotate 90° clockwise");
      rotateBtn.setAttribute("aria-label", t("tools.pdf-organize.js.rotate_aria", {}, "Rotate page 90 degrees"));
      if (OmniUI.icon) rotateBtn.appendChild(OmniUI.icon("rotate-cw", 13));
      rotateBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        const rot = ((parseInt(card.dataset.rotation, 10) || 0) + 90) % 360;
        card.dataset.rotation = String(rot);
        img.style.transform = rot ? `rotate(${rot}deg) scale(${rot % 180 === 0 ? 1 : 0.78})` : "";
        updateStats();
      });

      const deleteBtn = document.createElement("button");
      deleteBtn.type = "button";
      deleteBtn.className = "ot-icon-btn ot-btn--danger";
      deleteBtn.title = t("tools.pdf-organize.js.delete_title", {}, "Delete page");
      deleteBtn.setAttribute("aria-label", t("tools.pdf-organize.js.delete_aria", {}, "Delete page"));
      if (OmniUI.icon) deleteBtn.appendChild(OmniUI.icon("x", 13));
      deleteBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        if (pageGrid.children.length <= 1) {
          if (OmniUI.toast) OmniUI.toast.warning(t("tools.pdf-organize.js.min_one_page", {}, "At least 1 page must remain in the PDF."));
          return;
        }
        card.remove();
        updateStats();
      });

      actions.append(zoomBtn, rotateBtn, deleteBtn);
      foot.append(badge, actions);
      card.append(thumbWrap, foot);
      pageGrid.appendChild(card);
    });

    updateStats();
    initSortable();
  }

  function initSortable() {
    if (sortableInstance) sortableInstance.destroy();
    if (typeof Sortable === "undefined") {
      if (OmniUI.toast) OmniUI.toast.warning(t("tools.pdf-organize.js.sortable_missing", {}, "Drag-and-drop library failed to load."));
      return;
    }
    sortableInstance = new Sortable(pageGrid, {
      animation: 150,
      ghostClass: "ot-sortable-ghost",
      filter: "button",
      preventOnFilter: true,
      onEnd: updateStats,
    });
  }

  /* ---------- Dropzone Events (Click, Keyboard & Drag-and-Drop) ---------- */
  dropzone.addEventListener("click", () => { if (!busy) fileInput.click(); });
  dropzone.addEventListener("keydown", (e) => {
    if ((e.key === "Enter" || e.key === " ") && !busy) {
      e.preventDefault();
      fileInput.click();
    }
  });
  fileInput.addEventListener("change", () => {
    uploadFiles(fileInput.files);
    fileInput.value = "";
  });

  ["dragenter", "dragover"].forEach((evt) => {
    dropzone.addEventListener(evt, (e) => {
      e.preventDefault();
      dropzone.classList.add("is-dragover");
    });
  });
  ["dragleave", "drop"].forEach((evt) => {
    dropzone.addEventListener(evt, (e) => {
      e.preventDefault();
      dropzone.classList.remove("is-dragover");
    });
  });
  dropzone.addEventListener("drop", (e) => {
    if (!busy && e.dataTransfer) uploadFiles(e.dataTransfer.files);
  });

  /* ---------- Export Organized PDF ---------- */
  if (saveBtn) {
    saveBtn.addEventListener("click", async () => {
      if (!currentJobId || busy) return;
      hideAlert();
      busy = true;
      saveBtn.disabled = true;
      if (loadingSave) loadingSave.classList.remove("ot-hidden");

      const operations = Array.from(pageGrid.children).map((card) => ({
        file_id: parseInt(card.dataset.fileId, 10),
        page_index: parseInt(card.dataset.pageIndex, 10),
        rotation: parseInt(card.dataset.rotation, 10) || 0,
      }));

      const res = await OmniUI.http.fetchJson(`/pdf/organize/save/${currentJobId}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ operations }),
      });

      busy = false;
      if (loadingSave) loadingSave.classList.add("ot-hidden");
      saveBtn.disabled = false;

      if (!res.ok || !res.data || !res.data.download_url) {
        showError(res.error || t("tools.pdf-organize.js.export_failed", {}, "Failed to export organized PDF."));
        return;
      }

      if (downloadReady) {
        downloadReady.href = res.data.download_url;
        downloadReady.classList.remove("ot-hidden");
      }
      window.dispatchEvent(new CustomEvent("omni:jobCompleted", { detail: { job_id: currentJobId } }));
      if (OmniUI.toast) OmniUI.toast.success(t("tools.pdf-organize.js.ready_toast", {}, "Organized PDF ready for download."));
      window.location.href = res.data.download_url;
    });
  }

  if (OmniUI.chain) {
    OmniUI.chain.consumePending((file) => uploadFiles([file]));
  }
})();
