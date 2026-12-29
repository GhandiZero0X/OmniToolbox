/* Data Formatter & Converter + Image <-> Base64 Controller */
(() => {
  "use strict";

  const OmniUI = (window.OmniUI = window.OmniUI || {});
  const t = (key, vars, fb) => (OmniUI.t ? OmniUI.t(key, vars, fb) : (fb || key));

  const dataModeRadio = document.getElementById("df-mode-data");
  const b64ModeRadio = document.getElementById("df-mode-b64");
  const dataSection = document.getElementById("df-section-data");
  const b64Section = document.getElementById("df-section-b64");
  if (!dataSection || !b64Section) return;

  // Structured data controls
  const inputFmt = document.getElementById("df-input-format");
  const outputFmt = document.getElementById("df-output-format");
  const actionSelect = document.getElementById("df-action");
  const indentSelect = document.getElementById("df-indent");
  const outputFmtWrap = document.getElementById("df-output-format-wrap");
  const runBtn = document.getElementById("df-run-btn");
  const loadFileBtn = document.getElementById("df-load-file-btn");
  const dataFileInput = document.getElementById("df-file-input");
  const sampleBtn = document.getElementById("df-sample-btn");
  const clearBtn = document.getElementById("df-clear-btn");
  const inputArea = document.getElementById("df-input");
  const outputArea = document.getElementById("df-output");
  const copyOutBtn = document.getElementById("df-copy-btn");
  const downloadOutBtn = document.getElementById("df-download-btn");
  const inputStats = document.getElementById("df-input-stats");
  const outputStats = document.getElementById("df-output-stats");
  const statusBadge = document.getElementById("df-status-badge");
  const dataAlert = document.getElementById("df-alert");

  // Image <-> Base64 controls
  const encInput = document.getElementById("b64-image-input");
  const encBtn = document.getElementById("b64-encode-btn");
  const encPreview = document.getElementById("b64-enc-preview");
  const encEmpty = document.getElementById("b64-enc-empty");
  const encMeta = document.getElementById("b64-enc-meta");
  const encOut = document.getElementById("b64-enc-output");
  const encOutKind = document.getElementById("b64-output-kind");
  const encCopyBtn = document.getElementById("b64-copy-btn");
  const encAlert = document.getElementById("b64-enc-alert");

  const decInput = document.getElementById("b64-decode-input");
  const decBtn = document.getElementById("b64-decode-btn");
  const decPreview = document.getElementById("b64-dec-preview");
  const decEmpty = document.getElementById("b64-dec-empty");
  const decMeta = document.getElementById("b64-dec-meta");
  const decDownload = document.getElementById("b64-dec-download");
  const decAlert = document.getElementById("b64-dec-alert");

  let lastOutputFormat = "json";
  let lastEncodeData = null;
  let encObjectUrl = null;
  let pendingDataFile = null;

  const SAMPLE_JSON = JSON.stringify([
    { id: 1, name: "OmniToolbox", category: "Utilities", local_first: true, tags: ["flask", "offline"] },
    { id: 2, name: "Image Suite", category: "Media", local_first: true, tags: ["pillow", "webp"] },
  ], null, 2);

  function countStats(text) {
    const str = String(text || "");
    const chars = str.length;
    const lines = str ? str.split(/\r\n|\r|\n/).length : 0;
    const bytes = new Blob([str]).size;
    return t(
      "tools.utils-data-formatter.js.stats",
      { chars: chars.toLocaleString(), lines: lines.toLocaleString(), bytes: bytes.toLocaleString() },
      `${chars.toLocaleString()} chars · ${lines.toLocaleString()} lines · ${bytes.toLocaleString()} B`
    );
  }

  function showAlert(el, msg) {
    if (!el) return;
    el.textContent = msg;
    el.classList.remove("ot-hidden");
  }

  function hideAlert(el) {
    if (!el) return;
    el.classList.add("ot-hidden");
    el.textContent = "";
  }

  function syncMode() {
    const isB64 = b64ModeRadio && b64ModeRadio.checked;
    dataSection.classList.toggle("ot-hidden", isB64);
    b64Section.classList.toggle("ot-hidden", !isB64);
  }

  function syncActionUi() {
    if (!outputFmtWrap || !actionSelect) return;
    outputFmtWrap.classList.toggle("ot-hidden", actionSelect.value !== "convert");
  }

  [dataModeRadio, b64ModeRadio].filter(Boolean).forEach((r) => r.addEventListener("change", syncMode));
  if (actionSelect) actionSelect.addEventListener("change", syncActionUi);

  if (inputArea && inputStats) {
    const syncIn = () => { inputStats.textContent = countStats(inputArea.value); };
    inputArea.addEventListener("input", syncIn);
    syncIn();
  }
  if (outputArea && outputStats) {
    outputStats.textContent = countStats(outputArea.value);
  }

  if (sampleBtn && inputArea) {
    sampleBtn.addEventListener("click", () => {
      pendingDataFile = null;
      inputArea.value = SAMPLE_JSON;
      inputFmt.value = "auto";
      inputArea.dispatchEvent(new Event("input"));
      hideAlert(dataAlert);
    });
  }

  if (clearBtn && inputArea) {
    clearBtn.addEventListener("click", () => {
      pendingDataFile = null;
      inputArea.value = "";
      if (outputArea) outputArea.value = "";
      inputArea.dispatchEvent(new Event("input"));
      if (outputStats) outputStats.textContent = countStats("");
      if (statusBadge) {
        statusBadge.textContent = t("common.ready", {}, "Ready");
        statusBadge.className = "ot-badge ot-badge--mono";
      }
      if (downloadOutBtn) downloadOutBtn.disabled = true;
      hideAlert(dataAlert);
    });
  }

  if (loadFileBtn && dataFileInput) {
    loadFileBtn.addEventListener("click", () => dataFileInput.click());
    dataFileInput.addEventListener("change", async () => {
      const f = dataFileInput.files && dataFileInput.files[0];
      dataFileInput.value = "";
      if (!f) return;
      pendingDataFile = f;
      if (inputArea) {
        try {
          inputArea.value = await f.text();
          inputArea.dispatchEvent(new Event("input"));
        } catch (_err) {}
      }
      if (OmniUI.toast) OmniUI.toast.info(t("tools.utils-data-formatter.js.loaded_file", { name: f.name }, `Loaded "${f.name}".`));
    });
  }

  async function runStructuredData() {
    hideAlert(dataAlert);
    if (!inputArea.value.trim() && !pendingDataFile) {
      showAlert(dataAlert, t("tools.utils-data-formatter.js.empty_input", {}, "Paste input data or load a file first."));
      return;
    }

    runBtn.disabled = true;
    const fd = new FormData();
    fd.append("input_format", inputFmt.value);
    fd.append("output_format", outputFmt.value);
    fd.append("action", actionSelect.value);
    fd.append("indent", indentSelect.value);
    if (pendingDataFile && inputArea.value.length === 0) {
      fd.append("file", pendingDataFile, pendingDataFile.name);
    } else {
      fd.append("raw_text", inputArea.value);
    }

    const res = await OmniUI.http.fetchJson("/utils/data-formatter/process", { method: "POST", body: fd });
    runBtn.disabled = false;

    if (!res.ok || !res.data) {
      const invalidMsg = res.error || t("tools.utils-data-formatter.js.invalid_data", {}, "Invalid data input.");
      if (statusBadge) {
        statusBadge.textContent = t("tools.utils-data-formatter.js.invalid_badge", {}, "INVALID");
        statusBadge.className = "ot-badge ot-badge--mono ot-badge--err";
      }
      showAlert(dataAlert, invalidMsg);
      if (OmniUI.toast) OmniUI.toast.error(invalidMsg);
      return;
    }

    lastOutputFormat = res.data.output_format || "txt";
    outputArea.value = res.data.output || "";
    outputStats.textContent = countStats(outputArea.value);
    statusBadge.textContent = res.data.summary || t("common.ok", {}, "OK");
    statusBadge.className = "ot-badge ot-badge--mono ot-badge--ok";
    downloadOutBtn.disabled = false;
    if (OmniUI.toast) OmniUI.toast.success(res.data.summary || t("tools.utils-data-formatter.js.formatted_ok", {}, "Formatted successfully."));
  }

  if (runBtn) runBtn.addEventListener("click", runStructuredData);

  if (copyOutBtn && outputArea) {
    copyOutBtn.addEventListener("click", async () => {
      if (!outputArea.value) return;
      try {
        await navigator.clipboard.writeText(outputArea.value);
        if (OmniUI.toast) OmniUI.toast.success(t("tools.utils-data-formatter.js.output_copied", {}, "Output copied to clipboard."));
      } catch (_err) {
        if (OmniUI.toast) OmniUI.toast.error(t("common.copy_failed_manual", {}, "Copy failed. Select the text and copy manually."));
      }
    });
  }

  if (downloadOutBtn && outputArea) {
    downloadOutBtn.addEventListener("click", () => {
      if (!outputArea.value) return;
      const blob = new Blob([outputArea.value], { type: "text/plain;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `formatted.${lastOutputFormat}`;
      document.body.append(a);
      a.click();
      a.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    });
  }

  /* ---------- Image -> Base64 ---------- */
  function syncEncodeOutput() {
    if (!lastEncodeData || !encOut) return;
    const kind = encOutKind ? encOutKind.value : "data_uri";
    encOut.value = lastEncodeData[kind] || lastEncodeData.data_uri || "";
  }

  if (encOutKind) encOutKind.addEventListener("change", syncEncodeOutput);

  if (encInput) {
    encInput.addEventListener("change", () => {
      if (encObjectUrl) URL.revokeObjectURL(encObjectUrl);
      encObjectUrl = null;
      const file = encInput.files && encInput.files[0];
      if (!file) {
        encPreview.classList.add("ot-hidden");
        encEmpty.classList.remove("ot-hidden");
        return;
      }
      encObjectUrl = URL.createObjectURL(file);
      encPreview.src = encObjectUrl;
      encPreview.classList.remove("ot-hidden");
      encEmpty.classList.add("ot-hidden");
    });
  }

  if (encBtn && encInput) {
    encBtn.addEventListener("click", async () => {
      hideAlert(encAlert);
      const file = encInput.files && encInput.files[0];
      if (!file) {
        showAlert(encAlert, t("tools.utils-data-formatter.js.select_image_first", {}, "Select an image file first."));
        return;
      }
      encBtn.disabled = true;
      const fd = new FormData();
      fd.append("direction", "encode");
      fd.append("image_file", file, file.name);
      const res = await OmniUI.http.fetchJson("/utils/data-formatter/image-base64", { method: "POST", body: fd });
      encBtn.disabled = false;

      if (!res.ok || !res.data) {
        showAlert(encAlert, res.error || t("tools.utils-data-formatter.js.encode_failed", {}, "Failed to encode image."));
        return;
      }
      lastEncodeData = res.data;
      syncEncodeOutput();
      if (encMeta) {
        encMeta.textContent = t(
          "tools.utils-data-formatter.js.enc_meta",
          { mime: res.data.mime, dims: res.data.dimensions, bytes: res.data.bytes.toLocaleString() },
          `${res.data.mime} · ${res.data.dimensions} · ${res.data.bytes.toLocaleString()} B raw`
        );
      }
      if (OmniUI.toast) OmniUI.toast.success(t("tools.utils-data-formatter.js.encoded_toast", {}, "Image encoded to Base64."));
    });
  }

  if (encCopyBtn && encOut) {
    encCopyBtn.addEventListener("click", async () => {
      if (!encOut.value) return;
      try {
        await navigator.clipboard.writeText(encOut.value);
        if (OmniUI.toast) OmniUI.toast.success(t("tools.utils-data-formatter.js.b64_copied", {}, "Copied Base64 output."));
      } catch (_err) {
        if (OmniUI.toast) OmniUI.toast.error(t("common.copy_failed", {}, "Copy failed."));
      }
    });
  }

  /* ---------- Base64 -> Image ---------- */
  if (decBtn && decInput) {
    decBtn.addEventListener("click", async () => {
      hideAlert(decAlert);
      decDownload.classList.add("ot-hidden");
      if (!decInput.value.trim()) {
        showAlert(decAlert, t("tools.utils-data-formatter.js.paste_b64_first", {}, "Paste a Base64 string or Data URI first."));
        return;
      }
      decBtn.disabled = true;
      const fd = new FormData();
      fd.append("direction", "decode");
      fd.append("base64_input", decInput.value);
      const res = await OmniUI.http.fetchJson("/utils/data-formatter/image-base64", { method: "POST", body: fd });
      decBtn.disabled = false;

      if (!res.ok || !res.data) {
        showAlert(decAlert, res.error || t("tools.utils-data-formatter.js.decode_failed", {}, "Failed to decode Base64."));
        return;
      }
      if (res.data.preview_url) {
        decPreview.src = res.data.preview_url;
        decPreview.classList.remove("ot-hidden");
        decEmpty.classList.add("ot-hidden");
      }
      if (decMeta) {
        decMeta.textContent = t(
          "tools.utils-data-formatter.js.dec_meta",
          { mime: res.data.mime, dims: res.data.dimensions, bytes: res.data.bytes.toLocaleString() },
          `${res.data.mime} · ${res.data.dimensions} · ${res.data.bytes.toLocaleString()} B`
        );
      }
      decDownload.href = res.data.url;
      decDownload.classList.remove("ot-hidden");
      window.dispatchEvent(new CustomEvent("omni:jobCompleted", { detail: { job_id: res.data.job_id } }));
      if (OmniUI.toast) OmniUI.toast.success(t("tools.utils-data-formatter.js.decoded_toast", {}, "Base64 decoded to image."));
    });
  }

  // Tool chaining handoff support
  if (OmniUI.chain) {
    OmniUI.chain.consumePending(async (file) => {
      try {
        const text = await file.text();
        if (dataModeRadio) dataModeRadio.checked = true;
        syncMode();
        inputArea.value = text;
        inputFmt.value = "auto";
        inputArea.dispatchEvent(new Event("input"));
      } catch (_err) {}
    });
  }

  window.addEventListener("beforeunload", () => {
    if (encObjectUrl) URL.revokeObjectURL(encObjectUrl);
  });

  syncMode();
  syncActionUi();
})();
