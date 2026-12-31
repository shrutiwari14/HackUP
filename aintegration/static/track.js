const form = document.querySelector("#track-form");
const status = document.querySelector("#status");
const message = document.querySelector("#message");

async function loadStatus() {
  const token = document.querySelector("#token").value.trim();
  message.textContent = "Loading… / लोड हो रहा है…";
  const response = await fetch("/reports/track/" + encodeURIComponent(token));
  const data = await response.json();
  if (!response.ok) {
    message.textContent = (data.detail || "Unable to track") + " / ट्रैक नहीं कर सके।";
    return;
  }
  document.querySelector("#tracking-result").hidden = false;
  status.textContent = "";
  document.querySelector("#cluster-badge").textContent = data.cluster_status.replaceAll("_", " ");
  document.querySelector("#cluster-badge").className = "status-badge status-" + data.cluster_status;
  const fields = [
    ["Report status / शिकायत की स्थिति", data.report_status],
    ["Cluster status / समूह की स्थिति", data.cluster_status],
    ["Cluster size / शिकायतों की संख्या", data.cluster_size]
  ];
  for (const [label, value] of fields) {
    const line = document.createElement("p");
    line.textContent = label + ": " + value;
    status.append(line);
  }
  const image = document.querySelector("#after-photo");
  if (data.after_photo) {
    image.src = "/uploads/" + data.after_photo.split(/[\\\\/]/).pop();
    image.hidden = false;
    document.querySelector("#after-photo-wrap").hidden = false;
  } else {
    image.hidden = true;
    document.querySelector("#after-photo-wrap").hidden = true;
  }
  document.querySelector("#confirm-actions").hidden =
    data.cluster_status !== "awaiting_confirmation";
  message.textContent = "";
}

form.addEventListener("submit", event => {
  event.preventDefault();
  loadStatus();
});

async function vote(value) {
  const token = document.querySelector("#token").value.trim();
  const body = new URLSearchParams({ vote: value });
  const response = await fetch("/reports/track/" + encodeURIComponent(token) + "/confirm", {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body
  });
  const data = await response.json();
  message.textContent = response.ok
    ? ("Cluster status / समूह की स्थिति: " + data.cluster_status)
    : ((data.detail || "Vote failed") + " / वोट दर्ज नहीं हुआ।");
  if (response.ok) loadStatus();
}

document.querySelector("#fixed").addEventListener("click", () => vote("fixed"));
document.querySelector("#not-fixed").addEventListener("click", () => vote("not_fixed"));
