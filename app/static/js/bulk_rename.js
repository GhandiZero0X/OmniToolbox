/* Bulk File Renamer: Live real-time rename preview table with collision detection.
 * Built strictly with document.createElement + textContent (zero innerHTML).
 */
(() => {
  "use strict";

  const OmniUI = (window.OmniUI = window.OmniUI || {});
  const t = (key, vars, fb) => (OmniUI.t ? OmniUI.t(key, vars, fb) : (fb || key));
  const form = document.getElementById("tool-form");
  const previewPanel = document.getElementById("rename-preview-panel");
  const previewBody = document.getElementById("rename-preview-body");
  const previewBadge = document.getElementById("rename-preview-badge");
  if (!form || !previewPanel || !previewBody) return;

  const prefixInput = document.getElementById("prefix");
  const suffixInput = document.getElementById("suffix");
  const findInput = document.getElementById("find_text");
  const replaceInput = document.getElementById("replace_text");
  const regexCheck = document.getElementById("use_regex");
  const caseCheck = document.getElementById("case_sensitive");
  const caseSelect = document.getElementById("case_mode");
  const numberingSelect = document.getElementById("numbering");
  const startInput = document.getElementById("start_num");
  const padInput = document.getElementById("pad_width");
  const sepSelect = document.getElementById("separator");
  const extSelect = document.getElementById("extension_mode");
  const preserveCheck = document.getElementById("preserve_folders");

  let queuedFiles = [];

  function sanitizeComponent(raw, fallback = "file") {
    let text = String(raw || "").replace(/[\\/]/g, "_").replace(/[<>:"|?*\x00-\x1f]/g, "_");
    text = text.replace(/\s+/g, " ").replace(/^[ .]+|[ .]+$/g, "");
    return (!text || text === "." || text === "..") ? fallback : text;
  }

  function applyCase(stem, mode) {
    switch (mode) {
      case "lower": return stem.toLowerCase();
      case "upper": return stem.toUpperCase();
      case "title": return stem.replace(/\b\w/g, (c) => c.toUpperCase()).replace(/\B\w/g, (c) => c.toLowerCase());
      case "snake": return stem.split(/[^A-Za-z0-9]+/).filter(Boolean).map((w) => w.toLowerCase()).join("_") || stem.toLowerCase();
      case "kebab": return stem.split(/[^A-Za-z0-9]+/).filter(Boolean).map((w) => w.toLowerCase()).join("-") || stem.toLowerCase();
      default: return stem;
    }
  }

  function splitName(relPath) {
    const norm = String(relPath || "").replace(/\\/g, "/").replace(/^\/+/, "");
    const parts = norm.split("/").filter((p) => p && p !== "." && p !== "..");
    const base = parts.length ? parts[parts.length - 1] : "file";
    const dirs = parts.slice(0, -1).map((d) => sanitizeComponent(d, "")).filter(Boolean);
    const dot = base.lastIndexOf(".");
    if (dot > 0) {
      return { dirs, base, stem: base.slice(0, dot), ext: base.slice(dot) };
    }
    return { dirs, base, stem: base, ext: "" };
  }

  function renderPreview() {
    if (!queuedFiles.length) {
      previewPanel.classList.add("ot-hidden");
      previewBody.replaceChildren();
      return;
    }

    previewPanel.classList.remove("ot-hidden");
    previewBody.replaceChildren();

    const prefix = prefixInput.value || "";
    const suffix = suffixInput.value || "";
    const findText = findInput.value || "";
    const replaceText = replaceInput.value || "";
    const useRegex = Boolean(regexCheck.checked);
    const caseSens = Boolean(caseCheck.checked);
    const caseMode = caseSelect.value || "keep";
    const numMode = numberingSelect.value || "none";
    const startNum = Math.max(0, parseInt(startInput.value, 10) || 1);
    const padWidth = Math.max(1, Math.min(5, parseInt(padInput.value, 10) || 3));
    const sep = sepSelect.value === "space" ? " " : (sepSelect.value || "_");
    const extMode = extSelect.value || "keep";
    const preserveFolders = Boolean(preserveCheck.checked);

    let regex = null;
    if (findText && useRegex) {
      try {
        regex = new RegExp(findText, caseSens ? "g" : "gi");
      } catch (_err) {
        if (previewBadge) {
          previewBadge.textContent = t("tools.utils-bulk-rename.js.invalid_regex", {}, "Invalid regex");
          previewBadge.className = "ot-badge ot-badge--mono ot-badge--err";
        }
        return;
      }
    }

    const used = new Set();
    let changedCount = 0;
    let collisionCount = 0;

    queuedFiles.forEach((file, idx) => {
      const orig = file.webkitRelativePath || file.name;
      const { dirs, stem: rawStem, ext: rawExt } = splitName(orig);
      let stem = rawStem;

      if (findText) {
        if (regex) {
          stem = stem.replace(regex, replaceText);
        } else if (caseSens) {
          stem = stem.split(findText).join(replaceText);
        } else {
          const escaped = findText.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
          stem = stem.replace(new RegExp(escaped, "gi"), () => replaceText);
        }
      }

      stem = applyCase(stem, caseMode);
      stem = `${prefix}${stem}${suffix}`;

      if (numMode !== "none") {
        const seq = String(startNum + idx).padStart(padWidth, "0");
        stem = numMode === "prefix"
          ? (stem ? `${seq}${sep}${stem}` : seq)
          : (stem ? `${stem}${sep}${seq}` : seq);
      }

      stem = sanitizeComponent(stem, "file");
      let ext = rawExt;
      if (extMode === "lower") ext = ext.toLowerCase();
      else if (extMode === "upper") ext = ext.toUpperCase();

      const folderPrefix = preserveFolders && dirs.length ? `${dirs.join("/")}/` : "";
      let candidate = `${folderPrefix}${stem}${ext}`;
      let collided = false;
      let counter = 1;
      while (used.has(candidate.toLowerCase())) {
        collided = true;
        candidate = `${folderPrefix}${stem} (${counter})${ext}`;
        counter += 1;
      }
      used.add(candidate.toLowerCase());

      if (collided) collisionCount += 1;
      const changed = orig.replace(/\\/g, "/") !== candidate;
      if (changed) changedCount += 1;

      const tr = document.createElement("tr");
      const tdOrig = document.createElement("td");
      tdOrig.className = "ot-mono";
      tdOrig.textContent = orig;

      const tdArrow = document.createElement("td");
      tdArrow.textContent = "→";

      const tdNew = document.createElement("td");
      tdNew.className = "ot-mono " + (collided ? "ot-rename-collision" : changed ? "ot-rename-changed" : "");
      tdNew.textContent = candidate;

      const tdStatus = document.createElement("td");
      tdStatus.className = "ot-col-right";
      const badge = document.createElement("span");
      if (collided) {
        badge.className = "ot-badge ot-badge--mono ot-badge--warn";
        badge.textContent = t("tools.utils-bulk-rename.js.badge_dedup", {}, "AUTO-DEDUP");
      } else if (changed) {
        badge.className = "ot-badge ot-badge--mono ot-badge--accent";
        badge.textContent = t("tools.utils-bulk-rename.js.badge_renamed", {}, "RENAMED");
      } else {
        badge.className = "ot-badge ot-badge--mono";
        badge.textContent = t("tools.utils-bulk-rename.js.badge_same", {}, "SAME");
      }
      tdStatus.append(badge);

      tr.append(tdOrig, tdArrow, tdNew, tdStatus);
      previewBody.append(tr);
    });

    if (previewBadge) {
      if (collisionCount > 0) {
        const cKey = collisionCount === 1 ? "tools.utils-bulk-rename.js.collision_one" : "tools.utils-bulk-rename.js.collision_other";
        previewBadge.textContent = t(cKey, { renamed: changedCount, collisions: collisionCount }, `${changedCount} renamed · ${collisionCount} collision${collisionCount === 1 ? "" : "s"} resolved`);
        previewBadge.className = "ot-badge ot-badge--mono ot-badge--warn";
      } else {
        previewBadge.textContent = t("tools.utils-bulk-rename.js.will_rename", { renamed: changedCount, total: queuedFiles.length }, `${changedCount}/${queuedFiles.length} will rename`);
        previewBadge.className = "ot-badge ot-badge--mono ot-badge--ok";
      }
    }
  }

  form.addEventListener("filesChanged", (event) => {
    queuedFiles = (event.detail && event.detail.files) || [];
    renderPreview();
  });

  [
    prefixInput, suffixInput, findInput, replaceInput, regexCheck, caseCheck,
    caseSelect, numberingSelect, startInput, padInput, sepSelect, extSelect, preserveCheck,
  ].filter(Boolean).forEach((el) => {
    el.addEventListener("input", renderPreview);
    el.addEventListener("change", renderPreview);
  });
})();
