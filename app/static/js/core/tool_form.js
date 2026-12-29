/* Unified Tool Form Controller (OmniToolbox Design System #tool-form) */
(() => {
  "use strict";

  const OmniUI = (window.OmniUI = window.OmniUI || {});
  const t = (key, vars, fb) => (OmniUI.t ? OmniUI.t(key, vars, fb) : (fb || key));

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
      const expectedList = expr.slice(eq + 1).split(",").map((v) => v.trim()).filter(Boolean);
      const control = document.getElementById(controlId);
      if (!control) return;

      const evaluate = () => {
        const val = control.type === "checkbox" || control.type === "radio"
          ? (control.checked ? control.value : "")
          : control.value;
        handler(target, expectedList.includes(val));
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
  });
  bindConditionalRule("data-show-when", (el, match) => {
    el.classList.toggle("ot-hidden", !match);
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
      const label = reveal
        ? t("actions.hide_password", {}, "Hide password")
        : t("actions.show_password", {}, "Show password");
      btn.setAttribute("aria-label", label);
      btn.setAttribute("title", label);
      if (OmniUI.icon) btn.replaceChildren(OmniUI.icon(reveal ? "eye-off" : "eye", 14));
    });
  });

  /* =========================================================
   * 2. Upload Form Controller (#tool-form)
   * ======================================================= */
  const form = document.getElementById("tool-form");
  if (!form) return;

  const hiddenClass = "ot-hidden";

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
      const li = el("li", "ot-file-item");

      if (reorderEnabled) {
        li.append(el("span", "ot-badge ot-badge--mono ot-badge--accent", String(index + 1)));
      }

      if (OmniUI.icon) li.append(OmniUI.icon("file", 14));

      li.append(
        el("span", "ot-file-name", path),
        el("span", "ot-file-size", formatSize(file.size))
      );

      if (reorderEnabled) {
        const upBtn = el("button", "ot-icon-btn");
        upBtn.type = "button";
        upBtn.setAttribute("aria-label", t("dropzone.move_up_aria", { name: path }, "Move up " + path));
        upBtn.disabled = index === 0;
        if (OmniUI.icon) upBtn.append(OmniUI.icon("arrow-up", 13));
        upBtn.addEventListener("click", () => moveFile(index, -1));

        const downBtn = el("button", "ot-icon-btn");
        downBtn.type = "button";
        downBtn.setAttribute("aria-label", t("dropzone.move_down_aria", { name: path }, "Move down " + path));
        downBtn.disabled = index === files.length - 1;
        if (OmniUI.icon) downBtn.append(OmniUI.icon("arrow-down", 13));
        downBtn.addEventListener("click", () => moveFile(index, 1));

        li.append(upBtn, downBtn);
      }

      const removeBtn = el("button", "ot-icon-btn ot-btn--danger");
      removeBtn.type = "button";
      removeBtn.setAttribute("aria-label", t("dropzone.remove_aria", { name: path }, "Remove " + path));
      if (OmniUI.icon) removeBtn.append(OmniUI.icon("x", 13));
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
        problems.push(t("dropzone.unsupported_format", { name: path }, `${path}: unsupported format`));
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
        problems.push(t("dropzone.max_files_exceeded", { max: maxFiles }, `Maximum ${maxFiles} files per batch`));
        return;
      }
      files.push(file);
    });

    if (totalBytes() > maxBytes) {
      problems.push(t("dropzone.max_size_exceeded", { size: formatSize(maxBytes) }, `Total size exceeds ${formatSize(maxBytes)}`));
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
      submitBtn.textContent = t("actions.processing", {}, "Processing...");
    } else {
      submitBtn.replaceChildren(...submitOriginalNodes.map((n) => n.cloneNode(true)));
    }
  }

  function setProgress(percent, label, indeterminate, percentLabel) {
    if (!progressWrap || !progressBar) return;
    toggleHidden(progressWrap, false);
    progressBar.style.width = `${Math.max(0, Math.min(100, percent))}%`;
    progressBar.classList.toggle("is-indeterminate", Boolean(indeterminate));
    if (statusText) statusText.textContent = label;
    if (percentText) {
      percentText.textContent = percentLabel !== undefined
        ? percentLabel
        : (indeterminate ? "" : `${Math.round(percent)}%`);
    }
  }

  function renderNameCell(item) {
    const cell = el("td", "ot-result-name-cell");
    cell.title = item.name;

    const wrap = el("div", "ot-result-name-wrap");
    if (item.preview_url) {
      const link = el("a");
      link.href = item.preview_url;
      link.target = "_blank";
      link.rel = "noopener";
      const thumb = el("img", "ot-result-thumb");
      thumb.src = item.thumb_url || item.preview_url;
      thumb.alt = t("results.preview_alt", { name: item.name }, `Preview ${item.name}`);
      thumb.loading = "lazy";
      link.append(thumb);
      wrap.append(link);
    }

    const text = el("div", "ot-social-text-wrap");
    text.append(el("div", "ot-result-filename", item.name));
    if (item.info) text.append(el("div", "ot-result-sub ot-mono", item.info));
    if (item.note) text.append(el("div", "ot-result-sub", item.note));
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
        tr.append(el("td", "ot-col-right ot-mono", item.original_size_h));
        tr.append(el("td", "ot-col-right ot-mono", item.new_size_h));

        const metricCell = el("td", "ot-col-right");
        if (item.badge) {
          metricCell.append(el("span", "ot-badge ot-badge--mono ot-badge--accent", item.badge));
        } else if (item.kept_original) {
          const badge = el("span", "ot-badge ot-badge--mono", t("results.unchanged", {}, "Unchanged"));
          badge.title = t("results.kept_original_title", {}, "Original kept (could not reduce further)");
          metricCell.append(badge);
        } else {
          metricCell.append(el("span", "ot-badge ot-badge--mono ot-badge--ok", `-${item.saved_percent}%`));
        }
        tr.append(metricCell);

        const actionCell = el("td", "ot-col-right ot-col-actions");
        const actionsWrap = el("div", "ot-result-actions");

        if (OmniUI.chain) {
          const parsed = OmniUI.chain.extractJobAndFile(item.url);
          const sendBtn = parsed ? OmniUI.chain.createSendToButton(parsed.jobId, parsed.filename) : null;
          if (sendBtn) actionsWrap.append(sendBtn);
        }

        const link = el("a", "ot-btn ot-btn--sm");
        link.href = item.url;
        const dlText = t("results.download", {}, "Download");
        if (OmniUI.icon) {
          link.append(OmniUI.icon("download", 13), document.createTextNode(dlText));
        } else {
          link.textContent = dlText;
        }
        actionsWrap.append(link);
        actionCell.append(actionsWrap);
        tr.append(actionCell);
      } else {
        const errorCell = el("td", "ot-result-err", item.error || t("results.failed_to_process", {}, "Failed to process"));
        errorCell.colSpan = 4;
        tr.append(errorCell);
      }

      resultsBody.append(tr);
    });

    const s = data.summary;
    if (resultsSummary && s) {
      let summary = t("results.summary_completed", { count: s.success }, `${s.success} completed`);
      if (s.failed) summary += t("results.summary_failed", { count: s.failed }, `, ${s.failed} failed`);
      if (s.success) {
        summary += ` · ${s.original_size_h} -> ${s.new_size_h}`;
        if (s.show_savings) summary += ` (-${s.saved_percent}%)`;
      }
      const summaryText = el("span", null, summary);
      resultsSummary.replaceChildren(summaryText);
      const formattedDuration = OmniUI.formatDuration ? OmniUI.formatDuration(data.elapsed_seconds) : null;
      if (formattedDuration) {
        const durBadge = el("span", "ot-mono ot-duration-badge", formattedDuration);
        const durLabel = t(
          "results.completed_in",
          { duration: formattedDuration },
          `Completed in ${formattedDuration}`
        );
        durBadge.title = durLabel;
        durBadge.setAttribute("aria-label", durLabel);
        resultsSummary.append(durBadge);
      }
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
    window.dispatchEvent(new CustomEvent("omni:jobCompleted", { detail: { job_id: data.job_id } }));
    if (OmniUI.toast && s) {
      if (s.success && !s.failed) {
        const okKey = s.success === 1 ? "results.toast_processed_one" : "results.toast_processed_other";
        OmniUI.toast.success(t(okKey, { count: s.success }, `Processed ${s.success} file${s.success === 1 ? "" : "s"} successfully.`));
      } else if (s.success && s.failed) {
        OmniUI.toast.warning(t("results.toast_partial", { success: s.success, failed: s.failed }, `${s.success} succeeded, ${s.failed} failed.`));
      } else if (s.failed) {
        const failKey = s.failed === 1 ? "results.toast_failed_one" : "results.toast_failed_other";
        OmniUI.toast.error(t(failKey, { count: s.failed }, `${s.failed} file${s.failed === 1 ? "" : "s"} failed to process.`));
      }
    }
    resultsCard.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (busy || files.length === 0) return;

    if (totalBytes() > maxBytes) {
      showError(t("dropzone.upload_size_exceeded", { size: formatSize(maxBytes) }, `Total upload size exceeds ${formatSize(maxBytes)}.`));
      return;
    }

    hideAlert();
    toggleHidden(resultsCard, true);

    const formData = new FormData(form);
    formData.delete("files");
    files.forEach((file) => formData.append("files", file, filePath(file)));

    setBusy(true);
    setProgress(0, t("actions.uploading", {}, "Uploading..."), false);

    const res = await OmniUI.http.upload(form.getAttribute("action"), formData, {
      onProgress: (percent) => {
        if (percent >= 100) setProgress(100, t("actions.processing_server", {}, "Processing on server..."), true);
        else setProgress(percent, t("actions.uploading", {}, "Uploading..."), false);
      },
    });

    if (res.ok && res.status === 202 && res.data && res.data.status_url) {
      files = [];
      renderFileList();
      setProgress(0, t("actions.queued", {}, "Queued..."), true, "");
      const pollRes = await OmniUI.http.pollJob(res.data.status_url, {
        intervalMs: parseInt(form.dataset.pollMs, 10) || 1500,
        onProgress: (p) => {
          const total = p.total || 0;
          const pct = total ? (p.done / total) * 100 : 0;
          const isPct = form.dataset.progressUnit === "percent";
          const roundedPct = Math.round(pct);
          const label = isPct
            ? t("actions.processing_pct", { pct: roundedPct }, `Processing (${roundedPct}%)...`)
            : t("actions.processing_count", { done: p.done, total }, `Processing ${p.done} of ${total}...`);
          const badge = isPct ? `${roundedPct}%` : `${p.done}/${total}`;
          setProgress(pct, label, p.done === 0, badge);
        },
      });
      setBusy(false);
      toggleHidden(progressWrap, true);
      if (pollRes.ok && pollRes.data) {
        renderResults(pollRes.data);
        form.dispatchEvent(new CustomEvent("toolResult", { detail: pollRes.data }));
      } else {
        showError(pollRes.error || t("actions.job_failed", {}, "Job failed."));
      }
      return;
    }

    setBusy(false);
    toggleHidden(progressWrap, true);

    if (res.ok && res.data && res.data.results) {
      renderResults(res.data);
      form.dispatchEvent(new CustomEvent("toolResult", { detail: res.data }));
      files = [];
      renderFileList();
    } else {
      showError(res.error || t("actions.server_error", { status: res.status }, `Server error (HTTP ${res.status}).`));
    }
  });

  renderFileList();

  if (OmniUI.chain) {
    OmniUI.chain.consumePending((file) => addFiles([file]));
  }
})();
