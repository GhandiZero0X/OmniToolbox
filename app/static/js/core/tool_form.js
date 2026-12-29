/* Unified Tool Form Controller (supports both new .ot-* macro pages and legacy #tool-form pages) */
(() => {
  "use strict";

  const OmniUI = (window.OmniUI = window.OmniUI || {});

  /* =========================================================
   * 1. Range slider <output> sync & declarative visibility rules
   * ======================================================= */
  document.querySelectorAll("input[type=range][data-output], input[type=color][data-output]").forEach((ctrl) => {
    const output = document.getElementById(ctrl.dataset.output);
    if (!output) return;
    const sync = () => {
      output.textContent = ctrl.type === "color" ? ctrl.value.toUpperCase() : ctrl.value;
    };
    ctrl.addEventListener("input", sync);
    sync();
  });

  function bindConditionalRule(attrName, handler) {
    document.querySelectorAll(`[${attrName}]`).forEach((target) => {
      const expr = target.getAttribute(attrName) || "";
      const eq = expr.indexOf("=");
      if (eq < 1) return;
      const controlId = expr.slice(0, eq).trim();
      const expected = expr.slice(eq + 1).trim();
      const control = document.getElementById(controlId);
      if (!control) return;

      const evaluate = () => {
        const val = control.type === "checkbox" || control.type === "radio"
          ? (control.checked ? control.value : "")
          : control.value;
        handler(target, val === expected);
      };

      if (control.type === "radio" && control.name) {
        document.querySelectorAll(`input[type="radio"][name="${CSS.escape(control.name)}"]`).forEach((radio) => {
          radio.addEventListener("change", evaluate);
        });
      } else {
        control.addEventListener("change", evaluate);
      }
      evaluate();
    });
  }

  bindConditionalRule("data-hide-when", (el, match) => {
    el.classList.toggle("ot-hidden", match);
    el.classList.toggle("d-none", match);
  });
  bindConditionalRule("data-show-when", (el, match) => {
    el.classList.toggle("ot-hidden", !match);
    el.classList.toggle("d-none", !match);
  });
  bindConditionalRule("data-disable-when", (el, match) => {
    el.disabled = match;
  });

  // Declarative password visibility toggle (replaces inline scripts)
  document.querySelectorAll("[data-toggle-password]").forEach((btn) => {
    const input = document.getElementById(btn.getAttribute("data-toggle-password"));
    if (!input) return;
    btn.addEventListener("click", () => {
      const reveal = input.type === "password";
      input.type = reveal ? "text" : "password";
      btn.setAttribute("aria-label", reveal ? "Hide password" : "Show password");
      btn.setAttribute("title", reveal ? "Hide password" : "Show password");
      if (OmniUI.icon) btn.replaceChildren(OmniUI.icon(reveal ? "eye-off" : "eye", 14));
    });
  });

  /* =========================================================
   * 2. Upload Form Controller (#tool-form)
   * ======================================================= */
  const form = document.getElementById("tool-form");
  if (!form) return;

  const isModern = form.dataset.ui === "ot";
  const hiddenClass = isModern ? "ot-hidden" : "d-none";

  const dropzone = document.getElementById("dropzone");
  const fileInput = document.getElementById("file-input");
  const fileList = document.getElementById("file-list");
  const submitBtn = document.getElementById("submit-btn");
  const resetBtn = document.getElementById("reset-btn");
  const sortBtn = document.getElementById("sort-btn");
  const alertBox = document.getElementById("alert-box");
  const progressWrap = document.getElementById("progress-wrap");
  const progressBar = document.getElementById("progress-bar");
  const statusText = document.getElementById("status-text");
  const percentText = document.getElementById("percent-text");
  const resultsCard = document.getElementById("results");
  const resultsBody = document.getElementById("results-body");
  const resultsSummary = document.getElementById("results-summary");
  const zipBtn = document.getElementById("zip-btn");
  const folderBtn = document.getElementById("folder-btn");
  const folderInput = document.getElementById("folder-input");

  if (!dropzone || !fileInput || !fileList || !submitBtn) return;

  function formatSize(bytes) {
    const units = ["B", "KB", "MB", "GB"];
    let size = Number(bytes) || 0;
    let i = 0;
    while (size >= 1024 && i < units.length - 1) {
      size /= 1024;
      i += 1;
    }
    return (i === 0 ? size.toFixed(0) : size.toFixed(2)) + " " + units[i];
  }

  function extOf(name) {
    const dot = name.lastIndexOf(".");
    return dot >= 0 ? name.slice(dot).toLowerCase() : "";
  }

  function naturalCompare(a, b) {
    return a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: "base" });
  }

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function toggleHidden(node, hide) {
    if (!node) return;
    node.classList.toggle(hiddenClass, hide);
  }

  const acceptRaw = (form.dataset.accept || "").trim();
  const allowedExt = acceptRaw === "*"
    ? []
    : acceptRaw.split(",").map((s) => s.trim().toLowerCase()).filter(Boolean);
  const acceptAll = acceptRaw === "*" || allowedExt.length === 0;
  const maxFiles = parseInt(form.dataset.maxFiles, 10) || 20;
  const maxBytes = (parseInt(form.dataset.maxMb, 10) || 200) * 1024 * 1024;
  const reorderEnabled = form.dataset.reorder === "true";
  const submitOriginalNodes = Array.from(submitBtn.childNodes).map((n) => n.cloneNode(true));

  function filePath(file) {
    return file.webkitRelativePath || file.name;
  }

  let files = [];
  let busy = false;

  function showError(message) {
    if (alertBox) {
      alertBox.textContent = message;
      toggleHidden(alertBox, false);
    }
    if (OmniUI.toast) OmniUI.toast.error(message);
  }

  function hideAlert() {
    if (!alertBox) return;
    toggleHidden(alertBox, true);
    alertBox.textContent = "";
  }

  function totalBytes() {
    return files.reduce((sum, f) => sum + f.size, 0);
  }

  function moveFile(index, delta) {
    const target = index + delta;
    if (busy || target < 0 || target >= files.length) return;
    const [moved] = files.splice(index, 1);
    files.splice(target, 0, moved);
    renderFileList();
  }

  function renderFileList() {
    fileList.replaceChildren();

    files.forEach((file, index) => {
      const path = filePath(file);
      const li = el("li", isModern ? "ot-file-item" : "list-group-item");

      if (reorderEnabled) {
        li.append(el("span", isModern ? "ot-badge ot-badge--mono ot-badge--accent" : "badge text-bg-primary page-number", String(index + 1)));
      }

      if (isModern && OmniUI.icon) {
        li.append(OmniUI.icon("file", 14));
      } else {
        li.append(el("i", "bi bi-file-earmark text-body-secondary"));
      }

      li.append(
        el("span", isModern ? "ot-file-name" : "file-name", path),
        el("span", isModern ? "ot-file-size" : "badge text-bg-secondary", formatSize(file.size))
      );

      if (reorderEnabled) {
        const upBtn = el("button", isModern ? "ot-icon-btn" : "btn btn-sm btn-outline-secondary");
        upBtn.type = "button";
        upBtn.setAttribute("aria-label", "Move up " + path);
        upBtn.disabled = index === 0;
        if (isModern && OmniUI.icon) upBtn.append(OmniUI.icon("arrow-up", 13));
        else upBtn.innerHTML = '<i class="bi bi-arrow-up"></i>';
        upBtn.addEventListener("click", () => moveFile(index, -1));

        const downBtn = el("button", isModern ? "ot-icon-btn" : "btn btn-sm btn-outline-secondary");
        downBtn.type = "button";
        downBtn.setAttribute("aria-label", "Move down " + path);
        downBtn.disabled = index === files.length - 1;
        if (isModern && OmniUI.icon) downBtn.append(OmniUI.icon("arrow-down", 13));
        else downBtn.innerHTML = '<i class="bi bi-arrow-down"></i>';
        downBtn.addEventListener("click", () => moveFile(index, 1));

        li.append(upBtn, downBtn);
      }

      const removeBtn = el("button", isModern ? "ot-icon-btn ot-btn--danger" : "btn btn-sm btn-outline-danger");
      removeBtn.type = "button";
      removeBtn.setAttribute("aria-label", "Remove " + path);
      if (isModern && OmniUI.icon) removeBtn.append(OmniUI.icon("x", 13));
      else removeBtn.innerHTML = '<i class="bi bi-x-lg"></i>';
      removeBtn.addEventListener("click", () => {
        if (busy) return;
        files.splice(index, 1);
        renderFileList();
      });

      li.append(removeBtn);
      fileList.append(li);
    });

    submitBtn.disabled = busy || files.length === 0;
    if (sortBtn) toggleHidden(sortBtn, !(reorderEnabled && files.length > 1));

    // Preserves compatibility with watermark.js ROI preview listener
    form.dispatchEvent(new CustomEvent("filesChanged", { detail: { files: files.slice() } }));
  }

  function addFiles(newFiles) {
    hideAlert();
    const problems = [];
    const accepted = [];

    Array.from(newFiles).forEach((file) => {
      const path = filePath(file);
      if (!acceptAll && !allowedExt.includes(extOf(path))) {
        problems.push(`${path}: unsupported format`);
        return;
      }
      const duplicate = files.some(
        (f) => filePath(f) === path && f.size === file.size && f.lastModified === file.lastModified
      );
      if (!duplicate) accepted.push(file);
    });

    if (reorderEnabled) accepted.sort(naturalCompare);

    accepted.forEach((file) => {
      if (files.length >= maxFiles) {
        problems.push(`Maximum ${maxFiles} files per batch`);
        return;
      }
      files.push(file);
    });

    if (totalBytes() > maxBytes) {
      problems.push(`Total size exceeds ${formatSize(maxBytes)}`);
    }

    renderFileList();
    if (problems.length) {
      const msg = Array.from(new Set(problems)).join(" | ");
      if (alertBox) {
        alertBox.textContent = msg;
        toggleHidden(alertBox, false);
      }
      if (OmniUI.toast) OmniUI.toast.warning(msg);
    }
  }

  /* ---------- Dropzone & Keyboard ---------- */
  dropzone.addEventListener("click", () => { if (!busy) fileInput.click(); });
  dropzone.addEventListener("keydown", (event) => {
    if ((event.key === "Enter" || event.key === " ") && !busy) {
      event.preventDefault();
      fileInput.click();
    }
  });
  fileInput.addEventListener("change", () => {
    addFiles(fileInput.files);
    fileInput.value = "";
  });

  ["dragenter", "dragover"].forEach((type) => {
    dropzone.addEventListener(type, (event) => {
      event.preventDefault();
      dropzone.classList.add("is-dragover");
    });
  });
  ["dragleave", "drop"].forEach((type) => {
    dropzone.addEventListener(type, (event) => {
      event.preventDefault();
      dropzone.classList.remove("is-dragover");
    });
  });
  dropzone.addEventListener("drop", (event) => {
    if (!busy && event.dataTransfer) addFiles(event.dataTransfer.files);
  });

  if (folderBtn && folderInput) {
    folderBtn.addEventListener("click", () => { if (!busy) folderInput.click(); });
    folderInput.addEventListener("change", () => {
      if (folderInput.files.length) addFiles(folderInput.files);
      folderInput.value = "";
    });
  }

  if (sortBtn) {
    sortBtn.addEventListener("click", () => {
      if (busy) return;
      files.sort(naturalCompare);
      renderFileList();
    });
  }

  if (resetBtn) {
    resetBtn.addEventListener("click", () => {
      if (busy) return;
      files = [];
      renderFileList();
      hideAlert();
      toggleHidden(progressWrap, true);
      toggleHidden(resultsCard, true);
      if (resultsBody) resultsBody.replaceChildren();
    });
  }

  function setBusy(state) {
    busy = state;
    submitBtn.disabled = state || files.length === 0;
    if (resetBtn) resetBtn.disabled = state;
    if (folderBtn) folderBtn.disabled = state;
    if (state) {
      submitBtn.textContent = "Processing...";
    } else {
      submitBtn.replaceChildren(...submitOriginalNodes.map((n) => n.cloneNode(true)));
    }
  }

  function setProgress(percent, label, indeterminate, percentLabel) {
    if (!progressWrap || !progressBar) return;
    toggleHidden(progressWrap, false);
    progressBar.style.width = `${Math.max(0, Math.min(100, percent))}%`;
    if (isModern) {
      progressBar.classList.toggle("is-indeterminate", Boolean(indeterminate));
    } else {
      progressBar.classList.toggle("progress-bar-striped", Boolean(indeterminate));
      progressBar.classList.toggle("progress-bar-animated", Boolean(indeterminate));
    }
    if (statusText) statusText.textContent = label;
    if (percentText) {
      percentText.textContent = percentLabel !== undefined
        ? percentLabel
        : (indeterminate ? "" : `${Math.round(percent)}%`);
    }
  }

  function renderNameCell(item) {
    const cell = el("td", isModern ? "ot-result-name-cell" : "");
    cell.title = item.name;

    const wrap = el("div", isModern ? "ot-result-name-wrap" : "d-flex align-items-center gap-2");
    if (item.preview_url) {
      const link = el("a");
      link.href = item.preview_url;
      link.target = "_blank";
      link.rel = "noopener";
      const thumb = el("img", isModern ? "ot-result-thumb" : "result-thumb");
      thumb.src = item.thumb_url || item.preview_url;
      thumb.alt = `Preview ${item.name}`;
      thumb.loading = "lazy";
      link.append(thumb);
      wrap.append(link);
    }

    const text = el("div", "min-w-0");
    text.append(el("div", isModern ? "ot-result-filename" : "text-truncate", item.name));
    if (item.info) text.append(el("div", isModern ? "ot-result-sub ot-mono" : "small text-body-secondary text-wrap", item.info));
    if (item.note) text.append(el("div", isModern ? "ot-result-sub" : "small text-warning text-wrap", item.note));
    wrap.append(text);

    cell.append(wrap);
    return cell;
  }

  function renderResults(data) {
    if (!resultsBody || !resultsCard) return;
    resultsBody.replaceChildren();

    data.results.forEach((item) => {
      const tr = el("tr");
      tr.append(renderNameCell(item));

      if (item.status === "success") {
        tr.append(el("td", isModern ? "ot-col-right ot-mono" : "text-end text-nowrap ot-mono", item.original_size_h));
        tr.append(el("td", isModern ? "ot-col-right ot-mono" : "text-end text-nowrap ot-mono", item.new_size_h));

        const metricCell = el("td", isModern ? "ot-col-right" : "text-end");
        if (item.badge) {
          metricCell.append(el("span", isModern ? "ot-badge ot-badge--mono ot-badge--accent" : "badge text-bg-primary ot-mono", item.badge));
        } else if (item.kept_original) {
          const badge = el("span", isModern ? "ot-badge ot-badge--mono" : "badge text-bg-secondary", "Unchanged");
          badge.title = "Original kept (could not reduce further)";
          metricCell.append(badge);
        } else {
          metricCell.append(el("span", isModern ? "ot-badge ot-badge--mono ot-badge--ok" : "badge text-bg-success ot-mono", `-${item.saved_percent}%`));
        }
        tr.append(metricCell);

        const actionCell = el("td", isModern ? "ot-col-right" : "text-end");
        const link = el("a", isModern ? "ot-btn ot-btn--sm" : "btn btn-sm btn-primary");
        link.href = item.url;
        if (isModern && OmniUI.icon) {
          link.append(OmniUI.icon("download", 13), document.createTextNode("Download"));
        } else {
          link.innerHTML = '<i class="bi bi-download me-1"></i>Unduh';
        }
        actionCell.append(link);
        tr.append(actionCell);
      } else {
        const errorCell = el("td", isModern ? "ot-result-err" : "text-danger small", item.error || "Failed to process");
        errorCell.colSpan = 4;
        tr.append(errorCell);
      }

      resultsBody.append(tr);
    });

    const s = data.summary;
    if (resultsSummary && s) {
      let summary = `${s.success} completed`;
      if (s.failed) summary += `, ${s.failed} failed`;
      if (s.success) {
        summary += ` · ${s.original_size_h} -> ${s.new_size_h}`;
        if (s.show_savings) summary += ` (-${s.saved_percent}%)`;
      }
      resultsSummary.textContent = summary;
    }

    if (zipBtn) {
      if (data.zip_url) {
        zipBtn.href = data.zip_url;
        toggleHidden(zipBtn, false);
      } else {
        toggleHidden(zipBtn, true);
      }
    }

    toggleHidden(resultsCard, false);
    if (OmniUI.toast && s) {
      if (s.success && !s.failed) OmniUI.toast.success(`Processed ${s.success} file${s.success === 1 ? "" : "s"} successfully.`);
      else if (s.success && s.failed) OmniUI.toast.warning(`${s.success} succeeded, ${s.failed} failed.`);
      else if (s.failed) OmniUI.toast.error(`${s.failed} file${s.failed === 1 ? "" : "s"} failed to process.`);
    }
    resultsCard.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (busy || files.length === 0) return;

    if (totalBytes() > maxBytes) {
      showError(`Total upload size exceeds ${formatSize(maxBytes)}.`);
      return;
    }

    hideAlert();
    toggleHidden(resultsCard, true);

    const formData = new FormData(form);
    formData.delete("files");
    files.forEach((file) => formData.append("files", file, filePath(file)));

    setBusy(true);
    setProgress(0, "Uploading...", false);

    const res = await OmniUI.http.upload(form.getAttribute("action"), formData, {
      onProgress: (percent) => {
        if (percent >= 100) setProgress(100, "Processing on server...", true);
        else setProgress(percent, "Uploading...", false);
      },
    });

    if (res.ok && res.status === 202 && res.data && res.data.status_url) {
      files = [];
      renderFileList();
      setProgress(0, "Queued...", true, "");
      const pollRes = await OmniUI.http.pollJob(res.data.status_url, {
        intervalMs: parseInt(form.dataset.pollMs, 10) || 1500,
        onProgress: (p) => {
          const total = p.total || 0;
          const pct = total ? (p.done / total) * 100 : 0;
          setProgress(pct, `Processing ${p.done} of ${total}...`, p.done === 0, `${p.done}/${total}`);
        },
      });
      setBusy(false);
      toggleHidden(progressWrap, true);
      if (pollRes.ok && pollRes.data) renderResults(pollRes.data);
      else showError(pollRes.error || "Job failed.");
      return;
    }

    setBusy(false);
    toggleHidden(progressWrap, true);

    if (res.ok && res.data && res.data.results) {
      renderResults(res.data);
      files = [];
      renderFileList();
    } else {
      showError(res.error || `Server error (HTTP ${res.status}).`);
    }
  });

  renderFileList();
})();
