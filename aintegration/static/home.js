const reportCount = document.querySelector("#report-count");
const openCount = document.querySelector("#open-count");
const resolvedCount = document.querySelector("#resolved-count");
const mapMessage = document.querySelector("#map-message");
const openProblemList = document.querySelector("#open-problem-list");
const numberFormat = new Intl.NumberFormat();
let publicMap;

function addPublicMarkers(clusters) {
  const mapElement = document.querySelector("#public-map");
  publicMap = L.map(mapElement).setView([28.6139, 77.2090], 11);
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: "&copy; OpenStreetMap contributors"
  }).addTo(publicMap);
  const bounds = [];
  for (const cluster of clusters) {
    const point = [cluster.latitude, cluster.longitude];
    bounds.push(point);
    const marker = L.circleMarker(point, {
      radius: 8,
      color: "#102a43",
      weight: 2,
      fillColor: "#ee9b24",
      fillOpacity: 0.9
    }).addTo(publicMap);
    const popup = document.createElement("div");
    const category = document.createElement("strong");
    category.textContent = cluster.category;
    const reports = document.createElement("p");
    reports.textContent = numberFormat.format(cluster.report_count) + " reports · " + cluster.status.replaceAll("_", " ");
    popup.append(category, reports);
    marker.bindPopup(popup);
  }
  if (bounds.length > 1) publicMap.fitBounds(bounds, { padding: [30, 30], maxZoom: 14 });
  else if (bounds.length === 1) publicMap.setView(bounds[0], 14);
}

async function loadPublicSummary() {
  try {
    const response = await fetch("/clusters/public/summary");
    if (!response.ok) throw new Error("Could not load portal counts");
    const data = await response.json();
    reportCount.textContent = numberFormat.format(data.counts.reports);
    openCount.textContent = numberFormat.format(data.counts.open_clusters);
    resolvedCount.textContent = numberFormat.format(data.counts.resolved_clusters);
    addPublicMarkers(data.map_clusters);
    openProblemList.textContent = "";
    if (!data.map_clusters.length) {
      const empty = document.createElement("p");
      empty.className = "empty-state";
      empty.textContent = "No open problems with mapped locations.";
      openProblemList.append(empty);
    }
    for (const cluster of data.map_clusters) {
      const card = document.createElement("article");
      card.className = "open-problem-card";
      const category = document.createElement("h3");
      category.textContent = cluster.category;
      const status = document.createElement("span");
      status.className = "status-badge status-" + cluster.status;
      status.textContent = cluster.status.replaceAll("_", " ");
      const count = document.createElement("p");
      count.textContent = numberFormat.format(cluster.report_count) + " reports";
      const priority = document.createElement("p");
      priority.textContent = "Priority: " + cluster.priority + ". " + (cluster.priority_reason || "");
      card.append(category, status, count, priority);
      openProblemList.append(card);
    }
    mapMessage.textContent = data.map_clusters.length
      ? "Showing current open clusters from the portal database."
      : "There are no open clusters with mapped locations yet.";
  } catch {
    for (const count of [reportCount, openCount, resolvedCount]) count.textContent = "Unavailable";
    mapMessage.textContent = "Live portal information is temporarily unavailable.";
  }
}

loadPublicSummary();
