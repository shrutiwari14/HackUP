const reportMap = L.map("map").setView([28.6139, 77.2090], 12);
L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 19,
  attribution: "&copy; OpenStreetMap contributors"
}).addTo(reportMap);

let reportMarker;
const latitudeInput = document.querySelector("#latitude");
const longitudeInput = document.querySelector("#longitude");
const message = document.querySelector("#message");

function setPosition(lat, lng) {
  latitudeInput.value = lat;
  longitudeInput.value = lng;
  if (reportMarker) {
    reportMarker.setLatLng([lat, lng]);
  } else {
    reportMarker = L.marker([lat, lng], { draggable: true }).addTo(reportMap);
    reportMarker.on("dragend", () => {
      const position = reportMarker.getLatLng();
      latitudeInput.value = position.lat;
      longitudeInput.value = position.lng;
    });
  }
}

reportMap.on("click", event => setPosition(event.latlng.lat, event.latlng.lng));

document.querySelector("#location-button").addEventListener("click", () => {
  if (!navigator.geolocation) {
    message.textContent = "Location is unavailable. Tap the map to place the pin.";
    return;
  }
  message.textContent = "Finding your location…";
  navigator.geolocation.getCurrentPosition(
    position => {
      setPosition(position.coords.latitude, position.coords.longitude);
      reportMap.setView([position.coords.latitude, position.coords.longitude], 16);
      message.textContent = "Location added. You can move the pin if needed.";
    },
    () => {
      message.textContent = "Location permission was not granted. Tap the map to place the pin.";
    },
    { enableHighAccuracy: true, timeout: 10000 }
  );
});

document.querySelector("#report-form").addEventListener("submit", async event => {
  event.preventDefault();
  if (!latitudeInput.value || !longitudeInput.value) {
    message.textContent = "Choose a location using the button or by tapping the map.";
    return;
  }
  const submitButton = document.querySelector("#submit-button");
  submitButton.disabled = true;
  message.textContent = "Submitting your report…";
  try {
    const response = await fetch("/reports/submit", { method: "POST", body: new FormData(event.currentTarget) });
    const data = await response.json();
    if (!response.ok) {
      message.textContent = data.detail || "Submission failed. Please try again.";
      return;
    }
    message.textContent = data.needs_review
      ? "Report received and queued for review. Keep this tracking token: " + data.tracking_token
      : "Report received. Keep this tracking token: " + data.tracking_token;
    event.currentTarget.reset();
    latitudeInput.value = "";
    longitudeInput.value = "";
    if (reportMarker) {
      reportMap.removeLayer(reportMarker);
      reportMarker = null;
    }
  } catch {
    message.textContent = "Could not reach the portal. Check your connection and try again.";
  } finally {
    submitButton.disabled = false;
  }
});
