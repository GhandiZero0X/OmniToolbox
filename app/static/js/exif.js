/* EXIF & Metadata Inspector (auto-inspects queued images via POST /image/exif/inspect).
 * Renders all extracted tags strictly via document.createElement + textContent (zero XSS).
 */
(() => {
  "use strict";

  const OmniUI = (window.OmniUI = window.OmniUI || {});
  const t = (key, vars, fb) => (OmniUI.t ? OmniUI.t(key, vars, fb) : (fb || key));
  const form = document.getElementById("tool-form");
  const panel = document.getElementById("exif-inspect-panel");
  const listEl = document.getElementById("exif-list");
  const statusEl = document.getElementById("exif-status");
  const resetBtn = document.getElementById("reset-btn");
  if (!form || !panel || !listEl) return;

  const inspectUrl = form.dataset.inspectUrl || "/image/exif/inspect";
  let requestSeq = 0;

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function addRow(tbody, label, value, mono = false) {
    if (!value) return;
    const tr = el("tr");
    tr.append(el("th", "", label));
    tr.append(el("td", mono ? "ot-mono" : "", value));
    tbody.append(tr);
  }

  function renderItems(items) {
    listEl.replaceChildren();
    let gpsCount = 0;

    items.forEach((item) => {
      const card = el("div", "ot-exif-item");
      const head = el("div", "ot-exif-item-head");
      head.append(el("span", "ot-exif-item-name", item.name || t("common.image_fallback", {}, "Image")));

      const badges = el("div", "ot-exif-badges");
      if (item.status === "failed") {
        badges.append(el("span", "ot-badge ot-badge--mono ot-badge--err", t("common.error", {}, "ERROR")));
        head.append(badges);
        card.append(head);
        const body = el("div", "ot-exif-table");
        body.append(el("p", "ot-result-err", item.error || t("tools.image-exif.js.unable_to_read", {}, "Unable to read metadata.")));
        card.append(body);
        listEl.append(card);
        return;
      }

      if (item.gps_present) {
        gpsCount += 1;
        badges.append(el("span", "ot-badge ot-badge--mono ot-badge--warn", t("tools.image-exif.js.badge_gps", {}, "GPS DATA FOUND")));
      } else if (item.tag_count > 0 || item.has_icc || item.has_xmp_or_iptc) {
        badges.append(el("span", "ot-badge ot-badge--mono ot-badge--accent", t("tools.image-exif.js.badge_tags", { count: item.tag_count }, `${item.tag_count} TAGS`)));
      } else {
        badges.append(el("span", "ot-badge ot-badge--mono ot-badge--ok", t("tools.image-exif.js.badge_clean", {}, "CLEAN")));
      }

      if (item.format) badges.append(el("span", "ot-badge ot-badge--mono", item.format));
      head.append(badges);
      card.append(head);

      const table = el("table", "ot-exif-table");
      const tbody = el("tbody");
      addRow(tbody, t("tools.image-exif.js.row_dimensions", {}, "Dimensions"), item.dimensions, true);
      if (item.make || item.model) addRow(tbody, t("tools.image-exif.js.row_camera", {}, "Camera"), [item.make, item.model].filter(Boolean).join(" "));
      addRow(tbody, t("tools.image-exif.js.row_lens", {}, "Lens"), item.lens);
      const exposureParts = [item.exposure, item.f_number, item.iso ? `ISO ${item.iso}` : "", item.focal_length].filter(Boolean);
      if (exposureParts.length) addRow(tbody, t("tools.image-exif.js.row_capture", {}, "Capture"), exposureParts.join(" · "), true);
      addRow(tbody, t("tools.image-exif.js.row_date", {}, "Date taken"), item.capture_date, true);
      addRow(tbody, t("tools.image-exif.js.row_software", {}, "Software"), item.software);
      if (item.gps_present) {
        const coords = (item.gps_lat !== null && item.gps_lon !== null)
          ? `${item.gps_lat}, ${item.gps_lon}`
          : t("tools.image-exif.js.gps_present_fallback", {}, "GPS tags present");
        addRow(tbody, t("tools.image-exif.js.row_gps", {}, "GPS location"), coords, true);
      }
      const extras = [
        item.has_icc ? t("tools.image-exif.js.extra_icc", {}, "ICC Profile") : "",
        item.has_xmp_or_iptc ? t("tools.image-exif.js.extra_xmp", {}, "XMP / IPTC / Comment") : "",
      ].filter(Boolean);
      if (extras.length) addRow(tbody, t("tools.image-exif.js.row_extras", {}, "Extra chunks"), extras.join(", "));
      if (!tbody.children.length) addRow(tbody, t("tools.image-exif.js.row_metadata", {}, "Metadata"), t("tools.image-exif.js.no_tags_detected", {}, "No identifying EXIF/GPS tags detected."));

      table.append(tbody);
      card.append(table);
      listEl.append(card);
    });

    if (statusEl) {
      if (gpsCount > 0) {
        const gKey = gpsCount === 1 ? "tools.image-exif.js.status_gps_one" : "tools.image-exif.js.status_gps_other";
        statusEl.textContent = t(gKey, { count: gpsCount }, `${gpsCount} file${gpsCount === 1 ? "" : "s"} contain GPS location data`);
        statusEl.className = "ot-badge ot-badge--mono ot-badge--warn";
      } else {
        const iKey = items.length === 1 ? "tools.image-exif.js.status_inspected_one" : "tools.image-exif.js.status_inspected_other";
        statusEl.textContent = t(iKey, { count: items.length }, `${items.length} file${items.length === 1 ? "" : "s"} inspected`);
        statusEl.className = "ot-badge ot-badge--mono ot-badge--ok";
      }
    }
  }

  form.addEventListener("filesChanged", async (event) => {
    const files = (event.detail && event.detail.files) || [];
    const seq = ++requestSeq;

    if (!files.length) {
      panel.classList.add("ot-hidden");
      listEl.replaceChildren();
      return;
    }

    panel.classList.remove("ot-hidden");
    if (statusEl) {
      statusEl.textContent = t("tools.image-exif.js.inspecting", {}, "Inspecting...");
      statusEl.className = "ot-badge ot-badge--mono";
    }

    const fd = new FormData();
    files.forEach((f) => fd.append("files", f, f.name));

    const res = await OmniUI.http.fetchJson(inspectUrl, { method: "POST", body: fd });
    if (seq !== requestSeq) return;

    if (!res.ok || !res.data || !Array.isArray(res.data.items)) {
      if (statusEl) {
        statusEl.textContent = t("tools.image-exif.js.inspect_failed", {}, "Inspect failed");
        statusEl.className = "ot-badge ot-badge--mono ot-badge--err";
      }
      if (OmniUI.toast && res.error) OmniUI.toast.error(res.error);
      return;
    }

    renderItems(res.data.items);
  });

  if (resetBtn) {
    resetBtn.addEventListener("click", () => {
      requestSeq += 1;
      panel.classList.add("ot-hidden");
      listEl.replaceChildren();
    });
  }
})();
