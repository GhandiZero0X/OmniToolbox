/* Unified HTTP, CSRF, XHR Upload Progress & Job Polling Helper */
(() => {
  "use strict";

  const OmniUI = (window.OmniUI = window.OmniUI || {});
  const t = (key, vars, fb) => (OmniUI.t ? OmniUI.t(key, vars, fb) : (fb || key));

  function getCsrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") || "" : "";
  }

  // Install global same-origin fetch() CSRF header attachment once
  if (window.fetch && !window.__omniFetchWrapped) {
    const nativeFetch = window.fetch.bind(window);
    window.__omniFetchWrapped = true;
    window.fetch = (input, init) => {
      const token = getCsrfToken();
      const opts = init ? { ...init } : {};
      const method = (opts.method || (input instanceof Request ? input.method : "GET")).toUpperCase();
      if (token && !["GET", "HEAD", "OPTIONS", "TRACE"].includes(method)) {
        const headers = new Headers(opts.headers || (input instanceof Request ? input.headers : undefined));
        if (!headers.has("X-CSRFToken")) headers.set("X-CSRFToken", token);
        opts.headers = headers;
      }
      return nativeFetch(input, opts);
    };
  }

  /**
   * Parses standardized backend error schema:
   *   { status: "error", code: "...", message: "..." }
   * with fallback to legacy { error: "..." }.
   */
  function parseError(payload, status) {
    if (payload && typeof payload === "object") {
      if (typeof payload.message === "string" && payload.message.trim()) {
        return { message: payload.message, code: payload.code || "error" };
      }
      if (typeof payload.error === "string" && payload.error.trim()) {
        return { message: payload.error, code: payload.code || "error" };
      }
    }
    return {
      message: status
        ? t("errors.unexpected_http", { status }, `Server returned an unexpected error (HTTP ${status}).`)
        : t("errors.network_error", {}, "Network error. Check server connection."),
      code: "network_error",
    };
  }

  async function fetchJson(url, options = {}) {
    const headers = new Headers(options.headers || {});
    if (!headers.has("Accept")) headers.set("Accept", "application/json");
    if (!headers.has("X-Requested-With")) headers.set("X-Requested-With", "XMLHttpRequest");

    const response = await fetch(url, { ...options, headers });
    const contentType = response.headers.get("content-type") || "";
    let data = null;
    if (contentType.includes("application/json")) {
      try {
        data = await response.json();
      } catch (_err) {
        data = null;
      }
    }

    if (!response.ok) {
      const parsed = parseError(data, response.status);
      return { ok: false, status: response.status, data, error: parsed.message, code: parsed.code };
    }
    return { ok: true, status: response.status, data, error: null, code: null };
  }

  function upload(url, formData, options = {}) {
    return new Promise((resolve) => {
      const xhr = new XMLHttpRequest();
      xhr.open("POST", url);
      xhr.responseType = "json";
      xhr.setRequestHeader("Accept", "application/json");
      xhr.setRequestHeader("X-Requested-With", "XMLHttpRequest");

      const token = getCsrfToken();
      if (token) xhr.setRequestHeader("X-CSRFToken", token);

      if (typeof options.onProgress === "function") {
        xhr.upload.addEventListener("progress", (event) => {
          if (!event.lengthComputable) return;
          const percent = (event.loaded / event.total) * 100;
          options.onProgress(percent, event.loaded, event.total);
        });
      }

      xhr.addEventListener("load", () => {
        const data = xhr.response;
        if (xhr.status >= 200 && xhr.status < 300) {
          resolve({ ok: true, status: xhr.status, data, error: null, code: null });
          return;
        }
        const parsed = parseError(data, xhr.status);
        resolve({ ok: false, status: xhr.status, data, error: parsed.message, code: parsed.code });
      });

      xhr.addEventListener("error", () => {
        resolve({
          ok: false,
          status: 0,
          data: null,
          error: t("errors.server_unreachable", {}, "Could not reach the local server. Verify python run.py is running."),
          code: "network_error",
        });
      });

      xhr.send(formData);
    });
  }

  const sleep = (ms) => new Promise((resolve) => window.setTimeout(resolve, ms));

  async function pollJob(statusUrl, options = {}) {
    const intervalMs = options.intervalMs || 1500;
    const maxFailures = options.maxFailures || 5;
    let failures = 0;

    for (;;) {
      await sleep(intervalMs);
      let res;
      try {
        res = await fetchJson(statusUrl);
      } catch (_err) {
        failures += 1;
        if (failures >= maxFailures) {
          return {
            ok: false,
            status: 0,
            data: null,
            error: t("errors.poll_lost", {}, "Connection lost while polling job status."),
            code: "network_error",
          };
        }
        continue;
      }

      if (res.status === 404) {
        return {
          ok: false,
          status: 404,
          data: res.data,
          error: res.error || t("errors.poll_expired", {}, "Job not found or expired."),
          code: "not_found",
        };
      }
      if (!res.ok) {
        failures += 1;
        if (failures >= maxFailures) return res;
        continue;
      }

      failures = 0;
      const payload = res.data;
      if (payload && payload.state === "done") {
        return { ok: true, status: 200, data: payload, error: null, code: null };
      }
      if (typeof options.onProgress === "function" && payload) {
        options.onProgress(payload);
      }
    }
  }

  OmniUI.http = {
    getCsrfToken,
    parseError,
    fetchJson,
    upload,
    pollJob,
  };
})();
