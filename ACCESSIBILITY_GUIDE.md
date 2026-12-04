# ♿ Sight One: Accessibility & Assistive Engineering Guide

> **Project Mission:** Providing zero-vision, high-fidelity academic learning for blind and visually impaired students through spatial mental modeling, continuous background multimodal capture, and 2G basic keypad phone IVR dial-in.

---

## 1. Overview of the Two Models

| Feature / Dimension | **Model 1: Sight One Classroom Studio** | **Model 2: Sight One IVR Study Line** |
| :--- | :--- | :--- |
| **Target User** | Students & Teachers with PC/Laptop | Underprivileged/Rural Students with **No Internet & No Smartphone** |
| **Interface** | Streamlit Web App (High-Contrast, Screen-Reader friendly) | Any **$10 Basic 2G Keypad Feature Phone** or Landline |
| **Hardware Needed** | Standard Webcam & Microphone | Standard 2G Phone (No data plan needed) |
| **Core Technology** | Streamlit, OpenCV, Sounddevice, Gemini 3.5 Flash Lite, Edge-TTS, FPDF | Flask, Twilio Voice API, TwiML, Gemini 3.5 Flash Lite |
| **Student Action** | Listens on computer or downloads MP3 + accessible PDF | Dials a local phone number, listens, taps **1, 2, 3, 9** on tactile keypad |

---

## 2. Disability-First Adaptations (How it Eases Work for Blinds)

### A. Total Elimination of Visual Language ("Zero Visual Presumption")
- Standard AI and sighted teachers frequently say: *"As you can see on the board"*, *"Look at the red circle"*, or *"Notice this curve here"*.
- For a blind student, this causes **cognitive stalls**—moments where they feel completely excluded and lost.
- **Sight One Solution:** Strict system prompts enforce an absolute ban on visual references. Visuals are converted into tactile concepts, forces, directions, and mental physical anchors.

### B. Clock-Face Spatial Coordinate System
Visual diagrams (geometry, velocity-time curves, circuit diagrams, flowcharts) are translated into an intuitive mental clock:
1. **Frame of Reference:** First establishes the boundary (*"Imagine a rectangular coordinate plane with horizontal axis 0 to 10 seconds..."*).
2. **Clock Directions:**
   - **12 o'clock:** Straight up / top edge
   - **3 o'clock:** Far right edge
   - **6 o'clock:** Bottom edge / base
   - **9 o'clock:** Far left edge
   - **2 o'clock:** Upper-right diagonal rise
3. **Tactile Mental Tracing:**
   - Explicit instructions on how to trace with a finger: *"Place your index finger at the bottom left. Move your finger steadily upward and toward 2 o'clock to feel constant positive acceleration."*

### C. Spoken Math Formatting (Math-to-Speech)
Standard text-to-speech engines read equations poorly (e.g., `(v - u) / t` is spoken as *"open parenthesis v minus u close parenthesis slash t"*).  
Sight One reformulates equations into spoken academic language:  
> *"Acceleration a equals the fraction with numerator open quantity final velocity v minus initial velocity u close quantity, over denominator time t."*

### D. Earcons & Auditory Status Cues
Sighted users rely on visual indicators (a blinking red dot for recording, a spinning wheel for loading).  
For completely hands-free and non-visual operation, Sight One generates in-memory audio tones:
- 🎵 **Rising Two-Tone (440Hz -> 880Hz):** Recording actively started.
- 🎵 **Falling Two-Tone (880Hz -> 440Hz):** Recording stopped.
- 📷 **Soft High Ping (1200Hz):** Whiteboard snapshot auto-captured by camera.
- 🏆 **Major Triad Chord (C-E-G):** Synthesis complete, lesson ready.
- ⚠️ **Low Warning Buzz (180Hz):** Error / check input.

### E. Speech Rate Acceleration (+15% to +50%)
Experienced screen-reader (NVDA/JAWS/TalkBack) users listen to audio at significantly higher speeds than sighted users. Sight One includes native speech acceleration presets (`+15%`, `+25%`, `+40%`, `+50%`) powered by Microsoft Edge Neural Voices (`en-IN-NeerjaNeural`, `en-IN-PrabhatNeural`, `hi-IN-SwaraNeural`).

### F. Dual High-Contrast & Color-Blind Safe Modes
For low-vision and color-blind users:
- **High Contrast Mode:** Pure `#FFFF00` (Safety Yellow) typography on `#000000` (Pure Black) background, exceeding WCAG AAA 7:1 contrast ratios.
- **Color-Blind Safe Mode:** Navy Blue (`#0B192C`) with Amber Gold (`#FF9F1C`) interactive elements.
- **Typography Scaler:** Live slider from 100% up to 200% font sizing.

---

## 3. How to Use Model 1: Classroom Studio

```bash
# Launch Streamlit Classroom Studio
cd model1_classroom_studio
run_model1.bat
# or: streamlit run sight_one_app.py
```

1. Open your browser at `http://localhost:8501`.
2. Configure your accessibility theme and preferred tutor voice in the left sidebar.
3. Click **▶ [1] START CLASS RECORDING**:
   - The microphone begins recording 16kHz audio in the background.
   - The camera automatically snaps the blackboard every 15 seconds, resizing to 800x600.
4. When class ends, click **■ [2] END CLASS & SYNTHESIZE TUTOR**:
   - Gemini filters out background classroom noise, silence, and empty boards.
   - Edge-TTS synthesizes a full spoken personal tutor MP3.
   - FPDF builds a structured, screen-reader friendly PDF study guide.
5. The student can play the audio tutor directly or download the MP3 and PDF.

---

## 4. How to Use Model 2: IVR Keypad Phone Study Line

### Option A: Interactive Keypad Phone Simulator (No Phone Line Required)
To experience the phone call immediately in your terminal:
```bash
cd model2_ivr_studyline
python ivr_simulator.py
```
- The terminal simulates the phone ringing.
- The voice greets you with the daily class summary.
- You press **1**, **2**, **3**, or **9** on your computer keyboard to test Audio Image Zoom, Formulas, Summary, and SMS notes!

### Option B: Live 2G Phone Deployment with Twilio
1. **Generate the day's lesson from the teacher's board photo:**
   ```bash
   python model2_ivr_studyline/generate_lesson.py --board path/to/board.jpg
   ```
2. **Start the IVR server:**
   ```bash
   python model2_ivr_studyline/ivr_server.py
   ```
3. **Expose with ngrok:**
   ```bash
   ngrok http 5000
   ```
4. **Connect to Twilio:**
   - In your Twilio Console, set the Voice Webhook of your phone number to:  
     `https://your-ngrok-subdomain.ngrok-free.app/voice` (HTTP POST).
5. Any blind student can now dial the number from any basic button phone!

---

## 5. Hands-Free Voice Commander (Designed for Blind Users)

Sight One incorporates a **full-duplex, browser-native Voice Command Engine** using the Web Speech API and SpeechSynthesis:

### Wake Words & Activation:
- Say: **"Sight One"** or **"Sight One app start listening"** or tap the high-contrast microphone button.
- The assistant immediately replies with spoken audio: *"Sight One is listening. Please state your command."*

### Voice Commands Table:
| Spoken Voice Command | Trigger Action | Audio Feedback Spoken to Student |
| :--- | :--- | :--- |
| **"Start the lecture"** / **"Start recording"** | Begins live 16kHz audio & board snapshot capture | *"Sight One: Starting classroom recording now."* |
| **"Stop lecture"** / **"End class"** | Halts recording, buffers media, begins synthesis | *"Sight One: Stopping recording. Preserving lecture in safety buffer."* |
| **"Listen file"** / **"Play tutor"** | Plays synthesized accessible tutor audio lesson | *"Sight One: Playing synthesized accessible tutor lesson audio."* |
| **"Read summary"** / **"What is the summary"** | Plays the concise lesson summary | *"Sight One: Reading today's classroom lesson summary."* |
| **"Download notes"** / **"Download PDF"** | Triggers browser download of accessible study notes | *"Sight One: Dispatched download for accessible study notes PDF."* |
| **"Download audio"** / **"Download MP3"** | Triggers browser download of tutor MP3 | *"Sight One: Dispatched download for tutor lesson MP3."* |
| **"Retry synthesis"** / **"Retry"** | Retries lecture synthesis from the safety buffer | *"Sight One: Retrying lecture synthesis from safety buffer."* |

> 💡 **Tactile Stop Convenience:** As requested for blind users, you can start recording entirely hands-free via voice (*"Sight One start lecture"*), and stop at any time either via voice (*"Stop lecture"*) or with a single, massive tactile stop button on screen!

---

## 6. Gemini 503 Overloaded Protection & Safety Buffer

1. **Automatic Exponential Retry & Fallback Chain:**
   - Primary: `gemini-3.5-flash-lite`
   - If Google's API returns `503 Service Unavailable`, `429 Rate Limit`, or `Overloaded`, Sight One automatically retries with exponential backoff (`2s`, `4s`, `8s`).
   - If `3.5-flash-lite` remains congested, it automatically cascades through the fallback chain: `gemini-2.5-flash` ➔ `gemini-2.0-flash` ➔ `gemini-1.5-flash`.
2. **Zero-Loss Safety Buffer & Retry Buttons:**
   - When a class recording stops, all board snapshots and audio are **immediately locked into a persistent session safety buffer**.
   - If network or API failure occurs, **the lecture is NOT lost**.
   - The UI surfaces immediate retry buttons:
     - **🔄 [Retry Synthesis Now]**: Retries primary model.
     - **🔀 [Retry with Gemini 2.5 Flash]**: Immediately bypasses 3.5 server congestion.
     - **⚡ [Retry with Gemini 1.5 Flash]**: High-speed backup.
     - **🗑️ [Discard Preserved Lecture]**: Manually clears state if desired.
3. **Disk Recovery Panel:**
   - If the teacher accidentally reloads or closes the browser tab, the Disk Recovery option detects previous recorded frames and audio on disk and restores them into the Safety Buffer in one click.

---

## 7. Telephony Setup (Exotel & Twilio)

### Stopping Call Drops on Exotel (India):
- In Exotel App Bazaar, open the Greeting applet mapped to **Key 3** (Lecture Summary).
- Scroll to the bottom where it says **"Next"**:
  - By default, if "Next" is empty, Exotel hangs up when the summary finishes.
  - **Connect the "Next" port back to your IVR Menu applet**.
  - This keeps the student connected so they can replay Key 3, or explore Key 1 (diagrams) and Key 2 (formulas).

