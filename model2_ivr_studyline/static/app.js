(function () {
  let deferredInstallPrompt = null;
  let currentPlaybackRate = 1.0;

  // 1. Register PWA Service Worker
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", () => {
      navigator.serviceWorker.register("/sw.js").catch((err) => {
        console.warn("[Sight One PWA] SW registration warning:", err);
      });
    });
  }

  // 2. Install Sight One Prompt (Android / Chrome / Edge)
  const installBtn = document.getElementById("installAppBtn");
  const iosHint = document.getElementById("iosInstallHint");

  window.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault();
    deferredInstallPrompt = e;
    if (installBtn) installBtn.classList.remove("hidden");
  });

  if (installBtn) {
    installBtn.addEventListener("click", async () => {
      if (!deferredInstallPrompt) return;
      deferredInstallPrompt.prompt();
      const { outcome } = await deferredInstallPrompt.userChoice;
      deferredInstallPrompt = null;
      if (outcome === "accepted") {
        installBtn.classList.add("hidden");
      }
    });
  }

  // Detect iOS Safari where beforeinstallprompt is not fired
  const isIos = /iphone|ipad|ipod/i.test(navigator.userAgent);
  const isStandalone = window.matchMedia("(display-mode: standalone)").matches || window.navigator.standalone;
  if (isIos && !isStandalone && iosHint) {
    iosHint.classList.remove("hidden");
  }

  // 3. High-Contrast Accessibility Toggle
  const contrastBtn = document.getElementById("contrastToggleBtn");
  const savedContrast = localStorage.getItem("sightOneHighContrast") === "true";
  if (savedContrast) document.body.classList.add("high-contrast");

  if (contrastBtn) {
    contrastBtn.textContent = document.body.classList.contains("high-contrast")
      ? "🎨 Navy & Gold Theme"
      : "♿ High Contrast (Yellow/Black)";

    contrastBtn.addEventListener("click", () => {
      document.body.classList.toggle("high-contrast");
      const active = document.body.classList.contains("high-contrast");
      localStorage.setItem("sightOneHighContrast", String(active));
      contrastBtn.textContent = active ? "🎨 Navy & Gold Theme" : "♿ High Contrast (Yellow/Black)";
    });
  }

  // 4. Mobile Section Switcher (Teacher Upload vs Student View)
  const navTeacherBtn = document.getElementById("navTeacherBtn");
  const navStudentBtn = document.getElementById("navStudentBtn");
  const teacherSection = document.getElementById("teacherSection");
  const studentSection = document.getElementById("studentSection");

  function setMobileSection(which) {
    if (!teacherSection || !studentSection) return;
    if (which === "student") {
      teacherSection.classList.add("mobile-hidden");
      studentSection.classList.remove("mobile-hidden");
      navStudentBtn?.classList.add("active");
      navTeacherBtn?.classList.remove("active");
    } else {
      studentSection.classList.add("mobile-hidden");
      teacherSection.classList.remove("mobile-hidden");
      navTeacherBtn?.classList.add("active");
      navStudentBtn?.classList.remove("active");
    }
  }

  navTeacherBtn?.addEventListener("click", () => setMobileSection("teacher"));
  navStudentBtn?.addEventListener("click", () => setMobileSection("student"));

  // 5. Student Key Tabs (1, 2, 3)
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

  // 6. Playback Speed Control for All Built-In Audio Players
  function applyPlaybackRate(rate) {
    currentPlaybackRate = rate;
    document.querySelectorAll("audio").forEach((el) => {
      el.playbackRate = rate;
    });
  }

  document.querySelectorAll(".speed-chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      document.querySelectorAll(".speed-chip").forEach((c) => c.classList.remove("active"));
      chip.classList.add("active");
      const r = parseFloat(chip.dataset.rate || "1.0");
      applyPlaybackRate(r);
    });
  });

  document.querySelectorAll("audio").forEach((el) => {
    el.addEventListener("play", () => {
      el.playbackRate = currentPlaybackRate;
    });
  });

  // 7. Instant Browser Speech Read-Aloud Helpers
  function speakText(text) {
    if (!("speechSynthesis" in window)) return;
    window.speechSynthesis.cancel();
    const utter = new SpeechSynthesisUtterance(text);
    utter.rate = Math.min(2.0, Math.max(0.8, currentPlaybackRate));
    window.speechSynthesis.speak(utter);
  }

  document.querySelectorAll("[data-speak-target]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetId = btn.getAttribute("data-speak-target");
      const targetEl = document.getElementById(targetId);
      if (targetEl) {
        speakText(targetEl.innerText || targetEl.textContent || "");
      }
    });
  });

  document.getElementById("stopSpeechBtn")?.addEventListener("click", () => {
    if ("speechSynthesis" in window) window.speechSynthesis.cancel();
    document.querySelectorAll("audio").forEach((el) => {
      try { el.pause(); } catch (e) {}
    });
  });

  // 8. Board Image Preview on Teacher Upload
  const imageInput = document.getElementById("boardImageInput");
  const previewImg = document.getElementById("boardImagePreview");

  imageInput?.addEventListener("change", () => {
    const file = imageInput.files && imageInput.files[0];
    if (!file) {
      previewImg.classList.add("hidden");
      return;
    }
    const reader = new FileReader();
    reader.onload = (ev) => {
      previewImg.src = ev.target.result;
      previewImg.classList.remove("hidden");
    };
    reader.readAsDataURL(file);
  });

  // 9. Update Student View Dynamically Without Reloading
  function escapeHtml(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function refreshStudentView(lesson, versionTs) {
    const titleEl = document.getElementById("studentLessonTitle");
    const subjectEl = document.getElementById("studentSubjectBadge");
    const key1Text = document.getElementById("key1Content");
    const key2Container = document.getElementById("key2Content");
    const key3Text = document.getElementById("key3Content");

    if (titleEl) titleEl.textContent = lesson.lesson_title || "Classroom Lecture";
    if (subjectEl) subjectEl.textContent = lesson.subject_area || "General";

    // Key 1: Full Uncapped Explanation + Formulas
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

    // Key 2: Important Shapes, Diagrams, Graphs & Images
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

    // Key 3: Short 3-5 Min Summary
    const summaryHeadline = lesson.two_sentence_summary || "";
    const summary35 = lesson.lecture_summary_3_to_5_min || "";
    if (key3Text) {
      key3Text.textContent = summary35 && summary35 !== summaryHeadline
        ? `${summaryHeadline}\n\n${summary35}`
        : (summary35 || summaryHeadline || "No summary available.");
    }

    // Bust cache on all audio players so student plays newly uploaded audio immediately
    const ts = versionTs || Date.now();
    const audio1 = document.getElementById("audioPlayer1");
    const audio2 = document.getElementById("audioPlayer2");
    const audio3 = document.getElementById("audioPlayer3");
    if (audio1) { audio1.src = `/audio/1?v=${ts}`; audio1.load(); }
    if (audio2) { audio2.src = `/audio/2?v=${ts}`; audio2.load(); }
    if (audio3) { audio3.src = `/audio/3?v=${ts}`; audio3.load(); }
  }

  // 10. Teacher Upload Form Submission
  const uploadForm = document.getElementById("teacherUploadForm");
  const submitBtn = document.getElementById("uploadSubmitBtn");
  const statusAlert = document.getElementById("uploadStatusAlert");

  uploadForm?.addEventListener("submit", async (e) => {
    e.preventDefault();

    const imgFile = document.getElementById("boardImageInput")?.files[0];
    const audFile = document.getElementById("lectureAudioInput")?.files[0];
    const notesText = document.getElementById("notesTextInput")?.value?.trim() || "";

    if (!imgFile && !audFile && !notesText) {
      statusAlert.className = "alert alert-error";
      statusAlert.textContent = "⚠️ Please upload a board image, an audio recording, or paste lecture notes first.";
      statusAlert.classList.remove("hidden");
      return;
    }

    submitBtn.disabled = true;
    submitBtn.textContent = "⏳ Processing with Gemini & Updating Exotel IVR...";
    statusAlert.className = "alert alert-info";
    statusAlert.textContent = "🤖 Gemini is analyzing your lecture and synthesizing audio for Student View and Exotel Keys 1, 2, 3...";
    statusAlert.classList.remove("hidden");

    const formData = new FormData(uploadForm);

    try {
      const response = await fetch("/upload", {
        method: "POST",
        body: formData
      });
      const data = await response.json();

      if (!response.ok || !data.success) {
        throw new Error(data.error || "Failed to process lecture.");
      }

      refreshStudentView(data.lesson_data, data.version);

      statusAlert.className = "alert alert-success";
      statusAlert.innerHTML =
        `✅ <strong>Summary & Explanation Released Live at Server!</strong><br/>` +
        `Topic: <em>${escapeHtml(data.lesson_data?.lesson_title || "Updated Lecture")}</em>. ` +
        `Student View and Exotel Keys 1, 2, 3 are now updated.`;

      // On mobile screens, switch smoothly to Student View tab after upload succeeds
      if (window.innerWidth <= 900) {
        setMobileSection("student");
      }
      activateTab("3");
    } catch (err) {
      statusAlert.className = "alert alert-error";
      statusAlert.textContent = `❌ Upload failed: ${err.message}. Your inputs are preserved — please retry.`;
    } finally {
      submitBtn.disabled = false;
      submitBtn.textContent = "🚀 Process & Publish Live to Server";
    }
  });
})();
