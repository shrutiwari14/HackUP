const reportCount = document.querySelector("#report-count");
const openCount = document.querySelector("#open-count");
const resolvedCount = document.querySelector("#resolved-count");
const mapMessage = document.querySelector("#map-message");
const openProblemList = document.querySelector("#open-problem-list");
let numberFormat = new Intl.NumberFormat();
let publicMap;
let markerLayer;
let latestSummary;

function formatNumber(value) {
  return numberFormat.format(value);
}

function statusLabel(status) {
  const statuses = {
    open: "Open",
    assigned: "Assigned",
    awaiting_confirmation: "Awaiting confirmation",
    closed: "Closed"
  };
  return statuses[status] || status.replaceAll("_", " ");
}

function drawPublicMap(clusters) {
  if (!publicMap) {
    publicMap = L.map("public-map").setView([28.6139, 77.2090], 11);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: "&copy; OpenStreetMap contributors"
    }).addTo(publicMap);
    markerLayer = L.layerGroup().addTo(publicMap);
  }
  markerLayer.clearLayers();
  const bounds = [];
  for (const cluster of clusters) {
    const point = [cluster.latitude, cluster.longitude];
    bounds.push(point);
    const marker = L.circleMarker(point, {
      radius: 8,
      color: "#0F2A4D",
      weight: 2,
      fillColor: "#F97316",
      fillOpacity: 0.9
    }).addTo(markerLayer);
    const popup = document.createElement("div");
    const category = document.createElement("strong");
    window.portalSetText(category, cluster.category);
    const reports = document.createElement("p");
    window.portalSetText(
      reports,
      "{count} reports · {status}",
      { count: formatNumber(cluster.report_count), status: statusLabel(cluster.status) }
    );
    popup.append(category, reports);
    marker.bindPopup(popup);
  }
  if (bounds.length > 1) publicMap.fitBounds(bounds, { padding: [30, 30], maxZoom: 14 });
  else if (bounds.length === 1) publicMap.setView(bounds[0], 14);
  requestAnimationFrame(() => publicMap.invalidateSize());
}

function renderPublicSummary(data) {
  numberFormat = new Intl.NumberFormat(window.portalLanguage === "hi" ? "hi-IN" : "en-IN");
  reportCount.textContent = formatNumber(data.counts.reports);
  openCount.textContent = formatNumber(data.counts.open_clusters);
  resolvedCount.textContent = formatNumber(data.counts.resolved_clusters);
  drawPublicMap(data.map_clusters);

  openProblemList.textContent = "";
  if (!data.open_problems.length) {
    const empty = document.createElement("p");
    empty.className = "empty-state";
    window.portalSetText(empty, "No open problems with mapped locations.");
    openProblemList.append(empty);
  }
  for (const cluster of data.open_problems) {
    const card = document.createElement("article");
    card.className = "open-problem-card";
    const category = document.createElement("h3");
    window.portalSetText(category, cluster.category);
    const status = document.createElement("span");
    status.className = "status-badge status-" + cluster.status;
    window.portalSetText(status, statusLabel(cluster.status));
    const count = document.createElement("p");
    window.portalSetText(count, "{count} reports", { count: formatNumber(cluster.report_count) });
    const priority = document.createElement("p");
    window.portalSetText(
      priority,
      "Priority: {priority}. {reason}",
      {
        priority: cluster.priority,
        reason: window.portalPriorityReason(cluster.priority_reason)
      }
    );
    card.append(category, status, count, priority);
    openProblemList.append(card);
  }
  window.portalSetText(
    mapMessage,
    data.map_clusters.length
      ? "Showing current open clusters from the portal database."
      : "No open clusters have mapped locations yet."
  );
}

async function loadPublicSummary() {
  try {
    const response = await fetch("/clusters/public/summary");
    if (!response.ok) throw new Error("Could not load portal counts");
    latestSummary = await response.json();
    renderPublicSummary(latestSummary);
  } catch {
    for (const count of [reportCount, openCount, resolvedCount]) {
      window.portalSetText(count, "Unavailable");
    }
    window.portalSetText(mapMessage, "Live portal information is temporarily unavailable.");
  }
}

document.addEventListener("portal-language-change", () => {
  if (latestSummary) renderPublicSummary(latestSummary);
});

loadPublicSummary();
