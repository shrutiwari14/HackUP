const form = document.querySelector("#track-form");
const status = document.querySelector("#status");
const message = document.querySelector("#message");
let latestStatus;
let voteSubmitted = false;

function statusLabel(value) {
  const labels = {
    pending_review: "Pending review",
    needs_review: "Needs review",
    submitted: "Submitted",
    rejected: "Rejected",
    open: "Open",
    assigned: "Assigned",
    awaiting_confirmation: "Awaiting confirmation",
    closed: "Closed"
  };
  return labels[value] || value.replaceAll("_", " ");
}

function addTimelineStep(key, state) {
  const item = document.createElement("li");
  item.className = "timeline-step timeline-" + state;
  const marker = document.createElement("span");
  marker.className = "timeline-marker";
  marker.setAttribute("aria-hidden", "true");
  const title = document.createElement("strong");
  window.portalSetText(title, key);
  item.append(marker, title);
  status.append(item);
}

function renderTimeline(data) {
  status.textContent = "";
  const reportExists = data.report_status !== "rejected" && data.report_status !== "pending_review";
  if (data.report_status === "rejected") {
    addTimelineStep("Submission declined", "rejected");
    return;
  }
  const clusterStatus = data.cluster_status;
  const teamAssigned = ["assigned", "awaiting_confirmation", "closed"].includes(clusterStatus);
  const repairSubmitted = Boolean(data.after_photo) ||
    ["awaiting_confirmation", "closed"].includes(clusterStatus);
  const awaitingConfirmation = clusterStatus === "awaiting_confirmation";
  const closed = clusterStatus === "closed";
  addTimelineStep(
    reportExists ? "Report received" : "Review in progress",
    reportExists ? "complete" : "current"
  );
  if (data.report_status === "needs_review") {
    addTimelineStep("Review required", "current");
  }
  addTimelineStep("Team assigned", teamAssigned ? "complete" : "pending");
  addTimelineStep("Repair submitted", repairSubmitted ? "complete" : "pending");
  addTimelineStep(
    "Waiting for your confirmation",
    closed ? "complete" : awaitingConfirmation ? "current" : "pending"
  );
  addTimelineStep("Issue closed", closed ? "complete" : "pending");
}

function renderStatusSummary(data) {
  window.portalSetText(
    document.querySelector("#report-status-value"),
    statusLabel(data.report_status)
  );
  document.querySelector("#cluster-size-value").textContent =
    Number(data.cluster_size || 0).toLocaleString(window.portalLanguage === "hi" ? "hi-IN" : "en-IN");
}

function renderPhotos(data) {
  const beforePhoto = document.querySelector("#before-photo");
  const beforeUnavailable = document.querySelector("#before-photo-unavailable");
  if (data.before_photo) {
    beforePhoto.src = "/uploads/" + data.before_photo.split(/[\\/]/).pop();
    beforePhoto.hidden = false;
    beforeUnavailable.hidden = true;
  } else {
    beforePhoto.hidden = true;
    beforeUnavailable.hidden = false;
  }

  const afterPhoto = document.querySelector("#after-photo");
  const afterEmpty = document.querySelector("#after-photo-empty");
  document.querySelector("#after-photo-wrap").hidden = false;
  if (data.after_photo) {
    afterPhoto.src = "/uploads/" + data.after_photo.split(/[\\/]/).pop();
    afterPhoto.hidden = false;
    afterEmpty.hidden = true;
  } else {
    afterPhoto.removeAttribute("src");
    afterPhoto.hidden = true;
    afterEmpty.hidden = false;
  }
}

async function loadStatus() {
  const token = document.querySelector("#token").value.trim();
  if (!token) {
    window.portalSetText(message, "Enter your tracking token.");
    document.querySelector("#tracking-result").hidden = true;
    document.querySelector("#token").focus();
    return;
  }
  window.portalSetText(message, "Loading status…");
  try {
    const response = await fetch("/reports/track/" + encodeURIComponent(token));
    const data = await response.json();
    if (!response.ok) {
      window.portalSetText(message, data.detail || "Unable to track");
      document.querySelector("#tracking-result").hidden = true;
      return;
    }
    latestStatus = data;
    document.querySelector("#tracking-result").hidden = false;
    window.portalSetText(
      document.querySelector("#cluster-badge"),
      statusLabel(data.cluster_status)
    );
    document.querySelector("#cluster-badge").className =
      "status-badge status-" + data.cluster_status;
    renderTimeline(data);
    renderStatusSummary(data);
    renderPhotos(data);
    document.querySelector("#confirm-actions").hidden =
      data.cluster_status !== "awaiting_confirmation" || voteSubmitted;
    document.querySelector("#fixed").disabled = voteSubmitted;
    document.querySelector("#not-fixed").disabled = voteSubmitted;
    window.portalSetText(message, "");
  } catch (error) {
    console.error("Could not load tracking status:", error);
    window.portalSetText(message, "Unable to track");
  }
}

form.addEventListener("submit", event => {
  event.preventDefault();
  voteSubmitted = false;
  loadStatus();
});

async function vote(value) {
  const token = document.querySelector("#token").value.trim();
  const body = new URLSearchParams({ vote: value });
  const fixedButton = document.querySelector("#fixed");
  const notFixedButton = document.querySelector("#not-fixed");
  fixedButton.disabled = true;
  notFixedButton.disabled = true;
  try {
    const response = await fetch("/reports/track/" + encodeURIComponent(token) + "/confirm", {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body
    });
    const data = await response.json();
    if (!response.ok) {
      window.portalSetText(message, data.detail || "Vote failed");
      fixedButton.disabled = false;
      notFixedButton.disabled = false;
      return;
    }
    voteSubmitted = true;
    window.portalSetText(
      message,
      "Vote submitted: {status}",
      { status: window.portalText(statusLabel(data.cluster_status)) }
    );
    await loadStatus();
  } catch (error) {
    console.error("Could not submit the confirmation vote:", error);
    window.portalSetText(message, "Vote failed");
    fixedButton.disabled = false;
    notFixedButton.disabled = false;
  }
}

document.querySelector("#fixed").addEventListener("click", () => vote("fixed"));
document.querySelector("#not-fixed").addEventListener("click", () => vote("not_fixed"));

document.addEventListener("portal-language-change", () => {
  if (latestStatus) {
    renderTimeline(latestStatus);
    renderStatusSummary(latestStatus);
    renderPhotos(latestStatus);
    window.portalSetText(
      document.querySelector("#cluster-badge"),
      statusLabel(latestStatus.cluster_status)
    );
  }
});
