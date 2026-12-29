/* Tool Chaining ("Send to Tool"):
 * - Renders compact "Send to..." popovers on processed output files
 * - Safely hands off files via ?chain_job=<32-hex>&chain_file=<encoded>
 * - Fetches Blob from same-origin /download/<job_id>/<filename> and preloads target dropzone
 */
(() => {
  "use strict";

  const OmniUI = (window.OmniUI = window.OmniUI || {});
  const t = (key, vars, fb) => (OmniUI.t ? OmniUI.t(key, vars, fb) : (fb || key));
  const JOB_ID_RE = /^[a-f0-9]{32}$/;
  const DOWNLOAD_PATH_RE = /^\/download\/([a-f0-9]{32})\/(.+)$/;

  let catalog = [];
  const el = document.getElementById("ot-chain-map");
  if (el) {
    try {
      const parsed = JSON.parse(el.textContent || "[]");
      if (Array.isArray(parsed)) catalog = parsed;
    } catch (_err) {
      catalog = [];
    }
  }

  let openMenu = null;

  function closeOpenMenu() {
    if (!openMenu) return;
    openMenu.menu.classList.add("ot-hidden");
    openMenu.btn.setAttribute("aria-expanded", "false");
    openMenu = null;
  }

  function positionMenu(btn, menu) {
    const rect = btn.getBoundingClientRect();
    const menuW = Math.min(240, window.innerWidth - 16);
    const maxH = 260;

    // Align right edge of menu with right edge of button, clamped to viewport
    let left = rect.right - menuW;
    left = Math.max(8, Math.min(left, window.innerWidth - menuW - 8));

    // Open below by default; flip above if insufficient space below
    const spaceBelow = window.innerHeight - rect.bottom - 10;
    const spaceAbove = rect.top - 10;
    let top = rect.bottom + 5;
    if (spaceBelow < 180 && spaceAbove > spaceBelow) {
      const h = Math.min(maxH, menu.scrollHeight || maxH);
      top = Math.max(8, rect.top - h - 5);
    }

    menu.style.left = `${Math.round(left)}px`;
    menu.style.top = `${Math.round(top)}px`;
    menu.style.width = `${Math.round(menuW)}px`;
  }

  document.addEventListener("click", (e) => {
    if (!openMenu) return;
    if (!openMenu.wrap.contains(e.target)) closeOpenMenu();
  });

  window.addEventListener("resize", closeOpenMenu);
  window.addEventListener("scroll", closeOpenMenu, true);

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") closeOpenMenu();
  });

  function extOf(filename) {
    const clean = String(filename || "").split("?")[0];
    const dot = clean.lastIndexOf(".");
    return dot >= 0 ? clean.slice(dot).toLowerCase() : "";
  }

  function extractJobAndFile(downloadUrl) {
    if (!downloadUrl) return null;
    try {
      const parsed = new URL(downloadUrl, window.location.origin);
      if (parsed.origin !== window.location.origin) return null;
      const m = DOWNLOAD_PATH_RE.exec(parsed.pathname);
      if (!m) return null;
      const jobId = m[1];
      const filename = decodeURIComponent(m[2]);
      if (!JOB_ID_RE.test(jobId) || !filename || filename.includes("..") || filename.startsWith(".")) {
        return null;
      }
      return { jobId, filename };
    } catch (_err) {
      return null;
    }
  }

  function targetsFor(filename, excludePath = window.location.pathname) {
    const ext = extOf(filename);
    if (!ext) return [];
    const specific = [];
    const wildcard = [];

    catalog.forEach((tool) => {
      if (!tool || !tool.url || tool.url === excludePath) return;
      const accepts = Array.isArray(tool.accepts_ext) ? tool.accepts_ext : [];
      if (accepts.includes(ext)) {
        specific.push(tool);
      } else if (accepts.includes("*")) {
        wildcard.push(tool);
      }
    });
    return specific.concat(wildcard);
  }

  function createSendToButton(jobId, filename, options = {}) {
    if (!JOB_ID_RE.test(jobId || "") || !filename || filename.startsWith(".")) return null;
    const targets = targetsFor(filename, options.excludePath !== undefined ? options.excludePath : window.location.pathname);
    if (!targets.length) return null;

    const wrap = document.createElement("div");
    wrap.className = "ot-chain-wrap";

    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "ot-btn ot-btn--sm ot-btn--ghost";
    btn.setAttribute("aria-haspopup", "menu");
    btn.setAttribute("aria-expanded", "false");
    btn.title = t("chain.send_to_title", {}, "Send file to another tool");
    if (OmniUI.icon) btn.append(OmniUI.icon("send", 12));
    const label = document.createElement("span");
    label.textContent = t("chain.send_to", {}, "Send to");
    btn.append(label);

    const menu = document.createElement("div");
    menu.className = "ot-chain-menu ot-hidden";
    menu.setAttribute("role", "menu");

    const head = document.createElement("div");
    head.className = "ot-chain-menu-head";
    const extLabel = extOf(filename).toUpperCase() || t("common.file_fallback", {}, "file");
    head.textContent = t("chain.continue_with", { ext: extLabel }, `Continue with ${extLabel}`);
    menu.append(head);

    const encodedFile = encodeURIComponent(filename);
    targets.forEach((tool) => {
      const a = document.createElement("a");
      a.className = "ot-chain-item";
      a.setAttribute("role", "menuitem");
      a.href = `${tool.url}?chain_job=${jobId}&chain_file=${encodedFile}`;
      if (OmniUI.icon) a.append(OmniUI.icon(tool.icon || "arrow-right", 13));

      const nameSpan = document.createElement("span");
      nameSpan.className = "ot-chain-item-name";
      nameSpan.textContent = tool.name;

      const suiteSpan = document.createElement("span");
      suiteSpan.className = "ot-chain-item-suite";
      suiteSpan.textContent = tool.suite;

      a.append(nameSpan, suiteSpan);
      menu.append(a);
    });

    btn.addEventListener("click", (e) => {
      e.preventDefault();
      e.stopPropagation();
      const willOpen = menu.classList.contains("ot-hidden");
      closeOpenMenu();
      if (willOpen) {
        menu.classList.remove("ot-hidden");
        positionMenu(btn, menu);
        btn.setAttribute("aria-expanded", "true");
        openMenu = { wrap, btn, menu };
      }
    });

    wrap.append(btn, menu);
    return wrap;
  }

  let consumedOnce = false;

  async function consumePending(onFileLoaded) {
    if (consumedOnce || typeof onFileLoaded !== "function") return false;
    const params = new URLSearchParams(window.location.search);
    const jobId = (params.get("chain_job") || "").trim();
    const rawFile = (params.get("chain_file") || "").trim();
    if (!jobId && !rawFile) return false;

    consumedOnce = true;

    // Immediately clean URL query parameters via history.replaceState
    params.delete("chain_job");
    params.delete("chain_file");
    const cleanQuery = params.toString();
    const cleanUrl = window.location.pathname + (cleanQuery ? `?${cleanQuery}` : "") + window.location.hash;
    try {
      window.history.replaceState({}, "", cleanUrl);
    } catch (_err) {}

    if (!JOB_ID_RE.test(jobId) || !rawFile || rawFile.includes("..") || rawFile.startsWith(".") || /[\x00-\x1f]/.test(rawFile)) {
      if (OmniUI.toast) OmniUI.toast.warning(t("chain.invalid_ref", {}, "Invalid chained file reference."));
      return false;
    }

    const encodedPath = rawFile.split("/").map((seg) => encodeURIComponent(seg)).join("/");
    const downloadUrl = `/download/${jobId}/${encodedPath}`;

    try {
      const resp = await fetch(downloadUrl, { method: "GET", credentials: "same-origin" });
      if (!resp.ok) {
        if (OmniUI.toast) OmniUI.toast.warning(t("chain.expired", {}, "Previous job file has expired or is no longer available."));
        return false;
      }
      const blob = await resp.blob();
      const baseName = rawFile.split("/").pop() || rawFile;
      const file = new File([blob], baseName, { type: blob.type || "application/octet-stream" });
      onFileLoaded(file);
      if (OmniUI.toast) OmniUI.toast.success(t("chain.loaded", { name: baseName }, `Loaded "${baseName}" from previous job.`));
      return true;
    } catch (_err) {
      if (OmniUI.toast) OmniUI.toast.error(t("chain.load_error", {}, "Could not load file from previous job."));
      return false;
    }
  }

  OmniUI.chain = {
    catalog,
    targetsFor,
    extractJobAndFile,
    createSendToButton,
    consumePending,
  };
})();
