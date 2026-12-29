/* Favicon & App Icon Generator: live 16/32/64px checkerboard previews & copyable HTML snippet */
(() => {
  "use strict";

  const OmniUI = (window.OmniUI = window.OmniUI || {});
  const t = (key, vars, fb) => (OmniUI.t ? OmniUI.t(key, vars, fb) : (fb || key));
  const form = document.getElementById("tool-form");
  const canvases = Array.from(document.querySelectorAll("[data-favicon-size]"));
  const snippetBox = document.getElementById("favicon-snippet");
  const copyBtn = document.getElementById("copy-snippet-btn");
  const fitSelect = document.getElementById("fit_mode");
  const bgTransparent = document.getElementById("fav-bg-transparent");
  const bgColorOpt = document.getElementById("fav-bg-color-opt");
  const bgColorInput = document.getElementById("bg_color");
  const themeColorInput = document.getElementById("theme_color");
  const tabTitle = document.getElementById("fav-tab-title");
  const appNameInput = document.getElementById("app_name");
  const resetBtn = document.getElementById("reset-btn");
  if (!form || !canvases.length) return;

  let sourceImg = null;
  let sourceUrl = null;

  function buildSnippet() {
    const theme = (themeColorInput && themeColorInput.value) || "#2563eb";
    return [
      '<link rel="icon" href="/favicon.ico" sizes="any">',
      '<link rel="icon" type="image/png" sizes="16x16" href="/favicon-16x16.png">',
      '<link rel="icon" type="image/png" sizes="32x32" href="/favicon-32x32.png">',
      '<link rel="icon" type="image/png" sizes="48x48" href="/favicon-48x48.png">',
      '<link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png">',
      '<link rel="manifest" href="/site.webmanifest">',
      `<meta name="theme-color" content="${theme}">`,
    ].join("\n");
  }

  function renderIcon(canvas) {
    const size = parseInt(canvas.dataset.faviconSize, 10) || 32;
    const ctx = canvas.getContext("2d");
    canvas.width = size;
    canvas.height = size;
    ctx.clearRect(0, 0, size, size);

    const useColorBg = bgColorOpt && bgColorOpt.checked;
    if (useColorBg) {
      ctx.fillStyle = (bgColorInput && bgColorInput.value) || "#ffffff";
      ctx.fillRect(0, 0, size, size);
    }

    if (!sourceImg) return;
    const iw = sourceImg.naturalWidth;
    const ih = sourceImg.naturalHeight;
    if (!iw || !ih) return;

    const fit = (fitSelect && fitSelect.value) || "cover";
    if (fit === "contain") {
      const scale = Math.min(size / iw, size / ih);
      const dw = iw * scale;
      const dh = ih * scale;
      ctx.drawImage(sourceImg, (size - dw) / 2, (size - dh) / 2, dw, dh);
    } else {
      const side = Math.min(iw, ih);
      const sx = (iw - side) / 2;
      const sy = (ih - side) / 2;
      ctx.drawImage(sourceImg, sx, sy, side, side, 0, 0, size, size);
    }
  }

  function renderAll() {
    canvases.forEach(renderIcon);
    if (tabTitle && appNameInput) {
      tabTitle.textContent = (appNameInput.value || "").trim() || "OmniToolbox App";
    }
    if (snippetBox) {
      snippetBox.textContent = buildSnippet();
    }
  }

  form.addEventListener("filesChanged", (event) => {
    const first = ((event.detail && event.detail.files) || [])[0];
    if (sourceUrl) {
      URL.revokeObjectURL(sourceUrl);
      sourceUrl = null;
    }
    sourceImg = null;
    if (!first) {
      renderAll();
      return;
    }
    sourceUrl = URL.createObjectURL(first);
    const img = new Image();
    img.onload = () => {
      sourceImg = img;
      renderAll();
    };
    img.src = sourceUrl;
  });

  form.addEventListener("toolResult", (event) => {
    if (snippetBox && event.detail && event.detail.snippet) {
      snippetBox.textContent = event.detail.snippet;
    }
  });

  [fitSelect, bgTransparent, bgColorOpt, bgColorInput, themeColorInput, appNameInput]
    .filter(Boolean)
    .forEach((ctrl) => {
      ctrl.addEventListener("input", renderAll);
      ctrl.addEventListener("change", renderAll);
    });

  if (copyBtn && snippetBox) {
    copyBtn.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(snippetBox.textContent || "");
        if (OmniUI.toast) OmniUI.toast.success(t("tools.image-favicon.snippet_copied", {}, "HTML snippet copied to clipboard."));
      } catch (_err) {
        if (OmniUI.toast) OmniUI.toast.error(t("common.copy_failed_manual", {}, "Could not copy automatically. Select and copy manually."));
      }
    });
  }

  if (resetBtn) {
    resetBtn.addEventListener("click", () => {
      if (sourceUrl) URL.revokeObjectURL(sourceUrl);
      sourceUrl = null;
      sourceImg = null;
      renderAll();
    });
  }

  window.addEventListener("beforeunload", () => {
    if (sourceUrl) URL.revokeObjectURL(sourceUrl);
  });

  renderAll();
})();
