/* CSP-Safe Frontend i18n Bridge
 * Reads non-executable <script type="application/json" id="ot-i18n-data">
 * and exposes window.OmniUI.t(key, vars) + window.OmniUI.lang.
 */
(() => {
  "use strict";

  const OmniUI = (window.OmniUI = window.OmniUI || {});
  const dataEl = document.getElementById("ot-i18n-data");
  let dict = {};

  if (dataEl) {
    try {
      const parsed = JSON.parse(dataEl.textContent || "{}");
      if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
        dict = parsed;
      }
    } catch (_err) {
      dict = {};
    }
  }

  const lang = (document.documentElement.getAttribute("lang") || "en").trim().toLowerCase() || "en";

  function lookup(key) {
    if (!key || typeof key !== "string") return null;
    const parts = key.split(".");
    let node = dict;
    for (let i = 0; i < parts.length; i += 1) {
      if (!node || typeof node !== "object" || !(parts[i] in node)) {
        return null;
      }
      node = node[parts[i]];
    }
    return typeof node === "string" ? node : null;
  }

  function translate(key, vars = {}, fallback = null) {
    const raw = lookup(key);
    const template = raw !== null ? raw : (fallback !== null ? fallback : String(key || ""));
    if (!vars || typeof vars !== "object") return template;
    return template.replace(/\{([a-zA-Z0-9_]+)\}/g, (match, name) => {
      if (Object.prototype.hasOwnProperty.call(vars, name) && vars[name] !== undefined && vars[name] !== null) {
        return String(vars[name]);
      }
      return match;
    });
  }

  OmniUI.lang = lang;
  OmniUI.t = translate;
})();
