/* Live Client-Side Canvas Preview for Image Watermark Adder (text & logo modes) */
(() => {
  "use strict";

  const OmniUI = (window.OmniUI = window.OmniUI || {});
  const t = (key, vars, fb) => (OmniUI.t ? OmniUI.t(key, vars, fb) : (fb || key));
  const form = document.getElementById("tool-form");
  const canvas = document.getElementById("wm-preview-canvas");
  const emptyState = document.getElementById("wm-empty");
  const readout = document.getElementById("wm-readout");
  if (!form || !canvas) return;

  const ctx = canvas.getContext("2d");
  const textInput = document.getElementById("wm_text");
  const fontScaleInput = document.getElementById("font_scale");
  const textColorInput = document.getElementById("text_color");
  const logoInput = document.getElementById("logo_file");
  const logoMeta = document.getElementById("logo-file-meta");
  const logoScaleInput = document.getElementById("logo_scale");
  const opacityInput = document.getElementById("opacity");
  const positionSelect = document.getElementById("position");
  const marginInput = document.getElementById("margin");
  const modeTextRadio = document.getElementById("wm-mode-text");
  const modeLogoRadio = document.getElementById("wm-mode-logo");
  const resetBtn = document.getElementById("reset-btn");

  let baseImg = null;
  let baseUrl = null;
  let logoImg = null;
  let logoUrl = null;

  function activeMode() {
    return modeLogoRadio && modeLogoRadio.checked ? "logo" : "text";
  }

  function formatBytes(bytes) {
    const units = ["B", "KB", "MB"];
    let size = Number(bytes) || 0;
    let i = 0;
    while (size >= 1024 && i < units.length - 1) {
      size /= 1024;
      i += 1;
    }
    return (i === 0 ? size.toFixed(0) : size.toFixed(1)) + " " + units[i];
  }

  function computeAnchor(imgW, imgH, w, h, pos, m) {
    switch (pos) {
      case "top-left": return [m, m];
      case "top-center": return [(imgW - w) / 2, m];
      case "top-right": return [imgW - w - m, m];
      case "middle-left": return [m, (imgH - h) / 2];
      case "center": return [(imgW - w) / 2, (imgH - h) / 2];
      case "middle-right": return [imgW - w - m, (imgH - h) / 2];
      case "bottom-left": return [m, imgH - h - m];
      case "bottom-center": return [(imgW - w) / 2, imgH - h - m];
      default: return [imgW - w - m, imgH - h - m];
    }
  }

  function drawPreview() {
    if (!baseImg) {
      canvas.classList.add("ot-hidden");
      if (emptyState) emptyState.classList.remove("ot-hidden");
      if (readout) readout.textContent = t("tools.image-watermark-add.waiting_image", {}, "Waiting for image");
      return;
    }

    const maxPreviewW = 720;
    const scale = baseImg.naturalWidth > maxPreviewW ? maxPreviewW / baseImg.naturalWidth : 1;
    const cw = Math.max(1, Math.round(baseImg.naturalWidth * scale));
    const ch = Math.max(1, Math.round(baseImg.naturalHeight * scale));
    canvas.width = cw;
    canvas.height = ch;

    ctx.clearRect(0, 0, cw, ch);
    ctx.drawImage(baseImg, 0, 0, cw, ch);

    const mode = activeMode();
    const opacity = Math.max(0.05, Math.min(1, (parseFloat(opacityInput.value) || 60) / 100));
    const pos = positionSelect.value || "bottom-right";
    const margin = Math.round((parseFloat(marginInput.value) || 24) * scale);

    if (readout) {
      readout.textContent = `${baseImg.naturalWidth}×${baseImg.naturalHeight} · ${Math.round(opacity * 100)}%`;
    }

    ctx.save();
    ctx.globalAlpha = opacity;

    if (mode === "logo" && logoImg) {
      const pct = Math.max(5, Math.min(60, parseFloat(logoScaleInput.value) || 20)) / 100;
      const lw = Math.max(12, Math.round(cw * pct));
      const lh = Math.max(12, Math.round(logoImg.naturalHeight * (lw / Math.max(1, logoImg.naturalWidth))));

      if (pos === "tile") {
        const stepX = Math.max(lw + 48, 90);
        const stepY = Math.max(lh + 48, 80);
        for (let y = -lh; y < ch + lh; y += stepY) {
          for (let x = -lw; x < cw + lw; x += stepX) {
            ctx.save();
            ctx.translate(x + lw / 2, y + lh / 2);
            ctx.rotate((-30 * Math.PI) / 180);
            ctx.drawImage(logoImg, -lw / 2, -lh / 2, lw, lh);
            ctx.restore();
          }
        }
      } else {
        const [x, y] = computeAnchor(cw, ch, lw, lh, pos, margin);
        ctx.drawImage(logoImg, x, y, lw, lh);
      }
    } else if (mode === "text") {
      const text = (textInput.value || "").trim() || "© OmniToolbox";
      const fontScale = Math.max(25, Math.min(250, parseFloat(fontScaleInput.value) || 100)) / 100;
      const fontPx = Math.max(12, Math.round(Math.min(cw, ch) * 0.045 * fontScale));
      const color = textColorInput.value || "#ffffff";
      ctx.font = `600 ${fontPx}px Inter, system-ui, sans-serif`;
      ctx.textBaseline = "top";
      const tw = ctx.measureText(text).width;
      const th = fontPx * 1.15;

      const drawTextAt = (x, y) => {
        ctx.fillStyle = "rgba(0, 0, 0, 0.45)";
        ctx.fillText(text, x + 1, y + 1);
        ctx.fillStyle = color;
        ctx.fillText(text, x, y);
      };

      if (pos === "tile") {
        const stepX = Math.max(tw + 60, 120);
        const stepY = Math.max(th + 55, 85);
        for (let y = -th; y < ch + th; y += stepY) {
          for (let x = -tw; x < cw + tw; x += stepX) {
            ctx.save();
            ctx.translate(x + tw / 2, y + th / 2);
            ctx.rotate((-30 * Math.PI) / 180);
            drawTextAt(-tw / 2, -th / 2);
            ctx.restore();
          }
        }
      } else {
        const [x, y] = computeAnchor(cw, ch, tw, th, pos, margin);
        drawTextAt(x, y);
      }
    }

    ctx.restore();
    if (emptyState) emptyState.classList.add("ot-hidden");
    canvas.classList.remove("ot-hidden");
  }

  form.addEventListener("filesChanged", (event) => {
    const first = ((event.detail && event.detail.files) || [])[0];
    if (baseUrl) {
      URL.revokeObjectURL(baseUrl);
      baseUrl = null;
    }
    baseImg = null;
    if (!first) {
      drawPreview();
      return;
    }
    baseUrl = URL.createObjectURL(first);
    const img = new Image();
    img.onload = () => {
      baseImg = img;
      drawPreview();
    };
    img.onerror = () => {
      baseImg = null;
      drawPreview();
    };
    img.src = baseUrl;
  });

  if (logoInput) {
    logoInput.addEventListener("change", () => {
      if (logoUrl) {
        URL.revokeObjectURL(logoUrl);
        logoUrl = null;
      }
      logoImg = null;
      const file = logoInput.files && logoInput.files[0];
      if (!file) {
        if (logoMeta) logoMeta.textContent = t("tools.image-watermark-add.no_logo", {}, "No logo file selected.");
        drawPreview();
        return;
      }
      if (logoMeta) logoMeta.textContent = `${file.name} (${formatBytes(file.size)})`;
      logoUrl = URL.createObjectURL(file);
      const img = new Image();
      img.onload = () => {
        logoImg = img;
        drawPreview();
      };
      img.src = logoUrl;
    });
  }

  [textInput, fontScaleInput, textColorInput, logoScaleInput, opacityInput, positionSelect, marginInput, modeTextRadio, modeLogoRadio]
    .filter(Boolean)
    .forEach((ctrl) => {
      ctrl.addEventListener("input", drawPreview);
      ctrl.addEventListener("change", drawPreview);
    });

  if (resetBtn) {
    resetBtn.addEventListener("click", () => {
      if (baseUrl) URL.revokeObjectURL(baseUrl);
      if (logoUrl) URL.revokeObjectURL(logoUrl);
      baseUrl = null;
      logoUrl = null;
      baseImg = null;
      logoImg = null;
      if (logoInput) logoInput.value = "";
      if (logoMeta) logoMeta.textContent = t("tools.image-watermark-add.no_logo", {}, "No logo file selected.");
      drawPreview();
    });
  }

  window.addEventListener("beforeunload", () => {
    if (baseUrl) URL.revokeObjectURL(baseUrl);
    if (logoUrl) URL.revokeObjectURL(logoUrl);
  });
})();
