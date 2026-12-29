/* Workspace Shell: Theme Switcher, Sidebar, Ctrl+K Command Palette, Live /api/system-status & Dashboard Filter */
(() => {
  "use strict";

  const OmniUI = (window.OmniUI = window.OmniUI || {});
  const t = (key, vars, fb) => (OmniUI.t ? OmniUI.t(key, vars, fb) : (fb || key));
  const root = document.documentElement;

  /* =========================================================
   * 1. Theme Switcher (Light / Dark)
   * ======================================================= */
  const themeBtn = document.getElementById("theme-toggle");

  function currentTheme() {
    return root.getAttribute("data-theme") === "dark" ? "dark" : "light";
  }

  function applyTheme(theme) {
    root.setAttribute("data-theme", theme);
    try { localStorage.setItem("omni-theme", theme); } catch (_e) {}
    if (themeBtn && OmniUI.icon) {
      themeBtn.replaceChildren(OmniUI.icon(theme === "dark" ? "sun" : "moon", 15));
      const themeLabel = theme === "dark"
        ? t("topbar.switch_to_light", {}, "Switch to light theme")
        : t("topbar.switch_to_dark", {}, "Switch to dark theme");
      themeBtn.setAttribute("aria-label", themeLabel);
      themeBtn.setAttribute("title", themeLabel);
    }
  }

  if (themeBtn) {
    applyTheme(currentTheme());
    themeBtn.addEventListener("click", () => {
      applyTheme(currentTheme() === "dark" ? "light" : "dark");
    });
  }

  /* =========================================================
   * 1b. Topbar Language Switcher (POST /api/set-language)
   * ======================================================= */
  const langWrap = document.getElementById("ot-lang-wrap");
  const langToggle = document.getElementById("ot-lang-toggle");
  const langMenu = document.getElementById("ot-lang-menu");

  function closeLangMenu() {
    if (!langMenu || !langToggle) return;
    langMenu.classList.add("ot-hidden");
    langToggle.setAttribute("aria-expanded", "false");
  }

  if (langWrap && langToggle && langMenu) {
    langToggle.addEventListener("click", (e) => {
      e.preventDefault();
      e.stopPropagation();
      const willOpen = langMenu.classList.contains("ot-hidden");
      if (willOpen) {
        langMenu.classList.remove("ot-hidden");
        langToggle.setAttribute("aria-expanded", "true");
      } else {
        closeLangMenu();
      }
    });

    document.addEventListener("click", (e) => {
      if (!langWrap.contains(e.target)) closeLangMenu();
    });

    langMenu.querySelectorAll("[data-lang-choice]").forEach((option) => {
      option.addEventListener("click", async (e) => {
        const chosen = (option.getAttribute("data-lang-choice") || "").trim().toLowerCase();
        if (!chosen) return;
        e.preventDefault();
        if (chosen === OmniUI.lang) {
          closeLangMenu();
          return;
        }
        closeLangMenu();
        if (!OmniUI.http) {
          window.location.href = option.href;
          return;
        }
        const res = await OmniUI.http.fetchJson("/api/set-language", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ lang: chosen }),
        });
        if (res.ok) {
          window.location.reload();
        } else {
          window.location.href = option.href;
        }
      });
    });
  }

  /* =========================================================
   * 2. Sidebar Collapse (Desktop) & Drawer (Mobile / Tablet)
   * ======================================================= */
  const sidebar = document.getElementById("ot-sidebar");
  const backdrop = document.getElementById("ot-backdrop");
  const collapseBtn = document.getElementById("ot-sidebar-collapse");
  const mobileMenuBtn = document.getElementById("ot-mobile-menu");

  function closeDrawer() {
    if (sidebar) sidebar.classList.remove("is-open");
    if (backdrop) backdrop.classList.remove("is-open");
    if (mobileMenuBtn) mobileMenuBtn.setAttribute("aria-expanded", "false");
  }

  function openDrawer() {
    if (sidebar) sidebar.classList.add("is-open");
    if (backdrop) backdrop.classList.add("is-open");
    if (mobileMenuBtn) mobileMenuBtn.setAttribute("aria-expanded", "true");
  }

  if (collapseBtn) {
    collapseBtn.addEventListener("click", () => {
      const collapsed = root.classList.toggle("ot-sidebar-collapsed");
      try { localStorage.setItem("omni-sidebar", collapsed ? "collapsed" : "expanded"); } catch (_e) {}
    });
  }
  if (mobileMenuBtn) {
    mobileMenuBtn.addEventListener("click", () => {
      if (sidebar && sidebar.classList.contains("is-open")) closeDrawer();
      else openDrawer();
    });
  }
  if (backdrop) {
    backdrop.addEventListener("click", closeDrawer);
  }

  /* =========================================================
   * 3. Command Palette (Ctrl+K / Cmd+K)
   * ======================================================= */
  const cmdkBackdrop = document.getElementById("ot-cmdk");
  const cmdkInput = document.getElementById("ot-cmdk-input");
  const cmdkList = document.getElementById("ot-cmdk-list");
  const cmdkTriggers = document.querySelectorAll("[data-cmdk-open]");

  let toolIndex = [];
  const indexEl = document.getElementById("ot-tool-index");
  if (indexEl) {
    try { toolIndex = JSON.parse(indexEl.textContent || "[]"); } catch (_e) { toolIndex = []; }
  }

  let filtered = [];
  let selectedIdx = 0;

  function renderCmdk() {
    if (!cmdkList) return;
    cmdkList.replaceChildren();
    if (!filtered.length) {
      const empty = document.createElement("li");
      empty.className = "ot-cmdk-item";
      empty.style.cursor = "default";
      empty.textContent = t("topbar.cmdk_empty", {}, "No matching tools found.");
      cmdkList.appendChild(empty);
      return;
    }

    filtered.forEach((item, idx) => {
      const li = document.createElement("li");
      const a = document.createElement("a");
      a.href = item.url;
      a.className = "ot-cmdk-item" + (idx === selectedIdx ? " is-selected" : "");
      a.dataset.idx = String(idx);

      const left = document.createElement("div");
      left.className = "ot-cmdk-item-left";
      if (OmniUI.icon) left.appendChild(OmniUI.icon(item.icon || "file", 15));

      const textWrap = document.createElement("div");
      textWrap.style.minWidth = "0";
      const nameEl = document.createElement("div");
      nameEl.className = "ot-cmdk-item-name";
      nameEl.textContent = item.name;
      const suiteEl = document.createElement("div");
      suiteEl.className = "ot-cmdk-item-suite";
      suiteEl.textContent = item.suite;
      textWrap.append(nameEl, suiteEl);
      left.appendChild(textWrap);

      const right = document.createElement("div");
      right.className = "ot-format-list";
      (item.formats || []).slice(0, 3).forEach((fmt) => {
        const b = document.createElement("span");
        b.className = "ot-badge ot-badge--mono";
        b.textContent = fmt;
        right.appendChild(b);
      });

      a.append(left, right);
      a.addEventListener("mouseenter", () => {
        selectedIdx = idx;
        updateCmdkSelection();
      });
      li.appendChild(a);
      cmdkList.appendChild(li);
    });
  }

  function updateCmdkSelection() {
    if (!cmdkList) return;
    cmdkList.querySelectorAll(".ot-cmdk-item").forEach((el, i) => {
      el.classList.toggle("is-selected", i === selectedIdx);
      if (i === selectedIdx) el.scrollIntoView({ block: "nearest" });
    });
  }

  function filterCmdk(query) {
    const q = (query || "").trim().toLowerCase();
    if (!q) {
      filtered = toolIndex.slice(0, 14);
    } else {
      const terms = q.split(/\s+/).filter(Boolean);
      filtered = toolIndex.filter((item) => {
        const hay = item.keywords || `${item.name} ${item.suite} ${item.desc}`.toLowerCase();
        return terms.every((t) => hay.includes(t));
      }).slice(0, 14);
    }
    selectedIdx = 0;
    renderCmdk();
  }

  function openCmdk() {
    if (!cmdkBackdrop || !cmdkInput) return;
    cmdkBackdrop.classList.remove("ot-hidden");
    cmdkInput.value = "";
    filterCmdk("");
    window.setTimeout(() => cmdkInput.focus(), 10);
  }

  function closeCmdk() {
    if (!cmdkBackdrop) return;
    cmdkBackdrop.classList.add("ot-hidden");
  }

  cmdkTriggers.forEach((btn) => btn.addEventListener("click", openCmdk));

  if (cmdkBackdrop) {
    cmdkBackdrop.addEventListener("click", (e) => {
      if (e.target === cmdkBackdrop) closeCmdk();
    });
  }

  if (cmdkInput) {
    cmdkInput.addEventListener("input", () => filterCmdk(cmdkInput.value));
    cmdkInput.addEventListener("keydown", (e) => {
      if (e.key === "ArrowDown") {
        e.preventDefault();
        if (filtered.length) {
          selectedIdx = (selectedIdx + 1) % filtered.length;
          updateCmdkSelection();
        }
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        if (filtered.length) {
          selectedIdx = (selectedIdx - 1 + filtered.length) % filtered.length;
          updateCmdkSelection();
        }
      } else if (e.key === "Enter") {
        if (filtered[selectedIdx]) {
          e.preventDefault();
          window.location.href = filtered[selectedIdx].url;
        }
      } else if (e.key === "Escape") {
        e.preventDefault();
        closeCmdk();
      }
    });
  }

  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      if (cmdkBackdrop && !cmdkBackdrop.classList.contains("ot-hidden")) closeCmdk();
      else openCmdk();
    } else if (e.key === "Escape") {
      closeCmdk();
      closeDrawer();
      closeHistoryDrawer();
      closeLangMenu();
    }
  });

  /* =========================================================
   * 3b. Recent Jobs Slide-Over Drawer (GET / DELETE /api/recent-jobs)
   * ======================================================= */
  const historyToggle = document.getElementById("ot-history-toggle");
  const historyCount = document.getElementById("ot-history-count");
  const historyDrawer = document.getElementById("ot-history-drawer");
  const historyBackdrop = document.getElementById("ot-history-backdrop");
  const historyClose = document.getElementById("ot-history-close");
  const historyRefreshBtn = document.getElementById("ot-history-refresh");
  const historyList = document.getElementById("ot-history-list");
  const historyEmpty = document.getElementById("ot-history-empty");

  function closeHistoryDrawer() {
    if (!historyDrawer) return;
    historyDrawer.classList.add("ot-hidden");
    if (historyBackdrop) historyBackdrop.classList.add("ot-hidden");
    if (historyToggle) historyToggle.setAttribute("aria-expanded", "false");
  }

  function openHistoryDrawer() {
    if (!historyDrawer) return;
    historyDrawer.classList.remove("ot-hidden");
    if (historyBackdrop) historyBackdrop.classList.remove("ot-hidden");
    if (historyToggle) historyToggle.setAttribute("aria-expanded", "true");
    loadRecentJobs();
  }

  function formatDuration(seconds) {
    if (seconds === null || seconds === undefined || seconds === "" || typeof seconds === "boolean") {
      return null;
    }
    const n = Number(seconds);
    if (!Number.isFinite(n) || n < 0) return null;
    if (n < 10) return `${n.toFixed(2)}s`;
    if (n < 59.95) return `${n.toFixed(1)}s`;
    const totalTenths = Math.round(n * 10);
    const mins = Math.floor(totalTenths / 600);
    const rem = (totalTenths % 600) / 10;
    return `${mins}m ${rem.toFixed(1)}s`;
  }

  OmniUI.formatDuration = formatDuration;

  function formatRelativeTime(createdAtSec) {
    const diff = Math.max(0, Math.floor(Date.now() / 1000 - Number(createdAtSec || 0)));
    if (diff < 60) return t("history.just_now", {}, "Just now");
    if (diff < 3600) {
      const mins = Math.floor(diff / 60);
      return t("history.mins_ago", { count: mins }, `${mins}m ago`);
    }
    const hrs = Math.floor(diff / 3600);
    return t("history.hours_ago", { count: hrs }, `${hrs}h ago`);
  }

  function formatCountdown(seconds) {
    const secs = Math.max(0, Math.floor(Number(seconds) || 0));
    if (secs < 60) return t("history.secs_left", { count: secs }, `${secs}s left`);
    const mins = Math.ceil(secs / 60);
    if (mins < 60) return t("history.mins_left", { count: mins }, `${mins}m left`);
    const hrs = Math.floor(mins / 60);
    const rem = mins % 60;
    return rem
      ? t("history.hours_mins_left", { hours: hrs, mins: rem }, `${hrs}h ${rem}m left`)
      : t("history.hours_left", { hours: hrs }, `${hrs}h left`);
  }

  function renderHistoryJobs(jobs) {
    if (historyCount) {
      historyCount.textContent = String(jobs.length);
      historyCount.classList.toggle("ot-hidden", jobs.length === 0);
    }
    if (!historyList || !historyEmpty) return;
    historyList.replaceChildren();

    if (!jobs.length) {
      historyEmpty.classList.remove("ot-hidden");
      return;
    }
    historyEmpty.classList.add("ot-hidden");

    jobs.forEach((job) => {
      const card = document.createElement("article");
      card.className = "ot-history-card";

      const head = document.createElement("div");
      head.className = "ot-history-card-head";

      const titleWrap = document.createElement("div");
      titleWrap.className = "ot-history-card-title-wrap";
      const jobTitle = job.tool_name || t("history.recent_job_fallback", {}, "Recent Job");
      const title = document.createElement("div");
      title.className = "ot-history-card-title";
      title.textContent = jobTitle;
      const meta = document.createElement("div");
      meta.className = "ot-history-card-meta";
      meta.append(document.createTextNode(formatRelativeTime(job.created_at)));
      const formattedDuration = formatDuration(job.elapsed_seconds);
      if (formattedDuration) {
        const durBadge = document.createElement("span");
        durBadge.className = "ot-mono ot-duration-badge ot-duration-badge--compact";
        durBadge.textContent = formattedDuration;
        const durLabel = t(
          "history.duration_title",
          { duration: formattedDuration },
          `Processing time: ${formattedDuration}`
        );
        durBadge.title = durLabel;
        durBadge.setAttribute("aria-label", durLabel);
        meta.append(durBadge);
      }
      titleWrap.append(title, meta);

      const headRight = document.createElement("div");
      headRight.className = "ot-history-card-right";
      const ttlBadge = document.createElement("span");
      ttlBadge.className = "ot-badge ot-badge--mono " + (job.expires_in_seconds < 600 ? "ot-badge--warn" : "");
      ttlBadge.textContent = formatCountdown(job.expires_in_seconds);

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "ot-icon-btn ot-icon-btn--ghost ot-btn--danger";
      delBtn.setAttribute("aria-label", t("history.delete_aria", { name: jobTitle }, `Delete ${jobTitle}`));
      delBtn.title = t("history.delete_title", {}, "Delete job files");
      if (OmniUI.icon) delBtn.append(OmniUI.icon("trash-2", 13));
      delBtn.addEventListener("click", async () => {
        delBtn.disabled = true;
        const delRes = await OmniUI.http.fetchJson(`/api/recent-jobs/${job.job_id}`, { method: "DELETE" });
        if (delRes.ok) {
          if (OmniUI.toast) OmniUI.toast.info(t("history.deleted_toast", {}, "Deleted job outputs."));
          loadRecentJobs();
        } else {
          delBtn.disabled = false;
          if (OmniUI.toast) OmniUI.toast.error(delRes.error || t("history.delete_error", {}, "Could not delete job."));
        }
      });

      headRight.append(ttlBadge, delBtn);
      head.append(titleWrap, headRight);
      card.append(head);

      const fileUl = document.createElement("ul");
      fileUl.className = "ot-history-files";
      (job.files || []).forEach((f) => {
        const li = document.createElement("li");
        li.className = "ot-history-file";

        const fInfo = document.createElement("div");
        fInfo.className = "ot-history-file-info";
        const fName = document.createElement("div");
        fName.className = "ot-history-file-name";
        fName.textContent = f.name || f.filename;
        fName.title = f.name || f.filename;
        const fSize = document.createElement("div");
        fSize.className = "ot-history-file-size ot-mono";
        fSize.textContent = f.size_h || "";
        fInfo.append(fName, fSize);

        const fActions = document.createElement("div");
        fActions.className = "ot-history-file-actions";

        if (OmniUI.chain) {
          const sendBtn = OmniUI.chain.createSendToButton(job.job_id, f.filename);
          if (sendBtn) fActions.append(sendBtn);
        }

        const dl = document.createElement("a");
        dl.className = "ot-btn ot-btn--sm";
        dl.href = f.download_url;
        if (OmniUI.icon) dl.append(OmniUI.icon("download", 12));
        dl.append(document.createTextNode(t("results.download", {}, "Download")));
        fActions.append(dl);

        li.append(fInfo, fActions);
        fileUl.append(li);
      });
      card.append(fileUl);

      if (job.zip_url) {
        const foot = document.createElement("div");
        foot.className = "ot-history-card-foot";
        const zipA = document.createElement("a");
        zipA.className = "ot-btn ot-btn--sm ot-btn--primary ot-btn--full";
        zipA.href = job.zip_url;
        if (OmniUI.icon) zipA.append(OmniUI.icon("download", 13));
        zipA.append(document.createTextNode(t("results.download_all_zip", {}, "Download all (ZIP)")));
        foot.append(zipA);
        card.append(foot);
      }

      historyList.append(card);
    });
  }

  async function loadRecentJobs() {
    if (!OmniUI.http) return null;
    const res = await OmniUI.http.fetchJson("/api/recent-jobs");
    if (res.ok && res.data && Array.isArray(res.data.jobs)) {
      renderHistoryJobs(res.data.jobs);
      return res.data.jobs;
    }
    return null;
  }

  if (historyToggle) {
    historyToggle.addEventListener("click", () => {
      if (historyDrawer && !historyDrawer.classList.contains("ot-hidden")) closeHistoryDrawer();
      else openHistoryDrawer();
    });
  }
  if (historyClose) historyClose.addEventListener("click", closeHistoryDrawer);
  if (historyBackdrop) historyBackdrop.addEventListener("click", closeHistoryDrawer);
  if (historyRefreshBtn) {
    historyRefreshBtn.addEventListener("click", async () => {
      historyRefreshBtn.disabled = true;
      await loadRecentJobs();
      historyRefreshBtn.disabled = false;
    });
  }

  window.addEventListener("omni:jobCompleted", () => {
    loadRecentJobs();
  });

  OmniUI.history = {
    refresh: loadRecentJobs,
    open: openHistoryDrawer,
    close: closeHistoryDrawer,
  };
  loadRecentJobs();

  /* =========================================================
   * 4. Live Local Engine Status (GET /api/system-status)
   * ======================================================= */
  function resolvePath(obj, dotPath) {
    return dotPath.split(".").reduce((acc, part) => (acc && acc[part] !== undefined ? acc[part] : undefined), obj);
  }

  function buildEnvCard(label, ok, badgeText, detailText, warnOnly = false) {
    const card = document.createElement("div");
    card.className = "ot-env-card";

    const top = document.createElement("div");
    top.className = "ot-env-card-top";
    const nameEl = document.createElement("span");
    nameEl.textContent = label;
    const badge = document.createElement("span");
    badge.className = "ot-badge ot-badge--mono " + (ok ? "ot-badge--ok" : warnOnly ? "ot-badge--warn" : "ot-badge--err");
    badge.textContent = badgeText;
    top.append(nameEl, badge);

    const detail = document.createElement("div");
    detail.className = "ot-env-card-detail";
    detail.textContent = detailText;

    card.append(top, detail);
    return card;
  }

  function renderSystemStatus(payload) {
    const deps = payload && payload.dependencies;
    if (!deps) return;

    // Count core local engines ready
    const coreChecks = [
      Boolean(deps.ffmpeg && deps.ffmpeg.available),
      Boolean(deps.ghostscript && deps.ghostscript.available),
      Boolean(deps.ms_office && deps.ms_office.available),
      Boolean(deps.winrar && (deps.winrar.create_rar || deps.winrar.extract_rar)),
      Boolean(deps.realesrgan && deps.realesrgan.available),
      Boolean(deps.social_tools && (deps.social_tools.yt_dlp || deps.social_tools.gallery_dl)),
    ];
    const readyCount = coreChecks.filter(Boolean).length;
    const totalCount = coreChecks.length;

    // Update topbar status pill
    const pillDot = document.getElementById("ot-status-dot");
    const pillText = document.getElementById("ot-status-text");
    if (pillDot && pillText) {
      pillDot.className = "ot-dot " + (readyCount === totalCount ? "ot-dot--ok" : readyCount > 0 ? "ot-dot--warn" : "ot-dot--err");
      pillText.textContent = t("topbar.engines_pill", { ready: readyCount, total: totalCount }, `Engines ${readyCount}/${totalCount}`);
    }

    // Hydrate any inline dependency notices on tool pages (supports comma-separated AND paths)
    document.querySelectorAll("[data-requires]").forEach((el) => {
      const reqAttr = el.getAttribute("data-requires") || "";
      const paths = reqAttr.split(",").map((s) => s.trim()).filter(Boolean);
      if (!paths.length) return;
      const allReady = paths.every((p) => Boolean(resolvePath(deps, p)));
      el.classList.toggle("ot-hidden", allReady);
    });

    // Hydrate Overview Dashboard Environment Status panel if present
    const envGrid = document.getElementById("ot-env-grid");
    const envSummaryBadge = document.getElementById("ot-env-summary-badge");
    const envMeta = document.getElementById("ot-env-meta");
    if (envSummaryBadge) {
      envSummaryBadge.className = "ot-badge ot-badge--mono " + (readyCount === totalCount ? "ot-badge--ok" : "ot-badge--warn");
      envSummaryBadge.textContent = t("status.engines_ready", { ready: readyCount, total: totalCount }, `${readyCount}/${totalCount} engines ready`);
    }
    if (envMeta && payload.checked_at) {
      const dt = new Date(payload.checked_at * 1000);
      const baseMeta = t(
        "status.meta_checked",
        { platform: payload.platform, time: dt.toLocaleTimeString() },
        `${payload.platform} · checked ${dt.toLocaleTimeString()}`
      );
      envMeta.textContent = baseMeta + (payload.cached ? t("status.meta_cached", {}, " (cached)") : "");
    }
    if (envGrid) {
      envGrid.replaceChildren();

      const bReady = t("status.badges.ready", {}, "READY");
      const bMissing = t("status.badges.missing", {}, "MISSING");
      const bPartial = t("status.badges.partial", {}, "PARTIAL");
      const bNoSession = t("status.badges.no_session", {}, "NO SESSION");
      const bUnconfigured = t("status.badges.unconfigured", {}, "UNCONFIGURED");
      const bDefault = t("status.badges.default", {}, "DEFAULT");
      const bCustom = t("status.badges.custom", {}, "CUSTOM");
      const bNone = t("status.badges.none", {}, "NONE");
      const bOptional = t("status.badges.optional", {}, "OPTIONAL");
      const yesShort = t("status.cards.yes_short", {}, "ok");
      const noShort = t("status.cards.no_short", {}, "no");

      const ff = deps.ffmpeg || {};
      envGrid.appendChild(buildEnvCard(
        "FFmpeg",
        ff.available,
        ff.available ? bReady : bMissing,
        ff.available
          ? t("status.cards.ffmpeg_ok", {}, "Video & audio transcoding active")
          : t("status.cards.ffmpeg_missing", {}, "Install FFmpeg or set FFMPEG_PATH")
      ));

      const gs = deps.ghostscript || {};
      envGrid.appendChild(buildEnvCard(
        "Ghostscript",
        gs.available,
        gs.available ? bReady : bMissing,
        gs.available
          ? t("status.cards.gs_ok", {}, "PDF compression active")
          : t("status.cards.gs_missing", {}, "Install Ghostscript or set GHOSTSCRIPT_PATH")
      ));

      const off = deps.ms_office || {};
      const offApps = [off.word ? "Word" : null, off.excel ? "Excel" : null, off.powerpoint ? "PPT" : null].filter(Boolean);
      envGrid.appendChild(buildEnvCard(
        "MS Office COM",
        off.available,
        off.available ? bReady : bMissing,
        offApps.length ? offApps.join(" · ") : t("status.cards.office_missing", {}, "Word/Excel/PowerPoint not detected")
      ));

      const rar = deps.winrar || {};
      const rarParts = [
        rar.create_rar ? t("status.cards.rar_create", {}, "create") : null,
        rar.extract_rar ? t("status.cards.rar_extract", {}, "extract") : null,
      ].filter(Boolean);
      envGrid.appendChild(buildEnvCard(
        "WinRAR / UnRAR",
        rarParts.length > 0,
        rarParts.length === 2 ? bReady : rarParts.length ? bPartial : bMissing,
        rarParts.length
          ? t("status.cards.rar_caps", { caps: rarParts.join(", ") }, `Capabilities: ${rarParts.join(", ")}`)
          : t("status.cards.rar_missing", {}, "Optional: needed for .rar create/extract"),
        true
      ));

      const esr = deps.realesrgan || {};
      const modelCount = (esr.models || []).length;
      const vulkanLabel = esr.vulkan_runtime
        ? t("status.cards.esr_vulkan_ok", {}, "OK")
        : t("status.cards.esr_vulkan_check", {}, "check");
      envGrid.appendChild(buildEnvCard(
        "Real-ESRGAN GPU",
        esr.available,
        esr.available ? bReady : bMissing,
        esr.available
          ? t("status.cards.esr_ok", { vulkan: vulkanLabel, count: modelCount }, `Vulkan ${vulkanLabel} · ${modelCount} models`)
          : t("status.cards.esr_missing", {}, "Run python setup_realesrgan.py"),
        true
      ));

      const soc = deps.social_tools || {};
      const socOk = soc.yt_dlp && soc.gallery_dl;
      envGrid.appendChild(buildEnvCard(
        "Social CLIs",
        socOk,
        socOk ? bReady : bPartial,
        t("status.cards.social_detail", { yt: soc.yt_dlp ? yesShort : noShort, gdl: soc.gallery_dl ? yesShort : noShort }),
        true
      ));

      const tg = deps.telegram || {};
      envGrid.appendChild(buildEnvCard(
        "Telegram",
        tg.ready,
        tg.ready ? bReady : tg.configured ? bNoSession : bUnconfigured,
        t("status.cards.tg_detail", {
          lib: tg.library_installed ? yesShort : noShort,
          env: tg.configured ? yesShort : noShort,
          session: tg.session_present ? yesShort : noShort,
        }),
        true
      ));

      const ck = deps.cookies || {};
      const plats = ck.platforms || {};
      const readyPlats = Object.keys(plats).filter((p) => plats[p] && plats[p].available);
      envGrid.appendChild(buildEnvCard(
        "Social Cookies",
        readyPlats.length > 0,
        ck.default_cookies_present ? bDefault : readyPlats.length ? bCustom : bNone,
        readyPlats.length
          ? t("status.cards.cookies_ready", { platforms: readyPlats.join(", ") }, `Ready: ${readyPlats.join(", ")}`)
          : t("status.cards.cookies_missing", {}, "Place cookies.txt in project root"),
        true
      ));

      const wh = deps.whisper || {};
      envGrid.appendChild(buildEnvCard(
        "Whisper AI",
        wh.ready,
        wh.ready ? bReady : bOptional,
        wh.ready
          ? t("status.cards.whisper_ok", {}, "faster-whisper + FFmpeg ready")
          : t("status.cards.whisper_missing", {}, "pip install -r requirements-ai.txt"),
        true
      ));

      const ocr = deps.ocr || {};
      const ocrLangs = (ocr.languages || []).slice(0, 4).join(", ");
      envGrid.appendChild(buildEnvCard(
        "Tesseract OCR",
        ocr.available,
        ocr.available ? bReady : bOptional,
        ocr.available
          ? t("status.cards.ocr_ok", { langs: ocrLangs || t("status.cards.ocr_default", {}, "default") })
          : t("status.cards.ocr_missing", {}, "Install pytesseract + Tesseract OCR"),
        true
      ));
    }
  }

  async function loadSystemStatus(forceRefresh = false) {
    if (!OmniUI.http) return null;
    const url = forceRefresh ? "/api/system-status?refresh=1" : "/api/system-status";
    const res = await OmniUI.http.fetchJson(url);
    if (res.ok && res.data) {
      OmniUI.systemStatus = res.data;
      renderSystemStatus(res.data);
      window.dispatchEvent(new CustomEvent("omni:systemStatus", { detail: res.data }));
      return res.data;
    }
    return null;
  }

  const refreshEnvBtn = document.getElementById("ot-env-refresh");
  if (refreshEnvBtn) {
    refreshEnvBtn.addEventListener("click", async (e) => {
      e.preventDefault();
      e.stopPropagation();
      refreshEnvBtn.disabled = true;
      await loadSystemStatus(true);
      refreshEnvBtn.disabled = false;
      if (OmniUI.toast) OmniUI.toast.info(t("status.refreshed_toast", {}, "Local environment status refreshed."));
    });
  }

  OmniUI.status = { refresh: loadSystemStatus };
  loadSystemStatus(false);

  /* =========================================================
   * 5. Overview Dashboard Tool Directory Filter & Search
   * ======================================================= */
  const dirGrid = document.getElementById("ot-dir-grid");
  const dirSearch = document.getElementById("ot-dir-search");
  const dirTabs = document.querySelectorAll("[data-suite-tab]");
  const dirEmpty = document.getElementById("ot-dir-empty");
  const dirCount = document.getElementById("ot-dir-count");

  if (dirGrid) {
    let activeSuite = "all";
    const tiles = Array.from(dirGrid.querySelectorAll(".ot-tile"));

    function applyDirectoryFilter() {
      const q = (dirSearch ? dirSearch.value : "").trim().toLowerCase();
      const terms = q ? q.split(/\s+/).filter(Boolean) : [];
      let visible = 0;

      tiles.forEach((tile) => {
        const suite = tile.getAttribute("data-suite") || "";
        const keywords = (tile.getAttribute("data-keywords") || "").toLowerCase();
        const suiteMatch = activeSuite === "all" || suite === activeSuite;
        const textMatch = !terms.length || terms.every((t) => keywords.includes(t));
        const show = suiteMatch && textMatch;
        tile.classList.toggle("ot-hidden", !show);
        if (show) visible += 1;
      });

      if (dirEmpty) dirEmpty.classList.toggle("ot-hidden", visible > 0);
      if (dirCount) {
        const countKey = visible === 1 ? "dashboard.tool_count_one" : "dashboard.tool_count_other";
        dirCount.textContent = t(countKey, { count: visible }, `${visible} ${visible === 1 ? "tool" : "tools"}`);
      }
    }

    dirTabs.forEach((tab) => {
      tab.addEventListener("click", () => {
        activeSuite = tab.getAttribute("data-suite-tab") || "all";
        dirTabs.forEach((t) => {
          const active = t === tab;
          t.classList.toggle("is-active", active);
          t.setAttribute("aria-selected", active ? "true" : "false");
        });
        applyDirectoryFilter();
      });
    });

    if (dirSearch) {
      dirSearch.addEventListener("input", applyDirectoryFilter);
      document.addEventListener("keydown", (e) => {
        if (e.key === "/" && document.activeElement !== dirSearch && !["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)) {
          e.preventDefault();
          dirSearch.focus();
        }
      });
    }
  }
})();
