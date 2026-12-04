# 👁️ Video Insight & Sight One Assistive System

An AI-powered assistive education platform designed to make STEM, blackboard lectures, and classroom notes 100% accessible to visually impaired and blind students.

---

## 🚀 The Two Models

### 🎓 Model 1: Sight One — Continuous Accessible Classroom Studio
A complete standalone application for teachers and students with a computer:
- **Zero-Friction Recording:** 2-button workflow (`Start Class Recording` / `End Class & Synthesize Tutor`).
- **Background Multimodal Capture:** Daemon threads capture 16kHz audio and grab whiteboard snapshots every 15 seconds via OpenCV.
- **Noise & Silence Filtering:** Discards attendance, classroom chatter, and empty blackboard frames.
- **Spatial Clock-Face Mental Mapping:** Explains geometry, circuits, and graphs using clock coordinates (e.g., 12 o'clock, 2 o'clock rise) and tactile tracing guides without visual clichés.
- **Natural Neural TTS:** Microsoft Edge-TTS voices (`en-IN-NeerjaNeural`, `en-IN-PrabhatNeural`, `hi-IN-SwaraNeural`, etc.) with adjustable speed (`+15%` to `+50%`).
- **High-Contrast & Color-Blind UI:** High Contrast Yellow-on-Black (7:1+ ratio) and Navy & Amber Gold palettes.
- **🎙️ Hands-Free Voice Commander:** Wake word `"Sight One"` or `"Sight One app start listening"` with voice triggers for starting lectures, listening to files, playing summaries, and downloading PDF/MP3 files.
- **🛡️ Gemini 503 Retry Engine & Zero-Loss Safety Buffer:** Automated exponential retry loop with fallback model chain (`gemini-3.5-flash-lite` ➔ `gemini-2.5-flash` ➔ `gemini-2.0-flash` ➔ `gemini-1.5-flash`) plus UI retry buttons that preserve recorded whiteboard snapshots and audio if server load peaks.
- **Instant Output:** Downloadable accessible tutor MP3 and screen-reader compliant PDF notes.

**To Run Model 1:**
```bash
cd model1_classroom_studio
run_model1.bat
# or: streamlit run sight_one_app.py
```

---

### 📞 Model 2: Sight One Study Line — Interactive 2G Keypad Phone IVR
A zero-internet, zero-smartphone accessibility dial-in system for rural and underprivileged blind students:
- **Works on any $10 basic 2G feature phone or landline.**
- **Dual Telephony Support:** Works with both **Exotel** (`/exotel`) and **Twilio** (`/voice`).
- **Tactile DTMF Keypad Navigation:**
  - **Press 1:** Complete, Uncapped Classroom Explanation (Blind-accessible teaching from start to finish, no time limit).
  - **Press 2:** Important Shapes, Diagrams, Graphs & Whiteboard Images (Spatial clock-face coordinates and tactile walkthroughs).
  - **Press 3:** Short Lecture Summary (Focused 3 to 5 minute summary of core takeaways).
  - **Press 9:** Send study notes link via SMS.
- **Interactive Simulator Included:** Test the exact phone call experience in your terminal without needing a phone number!

**To Run Model 2:**
```bash
cd model2_ivr_studyline
run_model2.bat
# Option 1: Terminal Phone Simulator (Immediate Test)
# Option 2: Flask IVR Web Server
# Option 3: Teacher Lesson Generator
```

---

## ♿ Accessibility Documentation
For a complete breakdown of disability-first adaptations, mental mapping algorithms, and spoken math formatting, read [ACCESSIBILITY_GUIDE.md](file:///c:/Users/garvit/Desktop/video-insight/ACCESSIBILITY_GUIDE.md).

---

## 📦 Setup & Dependencies
All core dependencies (`streamlit`, `opencv-python`, `sounddevice`, `soundfile`, `edge-tts`, `google-genai`, `fpdf`, `Flask`, `numpy`, `scipy`, `pillow`) are listed in `requirements.txt`.

Configure your Gemini API key:
```bash
cp .env.example .env
# Edit .env and set GEMINI_API_KEY
```
