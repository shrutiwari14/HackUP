const loginForm = document.querySelector("#login-form");
const dashboard = document.querySelector("#dashboard");
const message = document.querySelector("#message");
let map;
let markers = [];

function badge(status) {
  const element = document.createElement("span");
  element.className = "status-badge status-" + status;
  element.textContent = status.replaceAll("_", " ");
  return element;
}

async function openCluster(clusterId) {
  const response = await fetch("/clusters/" + clusterId);
  if (!response.ok) {
    message.textContent = (await response.json()).detail || "Unable to load cluster";
    return;
  }
  const cluster = await response.json();
  const container = document.querySelector("#clusters");
  container.textContent = "";

  const article = document.createElement("article");
  article.className = "cluster-card";
  const back = document.createElement("button");
  back.className = "button button-outline";
  back.textContent = "← All clusters";
  back.addEventListener("click", loadClusters);
  const title = document.createElement("h2");
  title.textContent = cluster.headline || cluster.category + " cluster #" + cluster.id;
  const metadata = document.createElement("p");
  metadata.textContent = cluster.category + " · " + cluster.report_count + " reports · " + cluster.priority + " priority";
  article.append(back, title);
  if (cluster.is_repeat) {
    const repeatBadge = badge("repeat");
    repeatBadge.classList.add("status-repeat");
    article.append(repeatBadge);
  }
  article.append(badge(cluster.status), metadata);
  if (cluster.summary) {
    const summary = document.createElement("p");
    summary.textContent = cluster.summary;
    article.append(summary);
  }

  const reportHeading = document.createElement("h3");
  reportHeading.textContent = "Citizen reports";
  article.append(reportHeading);
  for (const report of cluster.reports) {
    const block = document.createElement("section");
    const text = document.createElement("p");
    text.textContent = report.original_text;
    block.append(text);
    if (report.photo_path) {
      const image = document.createElement("img");
      image.src = "/uploads/" + report.photo_path.split(/[\\\\/]/).pop();
      image.alt = "Citizen report photo";
      block.append(image);
    }
    article.append(block);
  }
  if (cluster.previous_ticket) {
    const earlierHeading = document.createElement("h3");
    earlierHeading.textContent = "Earlier closed ticket #" + cluster.previous_ticket.id;
    article.append(earlierHeading);
    const closedDate = document.createElement("p");
    closedDate.textContent = cluster.previous_ticket.closed_at
      ? "Closed " + new Date(cluster.previous_ticket.closed_at).toLocaleString()
      : "Closure date unavailable";
    article.append(closedDate);
    for (const previousReport of cluster.previous_ticket.reports) {
      const previousBlock = document.createElement("section");
      const previousText = document.createElement("p");
      previousText.textContent = previousReport.original_text;
      previousBlock.append(previousText);
      if (previousReport.photo_path) {
        const image = document.createElement("img");
        image.src = "/uploads/" + previousReport.photo_path.split(/[\\/]/).pop();
        image.alt = "Earlier report photo";
        previousBlock.append(image);
      }
      article.append(previousBlock);
    }
  }

  const assignHeading = document.createElement("h3");
  assignHeading.textContent = "Assign response team";
  const assign = document.createElement("input");
  assign.placeholder = "Team or assignee";
  assign.value = cluster.assignee || "";
  const assignButton = document.createElement("button");
  assignButton.className = "button button-primary";
  assignButton.textContent = "Save assignment";
  assignButton.addEventListener("click", async () => {
    const result = await fetch("/clusters/" + cluster.id + "/assign", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ assignee: assign.value })
    });
    const data = await result.json();
    message.textContent = result.ok ? "Assignment saved." : (data.detail || "Assignment failed");
    if (result.ok) openCluster(cluster.id);
  });
  article.append(assignHeading, assign, assignButton);

  const repairHeading = document.createElement("h3");
  repairHeading.textContent = "Submit repair evidence";
  const repairForm = document.createElement("form");
  repairForm.className = "repair-form";
  const photoLabel = document.createElement("label");
  photoLabel.className = "field";
  photoLabel.textContent = "After photo";
  const photo = document.createElement("input");
  photo.type = "file";
  photo.accept = "image/jpeg,image/png,image/webp";
  photo.required = true;
  photoLabel.append(photo);
  const latitude = document.createElement("input");
  latitude.placeholder = "Latitude";
  latitude.value = cluster.latitude ?? "";
  latitude.required = true;
  const longitude = document.createElement("input");
  longitude.placeholder = "Longitude";
  longitude.value = cluster.longitude ?? "";
  longitude.required = true;
  const submit = document.createElement("button");
  submit.className = "button button-primary";
  submit.textContent = "Check repair";
  repairForm.append(photoLabel, latitude, longitude, submit);
  repairForm.addEventListener("submit", async event => {
    event.preventDefault();
    const body = new FormData();
    body.append("after_photo", photo.files[0]);
    body.append("latitude", latitude.value);
    body.append("longitude", longitude.value);
    submit.disabled = true;
    const result = await fetch("/clusters/" + cluster.id + "/repair", { method: "POST", body });
    const data = await result.json();
    message.textContent = result.ok ? data.reason : (data.detail || "Repair check failed");
    submit.disabled = false;
    if (result.ok) openCluster(cluster.id);
  });
  article.append(repairHeading, repairForm);

  const repairHeadingList = document.createElement("h3");
  repairHeadingList.textContent = "Repair history";
  article.append(repairHeadingList);
  if (!cluster.repairs.length) {
    const none = document.createElement("p");
    none.className = "muted";
    none.textContent = "No repair evidence submitted yet.";
    article.append(none);
  }
  for (const repair of cluster.repairs) {
    const repairItem = document.createElement("section");
    repairItem.append(badge(repair.status));
    const reason = document.createElement("p");
    reason.textContent = repair.reason || "No review reason provided.";
    repairItem.append(reason);
    if (repair.after_photo_path) {
      const image = document.createElement("img");
      image.src = "/uploads/" + repair.after_photo_path.split(/[\\\\/]/).pop();
      image.alt = "Submitted after-repair photo";
      repairItem.append(image);
    }
    article.append(repairItem);
  }
  container.append(article);
}

async function loadClusters() {
  const response = await fetch("/clusters");
  if (response.status === 401 || response.status === 403) {
    dashboard.hidden = true;
    loginForm.hidden = false;
    return;
  }
  const clusters = await response.json();
  const container = document.querySelector("#clusters");
  const escalationContainer = document.querySelector("#escalated-clusters");
  container.textContent = "";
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
    empty.textContent = "No clusters are available yet.";
    container.append(empty);
  }
  const escalatedClusters = clusters.filter(cluster => cluster.escalated);
  if (!escalatedClusters.length) {
    const empty = document.createElement("p");
    empty.className = "empty-state";
    empty.textContent = "No escalated tickets.";
    escalationContainer.append(empty);
  }
  for (const cluster of escalatedClusters) {
    const card = document.createElement("article");
    card.className = "cluster-card";
    const label = document.createElement("span");
    label.className = "status-badge status-escalated";
    label.textContent = "Escalated: senior officer";
    const heading = document.createElement("h3");
    heading.textContent = cluster.headline || cluster.category + " cluster #" + cluster.id;
    const reason = document.createElement("p");
    reason.textContent = cluster.escalation_reason || "Requires senior review";
    const button = document.createElement("button");
    button.className = "button button-outline";
    button.textContent = "View ticket";
    button.addEventListener("click", () => openCluster(cluster.id));
    card.append(label, heading, reason, button);
    escalationContainer.append(card);
  }
  for (const cluster of clusters) {
    const article = document.createElement("article");
    article.className = "cluster-card";
    article.append(badge(cluster.status));
    if (cluster.is_repeat) {
      const repeat = badge("repeat");
      repeat.classList.add("status-repeat");
      article.append(repeat);
    }
    const title = document.createElement("h3");
    title.textContent = cluster.headline || cluster.category + " cluster #" + cluster.id;
    const detail = document.createElement("p");
    detail.textContent = cluster.category + " · " + cluster.report_count + " reports · " +
      cluster.priority + " priority" + (cluster.assignee ? " · Assigned: " + cluster.assignee : "");
    const detailButton = document.createElement("button");
    detailButton.className = "button button-outline";
    detailButton.textContent = "View details";
    detailButton.addEventListener("click", () => openCluster(cluster.id));
    article.append(title, detail, detailButton);
    container.append(article);

    if (cluster.latitude != null && cluster.longitude != null) {
      markers.push(L.marker([cluster.latitude, cluster.longitude]).addTo(map));
    }
  }
  dashboard.hidden = false;
  loginForm.hidden = true;
}

loginForm.addEventListener("submit", async event => {
  event.preventDefault();
  const response = await fetch("/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      username: document.querySelector("#username").value,
      password: document.querySelector("#password").value
    })
  });
  if (!response.ok) {
    message.textContent = (await response.json()).detail || "Login failed";
    return;
  }
  message.textContent = "";
  loadClusters();
});

document.querySelector("#logout").addEventListener("click", async () => {
  await fetch("/auth/logout", { method: "POST" });
  dashboard.hidden = true;
  loginForm.hidden = false;
});

fetch("/auth/me").then(response => {
  if (response.ok) loadClusters();
});
