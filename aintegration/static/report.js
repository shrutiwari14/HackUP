const reportMap = L.map("map").setView([28.6139, 77.2090], 12);
L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 19,
  attribution: "&copy; OpenStreetMap contributors"
}).addTo(reportMap);

let reportMarker;
const latitudeInput = document.querySelector("#latitude");
const longitudeInput = document.querySelector("#longitude");
const message = document.querySelector("#message");
const suggestionMessage = document.querySelector("#suggestion-message");
const suggestionButton = document.querySelector("#suggest-button");
const applySuggestionButton = document.querySelector("#apply-suggestion");
const categoryInput = document.querySelector('[name="category"]');
const descriptionInput = document.querySelector('[name="description"]');
let intakeSuggestion;

function clearIntakeSuggestion() {
  intakeSuggestion = undefined;
  applySuggestionButton.hidden = true;
}

descriptionInput.addEventListener("input", clearIntakeSuggestion);

const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
const voiceControls = document.querySelector("#voice-controls");
const voiceButton = document.querySelector("#voice-button");
if (SpeechRecognition) {
  voiceControls.hidden = false;
  voiceButton.addEventListener("click", () => {
    const recognition = new SpeechRecognition();
    recognition.lang = document.querySelector("#voice-language").value;
    recognition.continuous = false;
    recognition.interimResults = false;
    voiceButton.disabled = true;
    suggestionMessage.textContent = "Listening… / सुन रहा है…";
    recognition.onresult = event => {
      const transcript = event.results[0][0].transcript;
      descriptionInput.value = descriptionInput.value
        ? descriptionInput.value + " " + transcript
        : transcript;
      clearIntakeSuggestion();
      suggestionMessage.textContent = "Voice added to description. / आवाज़ विवरण में जोड़ी गई।";
    };
    recognition.onerror = () => {
      suggestionMessage.textContent = "Voice input failed. Please type your report. / आवाज़ इनपुट विफल हुआ।";
    };
    recognition.onend = () => {
      voiceButton.disabled = false;
    };
    recognition.start();
  });
}

suggestionButton.addEventListener("click", async () => {
  const description = descriptionInput.value.trim();
  if (!description) {
    clearIntakeSuggestion();
    suggestionMessage.textContent = "Add a description first. / पहले समस्या का विवरण लिखें।";
    return;
  }
  clearIntakeSuggestion();
  suggestionButton.disabled = true;
  suggestionMessage.textContent = "Getting AI suggestion… / AI सुझाव लिया जा रहा है…";
  try {
    const response = await fetch("/reports/suggest", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ description })
    });
    const result = await response.json();
    if (!response.ok) {
      suggestionMessage.textContent = result.detail || "Suggestion unavailable. / सुझाव उपलब्ध नहीं है।";
      return;
    }
    intakeSuggestion = result;
    const categoryLabel = result.category.replaceAll("_", " ");
    suggestionMessage.textContent =
      "AI suggests " + categoryLabel + " / " + result.severity +
      " severity. You can change the category. / श्रेणी बदल सकते हैं।";
    applySuggestionButton.hidden = false;
  } catch {
    suggestionMessage.textContent = "Suggestion unavailable. / सुझाव उपलब्ध नहीं है।";
  } finally {
    suggestionButton.disabled = false;
  }
});

applySuggestionButton.addEventListener("click", () => {
  if (intakeSuggestion) categoryInput.value = intakeSuggestion.category;
});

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
  const form = event.currentTarget;
  if (!latitudeInput.value || !longitudeInput.value) {
    message.textContent = "Choose a location using the button or by tapping the map.";
    return;
  }
  const submitButton = document.querySelector("#submit-button");
  submitButton.disabled = true;
  message.textContent = "Submitting your report…";
  let response;
  try {
    try {
      response = await fetch("/reports/submit", {
        method: "POST",
        body: new FormData(form)
      });
    } catch (error) {
      console.error("Report submission request failed before receiving a response:", error);
      message.textContent = "Could not reach the portal. Check your connection and try again.";
      return;
    }

    let data;
    try {
      data = await response.json();
    } catch (error) {
      console.error("Could not parse the report submission response:", error);
      message.textContent =
        `The portal returned an unreadable response (HTTP ${response.status}). ` +
        "Your report may have been received; check before retrying.";
      return;
    }

    if (!data || typeof data !== "object") {
      message.textContent =
        `The portal returned invalid data (HTTP ${response.status}). ` +
        "Your report may have been received; check before retrying.";
      return;
    }

    if (!response.ok) {
      const detail = typeof data.detail === "string"
        ? data.detail.trim()
        : Array.isArray(data.detail)
          ? data.detail.map(item => item && item.msg).filter(Boolean).join("; ")
          : "";
      message.textContent = detail
        ? `Submission failed: ${detail}`
        : `Submission failed (HTTP ${response.status}).`;
      return;
    }
    if (typeof data.tracking_token !== "string" || !data.tracking_token) {
      message.textContent =
        "The portal accepted the request but did not return a tracking token. " +
        "Contact support before submitting again.";
      return;
    }

    const suggestion = data.suggested_category
      ? " AI category: " + data.suggested_category + " / severity: " + data.severity + "."
      : "";
    message.textContent = (data.needs_review
      ? "Report received and queued for review. / शिकायत समीक्षा के लिए भेजी गई। "
      : "Report received. / शिकायत प्राप्त हुई। ") +
      "Tracking token / ट्रैकिंग टोकन: " + data.tracking_token + "." + suggestion;
    form.reset();
    latitudeInput.value = "";
    longitudeInput.value = "";
    if (reportMarker) {
      reportMap.removeLayer(reportMarker);
      reportMarker = null;
    }
  } catch (error) {
    console.error("Could not process the report submission response:", error);
    message.textContent =
      `The portal responded (HTTP ${response.status}), but the result could not be processed. ` +
      "Your report may have been received; check before retrying.";
  } finally {
    submitButton.disabled = false;
  }
});
