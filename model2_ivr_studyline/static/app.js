(function () {
  // =========================================================================
  // 1. PWA INSTALLATION & SERVICE WORKER
  // =========================================================================
  let deferredInstallPrompt = null;
  let currentPlaybackRate = 1.0;
  const isAuthenticated = document.body?.dataset?.authenticated === "true";
  let activeLectureId = document.body?.dataset?.activeLectureId
    ? parseInt(document.body.dataset.activeLectureId, 10)
    : null;

  if ("serviceWorker" in navigator) {
    window.addEventListener("load", () => {
      navigator.serviceWorker.register("/sw.js").catch((err) => {
        console.warn("[Sight One PWA] SW warning:", err);
      });
    });
  }

  const installBtn = document.getElementById("installAppBtn");
  const iosHint = document.getElementById("iosInstallHint");

  window.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault();
    deferredInstallPrompt = e;
    installBtn?.classList.remove("hidden");
  });

  installBtn?.addEventListener("click", async () => {
    if (!deferredInstallPrompt) return;
    deferredInstallPrompt.prompt();
    const { outcome } = await deferredInstallPrompt.userChoice;
    deferredInstallPrompt = null;
    if (outcome === "accepted") installBtn.classList.add("hidden");
  });

  const isIos = /iphone|ipad|ipod/i.test(navigator.userAgent);
  const isStandalone = window.matchMedia("(display-mode: standalone)").matches || window.navigator.standalone;
  if (isIos && !isStandalone) iosHint?.classList.remove("hidden");

  // =========================================================================
  // 2. ACCESSIBILITY THEME & MULTI-PAGE SIDEBAR NAVIGATION
  // =========================================================================
  const contrastBtn = document.getElementById("contrastToggleBtn");
  const contrastLabel = document.getElementById("contrastToggleLabel");
  if (localStorage.getItem("sightOneHighContrast") === "true") {
    document.body.classList.add("high-contrast");
  }

  function updateContrastLabel() {
    const labelText = document.body.classList.contains("high-contrast")
      ? "Standard Theme"
      : "High Contrast";
    if (contrastLabel) {
      contrastLabel.textContent = labelText;
    } else if (contrastBtn) {
      contrastBtn.textContent = labelText;
    }
  }
  updateContrastLabel();

  contrastBtn?.addEventListener("click", () => {
    document.body.classList.toggle("high-contrast");
    localStorage.setItem("sightOneHighContrast", String(document.body.classList.contains("high-contrast")));
    updateContrastLabel();
  });

  const appSidebar = document.getElementById("appSidebar");
  const sidebarBackdrop = document.getElementById("sidebarBackdrop");
  const openSidebarBtn = document.getElementById("openSidebarBtn");
  const closeSidebarBtn = document.getElementById("closeSidebarBtn");

  const PAGE_ROUTES = {
    dashboard: "/",
    studio: "/studio",
    library: "/library",
    notes: "/notes",
    practice: "/practice",
    voice: "/voice-controls"
  };

  function isMobileViewport() {
    return window.innerWidth <= 960;
  }

  function closeMobileSidebar() {
    appSidebar?.classList.remove("open");
    sidebarBackdrop?.classList.remove("open");
  }

  openSidebarBtn?.addEventListener("click", () => {
    appSidebar?.classList.add("open");
    sidebarBackdrop?.classList.add("open");
  });
  closeSidebarBtn?.addEventListener("click", closeMobileSidebar);
  sidebarBackdrop?.addEventListener("click", closeMobileSidebar);

  function switchAppPage(pageName, pushHistory = true) {
    const target = PAGE_ROUTES[pageName] ? pageName : "dashboard";
    document.querySelectorAll(".app-page").forEach((sec) => {
      sec.classList.toggle("active", sec.dataset.page === target);
    });
    document.querySelectorAll("[data-page-nav]").forEach((btn) => {
      btn.classList.toggle("active", btn.getAttribute("data-page-nav") === target);
    });
    closeMobileSidebar();
    window.scrollTo({ top: 0, behavior: "smooth" });
    if (pushHistory && window.history && window.history.pushState) {
      const nextPath = PAGE_ROUTES[target];
      if (window.location.pathname !== nextPath) {
        try {
          window.history.pushState({ page: target }, "", nextPath);
        } catch (e) {}
      }
    }
  }

  window.addEventListener("popstate", (ev) => {
    const p = ev.state?.page;
    if (p && PAGE_ROUTES[p]) {
      switchAppPage(p, false);
      return;
    }
    const path = window.location.pathname;
    const matched = Object.entries(PAGE_ROUTES).find(([, route]) => route === path);
    switchAppPage(matched ? matched[0] : "dashboard", false);
  });

  document.querySelectorAll("[data-page-nav]").forEach((el) => {
    el.addEventListener("click", (e) => {
      if (el.tagName === "A") e.preventDefault();
      const targetPage = el.getAttribute("data-page-nav") || "dashboard";
      switchAppPage(targetPage, true);
    });
  });

  function setMobileSection(which) {
    switchAppPage(which === "student" ? "notes" : "studio", false);
  }

  // =========================================================================
  // 3. EARCONS & SPEECH SYNTHESIS (BLIND FEEDBACK)
  // =========================================================================
  let isSpeakingFeedback = false;

  function playEarcon(type) {
    try {
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (!AudioCtx) return;
      const ctx = new AudioCtx();
      const now = ctx.currentTime;

      function tone(freq, startOffset, duration, waveType, vol) {
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = waveType || "sine";
        osc.frequency.setValueAtTime(freq, now + startOffset);
        gain.gain.setValueAtTime(vol || 0.2, now + startOffset);
        gain.gain.exponentialRampToValueAtTime(0.001, now + startOffset + duration);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(now + startOffset);
        osc.stop(now + startOffset + duration + 0.02);
      }

      if (type === "start") {
        tone(440, 0.0, 0.12, "sine", 0.22);
        tone(880, 0.14, 0.18, "sine", 0.25);
      } else if (type === "stop") {
        tone(880, 0.0, 0.12, "sine", 0.25);
        tone(440, 0.14, 0.20, "sine", 0.22);
      } else if (type === "snap") {
        tone(1200, 0.0, 0.05, "sine", 0.15);
      } else if (type === "success") {
        tone(523.25, 0.0, 0.11, "triangle", 0.22);
        tone(659.25, 0.12, 0.11, "triangle", 0.22);
        tone(783.99, 0.24, 0.26, "triangle", 0.26);
      } else if (type === "error") {
        tone(180, 0.0, 0.25, "sawtooth", 0.18);
      }
    } catch (e) {}
  }

  function speak(text) {
    if (!("speechSynthesis" in window) || !text) return;
    try {
      window.speechSynthesis.cancel();
      const utter = new SpeechSynthesisUtterance(text);
      utter.rate = 1.08;
      utter.lang = "en-US";
      isSpeakingFeedback = true;
      utter.onend = () => { setTimeout(() => { isSpeakingFeedback = false; }, 450); };
      utter.onerror = () => { isSpeakingFeedback = false; };
      window.speechSynthesis.speak(utter);
    } catch (e) {
      isSpeakingFeedback = false;
    }
  }

  function speakSequence(parts, rate = 1.05) {
    if (!("speechSynthesis" in window) || !Array.isArray(parts) || parts.length === 0) return;
    try {
      window.speechSynthesis.cancel();
      const cleanParts = parts.map((p) => String(p || "").trim()).filter(Boolean);
      if (cleanParts.length === 0) return;
      isSpeakingFeedback = true;
      cleanParts.forEach((txt, idx) => {
        const utter = new SpeechSynthesisUtterance(txt);
        utter.rate = rate;
        utter.lang = "en-US";
        if (idx === cleanParts.length - 1) {
          utter.onend = () => { setTimeout(() => { isSpeakingFeedback = false; }, 450); };
          utter.onerror = () => { isSpeakingFeedback = false; };
        }
        window.speechSynthesis.speak(utter);
      });
    } catch (e) {
      isSpeakingFeedback = false;
    }
  }

  // =========================================================================
  // 4. LIVE CAMERA + MIC STUDIO (getUserMedia + MediaRecorder + Auto-Capture)
  // =========================================================================
  const liveVideo = document.getElementById("liveCameraVideo");
  const camPlaceholder = document.getElementById("cameraPlaceholder");
  const captureCanvas = document.getElementById("captureCanvas");
  const recBanner = document.getElementById("studioRecBanner");
  const recStatusText = document.getElementById("studioRecStatusText");
  const recMetrics = document.getElementById("studioRecMetrics");

  const startLiveBtn = document.getElementById("startLiveBtn");
  const snapBoardBtn = document.getElementById("snapBoardBtn");
  const stopLiveBtn = document.getElementById("stopLiveBtn");
  const flipCameraBtn = document.getElementById("flipCameraBtn");
  const previewCameraBtn = document.getElementById("previewCameraBtn");
  const autoCaptureToggle = document.getElementById("autoCaptureToggle");
  const autoCaptureInterval = document.getElementById("autoCaptureInterval");

  const capturedGallerySection = document.getElementById("capturedGallerySection");
  const capturedCountLabel = document.getElementById("capturedCountLabel");
  const capturedThumbs = document.getElementById("capturedThumbs");
  const clearSnapsBtn = document.getElementById("clearSnapsBtn");

  const statusAlert = document.getElementById("uploadStatusAlert");
  const liveRetryBox = document.getElementById("liveRetryBox");
  const retryLiveUploadBtn = document.getElementById("retryLiveUploadBtn");

  let mediaStream = null;
  let audioRecorder = null;
  let audioChunks = [];
  let audioExt = "webm";
  let audioMime = "audio/webm";
  let capturedSnapshots = []; // Array of { blob, url }
  let isRecording = false;
  let recStartTime = 0;
  let recTimerHandle = null;
  let autoCaptureHandle = null;
  let facingMode = "environment"; // Rear camera default on phones
  let pendingLivePayload = null;  // Safety buffer on network/503 error

  function formatDuration(sec) {
    const m = String(Math.floor(sec / 60)).padStart(2, "0");
    const s = String(sec % 60).padStart(2, "0");
    return `${m}:${s}`;
  }

  function updateMetricsUI() {
    const elapsed = isRecording ? Math.floor((Date.now() - recStartTime) / 1000) : 0;
    if (recMetrics) {
      recMetrics.textContent = `${formatDuration(elapsed)} • ${capturedSnapshots.length} Snaps`;
    }
  }

  function renderCapturedGallery() {
    if (!capturedGallerySection || !capturedThumbs || !capturedCountLabel) return;
    capturedCountLabel.textContent = `Captured Board Snapshots (${capturedSnapshots.length})`;
    if (capturedSnapshots.length === 0) {
      capturedGallerySection.classList.add("hidden");
      capturedThumbs.innerHTML = "";
    } else {
      capturedGallerySection.classList.remove("hidden");
      capturedThumbs.innerHTML = capturedSnapshots
        .map((item, idx) => `<img src="${item.url}" alt="Board snapshot ${idx + 1}" />`)
        .join("");
    }
    updateMetricsUI();
  }

  clearSnapsBtn?.addEventListener("click", () => {
    capturedSnapshots.forEach((s) => URL.revokeObjectURL(s.url));
    capturedSnapshots = [];
    renderCapturedGallery();
  });

  async function openLiveStreams(needAudio) {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      throw new Error("Camera/Microphone requires HTTPS or localhost.");
    }

    // Stop previous stream if reopening
    stopMediaStreams();

    try {
      mediaStream = await navigator.mediaDevices.getUserMedia({
        video: {
          facingMode: { ideal: facingMode },
          width: { ideal: 1280 },
          height: { ideal: 720 }
        },
        audio: needAudio
          ? { echoCancellation: true, noiseSuppression: true, autoGainControl: true }
          : false
      });
    } catch (camErr) {
      console.warn("[Sight One Camera] Video+Audio failed, trying audio-only fallback:", camErr);
      if (!needAudio) throw camErr;
      // Graceful fallback: mic-only if phone/laptop has no camera or video denied
      mediaStream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true }
      });
    }

    const hasVideo = mediaStream.getVideoTracks().length > 0;
    if (hasVideo && liveVideo) {
      liveVideo.srcObject = mediaStream;
      liveVideo.classList.add("active");
      camPlaceholder?.classList.add("hidden");
      try { await liveVideo.play(); } catch (e) {}
    } else {
      liveVideo?.classList.remove("active");
      if (camPlaceholder) {
        camPlaceholder.textContent = "Microphone active (Audio-only mode — camera not available)";
        camPlaceholder.classList.remove("hidden");
      }
    }
    return mediaStream;
  }

  function stopMediaStreams() {
    if (mediaStream) {
      mediaStream.getTracks().forEach((t) => {
        try { t.stop(); } catch (e) {}
      });
      mediaStream = null;
    }
    if (liveVideo) {
      liveVideo.srcObject = null;
      liveVideo.classList.remove("active");
    }
    camPlaceholder?.classList.remove("hidden");
  }

  function captureBoardSnapshotAsync(announce) {
    return new Promise((resolve) => {
      if (!liveVideo || !captureCanvas || !mediaStream || mediaStream.getVideoTracks().length === 0) {
        if (announce) speak("Camera preview is not active.");
        resolve(false);
        return;
      }
      if (liveVideo.videoWidth === 0 || liveVideo.videoHeight === 0) {
        resolve(false);
        return;
      }

      const ctx = captureCanvas.getContext("2d");
      captureCanvas.width = 800;
      captureCanvas.height = 600;
      ctx.drawImage(liveVideo, 0, 0, 800, 600);

      captureCanvas.toBlob((blob) => {
        if (!blob) {
          resolve(false);
          return;
        }
        const url = URL.createObjectURL(blob);
        capturedSnapshots.push({ blob, url });
        renderCapturedGallery();
        playEarcon("snap");
        if (announce) speak("Board captured");
        resolve(true);
      }, "image/jpeg", 0.72);
    });
  }

  function captureBoardSnapshot(announce) {
    if (!liveVideo || !captureCanvas || !mediaStream || mediaStream.getVideoTracks().length === 0) {
      if (announce) speak("Camera preview is not active.");
      return false;
    }
    if (liveVideo.videoWidth === 0 || liveVideo.videoHeight === 0) {
      return false;
    }
    captureBoardSnapshotAsync(announce);
    return true;
  }

  function getSupportedAudioMime() {
    const candidates = [
      { mime: "audio/webm;codecs=opus", ext: "webm" },
      { mime: "audio/webm", ext: "webm" },
      { mime: "audio/mp4", ext: "m4a" },
      { mime: "audio/ogg;codecs=opus", ext: "ogg" }
    ];
    if (typeof MediaRecorder === "undefined" || !MediaRecorder.isTypeSupported) {
      return { mime: "", ext: "webm" };
    }
    for (const c of candidates) {
      if (MediaRecorder.isTypeSupported(c.mime)) return c;
    }
    return { mime: "", ext: "webm" };
  }

  function startAutoCaptureTimer() {
    stopAutoCaptureTimer();
    if (!autoCaptureToggle?.checked) return;
    const secs = parseInt(autoCaptureInterval?.value || "15", 10);
    // Snap initial frame after camera exposure settles (matches recorders.py)
    setTimeout(() => {
      if (isRecording && autoCaptureToggle?.checked) {
        captureBoardSnapshot(false);
      }
    }, 1200);
    autoCaptureHandle = setInterval(() => {
      if (isRecording && autoCaptureToggle?.checked) {
        captureBoardSnapshot(false);
      }
    }, secs * 1000);
  }

  function stopAutoCaptureTimer() {
    if (autoCaptureHandle) {
      clearInterval(autoCaptureHandle);
      autoCaptureHandle = null;
    }
  }

  previewCameraBtn?.addEventListener("click", async () => {
    try {
      await openLiveStreams(false);
      snapBoardBtn.disabled = false;
      speak("Camera preview active");
    } catch (err) {
      statusAlert.className = "alert alert-error";
      statusAlert.textContent = `⚠️ Could not open camera: ${err.message}`;
      statusAlert.classList.remove("hidden");
    }
  });

  flipCameraBtn?.addEventListener("click", async () => {
    facingMode = facingMode === "environment" ? "user" : "environment";
    if (mediaStream && !isRecording) {
      await openLiveStreams(false);
    } else if (isRecording) {
      // Switch only video track while keeping audio recording uninterrupted!
      try {
        const newVidStream = await navigator.mediaDevices.getUserMedia({
          video: { facingMode: { exact: facingMode }, width: { ideal: 1280 }, height: { ideal: 720 } }
        });
        const newTrack = newVidStream.getVideoTracks()[0];
        if (newTrack && mediaStream) {
          mediaStream.getVideoTracks().forEach((t) => {
            mediaStream.removeTrack(t);
            t.stop();
          });
          mediaStream.addTrack(newTrack);
          liveVideo.srcObject = mediaStream;
        }
      } catch (e) {
        console.warn("Camera flip failed:", e);
      }
    }
  });

  snapBoardBtn?.addEventListener("click", () => captureBoardSnapshot(true));

  async function startLiveRecording(fromVoice) {
    if (isRecording) {
      if (fromVoice) speak("Recording is already active");
      return;
    }

    liveRetryBox?.classList.add("hidden");
    statusAlert?.classList.add("hidden");

    try {
      const stream = await openLiveStreams(true);
      const audioTracks = stream.getAudioTracks();
      if (audioTracks.length === 0) {
        throw new Error("Microphone permission was not granted.");
      }

      // Reset session buffers
      capturedSnapshots.forEach((s) => URL.revokeObjectURL(s.url));
      capturedSnapshots = [];
      renderCapturedGallery();
      audioChunks = [];

      const audioOnlyStream = new MediaStream(audioTracks);
      const chosen = getSupportedAudioMime();
      // Keep codec for MediaRecorder, but strip ';codecs=...' for clean Gemini upload MIME
      const recorderMime = chosen.mime || "";
      audioMime = (recorderMime || "audio/webm").split(";")[0].trim();
      audioExt = chosen.ext;

      audioRecorder = recorderMime
        ? new MediaRecorder(audioOnlyStream, { mimeType: recorderMime })
        : new MediaRecorder(audioOnlyStream);

      audioRecorder.ondataavailable = (ev) => {
        if (ev.data && ev.data.size > 0) audioChunks.push(ev.data);
      };

      audioRecorder.start(1000);
      isRecording = true;
      recStartTime = Date.now();

      if (recBanner) recBanner.className = "rec-banner rec-active";
      if (recStatusText) recStatusText.textContent = "Recording Live — Speak and show board";
      startLiveBtn.disabled = true;
      snapBoardBtn.disabled = false;
      stopLiveBtn.disabled = false;

      recTimerHandle = setInterval(updateMetricsUI, 1000);
      startAutoCaptureTimer();

      playEarcon("start");
      speak("Recording started");
    } catch (err) {
      playEarcon("error");
      statusAlert.className = "alert alert-error";
      statusAlert.textContent = `Could not start live studio: ${err.message}`;
      statusAlert.classList.remove("hidden");
      speak("Could not start recording. Please allow microphone and camera access.");
    }
  }

  async function parseJsonResponse(response) {
    const rawText = await response.text();
    try {
      return JSON.parse(rawText);
    } catch (e) {
      const preview = rawText.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim().slice(0, 140);
      throw new Error(`Server returned HTTP ${response.status}${preview ? ": " + preview : ""}`);
    }
  }

  let isUploading = false;

  async function uploadPayloadToServer(audioBlob, snapsArray, extName, mimeType) {
    isUploading = true;
    statusAlert.className = "alert alert-info";
    statusAlert.textContent = "Processing lecture and updating Student View & IVR line...";
    statusAlert.classList.remove("hidden");
    liveRetryBox?.classList.add("hidden");

    const formData = new FormData();
    const titleHint = document.getElementById("lessonTitleInput")?.value?.trim();
    const modelChoice = document.getElementById("modelSelectInput")?.value || "gemini-3.5-flash-lite";
    if (titleHint) formData.append("lesson_title", titleHint);
    formData.append("model_name", modelChoice);
    const publishToggle = document.getElementById("publishToIvrToggle");
    const publishToIvr = isAuthenticated ? Boolean(publishToggle?.checked) : true;
    formData.append("publish_to_ivr", publishToIvr ? "true" : "false");
    formData.append("source_type", "live");
    formData.append("duration_sec", String(recStartTime ? Math.max(0, Math.floor((Date.now() - recStartTime) / 1000)) : 0));

    if (audioBlob && audioBlob.size > 0) {
      const cleanMime = (mimeType || "audio/webm").split(";")[0].trim();
      formData.append("audio", new File([audioBlob], `live_lecture.${extName}`, { type: cleanMime }));
    }
    snapsArray.forEach((snap, idx) => {
      formData.append("images", snap.blob, `board_snap_${String(idx + 1).padStart(3, "0")}.jpg`);
    });

    try {
      const response = await fetch("/upload", { method: "POST", body: formData, cache: "no-store" });
      const data = await parseJsonResponse(response);
      if (!response.ok || !data.success) {
        throw new Error(data.error || "Server processing error.");
      }

      pendingLivePayload = null;
      const savedId = data.saved_lecture?.id || null;
      refreshStudentView(data.lesson_data, data.version, savedId, data.media || null);
      if (isAuthenticated) refreshMyLectures(document.getElementById("librarySearchInput")?.value || "");

      playEarcon("success");
      speak(isAuthenticated && !data.published_to_ivr
        ? "Lecture saved to your personal Sight One account"
        : "Lecture is now live on Sight One");

      statusAlert.className = "alert alert-success";
      const destLabel = isAuthenticated && !data.published_to_ivr
        ? "Saved privately to your personal library."
        : "Published live to Sight One &amp; Phone IVR (Keys 1, 2, 3).";
      statusAlert.innerHTML =
        `<strong>${destLabel}</strong><br/>` +
        `Topic: <em>${escapeHtml(data.lesson_data?.lesson_title || "Class Lecture")}</em>`;

      activateTab("3");
      switchAppPage("library", true);
    } catch (err) {
      playEarcon("error");
      speak("Upload paused due to an error. Your recording is safely saved. Tap retry.");
      statusAlert.className = "alert alert-error";
      statusAlert.textContent = `Processing error: ${err.message}`;
      liveRetryBox?.classList.remove("hidden");
    } finally {
      isUploading = false;
    }
  }

  async function stopLiveRecordingAndPublish() {
    if (!isRecording) return;
    isRecording = false;
    stopAutoCaptureTimer();
    if (recTimerHandle) {
      clearInterval(recTimerHandle);
      recTimerHandle = null;
    }

    // Grab final board frame cleanly before closing camera stream
    if (capturedSnapshots.length === 0) {
      await captureBoardSnapshotAsync(false);
    }

    if (recBanner) recBanner.className = "rec-banner rec-standby";
    if (recStatusText) recStatusText.textContent = "Uploading — Sending to Sight One server...";
    startLiveBtn.disabled = false;
    snapBoardBtn.disabled = true;
    stopLiveBtn.disabled = true;

    playEarcon("stop");
    speak("Processing lecture, please wait");

    const finishedAudioBlob = await new Promise((resolve) => {
      if (!audioRecorder || audioRecorder.state === "inactive") {
        resolve(new Blob(audioChunks, { type: audioMime }));
        return;
      }
      audioRecorder.onstop = () => {
        resolve(new Blob(audioChunks, { type: audioMime }));
      };
      try { audioRecorder.stop(); } catch (e) { resolve(new Blob(audioChunks, { type: audioMime })); }
    });

    stopMediaStreams();

    // Preserve in memory safety buffer in case network or Gemini 503 fails
    pendingLivePayload = {
      audioBlob: finishedAudioBlob,
      snapshots: [...capturedSnapshots],
      ext: audioExt,
      mime: audioMime
    };

    if (recStatusText) recStatusText.textContent = "Standby — Ready to record";
    await uploadPayloadToServer(
      pendingLivePayload.audioBlob,
      pendingLivePayload.snapshots,
      pendingLivePayload.ext,
      pendingLivePayload.mime
    );
  }

  startLiveBtn?.addEventListener("click", () => startLiveRecording(false));
  stopLiveBtn?.addEventListener("click", () => stopLiveRecordingAndPublish());
  retryLiveUploadBtn?.addEventListener("click", () => {
    if (pendingLivePayload) {
      speak("Retrying upload now");
      uploadPayloadToServer(
        pendingLivePayload.audioBlob,
        pendingLivePayload.snapshots,
        pendingLivePayload.ext,
        pendingLivePayload.mime
      );
    }
  });

  // =========================================================================
  // 5. CONTINUOUS BROWSER VOICE RECOGNITION (MATCHING MODEL 1 COMMANDS)
  // =========================================================================
  const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  const voiceBadge = document.getElementById("voiceStatusBadge");
  const voiceBox = document.getElementById("voiceTranscriptBox");
  const toggleVoiceBtn = document.getElementById("toggleVoiceBtn");
  const readCommandsBtn = document.getElementById("readCommandsBtn");
  const wakeWordOnlyCheckbox = document.getElementById("wakeWordOnlyCheckbox");
  const voiceMiniPill = document.getElementById("voiceMiniPill");
  const voiceMiniText = document.getElementById("voiceMiniText");

  voiceMiniPill?.addEventListener("click", () => switchAppPage("voice", true));

  let recognition = null;
  let voiceListening = false;
  let voiceUserPaused = false;
  let voiceWaitingGesture = false;
  let requireWakeWord = false; // Allow direct "Start recording" OR "Sight One start recording"

  const WAKE_REGEX = /(?:^|\b)(?:hey\s+|ok\s+|okay\s+|hello\s+)?(?:sight\s*one|site\s*one|side\s*one|cite\s*one|sight\s*1|site\s*1|sightone|siteone|sign\s*one|sight\s*on|hey\s*sight|hey\s*site)(?:\s+app)?(?:\s+start\s+listening)?\b/i;

  function syncVoiceUI() {
    if (!voiceBadge || !toggleVoiceBtn) return;
    if (voiceUserPaused) {
      voiceBadge.className = "voice-badge voice-standby";
      voiceBadge.textContent = "Voice Paused";
      if (voiceMiniText) voiceMiniText.textContent = "Voice Paused";
      toggleVoiceBtn.className = "btn btn-voice paused";
      toggleVoiceBtn.textContent = "Resume Voice";
    } else if (voiceWaitingGesture) {
      voiceBadge.className = "voice-badge voice-standby";
      voiceBadge.textContent = "Tap anywhere once to enable voice";
      if (voiceMiniText) voiceMiniText.textContent = "Tap to Enable Voice";
      toggleVoiceBtn.className = "btn btn-voice paused";
      toggleVoiceBtn.textContent = "Enable Voice";
    } else if (voiceListening) {
      voiceBadge.className = "voice-badge voice-listening";
      voiceBadge.textContent = requireWakeWord
        ? 'Listening (Say "Sight One...")'
        : "Always Listening";
      if (voiceMiniText) voiceMiniText.textContent = requireWakeWord ? "Wake Word Active" : "Voice Listening";
      toggleVoiceBtn.className = "btn btn-voice";
      toggleVoiceBtn.textContent = "Pause Voice";
    } else {
      voiceBadge.className = "voice-badge voice-standby";
      voiceBadge.textContent = "Starting voice...";
      if (voiceMiniText) voiceMiniText.textContent = "Voice Ready";
    }
  }

  let isDictatingPractice = false;

  function handleVoicePhrase(raw) {
    if (!raw) return;
    const trimmed = raw.trim();
    const lower = trimmed.toLowerCase();

    // Always allow explicit stop-reading / silence commands even mid-playback
    if (
      lower.includes("stop audio") ||
      lower.includes("pause audio") ||
      lower.includes("stop reading") ||
      lower === "silence"
    ) {
      document.getElementById("stopSpeechBtn")?.click();
      return;
    }

    if (isSpeakingFeedback) return;

    if (isDictatingPractice) {
      isDictatingPractice = false;
      const customInp = document.getElementById("practiceCustomInput");
      const dictateBtn = document.getElementById("dictatePracticeBtn");
      if (customInp) customInp.value = trimmed;
      if (dictateBtn) dictateBtn.textContent = "Speak";
      if (voiceBox) voiceBox.textContent = `Practice request captured: "${trimmed}"`;
      speak("Captured practice request. Tap generate or say generate practice questions.");
      return;
    }

    const hasWake = WAKE_REGEX.test(lower);

    if (requireWakeWord && !hasWake) return;

    const cmd = hasWake ? lower.replace(WAKE_REGEX, " ").trim() : lower;
    if (voiceBox) voiceBox.textContent = `Heard: "${trimmed}"`;
    if (voiceMiniText) voiceMiniText.textContent = `Heard: "${trimmed.slice(0, 26)}"`;

    // Start recording / Start lecture
    if (
      cmd.includes("start recording") ||
      cmd.includes("start lecture") ||
      cmd.includes("start the lecture") ||
      cmd.includes("start the lec") ||
      cmd.includes("start class") ||
      cmd.includes("begin recording") ||
      cmd.includes("begin class")
    ) {
      switchAppPage("studio", true);
      startLiveRecording(true);
      return;
    }

    // Capture board / Take photo
    if (
      cmd.includes("capture board") ||
      cmd.includes("take photo") ||
      cmd.includes("snap board") ||
      cmd.includes("capture photo") ||
      cmd.includes("take snapshot") ||
      cmd.includes("take picture")
    ) {
      captureBoardSnapshot(true);
      return;
    }

    // Stop recording / Finish lecture -> automatically uploads to /upload
    if (
      cmd.includes("stop recording") ||
      cmd.includes("finish lecture") ||
      cmd.includes("stop lecture") ||
      cmd.includes("stop the lecture") ||
      cmd.includes("stop the lec") ||
      cmd.includes("end class") ||
      cmd.includes("finish class") ||
      cmd.includes("publish lecture")
    ) {
      if (isRecording) {
        stopLiveRecordingAndPublish();
      } else {
        speak("No recording is currently active.");
      }
      return;
    }

    // Ignore playback/navigation voice triggers mid-recording so lecture speech doesn't fire them
    if (isRecording) return;

    // Hands-free Sidebar Page Navigation commands
    if (cmd.includes("open dashboard") || cmd.includes("go to dashboard") || cmd.includes("go home")) {
      switchAppPage("dashboard", true);
      speak("Opened Dashboard");
      return;
    }
    if (cmd.includes("go to studio") || cmd.includes("open studio") || cmd.includes("live studio")) {
      switchAppPage("studio", true);
      speak("Opened Live Studio");
      return;
    }
    if (cmd.includes("my lectures") || cmd.includes("open lectures") || cmd.includes("go to lectures") || cmd.includes("open library")) {
      switchAppPage("library", true);
      speak("Opened My Lectures and Captured Media");
      return;
    }
    if (cmd.includes("study notes") || cmd.includes("go to notes") || cmd.includes("open notes")) {
      switchAppPage("notes", true);
      speak("Opened Study Notes");
      return;
    }
    if (cmd.includes("go to voice") || cmd.includes("open voice") || cmd.includes("voice settings")) {
      switchAppPage("voice", true);
      speak("Opened Voice and IVR Controls");
      return;
    }

    // Student View playback & navigation commands
    if (cmd.includes("stop audio") || cmd.includes("pause audio") || cmd.includes("silence")) {
      document.getElementById("stopSpeechBtn")?.click();
      return;
    }
    if (cmd.includes("listen file") || cmd.includes("play audio") || cmd.includes("play explanation") || cmd.includes("full explanation")) {
      switchAppPage("notes", true);
      activateTab("1");
      const a1 = document.getElementById("audioPlayer1");
      if (a1) { a1.play().catch(() => {}); speak("Playing full lecture explanation"); }
      return;
    }
    if (cmd.includes("read summary") || cmd.includes("play summary") || cmd.includes("summary")) {
      switchAppPage("notes", true);
      activateTab("3");
      const a3 = document.getElementById("audioPlayer3");
      if (a3) { a3.play().catch(() => {}); speak("Playing lecture summary"); }
      return;
    }
    if (cmd.includes("explain diagram") || cmd.includes("diagram") || cmd.includes("shape") || cmd.includes("graph") || cmd.includes("image")) {
      switchAppPage("notes", true);
      activateTab("2");
      const a2 = document.getElementById("audioPlayer2");
      if (a2) { a2.play().catch(() => {}); speak("Playing diagrams and shapes explanation"); }
      return;
    }
    // Download voice commands (Practice MP3 & PDF, Complete Pack, Active Tab Audio MP3 & Notes PDF)
    if (
      cmd.includes("download question mp3") ||
      cmd.includes("download questions mp3") ||
      cmd.includes("download generated question mp3") ||
      cmd.includes("download practice mp3") ||
      cmd.includes("download practice audio") ||
      cmd.includes("download question audio") ||
      cmd.includes("download questions audio") ||
      cmd.includes("question mp3") ||
      cmd.includes("practice mp3")
    ) {
      switchAppPage("practice", true);
      if (currentPracticeData && Array.isArray(currentPracticeData.questions) && currentPracticeData.questions.length > 0) {
        downloadPracticeMp3Btn?.click();
      } else {
        speak("No practice questions generated yet. Say generate practice questions first.");
      }
      return;
    }
    if (cmd.includes("download practice") || cmd.includes("practice pdf") || cmd.includes("download worksheet")) {
      switchAppPage("practice", true);
      if (currentPracticeData && Array.isArray(currentPracticeData.questions) && currentPracticeData.questions.length > 0) {
        downloadPracticePdfBtn?.click();
      } else {
        speak("No practice sheet is generated yet. Say generate practice questions first.");
      }
      return;
    }
    if (cmd.includes("download complete") || cmd.includes("download all") || cmd.includes("complete pdf") || cmd.includes("lecture pack")) {
      switchAppPage("notes", true);
      document.getElementById("dlPdfAll")?.click();
      playEarcon("snap");
      speak("Downloading complete lecture PDF");
      return;
    }
    if (cmd.includes("download summary audio") || cmd.includes("download summary mp3")) {
      document.getElementById("dlAudio3")?.click();
      playEarcon("snap");
      speak("Downloading AI short summary audio");
      return;
    }
    if (cmd.includes("download image audio") || cmd.includes("download diagram audio")) {
      document.getElementById("dlAudio2")?.click();
      playEarcon("snap");
      speak("Downloading AI image explanation audio");
      return;
    }
    if (cmd.includes("download audio") || cmd.includes("download mp3") || cmd.includes("download explanation audio") || cmd.includes("download full audio")) {
      const activeKey = (cmd.includes("full") || cmd.includes("explanation"))
        ? "1"
        : (document.querySelector(".tab-btn.active")?.dataset?.tab || "3");
      document.getElementById(`dlAudio${activeKey}`)?.click();
      playEarcon("snap");
      speak("Downloading AI audio explanation");
      return;
    }
    if (cmd.includes("download summary pdf") || cmd.includes("download summary notes")) {
      document.getElementById("dlPdf3")?.click();
      playEarcon("snap");
      speak("Downloading AI short summary PDF");
      return;
    }
    if (cmd.includes("download image pdf") || cmd.includes("download diagram pdf")) {
      document.getElementById("dlPdf2")?.click();
      playEarcon("snap");
      speak("Downloading AI image explanation PDF");
      return;
    }
    if (cmd.includes("download pdf") || cmd.includes("download notes") || cmd.includes("download file")) {
      const activeKey = (cmd.includes("full") || cmd.includes("explanation"))
        ? "1"
        : (document.querySelector(".tab-btn.active")?.dataset?.tab || "3");
      document.getElementById(`dlPdf${activeKey}`)?.click();
      playEarcon("snap");
      speak("Downloading AI notes PDF");
      return;
    }

    if (
      cmd.includes("generated question") ||
      cmd.includes("say the question") ||
      cmd.includes("say question") ||
      cmd.includes("read question") ||
      cmd.includes("read the question") ||
      cmd.includes("read practice") ||
      cmd.includes("say practice") ||
      cmd.includes("read answer") ||
      cmd.includes("read solution") ||
      /^(read|say).*(1|2|3|4|5|one|two|three|four|five|first|second|third|fourth|fifth).*question/.test(cmd) ||
      /^(read|say)\s+question\s*(1|2|3|4|5|one|two|three|four|five)/.test(cmd)
    ) {
      switchAppPage("practice", true);
      speakPracticeSelection(cmd);
      return;
    }

    if (cmd.includes("practice") || cmd.includes("generate questions") || cmd.includes("generate 5")) {
      switchAppPage("practice", true);
      document.getElementById("generatePracticeBtn")?.click();
      return;
    }
    if (
      cmd.includes("sync lecture") ||
      cmd.includes("refresh lecture") ||
      cmd.includes("latest lecture") ||
      cmd.includes("check update")
    ) {
      syncLatestLesson(true);
      return;
    }

    if (cmd.includes("retry")) {
      if (pendingLivePayload) retryLiveUploadBtn?.click();
      return;
    }
    if (hasWake && (!cmd || cmd === "listening")) {
      playEarcon("start");
      speak("Sight One is listening. Say start recording, capture board, stop recording, open my lectures, or read summary.");
    }
  }

  let consecutiveVoiceErrors = 0;

  function startVoiceRecognition(silentIfBlocked) {
    if (!SpeechRecognition) {
      if (voiceBox) voiceBox.textContent = "Hands-free voice commands require Chrome, Edge, or Android Chrome.";
      if (voiceBadge) voiceBadge.textContent = "Voice API Unavailable";
      return;
    }
    if (voiceListening) {
      syncVoiceUI();
      return;
    }

    voiceUserPaused = false;
    try {
      const rec = new SpeechRecognition();
      rec.continuous = true;
      rec.interimResults = false;
      rec.lang = "en-US";

      rec.onstart = () => {
        voiceListening = true;
        voiceWaitingGesture = false;
        syncVoiceUI();
      };

      rec.onresult = (event) => {
        consecutiveVoiceErrors = 0;
        const last = event.results[event.results.length - 1];
        if (last && last.isFinal) {
          handleVoicePhrase(last[0].transcript);
        }
      };

      rec.onerror = (event) => {
        const err = event && event.error;
        if (err === "not-allowed" || err === "service-not-allowed") {
          voiceListening = false;
          if (silentIfBlocked) {
            voiceWaitingGesture = true;
            document.addEventListener("pointerdown", () => {
              if (!voiceUserPaused && !voiceListening) startVoiceRecognition(false);
            }, { once: true, capture: true });
          } else {
            speak("Please allow microphone permission in your browser.");
          }
          syncVoiceUI();
        } else if (err === "aborted" || err === "audio-capture" || err === "network") {
          consecutiveVoiceErrors += 1;
        }
      };

      rec.onend = () => {
        voiceListening = false;
        if (voiceUserPaused || voiceWaitingGesture) {
          syncVoiceUI();
          return;
        }
        // Prevent tight infinite restart loops on Android/iOS when mic focus is busy
        if (consecutiveVoiceErrors >= 3) {
          voiceWaitingGesture = true;
          syncVoiceUI();
          if (voiceBadge) voiceBadge.textContent = "Voice Paused (Tap Enable Voice)";
          return;
        }
        setTimeout(() => startVoiceRecognition(true), 1200);
      };

      recognition = rec;
      rec.start();
    } catch (e) {
      voiceListening = false;
      syncVoiceUI();
    }
  }

  function pauseVoiceRecognition() {
    voiceUserPaused = true;
    voiceWaitingGesture = false;
    if (recognition) {
      try { recognition.stop(); } catch (e) {}
    }
    voiceListening = false;
    syncVoiceUI();
  }

  toggleVoiceBtn?.addEventListener("click", () => {
    consecutiveVoiceErrors = 0;
    if (voiceListening) pauseVoiceRecognition();
    else startVoiceRecognition(false);
  });

  wakeWordOnlyCheckbox?.addEventListener("change", () => {
    requireWakeWord = Boolean(wakeWordOnlyCheckbox.checked);
    syncVoiceUI();
  });

  readCommandsBtn?.addEventListener("click", () => {
    speak(
      "Sight One voice commands: Say start recording to begin live audio and camera capture. " +
      "Say capture board or take photo to snap the whiteboard. " +
      "Say stop recording or finish lecture to upload and publish live. " +
      "For students, say read summary, listen file, explain diagram, generate practice questions, " +
      "say the generated question, download question MP3, " +
      "download audio, download notes, download complete PDF, or download practice sheet."
    );
  });

  document.addEventListener("keydown", (e) => {
    if (e.altKey && (e.key === "v" || e.key === "V")) {
      e.preventDefault();
      if (voiceListening) pauseVoiceRecognition();
      else startVoiceRecognition(false);
    }
  });

  // Auto-start hands-free listening immediately on page load
  startVoiceRecognition(true);

  // =========================================================================
  // 6. STUDENT VIEW TABS, PLAYBACK SPEED & READ-ALOUD
  // =========================================================================
  const tabBtns = document.querySelectorAll(".tab-btn");
  const tabPanels = document.querySelectorAll(".tab-panel");

  function activateTab(tabKey) {
    tabBtns.forEach((b) => {
      const isTarget = b.dataset.tab === tabKey;
      b.classList.toggle("active", isTarget);
      b.setAttribute("aria-selected", String(isTarget));
    });
    tabPanels.forEach((p) => {
      p.classList.toggle("active", p.id === `panel-${tabKey}`);
    });
  }

  tabBtns.forEach((btn) => {
    btn.addEventListener("click", () => activateTab(btn.dataset.tab));
  });

  document.querySelectorAll(".speed-chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      document.querySelectorAll(".speed-chip").forEach((c) => c.classList.remove("active"));
      chip.classList.add("active");
      currentPlaybackRate = parseFloat(chip.dataset.rate || "1.0");
      document.querySelectorAll("audio").forEach((el) => { el.playbackRate = currentPlaybackRate; });
    });
  });

  document.querySelectorAll("audio").forEach((el) => {
    el.addEventListener("play", () => {
      isSpeakingFeedback = false;
      if ("speechSynthesis" in window) {
        try { window.speechSynthesis.cancel(); } catch (e) {}
      }
      el.playbackRate = currentPlaybackRate;
      document.querySelectorAll("audio").forEach((other) => {
        if (other !== el && !other.paused) {
          try { other.pause(); } catch (e) {}
        }
      });
    });
    el.addEventListener("error", () => {
      if (el.getAttribute("src")) {
        updateSyncStatusText("Audio is preparing or temporarily busy — tap Play again in a moment.");
      }
    });
  });

  document.querySelectorAll("[data-speak-target]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetEl = document.getElementById(btn.getAttribute("data-speak-target"));
      if (targetEl) speak(targetEl.innerText || targetEl.textContent || "");
    });
  });

  document.getElementById("stopSpeechBtn")?.addEventListener("click", () => {
    isSpeakingFeedback = false;
    if ("speechSynthesis" in window) window.speechSynthesis.cancel();
    document.querySelectorAll("audio").forEach((el) => {
      try { el.pause(); } catch (e) {}
    });
  });

  // =========================================================================
  // 7. MANUAL UPLOAD FALLBACK + STUDENT VIEW REFRESH
  // =========================================================================
  const imageInput = document.getElementById("boardImageInput");
  const previewImg = document.getElementById("boardImagePreview");

  imageInput?.addEventListener("change", () => {
    const file = imageInput.files && imageInput.files[0];
    if (!file) {
      previewImg?.classList.add("hidden");
      return;
    }
    const reader = new FileReader();
    reader.onload = (ev) => {
      if (previewImg) {
        previewImg.src = ev.target.result;
        previewImg.classList.remove("hidden");
      }
    };
    reader.readAsDataURL(file);
  });

  function escapeHtml(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  const studentSection = document.getElementById("studentSection");
  const syncLatestBtn = document.getElementById("syncLatestBtn");
  const studentSyncStatus = document.getElementById("studentSyncStatus");
  let currentLessonVersion = parseInt(studentSection?.dataset?.version || "0", 10) || 0;
  let currentMediaMeta = { original_audio: null, images: [] };

  const initialMediaScript = document.getElementById("initialMediaJson");
  if (initialMediaScript) {
    try {
      const parsedMedia = JSON.parse(initialMediaScript.textContent || "null");
      if (parsedMedia && typeof parsedMedia === "object") {
        currentMediaMeta = parsedMedia;
      }
    } catch (e) {}
  }

  function updateSyncStatusText(msg) {
    if (studentSyncStatus) studentSyncStatus.textContent = msg;
  }

  function openLightbox(src, title) {
    const modal = document.getElementById("imageLightboxModal");
    const img = document.getElementById("lightboxImg");
    const cap = document.getElementById("lightboxCaption");
    if (!modal || !img) return;
    img.src = src;
    if (cap) cap.textContent = title || "Board Snapshot";
    modal.classList.remove("hidden");
  }

  function closeLightbox() {
    document.getElementById("imageLightboxModal")?.classList.add("hidden");
  }

  document.getElementById("closeLightboxBtn")?.addEventListener("click", closeLightbox);
  document.getElementById("imageLightboxModal")?.addEventListener("click", (ev) => {
    if (ev.target && ev.target.id === "imageLightboxModal") closeLightbox();
  });

  function renderLectureDetailMedia(mediaMeta, lectureId, lesson, tsVal) {
    const meta = mediaMeta && typeof mediaMeta === "object" ? mediaMeta : { original_audio: null, images: [] };
    currentMediaMeta = meta;
    const ts = tsVal || Date.now();
    const bust = `${ts}_${Date.now()}`;

    const detailTitle = document.getElementById("detailLectureTitle");
    const detailSub = document.getElementById("detailLectureSubject");
    const detailEyebrow = document.getElementById("detailLectureEyebrow");
    if (detailTitle && lesson) detailTitle.textContent = lesson.lesson_title || "Classroom Lecture";
    if (detailSub && lesson) detailSub.textContent = lesson.subject_area || "General";
    if (detailEyebrow) {
      detailEyebrow.textContent = lectureId ? `Selected Lecture #${lectureId}` : "Current Active Lecture Media";
    }

    const dashTitle = document.getElementById("dashActiveTitle");
    const dashSub = document.getElementById("dashActiveSubject");
    const dashSummary = document.getElementById("dashActiveSummary");
    if (dashTitle && lesson) dashTitle.textContent = lesson.lesson_title || "Classroom Lecture";
    if (dashSub && lesson) dashSub.textContent = lesson.subject_area || "General";
    if (dashSummary && lesson) dashSummary.textContent = lesson.two_sentence_summary || "";

    const origWrap = document.getElementById("originalAudioWrap");
    const origPlayer = document.getElementById("originalAudioPlayer");
    const origEmpty = document.getElementById("originalAudioEmpty");
    const origUrl = lectureId
      ? `/api/my-lectures/${lectureId}/original-audio?v=${bust}`
      : `/api/latest-media/original-audio?v=${bust}`;

    if (origPlayer) {
      try { origPlayer.pause(); } catch (e) {}
      if (meta.original_audio) {
        origPlayer.src = origUrl;
        origPlayer.load();
        origWrap?.classList.remove("hidden");
        origEmpty?.classList.add("hidden");
      } else {
        origPlayer.removeAttribute("src");
        origWrap?.classList.add("hidden");
        origEmpty?.classList.remove("hidden");
      }
    }

    const audioPrefix = lectureId ? `/api/my-lectures/${lectureId}/audio` : "/audio";
    const pdfPrefix = lectureId ? `/api/my-lectures/${lectureId}/pdf` : "/download/pdf";
    [
      [document.getElementById("libAudioPlayer1"), `${audioPrefix}/1?v=${bust}`],
      [document.getElementById("libAudioPlayer2"), `${audioPrefix}/2?v=${bust}`],
      [document.getElementById("libAudioPlayer3"), `${audioPrefix}/3?v=${bust}`]
    ].forEach(([el, nextSrc]) => {
      if (!el) return;
      try { el.pause(); } catch (e) {}
      try { el.currentTime = 0; } catch (e) {}
      el.src = nextSrc;
      el.load();
    });

    const libLinks = {
      libDlAudio1: `${audioPrefix}/1?download=1&v=${ts}`,
      libDlAudio2: `${audioPrefix}/2?download=1&v=${ts}`,
      libDlAudio3: `${audioPrefix}/3?download=1&v=${ts}`,
      libDlPdf1: `${pdfPrefix}/1?v=${ts}`,
      libDlPdf2: `${pdfPrefix}/2?v=${ts}`,
      libDlPdf3: `${pdfPrefix}/3?v=${ts}`
    };
    Object.entries(libLinks).forEach(([id, href]) => {
      const el = document.getElementById(id);
      if (el) el.setAttribute("href", href);
    });

    const imgGrid = document.getElementById("lectureCapturedImagesGrid");
    const imgCountBadge = document.getElementById("capturedImagesCountBadge");
    const images = Array.isArray(meta.images) ? meta.images : [];
    const imgPrefix = lectureId ? `/api/my-lectures/${lectureId}/images/` : "/api/latest-media/images/";

    if (imgCountBadge) imgCountBadge.textContent = `${images.length} photos`;
    if (imgGrid) {
      if (images.length === 0) {
        imgGrid.innerHTML = '<div class="empty-library-box" style="grid-column: 1 / -1;"><span>No board snapshots or images were captured with this lecture yet. Snap a board photo in Live Studio or upload images to see them here.</span></div>';
      } else {
        imgGrid.innerHTML = images
          .map((fname, idx) => {
            const fullSrc = `${imgPrefix}${encodeURIComponent(fname)}?v=${bust}`;
            return `
              <button class="captured-photo-card lightbox-trigger" type="button" data-img-src="${fullSrc}" data-img-title="Board Photo ${idx + 1}">
                <img src="${fullSrc}" alt="Captured board image ${idx + 1}" loading="lazy" />
                <div class="captured-photo-caption">
                  <span>Board Photo ${idx + 1}</span>
                  <span>Zoom</span>
                </div>
              </button>
            `;
          })
          .join("");
      }
    }
  }

  function refreshStudentView(lesson, versionTs, lectureIdOverride, mediaOverride) {
    if (lectureIdOverride !== undefined) {
      activeLectureId = lectureIdOverride;
      document.body.dataset.activeLectureId = activeLectureId ? String(activeLectureId) : "";
    }
    const headingEl = document.getElementById("studentHeading");
    if (headingEl) {
      headingEl.textContent = activeLectureId ? `Personal Lecture #${activeLectureId}` : "Student Study View";
    }
    const titleEl = document.getElementById("studentLessonTitle");
    const subjectEl = document.getElementById("studentSubjectBadge");
    const key1Text = document.getElementById("key1Content");
    const key2Container = document.getElementById("key2Content");
    const key3Text = document.getElementById("key3Content");

    if (titleEl) titleEl.textContent = lesson.lesson_title || "Classroom Lecture";
    if (subjectEl) subjectEl.textContent = lesson.subject_area || "General";

    let fullText = lesson.complete_audio_tutor_script || lesson.two_sentence_summary || "No explanation available.";
    const formulas = Array.isArray(lesson.formulas_and_definitions) ? lesson.formulas_and_definitions : [];
    if (formulas.length > 0) {
      fullText += "\n\n--- Key Formulas & Definitions ---\n";
      formulas.forEach((f, idx) => {
        fullText += `\n${idx + 1}. ${f.concept_name || "Formula"}: ${f.spoken_accessible_form || f.written_notation || ""}`;
        if (Array.isArray(f.variable_breakdown) && f.variable_breakdown.length > 0) {
          fullText += `\n   Where: ${f.variable_breakdown.join("; ")}`;
        }
      });
    }
    if (key1Text) key1Text.textContent = fullText;

    const diagrams = Array.isArray(lesson.spatial_diagrams) ? lesson.spatial_diagrams : [];
    if (key2Container) {
      if (diagrams.length === 0) {
        key2Container.innerHTML = '<div class="content-box">No whiteboard shapes, diagrams, graphs, or images were extracted for this lecture.</div>';
      } else {
        key2Container.innerHTML = diagrams
          .map((d, idx) => {
            const steps = Array.isArray(d.clock_step_by_step)
              ? d.clock_step_by_step.map((s) => `<li>${escapeHtml(s)}</li>`).join("")
              : "";
            return `
              <div class="diagram-item">
                <h4>${escapeHtml(d.figure_type || "Figure")} ${idx + 1}: ${escapeHtml(d.diagram_name || "Visual Item")}</h4>
                <p><strong>Overall Layout:</strong> ${escapeHtml(d.spatial_overview || "")}</p>
                ${steps ? `<ul>${steps}</ul>` : ""}
                <p><strong>Tactile Tracing Guide:</strong> ${escapeHtml(d.tactile_mental_walkthrough || "")}</p>
              </div>
            `;
          })
          .join("");
      }
    }

    const summaryHeadline = lesson.two_sentence_summary || "";
    const summary35 = lesson.lecture_summary_3_to_5_min || "";
    if (key3Text) {
      key3Text.textContent = summary35 && summary35 !== summaryHeadline
        ? `${summaryHeadline}\n\n${summary35}`
        : (summary35 || summaryHeadline || "No summary available.");
    }

    const ts = versionTs || Date.now();
    const bust = `${ts}_${Date.now()}`;
    currentLessonVersion = ts;
    if (studentSection) studentSection.dataset.version = String(ts);
    const audioPrefix = activeLectureId ? `/api/my-lectures/${activeLectureId}/audio` : "/audio";
    const pdfPrefix = activeLectureId ? `/api/my-lectures/${activeLectureId}/pdf` : "/download/pdf";
    [
      [document.getElementById("audioPlayer1"), `${audioPrefix}/1?v=${bust}`],
      [document.getElementById("audioPlayer2"), `${audioPrefix}/2?v=${bust}`],
      [document.getElementById("audioPlayer3"), `${audioPrefix}/3?v=${bust}`]
    ].forEach(([el, nextSrc]) => {
      if (!el) return;
      try { el.pause(); } catch (e) {}
      try { el.currentTime = 0; } catch (e) {}
      el.src = nextSrc;
      el.load();
    });

    // Update AI Audio & PDF download links with fresh version query
    const dlMap = {
      dlAudio1: `${audioPrefix}/1?download=1&v=${ts}`,
      dlAudio2: `${audioPrefix}/2?download=1&v=${ts}`,
      dlAudio3: `${audioPrefix}/3?download=1&v=${ts}`,
      dlPdf1: `${pdfPrefix}/1?v=${ts}`,
      dlPdf2: `${pdfPrefix}/2?v=${ts}`,
      dlPdf3: `${pdfPrefix}/3?v=${ts}`,
      dlPdfAll: `${pdfPrefix}/all?v=${ts}`
    };
    Object.entries(dlMap).forEach(([id, href]) => {
      const el = document.getElementById(id);
      if (el) el.setAttribute("href", href);
    });

    if (mediaOverride !== undefined) {
      renderLectureDetailMedia(mediaOverride, activeLectureId, lesson, ts);
    } else {
      renderLectureDetailMedia(currentMediaMeta, activeLectureId, lesson, ts);
    }

    updateSyncStatusText(
      activeLectureId
        ? `Viewing your saved lecture #${activeLectureId} (${new Date().toLocaleTimeString()})`
        : `Synced with live server (${new Date().toLocaleTimeString()})`
    );
  }

  async function syncLatestLesson(manual = false) {
    if (isRecording || isUploading) return;
    // Do not overwrite a signed-in user's personal lecture view with public IVR sync during background polling
    if (isAuthenticated && activeLectureId && !manual) {
      return;
    }
    if (manual && syncLatestBtn) {
      syncLatestBtn.disabled = true;
      syncLatestBtn.textContent = "Syncing...";
    }
    try {
      if (isAuthenticated && manual) {
        await refreshMyLectures(document.getElementById("librarySearchInput")?.value || "");
        if (activeLectureId) {
          await openSavedLecture(activeLectureId, false);
          updateSyncStatusText(`Personal archive synced (${new Date().toLocaleTimeString()})`);
          return;
        }
      }
      const res = await fetch(`/api/sync?t=${Date.now()}`, { cache: "no-store" });
      if (!res.ok) return;
      const data = await res.json();
      if (!data?.success || !data.lesson_data) return;

      const remoteTitle = data.lesson_data.lesson_title || "";
      const localTitle = document.getElementById("studentLessonTitle")?.textContent || "";
      const changed = (data.version && data.version !== currentLessonVersion) || (remoteTitle && remoteTitle !== localTitle);

      if (changed) {
        let nextMedia = currentMediaMeta;
        try {
          const mRes = await fetch(`/api/latest-media?t=${Date.now()}`, { cache: "no-store" });
          if (mRes.ok) {
            const mData = await mRes.json();
            if (mData?.media) nextMedia = mData.media;
          }
        } catch (e) {}
        refreshStudentView(data.lesson_data, data.version, null, nextMedia);
        if (manual) {
          playEarcon("success");
          speak("Loaded latest lecture from server");
        }
      } else if (manual) {
        updateSyncStatusText(`Already up to date (${new Date().toLocaleTimeString()})`);
        speak("Student view is already up to date");
      } else {
        updateSyncStatusText(`Live server checked (${new Date().toLocaleTimeString()})`);
      }
    } catch (e) {
      if (manual) updateSyncStatusText("Could not reach server to sync.");
    } finally {
      if (manual && syncLatestBtn) {
        syncLatestBtn.disabled = false;
        syncLatestBtn.textContent = "Sync Latest";
      }
    }
  }

  syncLatestBtn?.addEventListener("click", () => syncLatestLesson(true));
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") syncLatestLesson(false);
  });
  window.addEventListener("focus", () => syncLatestLesson(false));
  setTimeout(() => syncLatestLesson(false), 600);
  setInterval(() => {
    if (document.visibilityState === "visible") syncLatestLesson(false);
  }, 30000);

  // =========================================================================
  // 8. AI PRACTICE QUESTIONS SECTION (STUDENT VIEW)
  // =========================================================================
  const generatePracticeBtn = document.getElementById("generatePracticeBtn");
  const readAllPracticeBtn = document.getElementById("readAllPracticeBtn");
  const downloadPracticeMp3Btn = document.getElementById("downloadPracticeMp3Btn");
  const downloadPracticePdfBtn = document.getElementById("downloadPracticePdfBtn");
  const dictatePracticeBtn = document.getElementById("dictatePracticeBtn");
  const practiceStatusAlert = document.getElementById("practiceStatusAlert");
  const practiceQuestionsList = document.getElementById("practiceQuestionsList");
  let currentPracticeData = null;

  function formatPracticeQuestionSpeech(item, idx, includeAnswer) {
    const qNum = item.number || idx + 1;
    const optSpeech = Array.isArray(item.options) && item.options.length > 0
      ? ` Options are: ${item.options.join(". ")}.`
      : "";
    let speech = `Question ${qNum}: ${item.question || ""}.${optSpeech}`;
    if (includeAnswer) {
      speech += ` Hint: ${item.hint || ""}. Step-by-step answer: ${item.step_by_step_answer || ""}.`;
    }
    return speech;
  }

  function parseQuestionIndexFromCmd(cmd) {
    const patterns = [
      [/\b(1|one|first)\b/, 0],
      [/\b(2|two|second)\b/, 1],
      [/\b(3|three|third)\b/, 2],
      [/\b(4|four|fourth)\b/, 3],
      [/\b(5|five|fifth)\b/, 4]
    ];
    for (const [re, idx] of patterns) {
      if (re.test(cmd)) return idx;
    }
    return -1;
  }

  function speakPracticeSelection(cmd = "") {
    const questions = Array.isArray(currentPracticeData?.questions) ? currentPracticeData.questions : [];
    if (questions.length === 0) {
      speak("No practice questions generated yet. Say generate practice questions first.");
      return;
    }
    const lowerCmd = String(cmd || "").toLowerCase();
    const includeAnswer =
      lowerCmd.includes("answer") ||
      lowerCmd.includes("solution") ||
      lowerCmd.includes("hint");
    const targetIdx = parseQuestionIndexFromCmd(lowerCmd);

    if (targetIdx >= 0 && targetIdx < questions.length) {
      speakSequence([formatPracticeQuestionSpeech(questions[targetIdx], targetIdx, includeAnswer)], currentPlaybackRate || 1.05);
      return;
    }

    const parts = [
      `Reading ${questions.length} generated practice questions.`,
      ...questions.map((item, idx) => formatPracticeQuestionSpeech(item, idx, includeAnswer))
    ];
    speakSequence(parts, currentPlaybackRate || 1.05);
  }

  readAllPracticeBtn?.addEventListener("click", () => {
    speakPracticeSelection("");
  });

  dictatePracticeBtn?.addEventListener("click", () => {
    if (!SpeechRecognition) {
      speak("Voice dictation requires Chrome or Edge. Please type your request.");
      return;
    }
    isDictatingPractice = true;
    dictatePracticeBtn.textContent = "Listening...";
    if (!voiceListening) startVoiceRecognition(false);
    speak("Speak your practice question request now");
  });

  function renderPracticeQuestions(practiceData) {
    if (!practiceQuestionsList) return;
    const questions = Array.isArray(practiceData?.questions) ? practiceData.questions : [];
    if (questions.length === 0) {
      practiceQuestionsList.innerHTML = '<div class="content-box">No practice questions were returned. Please try again.</div>';
      readAllPracticeBtn?.classList.add("hidden");
      downloadPracticeMp3Btn?.classList.add("hidden");
      downloadPracticePdfBtn?.classList.add("hidden");
      return;
    }

    practiceQuestionsList.innerHTML = questions
      .map((q, idx) => {
        const qNum = q.number || idx + 1;
        const qType = q.type || "Question";
        const options = Array.isArray(q.options) && q.options.length > 0
          ? `<ul class="practice-options">${q.options.map((o) => `<li>${escapeHtml(o)}</li>`).join("")}</ul>`
          : "";
        const hint = q.hint || "Think back to the core definitions and relationships from the lecture.";
        const ans = q.step_by_step_answer || "";
        return `
          <div class="practice-card">
            <div class="practice-card-head">
              <h4 class="practice-card-title">Question ${qNum} (${escapeHtml(qType)})</h4>
              <button class="btn btn-secondary btn-sm practice-speak-btn" type="button" data-q-index="${idx}">
                Read Question &amp; Answer Aloud
              </button>
            </div>
            <div>${escapeHtml(q.question || "")}</div>
            ${options}
            <details class="practice-toggle">
              <summary>Show / Hide Hint</summary>
              <p>${escapeHtml(hint)}</p>
            </details>
            <details class="practice-toggle">
              <summary>Show / Hide Answer (Step-by-Step)</summary>
              <p>${escapeHtml(ans)}</p>
            </details>
          </div>
        `;
      })
      .join("");

    practiceQuestionsList.querySelectorAll(".practice-speak-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = parseInt(btn.getAttribute("data-q-index") || "0", 10);
        const item = questions[idx];
        if (!item) return;
        speakSequence([formatPracticeQuestionSpeech(item, idx, true)], currentPlaybackRate || 1.05);
      });
    });

    readAllPracticeBtn?.classList.remove("hidden");
    downloadPracticeMp3Btn?.classList.remove("hidden");
    downloadPracticePdfBtn?.classList.remove("hidden");
  }

  generatePracticeBtn?.addEventListener("click", async () => {
    const difficulty = document.getElementById("practiceDifficulty")?.value || "Medium";
    const questionType = document.getElementById("practiceType")?.value || "Mixed";
    const customRequest = document.getElementById("practiceCustomInput")?.value?.trim() || "";
    const modelChoice = document.getElementById("modelSelectInput")?.value || "gemini-3.5-flash-lite";

    generatePracticeBtn.disabled = true;
    generatePracticeBtn.textContent = "Generating 5 Questions...";
    practiceStatusAlert.className = "alert alert-info";
    practiceStatusAlert.textContent = "Generating 5 practice questions with hints and solutions...";
    practiceStatusAlert.classList.remove("hidden");
    speak("Generating 5 practice questions, please wait");

    try {
      const res = await fetch("/practice", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          difficulty,
          question_type: questionType,
          custom_request: customRequest,
          model_name: modelChoice,
          lecture_id: activeLectureId || null
        })
      });
      const data = await res.json();
      if (!res.ok || !data.success) {
        throw new Error(data.error || "Could not generate practice questions.");
      }

      currentPracticeData = data.practice;
      renderPracticeQuestions(currentPracticeData);
      playEarcon("success");
      speak("5 practice questions are ready");
      practiceStatusAlert.className = "alert alert-success";
      practiceStatusAlert.textContent = `Generated 5 ${escapeHtml(difficulty)} (${escapeHtml(questionType)}) practice questions.`;
    } catch (err) {
      playEarcon("error");
      practiceStatusAlert.className = "alert alert-error";
      practiceStatusAlert.textContent = `Practice generation failed: ${err.message}`;
      speak("Practice generation failed. Please try again.");
    } finally {
      generatePracticeBtn.disabled = false;
      generatePracticeBtn.textContent = "Generate 5 Practice Questions";
    }
  });

  async function downloadPracticeAsset(endpoint, filename, btn, failMsg, spokenDoneMsg) {
    if (!currentPracticeData) {
      speak("No practice questions generated yet. Say generate practice questions first.");
      return;
    }
    if (btn) btn.disabled = true;
    try {
      const res = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(currentPracticeData)
      });
      if (!res.ok) throw new Error(failMsg);
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      playEarcon("snap");
      speak(spokenDoneMsg);
    } catch (err) {
      practiceStatusAlert.className = "alert alert-error";
      practiceStatusAlert.textContent = `Download error: ${err.message}`;
      practiceStatusAlert.classList.remove("hidden");
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  downloadPracticeMp3Btn?.addEventListener("click", () => {
    downloadPracticeAsset(
      "/download/practice-mp3",
      "SightOne_Practice_Questions.mp3",
      downloadPracticeMp3Btn,
      "Failed to build practice questions MP3.",
      "Downloaded practice questions MP3"
    );
  });

  downloadPracticePdfBtn?.addEventListener("click", () => {
    downloadPracticeAsset(
      "/download/practice-pdf",
      "SightOne_Practice_Sheet.pdf",
      downloadPracticePdfBtn,
      "Failed to build practice PDF.",
      "Downloaded practice sheet PDF"
    );
  });

  const uploadForm = document.getElementById("teacherUploadForm");
  const submitBtn = document.getElementById("uploadSubmitBtn");

  uploadForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const imgCount = document.getElementById("boardImageInput")?.files?.length || 0;
    const audFile = document.getElementById("lectureAudioInput")?.files[0];
    const notesText = document.getElementById("notesTextInput")?.value?.trim() || "";

    if (!imgCount && !audFile && !notesText) {
      statusAlert.className = "alert alert-error";
      statusAlert.textContent = "Please upload a board photo, audio file, or paste lecture notes first.";
      statusAlert.classList.remove("hidden");
      return;
    }

    submitBtn.disabled = true;
    submitBtn.textContent = "Processing Manual Files...";
    statusAlert.className = "alert alert-info";
    statusAlert.textContent = "Processing uploaded files and notes...";
    statusAlert.classList.remove("hidden");

    isUploading = true;
    try {
      const formData = new FormData(uploadForm);
      const publishToggle = document.getElementById("publishToIvrToggle");
      const publishToIvr = isAuthenticated ? Boolean(publishToggle?.checked) : true;
      formData.append("publish_to_ivr", publishToIvr ? "true" : "false");
      formData.append("source_type", "manual");

      const response = await fetch("/upload", { method: "POST", body: formData, cache: "no-store" });
      const data = await parseJsonResponse(response);
      if (!response.ok || !data.success) {
        throw new Error(data.error || "Failed to process lecture.");
      }
      const savedId = data.saved_lecture?.id || null;
      refreshStudentView(data.lesson_data, data.version, savedId, data.media || null);
      if (isAuthenticated) refreshMyLectures(document.getElementById("librarySearchInput")?.value || "");
      playEarcon("success");
      speak(isAuthenticated && !data.published_to_ivr
        ? "Lecture saved to your personal Sight One account"
        : "Lecture is now live on Sight One");
      statusAlert.className = "alert alert-success";
      const destLabel = isAuthenticated && !data.published_to_ivr
        ? "Saved privately to your personal library."
        : "Published live to Sight One &amp; Phone IVR.";
      statusAlert.innerHTML = `<strong>${destLabel}</strong> Topic: <em>${escapeHtml(data.lesson_data?.lesson_title || "Updated Lecture")}</em>`;
      activateTab("3");
      switchAppPage("library", true);
    } catch (err) {
      playEarcon("error");
      statusAlert.className = "alert alert-error";
      statusAlert.textContent = `Manual upload failed: ${err.message}`;
    } finally {
      isUploading = false;
      submitBtn.disabled = false;
      submitBtn.textContent = "Process & Publish Manual Files";
    }
  });

  // =========================================================================
  // 9. PERSONAL ACCOUNT LIBRARY, DASHBOARD RECENT GRID & GLOBAL SEARCH
  // =========================================================================
  const globalSearchInput = document.getElementById("globalSearchInput");
  const librarySearchInput = document.getElementById("librarySearchInput");
  const myLecturesGrid = document.getElementById("myLecturesGrid");
  const dashboardRecentGrid = document.getElementById("dashboardRecentGrid");
  const railRecentList = document.getElementById("railRecentList");
  const libraryCountBadge = document.getElementById("libraryCountBadge");
  const sidebarLibraryCount = document.getElementById("sidebarLibraryCount");
  const statTotalBadge = document.getElementById("statTotalBadge");
  const statLecturesNum = document.getElementById("statLecturesNum");
  const statSnapsNum = document.getElementById("statSnapsNum");

  document.getElementById("heroStartBtn")?.addEventListener("click", () => {
    switchAppPage("studio", true);
    startLiveRecording(false);
  });

  document.getElementById("heroLibraryBtn")?.addEventListener("click", () => {
    switchAppPage("library", true);
  });

  function renderLectureCardHtml(item, isDashboardCompact = false) {
    const isActive = activeLectureId && Number(activeLectureId) === Number(item.id);
    const imgCount = Array.isArray(item.captured_images) ? item.captured_images.length : 0;
    const badges = `
      <div class="lecture-media-badges">
        ${item.has_original_audio ? '<span class="media-tag">🎙️ Original Audio</span>' : ""}
        ${imgCount > 0 ? `<span class="media-tag">📷 ${imgCount} Photos</span>` : ""}
        <span class="media-tag">🎧 3 AI Audios</span>
      </div>
    `;
    const actions = isDashboardCompact
      ? `
        <div class="lecture-card-actions">
          <button class="btn btn-accent btn-xs open-saved-btn" type="button" data-lecture-id="${item.id}">Open Media &amp; Audio</button>
          <button class="btn btn-secondary btn-xs open-notes-btn" type="button" data-lecture-id="${item.id}">Notes</button>
        </div>
      `
      : `
        <div class="lecture-card-actions">
          <button class="btn btn-accent btn-xs open-saved-btn" type="button" data-lecture-id="${item.id}">Open</button>
          <a class="btn btn-secondary btn-xs" href="/api/my-lectures/${item.id}/audio/3?download=1" style="text-decoration: none;">MP3</a>
          <a class="btn btn-secondary btn-xs" href="/api/my-lectures/${item.id}/pdf/all" style="text-decoration: none;">PDF</a>
          <button class="btn btn-secondary btn-xs delete-saved-btn" type="button" data-lecture-id="${item.id}">Delete</button>
        </div>
      `;

    return `
      <article class="lecture-card ${isActive ? "active-record" : ""}" data-lecture-id="${item.id}">
        <div class="lecture-card-top">
          <span class="subject-pill">${escapeHtml(item.subject_area || "General")}</span>
          <span class="lecture-date">${escapeHtml(item.created_display || "")}</span>
        </div>
        <h3 class="lecture-card-title">${escapeHtml(item.lesson_title || "Classroom Lecture")}</h3>
        <p class="lecture-card-summary">${escapeHtml(item.two_sentence_summary || "Open to inspect original audio, AI explanations, or captured images.")}</p>
        ${badges}
        ${actions}
      </article>
    `;
  }

  async function refreshMyLectures(query = "") {
    if (!isAuthenticated || !myLecturesGrid) return;
    try {
      const res = await fetch(`/api/my-lectures?q=${encodeURIComponent(query)}&t=${Date.now()}`, { cache: "no-store" });
      if (!res.ok) return;
      const data = await res.json();
      if (!data?.success) return;
      const items = Array.isArray(data.lectures) ? data.lectures : [];

      if (libraryCountBadge) libraryCountBadge.textContent = `${items.length} saved`;
      if (!query) {
        if (sidebarLibraryCount) sidebarLibraryCount.textContent = String(items.length);
        if (statTotalBadge) statTotalBadge.textContent = String(items.length);
        if (statLecturesNum) statLecturesNum.textContent = String(items.length);
        if (statSnapsNum && data.stats && typeof data.stats.total_snaps === "number") {
          statSnapsNum.textContent = String(data.stats.total_snaps);
        }
      }

      if (items.length === 0) {
        myLecturesGrid.innerHTML = `<div class="empty-library-box" style="grid-column: 1 / -1;">${
          query
            ? `No captured lectures matching "${escapeHtml(query)}".`
            : "No captures saved yet. Record a live class or upload notes in Live Studio to save your first lecture."
        }</div>`;
      } else {
        myLecturesGrid.innerHTML = items.map((item) => renderLectureCardHtml(item, false)).join("");
      }

      if (dashboardRecentGrid && !query) {
        if (items.length === 0) {
          dashboardRecentGrid.innerHTML = '<div class="empty-library-box" style="grid-column: 1 / -1;"><span>No saved captures yet. Record your first lecture in Live Studio!</span></div>';
        } else {
          dashboardRecentGrid.innerHTML = items.slice(0, 3).map((item) => renderLectureCardHtml(item, true)).join("");
        }
      }

      if (railRecentList && !query) {
        if (items.length === 0) {
          railRecentList.innerHTML = '<p class="rail-empty-note">Record or upload your first class in Live Studio to see quick shortcuts here.</p>';
        } else {
          railRecentList.innerHTML = items.slice(0, 4)
            .map((item) => `
              <div class="rail-list-item">
                <div class="rail-item-avatar">${escapeHtml((item.subject_area || "LE").slice(0, 2).toUpperCase())}</div>
                <div class="rail-item-body">
                  <div class="rail-item-title">${escapeHtml(item.lesson_title || "Lecture")}</div>
                  <div class="rail-item-sub">${escapeHtml(item.subject_area || "General")} · ${escapeHtml(item.created_display || "")}</div>
                </div>
                <button class="btn btn-secondary btn-xs open-saved-btn" type="button" data-lecture-id="${item.id}">Open</button>
              </div>
            `)
            .join("");
        }
      }
    } catch (e) {
      console.warn("[Sight One Library] Refresh failed:", e);
    }
  }

  async function openSavedLecture(lectureId, announce = true, targetPage = "library") {
    if (!lectureId) return;
    try {
      const res = await fetch(`/api/my-lectures/${lectureId}?t=${Date.now()}`, { cache: "no-store" });
      if (!res.ok) return;
      const data = await res.json();
      if (!data?.success || !data.lecture?.lesson_data) return;

      const rec = data.lecture;
      refreshStudentView(rec.lesson_data, Date.now(), rec.id, rec.media || { original_audio: null, images: [] });
      if (rec.practice_data) {
        currentPracticeData = rec.practice_data;
        renderPracticeQuestions(currentPracticeData);
      } else {
        currentPracticeData = null;
        if (practiceQuestionsList) practiceQuestionsList.innerHTML = "";
        readAllPracticeBtn?.classList.add("hidden");
        downloadPracticeMp3Btn?.classList.add("hidden");
        downloadPracticePdfBtn?.classList.add("hidden");
      }

      document.querySelectorAll(".lecture-card").forEach((c) => {
        c.classList.toggle("active-record", Number(c.dataset.lectureId) === Number(rec.id));
      });

      if (announce) {
        switchAppPage(targetPage || "library", true);
        speak(`Opened ${rec.lesson_title || "saved lecture"}`);
      }
    } catch (e) {
      console.warn("[Sight One Library] Open failed:", e);
    }
  }

  document.addEventListener("click", async (ev) => {
    const lightboxBtn = ev.target.closest?.(".lightbox-trigger");
    if (lightboxBtn) {
      const src = lightboxBtn.getAttribute("data-img-src");
      const title = lightboxBtn.getAttribute("data-img-title") || "Board Photo";
      if (src) openLightbox(src, title);
      return;
    }

    const openBtn = ev.target.closest?.(".open-saved-btn");
    if (openBtn) {
      const id = parseInt(openBtn.getAttribute("data-lecture-id") || "0", 10);
      if (id) openSavedLecture(id, true, "library");
      return;
    }

    const notesBtn = ev.target.closest?.(".open-notes-btn");
    if (notesBtn) {
      const id = parseInt(notesBtn.getAttribute("data-lecture-id") || "0", 10);
      if (id) openSavedLecture(id, true, "notes");
      return;
    }

    const delBtn = ev.target.closest?.(".delete-saved-btn");
    if (delBtn) {
      const id = parseInt(delBtn.getAttribute("data-lecture-id") || "0", 10);
      if (!id) return;
      delBtn.disabled = true;
      try {
        const res = await fetch(`/api/my-lectures/${id}`, { method: "DELETE" });
        if (res.ok) {
          if (Number(activeLectureId) === id) {
            activeLectureId = null;
            renderLectureDetailMedia({ original_audio: null, images: [] }, null, null);
          }
          await refreshMyLectures(librarySearchInput?.value || "");
          speak("Deleted saved lecture");
        }
      } finally {
        delBtn.disabled = false;
      }
    }
  });

  let searchDebounce = null;
  function handleSearchInput(val, fromGlobal = false) {
    if (librarySearchInput && fromGlobal) librarySearchInput.value = val;
    if (globalSearchInput && !fromGlobal) globalSearchInput.value = val;
    clearTimeout(searchDebounce);
    searchDebounce = setTimeout(() => {
      if (fromGlobal && val.trim().length > 0) {
        switchAppPage("library", true);
      }
      if (isAuthenticated) {
        refreshMyLectures(val.trim());
      }
    }, 180);
  }

  librarySearchInput?.addEventListener("input", () => handleSearchInput(librarySearchInput.value, false));
  globalSearchInput?.addEventListener("input", () => handleSearchInput(globalSearchInput.value, true));
  globalSearchInput?.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      switchAppPage("library", true);
      if (isAuthenticated) refreshMyLectures(globalSearchInput.value.trim());
    }
  });

  // Restore saved practice questions attached to the active lecture on initial page load
  const initialPracticeScript = document.getElementById("initialPracticeJson");
  if (initialPracticeScript) {
    try {
      const parsedPractice = JSON.parse(initialPracticeScript.textContent || "null");
      if (parsedPractice && Array.isArray(parsedPractice.questions) && parsedPractice.questions.length > 0) {
        currentPracticeData = parsedPractice;
        renderPracticeQuestions(currentPracticeData);
      }
    } catch (e) {}
  }
})();
