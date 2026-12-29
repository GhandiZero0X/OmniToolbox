/* Shared Social Media Downloader & Scraper Controller
 * Replaces duplicated inline scripts across all 6 social templates.
 * Uses OmniUI.http (CSRF + standardized { status, code, message } error parsing),
 * OmniUI.http.pollJob (Telegram async 202 jobs), OmniUI.toast, and safe DOM rendering (zero XSS).
 */
(() => {
  "use strict";

  const OmniUI = (window.OmniUI = window.OmniUI || {});
  const t = (key, vars, fb) => (OmniUI.t ? OmniUI.t(key, vars, fb) : (fb || key));
  const form = document.getElementById("social-form");
  if (!form) return;

  const submitBtn = document.getElementById("submit-btn");
  const resetBtn = document.getElementById("reset-btn");
  const alertBox = document.getElementById("alert-box");
  const progressWrap = document.getElementById("progress-wrap");
  const progressBar = document.getElementById("progress-bar");
  const statusText = document.getElementById("status-text");
  const percentText = document.getElementById("percent-text");
  const resultsCard = document.getElementById("results");
  const resultsBody = document.getElementById("results-body");
  const resultsSummary = document.getElementById("results-summary");
  const zipBtn = document.getElementById("zip-btn");

  const mode = form.dataset.socialMode || "sync";
  const endpoint = form.getAttribute("action");
  const initialStatusLabel = statusText ? statusText.textContent : t("actions.social_contacting", {}, "Contacting platform...");
  const submitOriginalNodes = submitBtn ? Array.from(submitBtn.childNodes).map((n) => n.cloneNode(true)) : [];
  let busy = false;

  // Declarative prefix match visibility helper (e.g. Instagram story_* warning note)
  document.querySelectorAll("[data-show-when-prefix]").forEach((target) => {
    const expr = target.getAttribute("data-show-when-prefix") || "";
    const eq = expr.indexOf("=");
    if (eq < 1) return;
    const control = document.getElementById(expr.slice(0, eq).trim());
    const prefix = expr.slice(eq + 1).trim();
    if (!control) return;
    const sync = () => {
      target.classList.toggle("ot-hidden", !(control.value || "").startsWith(prefix));
    };
    control.addEventListener("change", sync);
    sync();
  });

  function showError(message) {
    if (alertBox) {
      alertBox.textContent = message;
      alertBox.classList.remove("ot-hidden");
    }
    if (OmniUI.toast) OmniUI.toast.error(message);
  }

  function hideAlert() {
    if (!alertBox) return;
    alertBox.classList.add("ot-hidden");
    alertBox.textContent = "";
  }

  function setBusy(state) {
    busy = state;
    if (submitBtn) {
      submitBtn.disabled = state;
      if (state) {
        submitBtn.textContent = t("actions.processing", {}, "Processing...");
      } else {
        submitBtn.replaceChildren(...submitOriginalNodes.map((n) => n.cloneNode(true)));
      }
    }
    if (resetBtn) resetBtn.disabled = state;
  }

  function setProgress(percent, label, indeterminate, percentLabel) {
    if (!progressWrap || !progressBar) return;
    progressWrap.classList.remove("ot-hidden");
    progressBar.style.width = `${Math.max(0, Math.min(100, percent))}%`;
    progressBar.classList.toggle("is-indeterminate", Boolean(indeterminate));
    if (statusText) statusText.textContent = label;
    if (percentText) {
      percentText.textContent = percentLabel !== undefined
        ? percentLabel
        : (indeterminate ? "" : `${Math.round(percent)}%`);
    }
  }

  function hideProgress() {
    if (progressWrap) progressWrap.classList.add("ot-hidden");
    if (progressBar) {
      progressBar.style.width = "0%";
      progressBar.classList.remove("is-indeterminate");
    }
  }

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function renderNameCell(item) {
    const cell = el("td", "ot-result-name-cell");
    cell.title = item.name || "";

    const wrap = el("div", "ot-result-name-wrap");
    if (item.preview_url) {
      const link = document.createElement("a");
      link.href = item.preview_url;
      link.target = "_blank";
      link.rel = "noopener";
      const thumb = el("img", "ot-result-thumb");
      thumb.src = item.thumb_url || item.preview_url;
      thumb.alt = t("results.preview_alt", { name: item.name || t("common.media_fallback", {}, "Media") }, `Preview ${item.name || "media"}`);
      thumb.loading = "lazy";
      link.append(thumb);
      wrap.append(link);
    } else if (OmniUI.icon) {
      const iconName = item.badge === "MP3"
        ? "play-circle"
        : item.badge === "MP4"
          ? "film"
          : (item.badge && item.badge.includes("Tweet")) || (item.name || "").endsWith(".zip")
            ? "archive"
            : "image";
      wrap.append(OmniUI.icon(iconName, 16));
    }

    const text = el("div", "ot-social-text-wrap");
    text.append(el("div", "ot-result-filename", item.name || t("common.media_fallback", {}, "Media")));
    if (item.info) text.append(el("div", "ot-result-sub ot-mono", item.info));
    if (item.note) text.append(el("div", "ot-result-sub", item.note));
    wrap.append(text);

    cell.append(wrap);
    return cell;
  }

  function renderResults(data) {
    if (!resultsBody || !resultsCard) return;
    resultsBody.replaceChildren();

    const rows = Array.isArray(data.results) ? data.results : [];
    rows.forEach((item) => {
      const tr = el("tr");
      tr.append(renderNameCell(item));

      if (item.status === "success") {
        tr.append(el("td", "ot-col-right ot-mono", item.original_size_h || "-"));
        tr.append(el("td", "ot-col-right ot-mono", item.new_size_h || "-"));

        const metricCell = el("td", "ot-col-right");
        metricCell.append(el("span", "ot-badge ot-badge--mono ot-badge--accent", item.badge || "FILE"));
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
        if (OmniUI.icon) link.append(OmniUI.icon("download", 13));
        link.append(document.createTextNode(t("results.download", {}, "Download")));
        actionsWrap.append(link);
        actionCell.append(actionsWrap);
        tr.append(actionCell);
      } else {
        // Unified 5-col table: 1 name cell + 4-col error cell (fixes legacy 5-col misalignment bug)
        const errorCell = el("td", "ot-result-err", item.error || t("actions.social_download_failed", {}, "Download failed."));
        errorCell.colSpan = 4;
        tr.append(errorCell);
      }

      resultsBody.append(tr);
    });

    const s = data.summary;
    if (resultsSummary && s) {
      let summary = t("results.summary_ready", { count: s.success }, `${s.success} ready`);
      if (s.failed) summary += t("results.summary_failed", { count: s.failed }, `, ${s.failed} failed`);
      if (s.success && s.new_size_h) summary += ` · ${s.new_size_h}`;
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
        zipBtn.classList.remove("ot-hidden");
      } else {
        zipBtn.href = "#";
        zipBtn.classList.add("ot-hidden");
      }
    }

    resultsCard.classList.remove("ot-hidden");
    window.dispatchEvent(new CustomEvent("omni:jobCompleted", { detail: { job_id: data.job_id } }));

    if (OmniUI.toast && s) {
      if (s.success && !s.failed) {
        const okKey = s.success === 1 ? "results.toast_prepared_one" : "results.toast_prepared_other";
        OmniUI.toast.success(t(okKey, { count: s.success }, `Prepared ${s.success} item${s.success === 1 ? "" : "s"} for download.`));
      } else if (s.success && s.failed) {
        OmniUI.toast.warning(t("results.toast_partial", { success: s.success, failed: s.failed }, `${s.success} succeeded, ${s.failed} failed.`));
      } else if (s.failed) {
        const failKey = s.failed === 1 ? "results.toast_items_failed_one" : "results.toast_items_failed_other";
        OmniUI.toast.error(t(failKey, { count: s.failed }, `${s.failed} item${s.failed === 1 ? "" : "s"} failed.`));
      }
    }
    resultsCard.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  if (resetBtn) {
    resetBtn.addEventListener("click", () => {
      if (busy) return;
      form.reset();
      hideAlert();
      hideProgress();
      if (resultsCard) resultsCard.classList.add("ot-hidden");
      if (resultsBody) resultsBody.replaceChildren();
      if (zipBtn) {
        zipBtn.href = "#";
        zipBtn.classList.add("ot-hidden");
      }
      // Re-sync declarative story hints after reset
      document.querySelectorAll("[data-show-when-prefix]").forEach((target) => {
        const expr = target.getAttribute("data-show-when-prefix") || "";
        const eq = expr.indexOf("=");
        const control = eq > 0 ? document.getElementById(expr.slice(0, eq).trim()) : null;
        if (control) control.dispatchEvent(new Event("change"));
      });
    });
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (busy || !endpoint) return;

    hideAlert();
    if (resultsCard) resultsCard.classList.add("ot-hidden");
    if (resultsBody) resultsBody.replaceChildren();
    if (zipBtn) {
      zipBtn.href = "#";
      zipBtn.classList.add("ot-hidden");
    }

    const formData = new FormData(form);
    setBusy(true);
    setProgress(100, initialStatusLabel, true, mode === "async" ? t("actions.social_starting", {}, "Starting...") : "");

    try {
      const res = await OmniUI.http.fetchJson(endpoint, {
        method: "POST",
        body: formData,
      });

      if (!res.ok) {
        showError(res.error || t("actions.social_request_failed", {}, "Request failed."));
        return;
      }

      if (mode === "async" && res.status === 202 && res.data && res.data.status_url) {
        const totalEst = res.data.total || 0;
        setProgress(0, t("actions.social_connecting_telegram", {}, "Connecting to Telegram..."), true, `0/${totalEst || "?"}`);

        const pollRes = await OmniUI.http.pollJob(res.data.status_url, {
          intervalMs: parseInt(form.dataset.pollMs, 10) || 2000,
          maxFailures: 5,
          onProgress: (p) => {
            const total = p.total || totalEst || 0;
            const done = p.done || 0;
            const pct = total ? (done / total) * 100 : 0;
            setProgress(
              pct,
              t("actions.social_processing_messages", { done, total }, `Processing ${done} of ${total} messages...`),
              done === 0,
              `${done}/${total}`
            );
          },
        });

        if (!pollRes.ok || !pollRes.data) {
          showError(pollRes.error || t("actions.social_bg_failed", {}, "Background download failed."));
          return;
        }
        renderResults(pollRes.data);
        return;
      }

      if (res.data && Array.isArray(res.data.results)) {
        renderResults(res.data);
      } else {
        showError(t("actions.social_unexpected_response", {}, "Unexpected response format from server."));
      }
    } catch (_err) {
      showError(t("errors.server_unreachable", {}, "Network error. Verify python run.py is running."));
    } finally {
      hideProgress();
      setBusy(false);
    }
  });
})();
