/*
 * Nexora shared UI helpers — exposed as the global `NX`.
 *
 *   NX.api(path, opts)            fetch wrapper for the JSON API (see below)
 *   NX.toast(title, msg, type)    show a Bootstrap toast (type: success|danger|warning|info)
 *   NX.badge(status)              HTML string for a status badge
 *   NX.escapeHtml(value)          escape text before putting it in innerHTML
 *   NX.renderIcons()              (re)draw Lucide icons: <i data-lucide="name"></i>
 *                                 (runs on page load; call again after injecting new icons)
 *
 * Loaded from <head> by base.html, so page scripts can use NX immediately.
 */
(function (global) {
  "use strict";

  var ESCAPES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };

  function escapeHtml(value) {
    if (value === null || value === undefined) return "";
    return String(value).replace(/[&<>"']/g, function (ch) {
      return ESCAPES[ch];
    });
  }

  /* ---- api ---------------------------------------------------------- */

  function isPlainBody(body) {
    if (body === null || typeof body !== "object") return false;
    if (typeof FormData !== "undefined" && body instanceof FormData) return false;
    if (typeof URLSearchParams !== "undefined" && body instanceof URLSearchParams) return false;
    if (typeof Blob !== "undefined" && body instanceof Blob) return false;
    if (typeof ArrayBuffer !== "undefined" && body instanceof ArrayBuffer) return false;
    return true;
  }

  function hasHeader(headers, name) {
    var lower = name.toLowerCase();
    return Object.keys(headers).some(function (key) {
      return key.toLowerCase() === lower;
    });
  }

  // FastAPI sends `detail` as a string for HTTPException and as a list of
  // {loc, msg, ...} objects for 422 validation errors.
  function detailMessage(detail, fallback) {
    if (typeof detail === "string" && detail) return detail;
    if (Array.isArray(detail) && detail.length) {
      return detail
        .map(function (item) {
          if (item && item.msg) {
            var where = Array.isArray(item.loc) ? item.loc.slice(1).join(".") : "";
            return where ? where + ": " + item.msg : item.msg;
          }
          return typeof item === "string" ? item : JSON.stringify(item);
        })
        .join("; ");
    }
    if (detail && typeof detail === "object") return JSON.stringify(detail);
    return fallback;
  }

  /**
   * Call the JSON API with the login cookie.
   *
   *   const jobs = await NX.api("/api/jobs");
   *   await NX.api("/api/graduates/applications", { method: "POST", body: { listing_id: 1, cover_letter: "…" } });
   *
   * - Object bodies are JSON-encoded (Content-Type set for you); strings, FormData etc. pass through.
   * - Resolves with the parsed JSON (or null for an empty response).
   * - Rejects with an Error that has `.status` (HTTP status; 0 for a network failure), `.detail`
   *   (the API's `detail`) and `.data` (the parsed body). `.message` is the API's detail text, so
   *   403/409 messages can be shown directly: `NX.toast("Could not apply", err.message, "danger")`.
   * - A 401 redirects to /login (not when already on /login, or with `{ redirectOn401: false }`).
   */
  function api(path, opts) {
    opts = opts || {};
    var init = {
      method: opts.method || (opts.body !== undefined ? "POST" : "GET"),
      credentials: "same-origin",
      headers: Object.assign({ Accept: "application/json" }, opts.headers || {}),
    };
    if (opts.signal) init.signal = opts.signal;

    if (opts.body !== undefined && opts.body !== null) {
      if (isPlainBody(opts.body)) {
        init.body = JSON.stringify(opts.body);
        if (!hasHeader(init.headers, "Content-Type")) {
          init.headers["Content-Type"] = "application/json";
        }
      } else {
        init.body = opts.body;
      }
    }

    var url = /^(https?:)?\/\//.test(path) || path.charAt(0) === "/" ? path : "/" + path;

    return fetch(url, init).then(
      function (res) {
        return res.text().then(function (text) {
          var data = null;
          if (text) {
            try {
              data = JSON.parse(text);
            } catch (e) {
              data = text;
            }
          }
          if (res.ok) return data;

          var detail = data && typeof data === "object" ? data.detail : data;
          var err = new Error(detailMessage(detail, res.statusText || "Request failed (" + res.status + ")"));
          err.status = res.status;
          err.detail = detail;
          err.data = data;

          if (res.status === 401 && opts.redirectOn401 !== false && global.location.pathname !== "/login") {
            global.location.assign("/login");
          }
          throw err;
        });
      },
      function (netErr) {
        var err = new Error("Network error. Check your connection and try again.");
        err.status = 0;
        err.detail = netErr && netErr.message;
        throw err;
      }
    );
  }

  /* ---- toast -------------------------------------------------------- */

  var TOAST_TYPES = { success: 1, danger: 1, warning: 1, info: 1 };

  function toast(title, msg, type) {
    var el = document.getElementById("appToast");
    if (!el || !global.bootstrap) return;
    type = TOAST_TYPES[type] ? type : "info";

    var titleEl = document.getElementById("toastTitle");
    var bodyEl = document.getElementById("toastContent");
    if (titleEl) titleEl.textContent = title || "";
    if (bodyEl) bodyEl.textContent = msg || "";

    el.className = el.className.replace(/\bnx-toast-\w+\b/g, "").trim() + " nx-toast-" + type;
    global.bootstrap.Toast.getOrCreateInstance(el, { delay: type === "danger" ? 5000 : 2500 }).show();
  }

  /* ---- badge -------------------------------------------------------- */

  var BADGE_LABELS = {
    submitted: "Submitted",
    reviewed: "Reviewed",
    shortlisted: "Shortlisted",
    rejected: "Rejected",
    hired: "Hired",
    pending: "Pending",
    published: "Published",
  };

  /** HTML for a status badge. Known: submitted, reviewed, shortlisted, rejected, hired, pending, published. */
  function badge(status) {
    var key = String(status === null || status === undefined ? "" : status).toLowerCase().trim();
    var known = Object.prototype.hasOwnProperty.call(BADGE_LABELS, key);
    var label = known ? BADGE_LABELS[key] : key.charAt(0).toUpperCase() + key.slice(1) || "Unknown";
    return '<span class="nx-badge' + (known ? " nx-badge-" + key : "") + '">' + escapeHtml(label) + "</span>";
  }

  /* ---- icons -------------------------------------------------------- */

  function renderIcons() {
    if (!global.lucide || typeof global.lucide.createIcons !== "function") return;
    global.lucide.createIcons({ attrs: { width: 18, height: 18 } });
  }

  global.NX = {
    api: api,
    toast: toast,
    badge: badge,
    escapeHtml: escapeHtml,
    renderIcons: renderIcons,
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", function () {
      renderIcons();
    });
  } else {
    renderIcons();
  }
})(window);
