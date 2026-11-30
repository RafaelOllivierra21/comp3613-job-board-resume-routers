(() => {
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

  function downloadJson(payload, listingId) {
    const blob = new Blob([`${JSON.stringify(payload, null, 2)}\n`], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `nexora-applicants-${listingId}.json`;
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
      const payload = await requestJson(
        `/api/admin/listings/${encodeURIComponent(listingId)}/export`,
      );
      if (payload.format !== "json" || !Array.isArray(payload.package)) {
        throw new Error("The applicant export response has an unexpected format.");
      }

      downloadJson(payload, listingId);
      setStatus(
        exportStatus,
        `Downloaded ${payload.package.length} applicant record${payload.package.length === 1 ? "" : "s"}.`,
        "success",
      );
    } catch (error) {
      const message = error instanceof Error ? error.message : "Unable to export applicants.";
      setStatus(exportStatus, message, "error");
    } finally {
      exportButton.textContent = "Export applicants";
      exportButton.disabled = exportListing.disabled || !exportListing.value;
    }
  });

  loadPendingListings().then(({ listings, error }) => loadExportOptions(listings, error));
})();
