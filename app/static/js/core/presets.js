/* Saved Presets Manager (localStorage, namespaced per tool pathname).
 * Auto-attaches a compact Presets bar inside .ot-workspace-side .ot-panel
 * on any tool page with configurable settings inputs.
 * Excludes file, password, hidden, and CSRF inputs.
 */
(() => {
  "use strict";

  const OmniUI = (window.OmniUI = window.OmniUI || {});
  const t = (key, vars, fb) => (OmniUI.t ? OmniUI.t(key, vars, fb) : (fb || key));
  const sidePanel = document.querySelector(".ot-workspace-side .ot-panel");
  if (!sidePanel) return;

  const EXCLUDED_TYPES = new Set(["file", "password", "hidden", "submit", "button", "reset"]);
  const STORAGE_KEY = `ot_presets_v1:${window.location.pathname}`;

  function getConfigurableControls() {
    const scope = sidePanel.closest("form") || sidePanel;
    const all = Array.from(scope.querySelectorAll("select[name], input[name], textarea[name]"));
    return all.filter((el) => {
      const name = (el.getAttribute("name") || "").trim();
      if (!name || name === "csrf_token") return false;
      if (el.tagName === "INPUT") {
        const type = (el.type || "text").toLowerCase();
        if (EXCLUDED_TYPES.has(type)) return false;
      }
      return true;
    });
  }

  const controls = getConfigurableControls();
  if (!controls.length) return;

  function loadPresets() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) return {};
      const parsed = JSON.parse(raw);
      return parsed && typeof parsed === "object" && !Array.isArray(parsed) ? parsed : {};
    } catch (_err) {
      return {};
    }
  }

  function savePresets(map) {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(map));
      return true;
    } catch (_err) {
      if (OmniUI.toast) OmniUI.toast.error(t("presets.save_error", {}, "Could not save preset to localStorage."));
      return false;
    }
  }

  function captureValues() {
    const values = {};
    const current = getConfigurableControls();
    current.forEach((el) => {
      const name = el.getAttribute("name");
      if (el.tagName === "INPUT" && el.type === "radio") {
        if (el.checked) values[name] = el.value;
      } else if (el.tagName === "INPUT" && el.type === "checkbox") {
        values[name] = Boolean(el.checked);
      } else {
        values[name] = el.value;
      }
    });
    return values;
  }

  function applyValues(values) {
    if (!values || typeof values !== "object") return;
    const current = getConfigurableControls();
    current.forEach((el) => {
      const name = el.getAttribute("name");
      if (!(name in values)) return;
      const val = values[name];

      if (el.tagName === "INPUT" && el.type === "radio") {
        const shouldCheck = String(el.value) === String(val);
        if (el.checked !== shouldCheck) {
          el.checked = shouldCheck;
          el.dispatchEvent(new Event("change", { bubbles: true }));
        }
      } else if (el.tagName === "INPUT" && el.type === "checkbox") {
        el.checked = Boolean(val);
        el.dispatchEvent(new Event("change", { bubbles: true }));
      } else {
        el.value = String(val);
        el.dispatchEvent(new Event("input", { bubbles: true }));
        el.dispatchEvent(new Event("change", { bubbles: true }));
      }
    });
  }

  /* ---------- Build Compact Presets Bar UI ---------- */
  const bar = document.createElement("div");
  bar.className = "ot-preset-bar";

  const row = document.createElement("div");
  row.className = "ot-preset-row";

  const iconWrap = document.createElement("span");
  iconWrap.className = "ot-preset-icon";
  if (OmniUI.icon) iconWrap.append(OmniUI.icon("bookmark", 13));

  const select = document.createElement("select");
  select.className = "ot-select ot-preset-select";
  select.setAttribute("aria-label", t("presets.select_aria", {}, "Saved presets"));

  const saveToggleBtn = document.createElement("button");
  saveToggleBtn.type = "button";
  saveToggleBtn.className = "ot-btn ot-btn--sm";
  saveToggleBtn.textContent = t("presets.save", {}, "Save");
  saveToggleBtn.title = t("presets.save_title", {}, "Save current settings as a preset");

  const delBtn = document.createElement("button");
  delBtn.type = "button";
  delBtn.className = "ot-icon-btn ot-btn--danger";
  delBtn.setAttribute("aria-label", t("presets.delete_aria", {}, "Delete selected preset"));
  delBtn.title = t("presets.delete_title", {}, "Delete selected preset");
  delBtn.disabled = true;
  if (OmniUI.icon) delBtn.append(OmniUI.icon("trash-2", 13));

  row.append(iconWrap, select, saveToggleBtn, delBtn);

  // Inline save form (zero window.prompt)
  const saveForm = document.createElement("div");
  saveForm.className = "ot-preset-save-row ot-hidden";

  const nameInput = document.createElement("input");
  nameInput.type = "text";
  nameInput.className = "ot-input ot-preset-name-input";
  nameInput.maxLength = 40;
  nameInput.placeholder = t("presets.name_placeholder", {}, "Preset name (e.g. WebP 80%)");
  nameInput.setAttribute("aria-label", t("presets.name_aria", {}, "Preset name"));

  const confirmBtn = document.createElement("button");
  confirmBtn.type = "button";
  confirmBtn.className = "ot-btn ot-btn--sm ot-btn--primary";
  confirmBtn.textContent = t("common.save", {}, "Save");

  const cancelBtn = document.createElement("button");
  cancelBtn.type = "button";
  cancelBtn.className = "ot-btn ot-btn--sm ot-btn--ghost";
  cancelBtn.textContent = t("common.cancel", {}, "Cancel");

  saveForm.append(nameInput, confirmBtn, cancelBtn);
  bar.append(row, saveForm);

  // Insert cleanly right at the top of .ot-panel
  sidePanel.insertBefore(bar, sidePanel.firstChild);

  function renderSelect(selectedName = "") {
    const presets = loadPresets();
    const names = Object.keys(presets).sort((a, b) => a.localeCompare(b));
    select.replaceChildren();

    const placeholder = document.createElement("option");
    placeholder.value = "";
    placeholder.textContent = names.length
      ? t("presets.count", { count: names.length }, `Presets (${names.length})`)
      : t("presets.none", {}, "No saved presets");
    select.append(placeholder);

    names.forEach((name) => {
      const opt = document.createElement("option");
      opt.value = name;
      opt.textContent = name;
      if (name === selectedName) opt.selected = true;
      select.append(opt);
    });

    delBtn.disabled = !select.value;
  }

  select.addEventListener("change", () => {
    const chosen = select.value;
    delBtn.disabled = !chosen;
    if (!chosen) return;
    const presets = loadPresets();
    if (presets[chosen]) {
      applyValues(presets[chosen]);
      if (OmniUI.toast) OmniUI.toast.info(t("presets.applied_toast", { name: chosen }, `Applied preset "${chosen}".`));
    }
  });

  saveToggleBtn.addEventListener("click", () => {
    const opening = saveForm.classList.contains("ot-hidden");
    saveForm.classList.toggle("ot-hidden", !opening);
    if (opening) {
      nameInput.value = select.value || "";
      nameInput.focus();
    }
  });

  cancelBtn.addEventListener("click", () => {
    saveForm.classList.add("ot-hidden");
    nameInput.value = "";
  });

  function commitSave() {
    const name = nameInput.value.trim().slice(0, 40);
    if (!name) {
      if (OmniUI.toast) OmniUI.toast.warning(t("presets.enter_name_warning", {}, "Enter a name for this preset."));
      nameInput.focus();
      return;
    }
    const presets = loadPresets();
    presets[name] = captureValues();
    if (savePresets(presets)) {
      saveForm.classList.add("ot-hidden");
      nameInput.value = "";
      renderSelect(name);
      if (OmniUI.toast) OmniUI.toast.success(t("presets.saved_toast", { name }, `Saved preset "${name}".`));
    }
  }

  confirmBtn.addEventListener("click", commitSave);
  nameInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      commitSave();
    } else if (e.key === "Escape") {
      saveForm.classList.add("ot-hidden");
    }
  });

  delBtn.addEventListener("click", () => {
    const chosen = select.value;
    if (!chosen) return;
    const presets = loadPresets();
    delete presets[chosen];
    if (savePresets(presets)) {
      renderSelect("");
      if (OmniUI.toast) OmniUI.toast.info(t("presets.deleted_toast", { name: chosen }, `Deleted preset "${chosen}".`));
    }
  });

  renderSelect("");
})();
