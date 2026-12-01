
document.addEventListener("DOMContentLoaded", () => {
  const dashboard = document.querySelector("[data-admin-dashboard]");
  if (!dashboard) return;

  const pendingList = dashboard.querySelector("[data-pending-listings]");
  const pendingStatus = dashboard.querySelector("[data-pending-status]");
  const pendingCount = dashboard.querySelector("[data-pending-count]");
  const exportForm = dashboard.querySelector("[data-export-form]");
  const exportListing = dashboard.querySelector("[data-export-listing]");
  const exportButton = dashboard.querySelector("[data-export-button]");
  const exportStatus = dashboard.querySelector("[data-export-status]");

  function setStatus(element, message, type = "") {
    element.textContent = message;
    element.className = "admin-status";
    if (type) element.classList.add(`admin-status--${type}`);
  }

  async function requestJson(url, options = {}) {
    const response = await fetch(url, {
      credentials: "same-origin",
      ...options,
    });
    const text = await response.text();
    let payload;

    try {
      payload = text ? JSON.parse(text) : {};
    } catch {
      throw new Error(`The server returned an invalid response (HTTP ${response.status}).`);
    }

    if (!response.ok) {
      const detail = payload.detail || payload.error || `Request failed (HTTP ${response.status}).`;
      throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
    }
    if (payload.ok === false) {
      throw new Error(payload.error || "The request could not be completed.");
    }
    return payload;
  }

  function showEmptyState(container, heading, detail) {
    const empty = document.createElement("div");
    empty.className = "admin-empty";
    const title = document.createElement("strong");
    title.textContent = heading;
    const description = document.createElement("span");
    description.textContent = detail;
    empty.append(title, description);
    container.replaceChildren(empty);
  }

  function createListingCard(listing) {
    const article = document.createElement("article");
    article.className = "admin-listing";

    const body = document.createElement("div");
    body.className = "admin-listing__body";

    const title = document.createElement("h3");
    title.className = "admin-listing__title";
    title.textContent = listing.title || "Untitled listing";
    body.append(title);

    if (listing.company) {
      const company = document.createElement("p");
      company.className = "admin-listing__company";
      company.textContent = listing.company;
      body.append(company);
    }

    if (listing.description) {
      const description = document.createElement("p");
      description.className = "admin-listing__description";
      description.textContent = listing.description;
      body.append(description);
    }

    if (listing.deadline) {
      const deadline = document.createElement("p");
      deadline.className = "admin-listing__deadline";
      deadline.textContent = `Deadline: ${listing.deadline}`;
      body.append(deadline);
    }

    const publishButton = document.createElement("button");
    publishButton.className = "admin-button";
    publishButton.type = "button";
    publishButton.textContent = "Publish";
    publishButton.addEventListener("click", () => publishListing(listing.id, publishButton));

    article.append(body, publishButton);
    return article;
  }

  async function loadPendingListings() {
    pendingList.setAttribute("aria-busy", "true");
    pendingCount.textContent = "…";
    setStatus(pendingStatus, "Loading pending listings…", "loading");

    try {
      const payload = await requestJson("/api/admin/listings/pending");
      if (!Array.isArray(payload.listings)) {
        throw new Error("The pending listings response is missing its listings array.");
      }

      pendingCount.textContent = String(payload.listings.length);
      if (payload.listings.length === 0) {
        showEmptyState(pendingList, "You're all caught up", "There are no pending job listings to review.");
        setStatus(pendingStatus, "");
      } else {
        pendingList.replaceChildren(...payload.listings.map(createListingCard));
        setStatus(pendingStatus, "");
      }
      return { listings: payload.listings, error: null };
    } catch (error) {
      pendingCount.textContent = "—";
      pendingList.replaceChildren();
      const message = error instanceof Error ? error.message : "Unable to load pending listings.";
      setStatus(pendingStatus, message, "error");
      return { listings: [], error: message };
    } finally {
      pendingList.setAttribute("aria-busy", "false");
    }
  }

  function setExportOptions(listings) {
    const previousValue = exportListing.value;
    const placeholder = document.createElement("option");
    placeholder.value = "";
    placeholder.textContent = listings.length ? "Select a job listing" : "No listings available";

    const options = listings.map((listing) => {
      const option = document.createElement("option");
      option.value = String(listing.id);
      const status = listing.status ? ` · ${listing.status}` : "";
      option.textContent = `${listing.title || "Untitled listing"} — ${listing.company || "Company not provided"}${status}`;
      return option;
    });
    exportListing.replaceChildren(placeholder, ...options);
    if (listings.some((listing) => String(listing.id) === previousValue)) {
      exportListing.value = previousValue;
    }
    exportListing.disabled = listings.length === 0;
    exportButton.disabled = listings.length === 0 || !exportListing.value;
  }

  async function loadExportOptions(pendingListings, pendingError) {
    setStatus(exportStatus, "Loading listings for export…", "loading");
    const listingsById = new Map();
    const errors = [];
    if (pendingError) errors.push(pendingError);
    for (const listing of pendingListings) {
      listingsById.set(String(listing.id), { ...listing, status: "pending" });
    }

    try {
      const payload = await requestJson("/api/jobs");
      if (!Array.isArray(payload.jobs)) {
        throw new Error("The jobs response is missing its jobs array.");
      }
      for (const listing of payload.jobs) {
        listingsById.set(String(listing.id), { ...listing, status: "published" });
      }
    } catch (error) {
      errors.push(error instanceof Error ? error.message : "Unable to load published listings.");
    }

    const listings = [...listingsById.values()];
    setExportOptions(listings);
    if (errors.length) {
      setStatus(
        exportStatus,
        `Some listings may be unavailable for export. ${errors.join(" ")}`,
        "error",
      );
    } else if (listings.length === 0) {
      setStatus(exportStatus, "No listings are currently available to select.");
    } else {
      setStatus(exportStatus, "");
    }
  }

  async function publishListing(listingId, button) {
    button.disabled = true;
    button.textContent = "Publishing…";
    setStatus(pendingStatus, "Publishing listing…", "loading");

    try {
      const payload = await requestJson(`/api/admin/listings/${encodeURIComponent(listingId)}/publish`, {
        method: "POST",
      });
      const refreshedPending = await loadPendingListings();
      await loadExportOptions(refreshedPending.listings, refreshedPending.error);

      if (refreshedPending.error) {
        setStatus(
          pendingStatus,
          `The listing was published, but pending listings could not be refreshed: ${refreshedPending.error}`,
          "error",
        );
      } else {
        const notified = Number(payload.count) || 0;
        const notificationMessage = payload.notified
          ? ` ${notified} subscriber${notified === 1 ? "" : "s"} notified.`
          : "";
        setStatus(pendingStatus, `Listing published successfully.${notificationMessage}`, "success");
      }
    } catch (error) {
      const message = error instanceof Error ? error.message : "Unable to publish this listing.";
      setStatus(pendingStatus, message, "error");
      button.disabled = false;
      button.textContent = "Publish";
    }
  }

  function downloadCsv(blob, listingId) {
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `applicants-${listingId}.csv`;
    document.body.append(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 0);
  }

  exportListing.addEventListener("change", () => {
    exportButton.disabled = exportListing.disabled || !exportListing.value;
  });

  exportForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const listingId = exportListing.value;

    if (!listingId) {
      setStatus(exportStatus, "Select a job listing before exporting applicants.", "error");
      return;
    }

    exportButton.disabled = true;
    exportButton.textContent = "Preparing export…";
    setStatus(exportStatus, "Retrieving applicants…", "loading");

    try {
      const response = await fetch(
        `/api/admin/listings/${encodeURIComponent(listingId)}/export?format=csv`,
        { credentials: "same-origin" },
      );

      if (!response.ok) {
        const text = await response.text();
        let detail = `Request failed (HTTP ${response.status}).`;

        try {
          const payload = text ? JSON.parse(text) : {};
          detail = payload.detail || payload.error || detail;
        } catch {
          // Keep the default error message.
        }

        throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
      }

      const blob = await response.blob();
      downloadCsv(blob, listingId);

      setStatus(exportStatus, "Applicant CSV downloaded successfully.", "success");
    } catch (error) {
      const message = error instanceof Error ? error.message : "Unable to export applicants.";
      setStatus(exportStatus, message, "error");
    } finally {
      exportButton.textContent = "Export applicants";
      exportButton.disabled = exportListing.disabled || !exportListing.value;
    }
  });

  loadPendingListings().then(({ listings, error }) => loadExportOptions(listings, error));
});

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

  /* ---- document links ----------------------------------------------- */

  /**
   * HTML for a resume / cover letter value. A http(s) link becomes a button that opens
   * in a new tab. Older applications that stored plain text still show that text.
   */
  function docLink(value, label, icon) {
    var v = value === null || value === undefined ? "" : String(value).trim();
    if (!v) return '<span class="nx-muted small">No ' + escapeHtml(label.toLowerCase()) + "</span>";
    if (/^https?:\/\/\S+$/i.test(v)) {
      return (
        '<a class="btn btn-secondary btn-sm nx-doc-link" href="' + escapeHtml(v) +
        '" target="_blank" rel="noopener noreferrer"><i data-lucide="' + escapeHtml(icon || "file-text") +
        '"></i>' + escapeHtml(label) + "</a>"
      );
    }
    return '<span class="small"><strong>' + escapeHtml(label) + ":</strong> " + escapeHtml(v) + "</span>";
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
    docLink: docLink,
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
