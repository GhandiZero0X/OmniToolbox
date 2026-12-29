/* Unified Toast Notification Manager — replaces window.alert() and legacy alerts */
(() => {
  "use strict";

  const OmniUI = (window.OmniUI = window.OmniUI || {});
  const ICON_BY_TYPE = {
    success: "check-circle",
    error: "alert-circle",
    warning: "alert-triangle",
    info: "info",
  };

  function getContainer() {
    let stack = document.getElementById("ot-toast-stack");
    if (!stack) {
      stack = document.createElement("div");
      stack.id = "ot-toast-stack";
      stack.className = "ot-toast-stack";
      stack.setAttribute("aria-live", "polite");
      document.body.appendChild(stack);
    }
    return stack;
  }

  function show(message, options = {}) {
    const type = ICON_BY_TYPE[options.type] ? options.type : "info";
    const duration = options.duration !== undefined ? options.duration : type === "error" ? 6000 : 4000;
    const stack = getContainer();

    const toast = document.createElement("div");
    toast.className = `ot-toast ot-toast--${type}`;
    toast.setAttribute("role", type === "error" ? "alert" : "status");

    if (OmniUI.icon) {
      toast.appendChild(OmniUI.icon(ICON_BY_TYPE[type], 16));
    }

    const body = document.createElement("div");
    body.className = "ot-toast-body";
    body.textContent = String(message || "");
    toast.appendChild(body);

    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "ot-icon-btn ot-icon-btn--ghost";
    const dismissLabel = OmniUI.t ? OmniUI.t("common.dismiss_notification") : "Dismiss notification";
    closeBtn.setAttribute("aria-label", dismissLabel);
    closeBtn.style.width = "22px";
    closeBtn.style.height = "22px";
    if (OmniUI.icon) closeBtn.appendChild(OmniUI.icon("x", 13));
    const dismiss = () => {
      if (toast.parentNode) toast.parentNode.removeChild(toast);
    };
    closeBtn.addEventListener("click", dismiss);
    toast.appendChild(closeBtn);

    stack.appendChild(toast);
    if (duration > 0) {
      window.setTimeout(dismiss, duration);
    }
    return dismiss;
  }

  OmniUI.toast = {
    show,
    success: (msg, opts) => show(msg, { ...opts, type: "success" }),
    error: (msg, opts) => show(msg, { ...opts, type: "error" }),
    warning: (msg, opts) => show(msg, { ...opts, type: "warning" }),
    info: (msg, opts) => show(msg, { ...opts, type: "info" }),
  };
})();
