const loginForm = document.querySelector("#login-form");
const dashboard = document.querySelector("#dashboard");
const message = document.querySelector("#message");
const clusterContainer = document.querySelector("#clusters");
const priorityList = document.querySelector("#priority-list");
const escalationContainer = document.querySelector("#escalated-clusters");
let map;
let markers = [];
let currentClusterId = null;
let dashboardLoaded = false;

function statusLabel(status) {
  const labels = {
    open: "Open",
    assigned: "Assigned",
    awaiting_confirmation: "Awaiting confirmation",
    closed: "Closed",
    pending_review: "Pending review",
    needs_review: "Needs review",
    repeat: "Repeat",
    escalated: "Escalated: senior officer"
  };
  return labels[status] || status.replaceAll("_", " ");
}

function badge(status) {
  const element = document.createElement("span");
  element.className = "status-badge status-" + status;
  window.portalSetText(element, statusLabel(status));
  return element;
}

function formattedDate(value) {
  return new Date(value).toLocaleString(window.portalLanguage === "hi" ? "hi-IN" : "en-IN");
}

function appendImage(parent, path, alt) {
  if (!path) return;
  const image = document.createElement("img");
  image.src = "/uploads/" + path.split(/[\\/]/).pop();
  image.alt = window.portalText(alt);
  image.dataset.enAlt = alt;
  image.dataset.hiAlt = window.portalText(alt);
  parent.append(image);
}

function makePrimaryAction(cluster) {
  if (cluster.status === "closed") return "View closed ticket";
  if (cluster.status === "awaiting_confirmation") return "Check confirmation";
  if (cluster.status === "open" && !cluster.assignee) return "Review and assign";
  if (cluster.status === "assigned") return "Review ticket";
  return "View ticket";
}

async function openCluster(clusterId) {
  try {
    const response = await fetch("/clusters/" + clusterId);
    if (!response.ok) {
      const error = await response.json();
      window.portalSetText(message, error.detail || "Unable to load cluster");
      return;
    }
    const cluster = await response.json();
    currentClusterId = cluster.id;
    clusterContainer.textContent = "";

    const article = document.createElement("article");
    article.className = "cluster-card cluster-detail-card";
    const back = document.createElement("button");
    back.className = "button button-outline";
    back.type = "button";
    window.portalSetText(back, "All clusters");
    back.addEventListener("click", () => {
      currentClusterId = null;
      loadClusters();
    });
    const title = document.createElement("h2");
    title.textContent = cluster.headline || window.portalText(
      "{category} cluster #{id}",
      { category: window.portalText(cluster.category), id: cluster.id }
    );
    const metadata = document.createElement("p");
    window.portalSetText(
      metadata,
      "{category} · {count} reports · {severity} severity · {priority} priority",
      {
        category: window.portalText(cluster.category),
        count: cluster.report_count,
        severity: window.portalText(cluster.severity || "severity pending review"),
        priority: window.portalText(cluster.priority)
      }
    );
    article.append(back, title);
    if (cluster.is_repeat) article.append(badge("Repeat"));
    article.append(badge(cluster.status), metadata);
    if (cluster.priority_reason) {
      const reason = document.createElement("p");
      window.portalSetText(
        reason,
        "Priority: {priority} · {reason}",
        {
          priority: window.portalText(cluster.priority),
          reason: window.portalPriorityReason(cluster.priority_reason)
        }
      );
      article.append(reason);
    }
    if (cluster.deadline_at) {
      const deadline = document.createElement("p");
      window.portalSetText(
        deadline,
        "Due: {date}",
        { date: formattedDate(cluster.deadline_at) }
      );
      article.append(deadline);
    }
    if (cluster.is_overdue) {
      const overdue = document.createElement("p");
      overdue.className = "status-overdue";
      window.portalSetText(overdue, "OVERDUE");
      article.append(overdue);
    }
    if (cluster.assignee) {
      const assigned = document.createElement("p");
      window.portalSetText(assigned, "Assigned: {assignee}", { assignee: cluster.assignee });
      article.append(assigned);
    }
    if (cluster.summary) {
      const summaryHeading = document.createElement("h3");
      window.portalSetText(summaryHeading, "Cluster summary");
      const summary = document.createElement("p");
      summary.textContent = cluster.summary;
      article.append(summaryHeading, summary);
    }

    const reportHeading = document.createElement("h3");
    window.portalSetText(reportHeading, "Citizen reports");
    article.append(reportHeading);
    for (const report of cluster.reports) {
      const block = document.createElement("section");
      const text = document.createElement("p");
      text.textContent = report.original_text;
      block.append(text);
      appendImage(block, report.photo_path, "Citizen report photo");
      article.append(block);
    }
    if (cluster.previous_ticket) {
      const earlierHeading = document.createElement("h3");
      window.portalSetText(
        earlierHeading,
        "Earlier closed ticket #{id}",
        { id: cluster.previous_ticket.id }
      );
      article.append(earlierHeading);
      const closedDate = document.createElement("p");
      window.portalSetText(
        closedDate,
        cluster.previous_ticket.closed_at
          ? "Closed {date}"
          : "Closure date unavailable",
        cluster.previous_ticket.closed_at
          ? { date: formattedDate(cluster.previous_ticket.closed_at) }
          : {}
      );
      article.append(closedDate);
      for (const previousReport of cluster.previous_ticket.reports) {
        const previousBlock = document.createElement("section");
        const previousText = document.createElement("p");
        previousText.textContent = previousReport.original_text;
        previousBlock.append(previousText);
        appendImage(previousBlock, previousReport.photo_path, "Earlier report photo");
        article.append(previousBlock);
      }
    }

    const assignHeading = document.createElement("h3");
    window.portalSetText(assignHeading, "Assign response team");
    const assignLabel = document.createElement("label");
    assignLabel.className = "field";
    const assignLabelText = document.createElement("span");
    window.portalSetText(assignLabelText, "Team or assignee");
    const assign = document.createElement("input");
    assign.placeholder = window.portalText("Team or assignee");
    assign.dataset.enPlaceholder = "Team or assignee";
    assign.dataset.hiPlaceholder = window.portalText("Team or assignee");
    assign.value = cluster.assignee || "";
    assignLabel.append(assignLabelText, assign);
    const assignButton = document.createElement("button");
    assignButton.className = "button button-primary";
    assignButton.type = "button";
    window.portalSetText(assignButton, "Save assignment");
    assignButton.addEventListener("click", async () => {
      try {
        const result = await fetch("/clusters/" + cluster.id + "/assign", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ assignee: assign.value })
        });
        const data = await result.json();
        window.portalSetText(message, result.ok ? "Assignment saved." : (data.detail || "Assignment failed"));
        if (result.ok) openCluster(cluster.id);
      } catch (error) {
        console.error("Could not save assignment:", error);
        window.portalSetText(message, "Assignment failed");
      }
    });
    article.append(assignHeading, assignLabel, assignButton);

    const severityHeading = document.createElement("h3");
    window.portalSetText(severityHeading, "Government severity review");
    const severityLabel = document.createElement("label");
    severityLabel.className = "field";
    const severityLabelText = document.createElement("span");
    window.portalSetText(severityLabelText, "Severity");
    const severitySelect = document.createElement("select");
    for (const severity of ["low", "medium", "high"]) {
      const option = document.createElement("option");
      option.value = severity;
      window.portalSetText(option, severity[0].toUpperCase() + severity.slice(1));
      option.selected = cluster.severity === severity;
      severitySelect.append(option);
    }
    severityLabel.append(severityLabelText, severitySelect);
    const severityButton = document.createElement("button");
    severityButton.className = "button button-outline";
    severityButton.type = "button";
    window.portalSetText(severityButton, "Update severity");
    severityButton.addEventListener("click", async () => {
      try {
        const result = await fetch("/clusters/" + cluster.id + "/severity", {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ severity: severitySelect.value })
        });
        const data = await result.json();
        window.portalSetText(message, result.ok ? "Severity updated." : (data.detail || "Update failed"));
        if (result.ok) openCluster(cluster.id);
      } catch (error) {
        console.error("Could not update severity:", error);
        window.portalSetText(message, "Update failed");
      }
    });
    article.append(severityHeading, severityLabel, severityButton);

    const repairHeading = document.createElement("h3");
    window.portalSetText(repairHeading, "Submit repair evidence");
    const repairForm = document.createElement("form");
    repairForm.className = "repair-form";
    const photoLabel = document.createElement("label");
    photoLabel.className = "field";
    const photoLabelText = document.createElement("span");
    window.portalSetText(photoLabelText, "After photo");
    const photo = document.createElement("input");
    photo.type = "file";
    photo.accept = "image/jpeg,image/png,image/webp";
    photoLabel.append(photoLabelText, photo);
    const latitudeLabel = document.createElement("label");
    latitudeLabel.className = "field";
    const latitudeLabelText = document.createElement("span");
    window.portalSetText(latitudeLabelText, "Latitude");
    const latitude = document.createElement("input");
    latitude.placeholder = window.portalText("Latitude");
    latitude.value = cluster.latitude ?? "";
    latitudeLabel.append(latitudeLabelText, latitude);
    const longitudeLabel = document.createElement("label");
    longitudeLabel.className = "field";
    const longitudeLabelText = document.createElement("span");
    window.portalSetText(longitudeLabelText, "Longitude");
    const longitude = document.createElement("input");
    longitude.placeholder = window.portalText("Longitude");
    longitude.value = cluster.longitude ?? "";
    longitudeLabel.append(longitudeLabelText, longitude);
    const submit = document.createElement("button");
    submit.className = "button button-primary";
    submit.type = "submit";
    window.portalSetText(submit, "Check repair");
    repairForm.append(photoLabel, latitudeLabel, longitudeLabel, submit);
    repairForm.addEventListener("submit", async event => {
      event.preventDefault();
      if (!photo.files[0]) {
        window.portalSetText(message, "Repair photo is required.");
        photo.focus();
        return;
      }
      if (!latitude.value.trim() || !longitude.value.trim()) {
        window.portalSetText(message, "Repair location is required.");
        (!latitude.value.trim() ? latitude : longitude).focus();
        return;
      }
      const body = new FormData();
      body.append("after_photo", photo.files[0]);
      body.append("latitude", latitude.value);
      body.append("longitude", longitude.value);
      submit.disabled = true;
      try {
        const result = await fetch("/clusters/" + cluster.id + "/repair", { method: "POST", body });
        const data = await result.json();
        window.portalSetText(message, result.ok ? data.reason : (data.detail || "Repair check failed"));
        if (result.ok) openCluster(cluster.id);
      } catch (error) {
        console.error("Could not submit repair evidence:", error);
        window.portalSetText(message, "Repair check failed");
      } finally {
        submit.disabled = false;
      }
    });
    article.append(repairHeading, repairForm);

    const repairHeadingList = document.createElement("h3");
    window.portalSetText(repairHeadingList, "Repair history");
    article.append(repairHeadingList);
    if (!cluster.repairs.length) {
      const none = document.createElement("p");
      none.className = "muted";
      window.portalSetText(none, "No repair evidence submitted yet.");
      article.append(none);
    }
    for (const repair of cluster.repairs) {
      const repairItem = document.createElement("section");
      repairItem.append(badge(repair.status));
      const reason = document.createElement("p");
      reason.textContent = repair.reason || window.portalText("No review reason provided.");
      repairItem.append(reason);
      appendImage(repairItem, repair.after_photo_path, "Submitted after-repair photo");
      article.append(repairItem);
    }
    clusterContainer.append(article);
  } catch (error) {
    console.error("Could not open cluster details:", error);
    window.portalSetText(message, "Unable to load cluster");
  }
}

function renderPriorityList(clusters) {
  priorityList.textContent = "";
  if (!clusters.length) {
    const empty = document.createElement("p");
    empty.className = "empty-state";
    window.portalSetText(empty, "No tickets to prioritize.");
    priorityList.append(empty);
    return;
  }
  for (const cluster of clusters) {
    const item = document.createElement("article");
    item.className = "priority-item";
    const heading = document.createElement("h3");
    heading.textContent = cluster.headline ||
      window.portalText("{category} cluster #{id}", {
        category: window.portalText(cluster.category),
        id: cluster.id
      });
    const priority = badge(cluster.priority);
    const detail = document.createElement("p");
    window.portalSetText(
      detail,
      "{category} · {count} reports · {severity} severity",
      {
        category: window.portalText(cluster.category),
        count: cluster.report_count,
        severity: window.portalText(cluster.severity || "severity pending review")
      }
    );
    const open = document.createElement("button");
    open.className = "button button-outline button-small";
    open.type = "button";
    window.portalSetText(open, "View ticket");
    open.addEventListener("click", () => openCluster(cluster.id));
    item.append(heading, priority, detail, open);
    priorityList.append(item);
  }
}

function nextAction(cluster) {
  return makePrimaryAction(cluster);
}

async function loadClusters() {
  try {
    const response = await fetch("/clusters");
    if (response.status === 401 || response.status === 403) {
      dashboardLoaded = false;
      dashboard.hidden = true;
      loginForm.hidden = false;
      return;
    }
    if (!response.ok) {
      const data = await response.json();
      window.portalSetText(message, data.detail || "Unable to load clusters");
      return;
    }
    const clusters = await response.json();
    await loadReviewQueue();
    clusterContainer.textContent = "";
    escalationContainer.textContent = "";
    if (!map) {
      map = L.map("map").setView([28.6139, 77.2090], 12);
      L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19,
        attribution: "&copy; OpenStreetMap contributors"
      }).addTo(map);
    }
    for (const marker of markers) marker.remove();
    markers = [];
    if (!clusters.length) {
      const empty = document.createElement("p");
      empty.className = "empty-state";
      window.portalSetText(empty, "No clusters are available yet.");
      clusterContainer.append(empty);
    }
    const escalatedClusters = clusters.filter(
      cluster => cluster.escalated && cluster.status !== "closed"
    );
    if (!escalatedClusters.length) {
      const empty = document.createElement("p");
      empty.className = "empty-state";
      window.portalSetText(empty, "No escalated tickets.");
      escalationContainer.append(empty);
    }
    for (const cluster of escalatedClusters) {
      const card = document.createElement("article");
      card.className = "cluster-card";
      card.append(badge("escalated"));
      const heading = document.createElement("h3");
      heading.textContent = cluster.headline ||
        window.portalText("{category} cluster #{id}", {
          category: window.portalText(cluster.category),
          id: cluster.id
        });
      const reason = document.createElement("p");
      window.portalSetText(
        reason,
        cluster.escalation_reason || "Requires senior review"
      );
      if (cluster.deadline_at) {
        reason.append(" · " + window.portalText("Ticket deadline: {date}", {
          date: formattedDate(cluster.deadline_at)
        }));
      }
      if (cluster.is_overdue) reason.append(" · " + window.portalText("OVERDUE"));
      const button = document.createElement("button");
      button.className = "button button-primary";
      button.type = "button";
      window.portalSetText(button, "Review ticket");
      button.addEventListener("click", () => openCluster(cluster.id));
      card.append(heading, reason, button);
      escalationContainer.append(card);
    }
    for (const cluster of clusters) {
      const article = document.createElement("article");
      article.className = "cluster-card";
      article.append(badge(cluster.status));
      if (cluster.is_repeat) article.append(badge("Repeat"));
      const title = document.createElement("h3");
      title.textContent = cluster.headline ||
        window.portalText("{category} cluster #{id}", {
          category: window.portalText(cluster.category),
          id: cluster.id
        });
      const detail = document.createElement("p");
      window.portalSetText(
        detail,
        "{category} · {count} reports · {severity} severity · {priority} priority",
        {
          category: window.portalText(cluster.category),
          count: cluster.report_count,
          severity: window.portalText(cluster.severity || "severity pending review"),
          priority: window.portalText(cluster.priority)
        }
      );
      const extras = [];
      if (cluster.deadline_at) {
        extras.push(window.portalText("Due: {date}", { date: formattedDate(cluster.deadline_at) }));
      }
      if (cluster.is_overdue) extras.push(window.portalText("OVERDUE"));
      if (cluster.assignee) {
        extras.push(window.portalText("Assigned: {assignee}", { assignee: cluster.assignee }));
      }
      if (extras.length) detail.append(" · " + extras.join(" · "));
      const detailButton = document.createElement("button");
      detailButton.className = "button button-primary";
      detailButton.type = "button";
      window.portalSetText(detailButton, nextAction(cluster));
      detailButton.addEventListener("click", () => openCluster(cluster.id));
      article.append(title, detail, detailButton);
      clusterContainer.append(article);

      if (cluster.latitude != null && cluster.longitude != null) {
        markers.push(L.marker([cluster.latitude, cluster.longitude]).addTo(map));
      }
    }

    const allCount = document.querySelector("#government-count-total");
    const openCount = document.querySelector("#government-count-open");
    const escalatedCount = document.querySelector("#government-count-escalated");
    const highCount = document.querySelector("#government-count-high");
    allCount.textContent = clusters.length.toLocaleString(window.portalLanguage === "hi" ? "hi-IN" : "en-IN");
    openCount.textContent = clusters.filter(cluster => cluster.status !== "closed").length
      .toLocaleString(window.portalLanguage === "hi" ? "hi-IN" : "en-IN");
    escalatedCount.textContent = escalatedClusters.length
      .toLocaleString(window.portalLanguage === "hi" ? "hi-IN" : "en-IN");
    highCount.textContent = clusters.filter(cluster => cluster.priority === "High").length
      .toLocaleString(window.portalLanguage === "hi" ? "hi-IN" : "en-IN");
    renderPriorityList(clusters);
    dashboardLoaded = true;
    dashboard.hidden = false;
    loginForm.hidden = true;
    requestAnimationFrame(() => map.invalidateSize());
  } catch (error) {
    console.error("Could not load government clusters:", error);
    window.portalSetText(message, "Unable to load clusters");
  }
}

async function loadReviewQueue() {
  const container = document.querySelector("#review-reports");
  container.textContent = "";
  const response = await fetch("/reports/review-queue");
  if (!response.ok) return;
  const reports = await response.json();
  if (!reports.length) {
    const empty = document.createElement("p");
    empty.className = "empty-state";
    window.portalSetText(empty, "No reports need review.");
    container.append(empty);
    return;
  }
  for (const report of reports) {
    const card = document.createElement("article");
    card.className = "cluster-card";
    const title = document.createElement("h3");
    window.portalSetText(
      title,
      "Report #{id} · {category}",
      { id: report.id, category: report.category }
    );
    const text = document.createElement("p");
    text.textContent = report.original_text;
    const suggestion = document.createElement("p");
    window.portalSetText(
      suggestion,
      "AI category: {category} · severity: {severity}",
      {
        category: report.suggested_category || "unavailable",
        severity: report.severity || "unavailable"
      }
    );
    appendImage(card, report.photo_path, "Photo attached to report");
    const actions = document.createElement("div");
    actions.className = "card-actions";
    for (const decision of ["approve", "reject"]) {
      const button = document.createElement("button");
      button.className = decision === "approve" ? "button button-primary" : "button button-outline";
      button.type = "button";
      window.portalSetText(button, decision === "approve" ? "Approve" : "Reject");
      button.addEventListener("click", async () => {
        try {
          const result = await fetch("/reports/" + report.id + "/review", {
            method: "POST",
            headers: { "Content-Type": "application/x-www-form-urlencoded" },
            body: new URLSearchParams({ decision })
          });
          const data = await result.json();
          window.portalSetText(message, result.ok ? "Review saved." : (data.detail || "Review failed"));
          if (result.ok) loadClusters();
        } catch (error) {
          console.error("Could not save report review:", error);
          window.portalSetText(message, "Review failed");
        }
      });
      actions.append(button);
    }
    card.append(title, text, suggestion, actions);
    container.append(card);
  }
}

loginForm.addEventListener("submit", async event => {
  event.preventDefault();
  const username = document.querySelector("#username").value.trim();
  const password = document.querySelector("#password").value;
  if (!username || !password) {
    window.portalSetText(message, "Enter both your username and password.");
    (!username ? document.querySelector("#username") : document.querySelector("#password")).focus();
    return;
  }
  try {
    const response = await fetch("/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        username,
        password
      })
    });
    if (!response.ok) {
      window.portalSetText(message, (await response.json()).detail || "Login failed");
      return;
    }
    window.portalSetText(message, "");
    loadClusters();
  } catch (error) {
    console.error("Could not sign in:", error);
    window.portalSetText(message, "Login failed");
  }
});

document.querySelector("#logout").addEventListener("click", async () => {
  await fetch("/auth/logout", { method: "POST" });
  dashboardLoaded = false;
  currentClusterId = null;
  dashboard.hidden = true;
  loginForm.hidden = false;
});

document.addEventListener("portal-language-change", () => {
  if (dashboardLoaded) {
    const clusterId = currentClusterId;
    loadClusters().then(() => {
      if (clusterId) openCluster(clusterId);
    });
  }
});

fetch("/auth/me").then(response => {
  if (response.ok) loadClusters();
}).catch(error => {
  console.error("Could not check the government session:", error);
});
