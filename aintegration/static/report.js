const reportMap = L.map("map").setView([28.6139, 77.2090], 12);
L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 19,
  attribution: "&copy; OpenStreetMap contributors"
}).addTo(reportMap);

let reportMarker;
let previewUrl;
let currentStep = 0;
const latitudeInput = document.querySelector("#latitude");
const longitudeInput = document.querySelector("#longitude");
const message = document.querySelector("#message");
const locationMessage = document.querySelector("#location-message");
const intakeMessage = document.querySelector("#intake-message");
const categoryField = document.querySelector("#category-field");
const categoryInput = document.querySelector('[name="category"]');
const descriptionInput = document.querySelector('[name="description"]');
const photoInput = document.querySelector("#report-photo");
const photoPreview = document.querySelector("#photo-preview");
const photoPreviewWrap = document.querySelector("#photo-preview-wrap");
const summaryCard = document.querySelector("#submission-summary");
const declinedCard = document.querySelector("#declined-card");
const submitButton = document.querySelector("#submit-button");
const waitState = document.querySelector("#submission-wait");
const waitText = document.querySelector("#submission-wait-text");
const stepPanels = [...document.querySelectorAll("[data-report-step]")];
const stepIndicators = [...document.querySelectorAll("[data-step-indicator]")];
const progressFill = document.querySelector("#step-progress-fill");
const progressBar = document.querySelector(".step-progress");
const formSubmit = document.querySelector("#form-submit");
const continueButton = document.querySelector("#report-continue");
const backButton = document.querySelector("#report-back");

const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
const voiceControls = document.querySelector("#voice-controls");
const voiceButton = document.querySelector("#voice-button");

function showStep(step) {
  currentStep = step;
  stepPanels.forEach((panel, index) => {
    panel.hidden = index !== step;
  });
  stepIndicators.forEach((indicator, index) => {
    indicator.classList.toggle("is-current", index === step);
    indicator.classList.toggle("is-complete", index < step);
    if (index === step) indicator.setAttribute("aria-current", "step");
    else indicator.removeAttribute("aria-current");
  });
  progressBar.setAttribute("aria-valuenow", String(step + 1));
  progressFill.style.width = `${((step + 1) / stepPanels.length) * 100}%`;
  backButton.hidden = step === 0;
  continueButton.hidden = step === stepPanels.length - 1;
  formSubmit.hidden = step !== stepPanels.length - 1;
  if (step === 2) {
    requestAnimationFrame(() => reportMap.invalidateSize());
  }
}

function validateCurrentStep() {
  if (currentStep === 0 && !descriptionInput.value.trim()) {
    window.portalSetText(intakeMessage, "Description is required");
    descriptionInput.focus();
    return false;
  }
  if (currentStep === 0 && !categoryInput.disabled && !categoryInput.value) {
    window.portalSetText(intakeMessage, "This field is required.");
    categoryInput.focus();
    return false;
  }
  if (currentStep === 1) {
    const file = photoInput.files[0];
    if (!file || !["image/jpeg", "image/png", "image/webp"].includes(file.type)) {
      window.portalSetText(message, "Add a supported image before continuing.");
      photoInput.focus();
      return false;
    }
  }
  if (currentStep === 2 && (!latitudeInput.value || !longitudeInput.value)) {
    window.portalSetText(
      locationMessage,
      "Choose a location using the button or by tapping the map."
    );
    return false;
  }
  return true;
}

continueButton.addEventListener("click", () => {
  if (validateCurrentStep()) showStep(Math.min(currentStep + 1, stepPanels.length - 1));
});

backButton.addEventListener("click", () => {
  showStep(Math.max(currentStep - 1, 0));
});

if (SpeechRecognition) {
  voiceControls.hidden = false;
  voiceButton.addEventListener("click", () => {
    const recognition = new SpeechRecognition();
    recognition.lang = document.querySelector("#voice-language").value;
    recognition.continuous = false;
    recognition.interimResults = false;
    voiceButton.disabled = true;
    window.portalSetText(intakeMessage, "Listening…");
    recognition.onresult = event => {
      const transcript = event.results[0][0].transcript;
      descriptionInput.value = descriptionInput.value
        ? descriptionInput.value + " " + transcript
        : transcript;
      window.portalSetText(intakeMessage, "Voice added to description.");
    };
    recognition.onerror = () => {
      window.portalSetText(intakeMessage, "Voice input failed. Please type your report.");
    };
    recognition.onend = () => {
      voiceButton.disabled = false;
    };
    recognition.start();
  });
}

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
  window.portalSetText(locationMessage, "Location added. You can move the pin if needed.");
}

reportMap.on("click", event => setPosition(event.latlng.lat, event.latlng.lng));

document.querySelector("#location-button").addEventListener("click", () => {
  if (!navigator.geolocation) {
    window.portalSetText(locationMessage, "Location is unavailable. Tap the map to place the pin.");
    return;
  }
  window.portalSetText(locationMessage, "Finding your location…");
  navigator.geolocation.getCurrentPosition(
    position => {
      setPosition(position.coords.latitude, position.coords.longitude);
      reportMap.setView([position.coords.latitude, position.coords.longitude], 16);
    },
    () => {
      window.portalSetText(
        locationMessage,
        "Location permission was not granted. Tap the map to place the pin."
      );
    },
    { enableHighAccuracy: true, timeout: 10000 }
  );
});

photoInput.addEventListener("change", () => {
  const file = photoInput.files[0];
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  previewUrl = file ? URL.createObjectURL(file) : null;
  photoPreviewWrap.hidden = !previewUrl;
  if (previewUrl) photoPreview.src = previewUrl;
  declinedCard.hidden = true;
  message.textContent = "";
});

document.querySelector("#choose-another-photo").addEventListener("click", () => {
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  previewUrl = null;
  photoInput.value = "";
  photoPreview.removeAttribute("src");
  photoPreviewWrap.hidden = true;
  declinedCard.hidden = true;
  message.textContent = "";
  showStep(1);
  photoInput.focus();
});

function categoryLabel(category) {
  const labels = {
    pothole: "Pothole",
    streetlight: "Streetlight",
    garbage: "Garbage",
    water: "Water",
    fallen_tree: "Fallen tree",
    traffic: "Traffic",
    other: "Other"
  };
  return labels[category] || category || "Other";
}

function renderSummary(data) {
  const translation = data.english_translation || descriptionInput.value.trim();
  window.portalSetText(
    document.querySelector("#summary-translation"),
    data.translation_status === "translated"
      ? translation
      : "Translation needs review: {text}",
    data.translation_status === "translated" ? {} : { text: translation }
  );
  window.portalSetText(
    document.querySelector("#summary-category"),
    categoryLabel(data.category)
  );
  const summarySeverity = document.querySelector("#summary-severity");
  summarySeverity.className = "status-badge" + (data.severity ? ` status-${data.severity}` : "");
  window.portalSetText(
    summarySeverity,
    data.severity ? data.severity[0].toUpperCase() + data.severity.slice(1) : "Pending review"
  );
  const reportCount = Number.isInteger(data.cluster_size) ? data.cluster_size : "Unknown";
  const summaryCluster = document.querySelector("#summary-cluster");
  summaryCluster.className = "status-badge status-" +
    (data.cluster_status === "joined" ? "joined" : "open");
  window.portalSetText(
    summaryCluster,
    data.cluster_status === "joined"
      ? "Joined existing cluster · {count} reports"
      : "New cluster · {count} reports",
    { count: reportCount }
  );
  const photoStatus = data.photo_status === "verified"
    ? "Verified: {reason}"
    : "Photo needs review: {reason}";
  const summaryPhoto = document.querySelector("#summary-photo");
  summaryPhoto.className = "status-badge " +
    (data.photo_status === "verified" ? "status-closed" : "status-needs_review");
  window.portalSetText(
    summaryPhoto,
    data.photo_reason ? photoStatus : data.photo_status === "verified" ? "Verified" : "Photo needs review",
    data.photo_reason ? { reason: data.photo_reason } : {}
  );
  window.portalSetText(
    document.querySelector("#summary-status"),
    data.needs_review ? "Needs review" : "Received"
  );
  summaryCard.hidden = false;
  declinedCard.hidden = true;
  document.querySelector("#report-form").hidden = true;
}

document.querySelector("#copy-token").addEventListener("click", async () => {
  const token = document.querySelector("#summary-token").textContent;
  try {
    await navigator.clipboard.writeText(token);
    window.portalSetText(message, "Token copied.");
  } catch {
    window.portalSetText(message, "Could not copy token. Select and copy it manually.");
  }
});

document.querySelector("#report-form").addEventListener("submit", async event => {
  event.preventDefault();
  const form = event.currentTarget;
  if (!validateCurrentStep()) return;

  let formData;
  try {
    formData = new FormData(form);
  } catch (error) {
    console.error("Could not prepare the report submission:", error);
    window.portalSetText(message, "Could not prepare the report. Check the form and attached photo.");
    return;
  }

  submitButton.disabled = true;
  waitState.hidden = false;
  window.portalSetText(waitText, "Checking your report…");
  message.textContent = "";
  declinedCard.hidden = true;
  const progressTimer = setTimeout(() => {
    window.portalSetText(
      waitText,
      "Still working. Please keep this page open while the portal finishes its checks."
    );
  }, 8000);
  let response;
  try {
    try {
      response = await fetch("/reports/submit", {
        method: "POST",
        body: formData
      });
    } catch (error) {
      console.error("Report submission request failed before receiving a response:", error);
      window.portalSetText(
        message,
        "Could not reach the portal. Check your connection and try again."
      );
      return;
    }

    let data;
    try {
      data = await response.json();
    } catch (error) {
      console.error("Could not parse the report submission response:", error);
      window.portalSetText(
        message,
        "The portal returned an unreadable response (HTTP {status}). Your report may have been received; check before retrying.",
        { status: response.status }
      );
      return;
    }

    if (!data || typeof data !== "object") {
      window.portalSetText(
        message,
        "The portal returned invalid data (HTTP {status}). Your report may have been received; check before retrying.",
        { status: response.status }
      );
      return;
    }

    if (!response.ok) {
      const detail = data.detail;
      const detailMessage = typeof detail === "string"
        ? detail.trim()
        : detail && typeof detail.message === "string"
          ? detail.message
          : Array.isArray(detail)
            ? detail.map(item => item && item.msg).filter(Boolean).join("; ")
            : "";
      if (detail && detail.code === "category_required") {
        categoryField.hidden = false;
        categoryInput.disabled = false;
        window.portalSetText(
          intakeMessage,
          detailMessage || "AI could not determine the category. Choose one to continue."
        );
        window.portalSetText(message, "");
        showStep(0);
        categoryInput.focus();
        return;
      }
      if (detail && detail.code === "photo_unrelated") {
        window.portalSetText(document.querySelector("#declined-reason"), detailMessage);
        declinedCard.hidden = false;
        window.portalSetText(message, "");
        return;
      }
      window.portalSetText(
        message,
        detailMessage
          ? "Submission failed: {detail}"
          : "Submission failed (HTTP {status}).",
        detailMessage ? { detail: detailMessage } : { status: response.status }
      );
      return;
    }
    if (typeof data.tracking_token !== "string" || !data.tracking_token) {
      window.portalSetText(
        message,
        "The portal accepted the request but did not return a tracking token. Contact support before submitting again."
      );
      return;
    }

    document.querySelector("#summary-token").textContent = data.tracking_token;
    renderSummary(data);
  } catch (error) {
    console.error("Could not process the report submission response:", error);
    window.portalSetText(
      message,
      "The portal responded (HTTP {status}), but the result could not be processed. Your report may have been received; check before retrying.",
      { status: response.status }
    );
  } finally {
    clearTimeout(progressTimer);
    waitState.hidden = true;
    submitButton.disabled = false;
  }
});

showStep(0);
