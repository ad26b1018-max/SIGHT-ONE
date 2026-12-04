"""
Sight One -- Unified Assistive Education Platform
Includes BOTH Model 1 (Classroom Studio) and Model 2 (2G Keypad Phone IVR Study Line).
Features:
- Live OpenCV camera auto-capture (every 15s) and 16kHz audio recording for BOTH models.
- Post-capture publishing choice:
    [1] Student Study Pack (MP3 Tutor + Accessible PDF)
    [2] Teacher IVR Server Line (Summary on Dialpad 3)
    [3] Dual Publish (Student + Teacher simultaneously)
- Dialpad 3: Complete spoken classroom lesson summary with instant audio preview.
- High-Contrast, Color-Blind Safe UI, Edge-TTS Neural Voices, and Gemini 3.5 Flash Lite.
"""

import os
import sys
import time
import json
import html as html_lib
import urllib.request
import streamlit as st

# Base path setup
STUDIO_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.abspath(os.path.join(STUDIO_DIR, ".."))
RECORDINGS_DIR = os.path.join(STUDIO_DIR, "recorded_lecture")
GENERATED_DIR = os.path.join(STUDIO_DIR, "generated_lesson")
TEMP_UPLOAD_DIR = os.path.join(STUDIO_DIR, "temp_upload")

if BASE_DIR not in sys.path:
    sys.path.append(BASE_DIR)

from shared.gemini_client import get_api_key, save_api_key_permanently, clear_saved_api_key
from shared.edge_tts_engine import AVAILABLE_VOICES, DEFAULT_VOICE, synthesize_speech
from shared.audio_feedback import play_start_tone, play_stop_tone, play_error_tone, play_success_tone
from shared.voice_assistant import get_voice_assistant_html
from shared.voice_command_parser import parse_voice_command
from model1_classroom_studio.recorders import ClassroomRecorder
from model1_classroom_studio.lecture_processor import process_classroom_lecture
from model2_ivr_studyline.ivr_server import (
    load_current_lesson,
    format_dialpad1_explanation,
    format_dialpad2_visuals,
    format_dialpad3_summary,
)
from model2_ivr_studyline.generate_lesson import generate_ivr_lesson_data

# Page Configuration
st.set_page_config(
    page_title="Sight One -- Assistive Classroom Studio & Study Line",
    page_icon="👁️",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Initialize Session State
if "recorder" not in st.session_state:
    st.session_state.recorder = ClassroomRecorder(output_dir=RECORDINGS_DIR)
if "is_recording" not in st.session_state:
    st.session_state.is_recording = False
if "recording_start_time" not in st.session_state:
    st.session_state.recording_start_time = None
if "latest_results" not in st.session_state:
    st.session_state.latest_results = None
if "pending_lecture" not in st.session_state:
    st.session_state.pending_lecture = None
if "synthesis_error" not in st.session_state:
    st.session_state.synthesis_error = None
if "persisted_api_key" not in st.session_state:
    st.session_state.persisted_api_key = get_api_key() or ""

# Model 2 State
if "ivr_call_active" not in st.session_state:
    st.session_state.ivr_call_active = False
if "ivr_audio_text" not in st.session_state:
    st.session_state.ivr_audio_text = ""
if "ivr_audio_file" not in st.session_state:
    st.session_state.ivr_audio_file = None
if "ivr_speed_multiplier" not in st.session_state:
    st.session_state.ivr_speed_multiplier = "+15%"

def check_ivr_server_status() -> bool:
    """Check if the local Flask IVR server is currently running on port 5000."""
    try:
        req = urllib.request.Request("http://127.0.0.1:5000/", headers={"User-Agent": "SightOneApp"})
        with urllib.request.urlopen(req, timeout=0.8) as response:
            return response.status == 200
    except Exception:
        return False

# Sidebar - Model Selection & Accessibility Settings
with st.sidebar:
    st.title("🎛️ Navigation & Models")
    
    selected_model = st.radio(
        "Choose Active Model:",
        [
            "🎓 Model 1: Classroom Studio (PC / Laptop)",
            "📞 Model 2: Keypad Phone Study Line (IVR Bridge)"
        ],
        index=0
    )
    
    st.markdown("---")
    st.title("♿ Accessibility Center")
    
    # 1. Visual Theme
    theme = st.selectbox(
        "Visual Palette (High Contrast / Color-Blind)",
        options=["Standard Dark", "High Contrast (Yellow on Black)", "Color-Blind Safe (Navy & Gold)", "Standard Light"],
        index=1,
        help="Custom contrast and color palettes optimized for low vision and color blindness."
    )

    # 2. Text Size Scaler
    font_scale = st.slider("Typography Scale (%)", min_value=100, max_value=200, value=120, step=10)

    # 3. Audio & TTS Settings
    st.markdown("### 🎙️ Audio & Voice Controls")
    selected_voice = st.selectbox(
        "Tutor Voice",
        options=list(AVAILABLE_VOICES.keys()),
        format_func=lambda k: AVAILABLE_VOICES[k],
        index=0
    )
    
    speed_rate = st.select_slider(
        "Tutor Speech Speed",
        options=["-10%", "+0%", "+15%", "+25%", "+40%", "+50%"],
        value="+15%",
        help="Screen-reader users often prefer +25% or +40% speed."
    )

    enable_cues = st.checkbox("Auditory Earcons (Status Tones)", value=True, help="Plays distinct beeps for start, stop, and snapshot capture.")

    # 4. API & Model Configuration (Auto-loaded & permanently saved in .env)
    st.markdown("### 🔑 AI & API Configuration")
    user_api_key = st.text_input(
        "Gemini API Key (Auto-Saved)",
        type="password",
        value=st.session_state.persisted_api_key,
        placeholder="Paste your Gemini API key once — saved forever!",
        help="Automatically saved to your project .env file so you never need to copy-paste it again."
    )
    cleaned_input_key = (user_api_key or "").strip()
    if cleaned_input_key and cleaned_input_key != "your_gemini_api_key_here":
        if cleaned_input_key != st.session_state.persisted_api_key or not get_api_key():
            if save_api_key_permanently(cleaned_input_key):
                st.session_state.persisted_api_key = cleaned_input_key
        st.success("✅ **API Key Saved Permanently** (Loaded automatically on startup)")
        if st.button("🗑️ Clear Saved Key", key="btn_clear_api_key", use_container_width=True):
            clear_saved_api_key()
            st.session_state.persisted_api_key = ""
            st.rerun()
    else:
        st.warning("⚠️ Enter your Gemini API key once above — it will auto-save to `.env` for all future sessions.")

    resolved_api_key = cleaned_input_key or get_api_key() or None

    selected_ai_model = st.selectbox(
        "Gemini Model Version",
        options=["gemini-3.5-flash-lite", "gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.0-flash", "gemini-1.5-flash"],
        index=0,
        help="Defaulted to Gemini 3.5 Flash Lite with automatic 503 exponential retry and fallback model chain."
    )

    # Server Status Badge in Sidebar
    st.markdown("---")
    server_online = check_ivr_server_status()
    if server_online:
        st.success("🟢 **IVR Phone Server: ONLINE** (Port 5000)")
    else:
        st.info("⚪ **IVR Phone Server: STANDBY**")

# Dynamic Custom CSS injection for Themes and Font Scaling
custom_css = ""
if theme == "High Contrast (Yellow on Black)":
    custom_css = f"""
    <style>
        .stApp {{
            background-color: #000000 !important;
            color: #FFFF00 !important;
            font-size: {font_scale}% !important;
        }}
        h1, h2, h3, h4, p, span, label, div {{
            color: #FFFF00 !important;
        }}
        .stButton>button {{
            background-color: #000000 !important;
            color: #FFFF00 !important;
            border: 3px solid #FFFF00 !important;
            font-weight: 900 !important;
            font-size: 1.2rem !important;
        }}
        .stButton>button:hover {{
            background-color: #FFFF00 !important;
            color: #000000 !important;
        }}
        .stAlert {{
            background-color: #111100 !important;
            border: 2px solid #FFFF00 !important;
            color: #FFFF00 !important;
        }}
    </style>
    """
elif theme == "Color-Blind Safe (Navy & Gold)":
    custom_css = f"""
    <style>
        .stApp {{
            background-color: #0B192C !important;
            color: #FFFFFF !important;
            font-size: {font_scale}% !important;
        }}
        h1, h2, h3, h4, p, span, label, div {{
            color: #FFFFFF !important;
        }}
        .stButton>button {{
            background-color: #FF9F1C !important;
            color: #0B192C !important;
            border: 2px solid #FFFFFF !important;
            font-weight: bold !important;
            font-size: 1.15rem !important;
        }}
        .stButton>button:hover {{
            background-color: #FFAA33 !important;
        }}
        .stAlert {{
            background-color: #1E3E62 !important;
            color: #FFFFFF !important;
            border: 2px solid #FF9F1C !important;
        }}
    </style>
    """
else:
    custom_css = f"""
    <style>
        .stApp {{
            font-size: {font_scale}% !important;
        }}
    </style>
    """
st.markdown(custom_css, unsafe_allow_html=True)

# Helper function to speak text for IVR phone simulator
def trigger_ivr_speech(text: str, custom_rate: str = None):
    st.session_state.ivr_audio_text = text
    rate = custom_rate or st.session_state.ivr_speed_multiplier
    out_file = os.path.join(BASE_DIR, "model2_ivr_studyline", "simulated_phone_audio.mp3")
    synthesize_speech(text, out_file, voice=selected_voice, rate=rate)
    st.session_state.ivr_audio_file = out_file

# Helper function to deploy existing results to Model 2 IVR
def deploy_lesson_to_ivr(lesson_data: dict):
    ivr_dir = os.path.join(BASE_DIR, "model2_ivr_studyline")
    os.makedirs(ivr_dir, exist_ok=True)
    ivr_json_path = os.path.join(ivr_dir, "lesson_data.json")
    with open(ivr_json_path, "w", encoding="utf-8") as f:
        json.dump(lesson_data, f, indent=2, ensure_ascii=False)

    d1_audio = os.path.join(ivr_dir, "dialpad1_explanation.mp3")
    d2_audio = os.path.join(ivr_dir, "dialpad2_diagrams.mp3")
    d3_audio = os.path.join(ivr_dir, "dialpad3_summary.mp3")

    synthesize_speech(format_dialpad1_explanation(lesson_data), d1_audio, voice=selected_voice, rate=speed_rate)
    synthesize_speech(format_dialpad2_visuals(lesson_data), d2_audio, voice=selected_voice, rate=speed_rate)
    synthesize_speech(format_dialpad3_summary(lesson_data), d3_audio, voice=selected_voice, rate=speed_rate)
    return d3_audio

# ==============================================================================
# LECTURE SAFETY BUFFER & RETRY ENGINE
# ==============================================================================

def execute_buffered_synthesis(pending: dict, model_name: str, deploy_ivr_flag: bool):
    """
    Executes Gemini synthesis for preserved lecture data.
    Automatically handles 503 retry, and if failure occurs, keeps pending_lecture intact!
    """
    snaps = pending.get("snapshots", [])
    audio_file = pending.get("audio_file")
    status_box = st.empty()
    
    def on_status_update(msg: str):
        status_box.info(f"🤖 {msg}")

    with st.spinner(f"🤖 Synthesizing lecture with {model_name} (Safety Buffer Active)..."):
        try:
            results = process_classroom_lecture(
                snapshot_paths=snaps,
                audio_path=audio_file,
                output_dir=GENERATED_DIR,
                api_key=resolved_api_key,
                tts_voice=selected_voice,
                tts_rate=speed_rate,
                enable_audio_cues=enable_cues,
                model_name=model_name,
                deploy_to_ivr=deploy_ivr_flag,
                status_callback=on_status_update
            )
            st.session_state.latest_results = results
            st.session_state.pending_lecture = None
            st.session_state.synthesis_error = None
            st.balloons()
            st.success(f"✅ Successfully synthesized lecture using {model_name}!")
            if deploy_ivr_flag:
                st.markdown("""
                <div style="background-color: #0d3b2e; border: 2px solid #2ecc71; border-radius: 8px; padding: 14px; margin: 10px 0;">
                    <strong style="color: #2ecc71;">🚀 SUMMARY HAS BEEN RELEASED AT SERVER!</strong>
                    <span style="color: #ffffff;"> Dialpad 3 is now updated with the full lesson explanation on Exotel & Twilio.</span>
                </div>
                """, unsafe_allow_html=True)
            st.rerun()
        except Exception as e:
            st.session_state.synthesis_error = str(e)
            if enable_cues:
                play_error_tone()
            st.error(f"Synthesis paused: {e}")
            st.rerun()

def render_lecture_safety_buffer_panel(target_view: str = "Model 1"):
    """
    Renders the Safety Buffer and Retry UI.
    If synthesis fails or is interrupted (e.g. 503 server overload),
    the recorded blackboard snapshots and audio are 100% preserved here,
    allowing one-click retry with primary or fallback models without losing lecture data.
    """
    pending = st.session_state.get("pending_lecture")
    
    if pending:
        snaps = pending.get("snapshots", [])
        audio_file = pending.get("audio_file")
        source = pending.get("source", "Classroom Recording")
        publish_tgt = pending.get("publish_target", "🌟 Dual Publish (Both)")
        err = st.session_state.get("synthesis_error")
        snaps_count = len(snaps)
        has_audio = bool(audio_file and os.path.exists(audio_file))
        audio_status = "1 Audio Recording (.wav)" if has_audio else "No Audio"

        st.markdown("---")
        
        # Display high-contrast alert card
        if err:
            st.markdown(f"""
            <div style="background-color: #2b0b0b; border: 2px solid #ff4d4f; border-radius: 8px; padding: 16px; margin: 12px 0;">
                <h3 style="color: #ff7875; margin-top: 0; font-size: 1.25em;">⚠️ SYNTHESIS PAUSED / HEAVY SERVER LOAD (503)</h3>
                <p style="color: #ffffff; font-size: 1.0em; margin-bottom: 8px;">
                    <strong>API Status:</strong> <code>{html_lib.escape(str(err)[:280])}</code>
                </p>
                <p style="color: #52c41a; font-weight: bold; font-size: 1.05em; margin-bottom: 0;">
                    🛡️ SAFETY BUFFER ACTIVE: Your classroom lecture ({snaps_count} blackboard snapshot(s), {audio_status}) is <strong>100% PRESERVED</strong>!
                    The recorded class was NOT lost. Use the retry buttons below to synthesize immediately.
                </p>
            </div>
            """, unsafe_allow_html=True)
        else:
            st.markdown(f"""
            <div style="background-color: #0b1d3a; border: 2px solid #1890ff; border-radius: 8px; padding: 14px; margin: 12px 0;">
                <h4 style="color: #69c0ff; margin-top: 0; font-size: 1.15em;">🛡️ LECTURE SAFETY BUFFER: Recording Preserved</h4>
                <p style="color: #ffffff; margin-bottom: 0;">
                    {snaps_count} blackboard snapshot(s) and {audio_status} from <em>{source}</em> are ready to synthesize.
                </p>
            </div>
            """, unsafe_allow_html=True)

        # Preserved Media Preview (Audio + Snapshots)
        with st.expander("🎧 Preview Preserved Lecture Media in Safety Buffer", expanded=False):
            if has_audio:
                st.write("🔊 **Preserved Classroom Audio:**")
                st.audio(audio_file)
            if snaps:
                st.write(f"🖼️ **Preserved Whiteboard Snapshots ({snaps_count}):**")
                cols = st.columns(min(4, max(1, snaps_count)))
                for idx, sp in enumerate(snaps):
                    with cols[idx % 4]:
                        if os.path.exists(sp):
                            st.image(sp, caption=f"Snap #{idx+1}", use_container_width=True)

        # Action / Retry Buttons (4 columns)
        st.markdown("#### 🔄 Retry Actions & Model Fallbacks:")
        c1, c2, c3, c4 = st.columns(4)
        
        deploy_ivr_flag = ("Teacher" in publish_tgt or "Dual Publish" in publish_tgt or "2G Phone" in publish_tgt or "Model 2" in target_view)

        with c1:
            if st.button("🔄 [Retry Synthesis Now]", key=f"btn_retry_primary_{target_view}", use_container_width=True, help="Retry with primary model (Gemini 3.5 Flash Lite) with exponential retry"):
                execute_buffered_synthesis(pending, selected_ai_model, deploy_ivr_flag)

        with c2:
            if st.button("🔀 [Retry with Gemini 2.5 Flash]", key=f"btn_retry_25_{target_view}", use_container_width=True, help="Bypass 3.5 server heavy load by forcing Gemini 2.5 Flash"):
                execute_buffered_synthesis(pending, "gemini-2.5-flash", deploy_ivr_flag)

        with c3:
            if st.button("⚡ [Retry with Gemini 1.5 Flash]", key=f"btn_retry_15_{target_view}", use_container_width=True, help="Ultra-fast fallback using Gemini 1.5 Flash"):
                execute_buffered_synthesis(pending, "gemini-1.5-flash", deploy_ivr_flag)

        with c4:
            if st.button("🗑️ [Discard Preserved Lecture]", key=f"btn_discard_pending_{target_view}", use_container_width=True, help="Clear this recording if you wish to record a new class"):
                st.session_state.pending_lecture = None
                st.session_state.synthesis_error = None
                st.info("Preserved recording buffer cleared.")
                st.rerun()

        st.markdown("---")

def render_disk_recovery_option(target_view: str = "Model 1"):
    """Check if previous session recordings exist on disk and allow one-click recovery."""
    if st.session_state.get("pending_lecture") is not None:
        return
        
    snaps_dir = os.path.join(RECORDINGS_DIR, "snapshots")
    audio_path = os.path.join(RECORDINGS_DIR, "lecture_audio.wav")
    
    saved_snaps = []
    if os.path.exists(snaps_dir):
        saved_snaps = sorted([os.path.join(snaps_dir, f) for f in os.listdir(snaps_dir) if f.lower().endswith(('.jpg', '.jpeg', '.png'))])
    has_audio = os.path.exists(audio_path)
    
    if saved_snaps or has_audio:
        with st.expander(f"💾 Disk Recovery: Load Previous Session Recording ({target_view})", expanded=False):
            st.write(f"Found **{len(saved_snaps)} whiteboard snapshot(s)** and **{'1 audio recording' if has_audio else 'no audio'}** saved on disk.")
            if st.button("📥 Load Saved Lecture into Safety Buffer", key=f"btn_load_disk_rec_{target_view}"):
                st.session_state.pending_lecture = {
                    "snapshots": saved_snaps,
                    "audio_file": audio_path if has_audio else None,
                    "publish_target": "🌟 Dual Publish (Both)",
                    "source": "Disk Saved Recording",
                    "timestamp": time.time()
                }
                st.session_state.synthesis_error = None
                st.rerun()

def render_tap_to_speak_bar(target_view: str = "Model 1", current_publish_target: str = "🌟 Dual Publish (Both)"):
    """Optional Native Audio Input bar via st.audio_input parsed by Gemini."""
    with st.expander("🎤 Alternative: Tap-to-Speak Voice Bar (Gemini Audio Parser)", expanded=False):
        audio_cmd = st.audio_input(
            "Tap to record a short voice command (e.g. 'Start lecture', 'Listen file', 'Download notes', 'Read summary')",
            key=f"audio_input_cmd_{target_view}"
        )
        if audio_cmd:
            audio_bytes = audio_cmd.read()
            with st.spinner("🤖 Recognizing your voice command with Gemini..."):
                parsed = parse_voice_command(audio_bytes, api_key=resolved_api_key)
                cmd = parsed.get("command", "UNKNOWN")
                transcript = parsed.get("transcript", "")
                
                st.info(f"🗣️ Heard: *\"{transcript}\"* ➔ Action: **{cmd}**")
                
                if cmd == "START_LECTURE":
                    if not st.session_state.is_recording:
                        st.session_state.recorder.start(
                            camera_index=0,
                            snapshot_interval=15,
                            enable_audio_cues=enable_cues
                        )
                        st.session_state.is_recording = True
                        st.session_state.recording_start_time = time.time()
                        st.success("✅ Classroom Recording Started via Voice Command!")
                        st.rerun()
                    else:
                        st.warning("Recording is already in progress.")

                elif cmd == "STOP_LECTURE":
                    if st.session_state.is_recording:
                        snaps, a_file = st.session_state.recorder.stop(enable_audio_cues=enable_cues)
                        st.session_state.is_recording = False
                        st.session_state.recording_start_time = None
                        deploy_ivr_flag = ("Teacher" in current_publish_target or "Dual Publish" in current_publish_target)
                        st.session_state.pending_lecture = {
                            "snapshots": snaps,
                            "audio_file": a_file,
                            "publish_target": current_publish_target,
                            "source": f"{target_view}: Voice Command",
                            "timestamp": time.time()
                        }
                        st.session_state.synthesis_error = None
                        execute_buffered_synthesis(st.session_state.pending_lecture, selected_ai_model, deploy_ivr_flag)
                    else:
                        st.info("No active recording to stop.")

                elif cmd == "LISTEN_FILE":
                    if st.session_state.latest_results and st.session_state.latest_results.get("audio_path"):
                        st.success("🔊 Playing tutor audio lesson...")
                        st.audio(st.session_state.latest_results["audio_path"], autoplay=True)
                    else:
                        d3 = os.path.join(BASE_DIR, "model2_ivr_studyline", "dialpad3_summary.mp3")
                        if os.path.exists(d3):
                            st.audio(d3, autoplay=True)
                        else:
                            st.warning("No lesson audio has been synthesized yet.")

                elif cmd == "READ_SUMMARY":
                    lesson = load_current_lesson()
                    sum_text = lesson.get("two_sentence_summary", "No summary recorded.")
                    st.info(f"📖 Summary: {sum_text}")
                    trigger_ivr_speech(f"Classroom Summary: {sum_text}")

                elif cmd == "DOWNLOAD_PDF":
                    if st.session_state.latest_results and st.session_state.latest_results.get("pdf_path"):
                        p = st.session_state.latest_results["pdf_path"]
                        if os.path.exists(p):
                            with open(p, "rb") as f:
                                st.download_button("⬇️ Click here to download Accessible PDF", f.read(), file_name="accessible_study_notes.pdf", key=f"dl_pdf_voice_{target_view}")
                    else:
                        st.warning("PDF study notes are not generated yet.")

                elif cmd == "DOWNLOAD_AUDIO":
                    if st.session_state.latest_results and st.session_state.latest_results.get("audio_path"):
                        ap = st.session_state.latest_results["audio_path"]
                        if os.path.exists(ap):
                            with open(ap, "rb") as f:
                                st.download_button("⬇️ Click here to download Tutor MP3", f.read(), file_name="accessible_tutor_lesson.mp3", key=f"dl_mp3_voice_{target_view}")
                    else:
                        st.warning("Tutor audio is not synthesized yet.")

                elif cmd == "RETRY":
                    if st.session_state.pending_lecture:
                        deploy_ivr_flag = ("Teacher" in current_publish_target or "Dual Publish" in current_publish_target)
                        execute_buffered_synthesis(st.session_state.pending_lecture, selected_ai_model, deploy_ivr_flag)
                    else:
                        st.info("No failed lecture pending in safety buffer.")

# ==============================================================================
# PERSISTENT "HEY GOOGLE" ALWAYS-ON VOICE COMMANDER (TOP-LEVEL, NO IFRAME)
# ==============================================================================
st.html(get_voice_assistant_html(), unsafe_allow_javascript=True)

# ==============================================================================
# VIEW 1: MODEL 1 - ACCESSIBLE CLASSROOM STUDIO
# ==============================================================================
if "Model 1" in selected_model:
    st.title("🎓 Model 1: Sight One Continuous Classroom Studio")
    st.markdown("""
    **Continuous classroom audio and blackboard capture for visually impaired students.**  
    *Transcribes, removes classroom noise, describes blackboard diagrams using clock-face spatial mental anchors, and speaks natural neural audio.*
    """)

    # Operational Status Banner
    if st.session_state.is_recording:
        elapsed = int(time.time() - st.session_state.recording_start_time)
        snaps_count = len(st.session_state.recorder.snapshot_paths)
        st.warning(f"🔴 **RECORDING IN PROGRESS** | Elapsed: {elapsed}s | Board Snapshots Captured: {snaps_count}")
    else:
        st.info("⚪ **STANDBY MODE** | Ready to capture classroom lecture.")

    # 1. Lecture Safety Buffer & Retry Panel (Preserves lecture on 503 error / interruptions)
    render_lecture_safety_buffer_panel(target_view="Model 1")
    render_disk_recovery_option(target_view="Model 1")

    # Post-Capture Destination Selector
    publish_target = st.radio(
        "🎯 Post-Capture Destination (How to output this lecture):",
        [
            "🎓 Student Mode (Personal MP3 Tutor + Accessible PDF)",
            "📞 Teacher Mode (Publish to 2G Phone Line: Key 1 Full | Key 2 Visuals | Key 3 Summary)",
            "🌟 Dual Publish (Both Student Pack + IVR Phone Line simultaneously)"
        ],
        index=2,
        help="Choose whether to generate student study files, push to the telephone line for keypad phones, or both."
    )

    # Optional Tap-to-Speak bar (honors live publish_target)
    render_tap_to_speak_bar(target_view="Model 1", current_publish_target=publish_target)

    col1, col2 = st.columns(2)

    with col1:
        # START BUTTON
        start_disabled = st.session_state.is_recording
        if st.button("▶ [1] START CLASS RECORDING", disabled=start_disabled, use_container_width=True):
            st.session_state.recorder.start(
                camera_index=0,
                snapshot_interval=15,
                enable_audio_cues=enable_cues
            )
            st.session_state.is_recording = True
            st.session_state.recording_start_time = time.time()
            st.rerun()

    with col2:
        # STOP BUTTON
        stop_disabled = not st.session_state.is_recording
        if st.button("■ [2] END CLASS & PROCESS LECTURE", disabled=stop_disabled, use_container_width=True):
            with st.spinner("Stopping capture and finalizing audio buffers..."):
                snaps, audio_file = st.session_state.recorder.stop(enable_audio_cues=enable_cues)
                st.session_state.is_recording = False
                st.session_state.recording_start_time = None
            
            st.success(f"Capture completed: {len(snaps)} whiteboard snapshots and audio recorded.")
            
            deploy_ivr_flag = ("Teacher Mode" in publish_target or "Dual Publish" in publish_target)
            
            # PRESERVE IN SAFETY BUFFER IMMEDIATELY BEFORE API CALL
            st.session_state.pending_lecture = {
                "snapshots": snaps,
                "audio_file": audio_file,
                "publish_target": publish_target,
                "source": "Model 1: Live Class Recording",
                "timestamp": time.time()
            }
            st.session_state.synthesis_error = None

            # Execute synthesis with automatic 503 retry and safety buffer preservation
            execute_buffered_synthesis(st.session_state.pending_lecture, selected_ai_model, deploy_ivr_flag)

    st.markdown("---")

    # Option B: Manual File Upload
    with st.expander("📁 Alternative: Upload Pre-Recorded Whiteboard Images & Audio"):
        st.write("If you already have photos of the board or recorded audio:")
        up_images = st.file_uploader("Upload Board Snapshots", type=["jpg", "jpeg", "png"], accept_multiple_files=True)
        up_audio = st.file_uploader("Upload Class Audio Recording", type=["wav", "mp3", "m4a"])
        
        up_publish_target = st.radio(
            "Upload Destination:",
            [
                "🎓 Student Mode (MP3 + PDF)",
                "📞 Teacher Mode (Publish to 2G Phone Line - Summary on Dialpad 3)",
                "🌟 Dual Publish (Both)"
            ],
            index=2,
            key="up_dest"
        )

        if st.button("🚀 Process Uploaded Files", key="btn_upload"):
            if not up_images and not up_audio:
                st.error("Please provide at least one whiteboard image or audio recording.")
            else:
                os.makedirs(TEMP_UPLOAD_DIR, exist_ok=True)
                saved_img_paths = []
                for img in up_images:
                    path = os.path.join(TEMP_UPLOAD_DIR, img.name)
                    with open(path, "wb") as f:
                        f.write(img.getbuffer())
                    saved_img_paths.append(path)
                    
                saved_audio_path = None
                if up_audio:
                    saved_audio_path = os.path.join(TEMP_UPLOAD_DIR, up_audio.name)
                    with open(saved_audio_path, "wb") as f:
                        f.write(up_audio.getbuffer())

                deploy_ivr_flag = ("Teacher Mode" in up_publish_target or "Dual Publish" in up_publish_target)

                # PRESERVE IN SAFETY BUFFER IMMEDIATELY BEFORE API CALL
                st.session_state.pending_lecture = {
                    "snapshots": saved_img_paths,
                    "audio_file": saved_audio_path,
                    "publish_target": up_publish_target,
                    "source": "Model 1: Uploaded Lecture Files",
                    "timestamp": time.time()
                }
                st.session_state.synthesis_error = None

                execute_buffered_synthesis(st.session_state.pending_lecture, selected_ai_model, deploy_ivr_flag)

    # Results Showcase
    if st.session_state.latest_results:
        res = st.session_state.latest_results
        data = res.get("lesson_data", {})
        audio_path = res.get("audio_path")
        pdf_path = res.get("pdf_path")
        ivr_deployed = res.get("ivr_deployed", False)
        dialpad3_audio = res.get("dialpad3_audio_path")

        st.markdown("## 🎧 Synthesized Accessible Study Materials")
        
        # Title & Summary + Hidden Voice Data Anchors
        summary_short_val = data.get("two_sentence_summary", "")
        summary_3_5_val = data.get("lecture_summary_3_to_5_min", "") or summary_short_val
        diagrams_list = data.get("spatial_diagrams", [])
        formulas_list = data.get("formulas_and_definitions", [])

        diagram_speech_parts = []
        for idx, d_item in enumerate(diagrams_list, 1):
            diagram_speech_parts.append(
                f"Figure {idx}: {d_item.get('diagram_name', '')}. "
                f"{d_item.get('spatial_overview', '')}. "
                f"Positions: {'. '.join(d_item.get('clock_step_by_step', []))}. "
                f"{d_item.get('tactile_mental_walkthrough', '')}"
            )
        diagram_speech = " ".join(diagram_speech_parts) or "No whiteboard diagrams detected."

        formula_speech_parts = []
        for f_item in formulas_list:
            formula_speech_parts.append(
                f"{f_item.get('concept_name', '')}: {f_item.get('spoken_accessible_form', '')}. "
                f"Where {'. '.join(f_item.get('variable_breakdown', []))}."
            )
        formula_speech = " ".join(formula_speech_parts) or "No formulas recorded."

        st.markdown(
            f'<div id="so-summary-text-data" data-summary="{html_lib.escape(summary_3_5_val, quote=True)}"></div>'
            f'<div id="so-diagram-text-data" data-diagram="{html_lib.escape(diagram_speech, quote=True)}"></div>'
            f'<div id="so-formula-text-data" data-formulas="{html_lib.escape(formula_speech, quote=True)}"></div>',
            unsafe_allow_html=True
        )

        st.subheader(f"📖 {data.get('lesson_title', 'Lesson')} ({data.get('subject_area', 'General')})")
        st.info(f"**Quick-Listen Headline:** {summary_short_val}")
        if summary_3_5_val and summary_3_5_val != summary_short_val:
            with st.expander("⏱️ 3 to 5 Minute Structured Summary (Dialpad 3)", expanded=False):
                st.write(summary_3_5_val)

        # IVR Deployment Status Callout
        if ivr_deployed:
            st.markdown("""
            <div style="background-color: #0d3b2e; border: 2px solid #2ecc71; border-radius: 8px; padding: 16px; margin: 15px 0;">
                <h3 style="color: #2ecc71; margin-top: 0; font-size: 1.3em;">🚀 LECTURE HAS BEEN RELEASED AT SERVER!</h3>
                <p style="color: #ffffff; margin-bottom: 6px; font-size: 1.05em;">
                    Full explanation, shapes/diagrams, and summary are now <strong>LIVE on your telephony server</strong>.
                </p>
                <p style="color: #64ffda; margin-bottom: 0; font-size: 0.95em;">
                    📞 Phone Keys: <strong>Key 1</strong> = Full Uncapped Class Explanation | <strong>Key 2</strong> = Shapes, Diagrams, Graphs &amp; Images | <strong>Key 3</strong> = 3–5 Min Summary
                </p>
            </div>
            """, unsafe_allow_html=True)
            if dialpad3_audio and os.path.exists(dialpad3_audio):
                st.markdown("🔊 **Preview Dialpad 3 (3 to 5 Minute Summary Audio):**")
                st.markdown('<div id="so-summary-audio-anchor"></div>', unsafe_allow_html=True)
                st.audio(dialpad3_audio, format="audio/mp3")
        else:
            # One-click button to push to phone line now!
            if st.button("📤 Push This Lesson to 2G IVR Phone Line (Map Summary to Dialpad 3)", key="btn_push_ivr_now"):
                d3_audio = deploy_lesson_to_ivr(data)
                res["ivr_deployed"] = True
                res["dialpad3_audio_path"] = d3_audio
                st.session_state.latest_results = res
                st.markdown("""
                <div style="background-color: #0d3b2e; border: 2px solid #2ecc71; border-radius: 8px; padding: 14px; margin: 10px 0;">
                    <strong style="color: #2ecc71;">🚀 Summary has been released at server!</strong>
                    <span style="color: #ffffff;"> Dialpad 3 is now updated on Exotel & Twilio.</span>
                </div>
                """, unsafe_allow_html=True)
                st.rerun()

        # Audio Player & Downloads
        col_a, col_b, col_c = st.columns([2, 1, 1])
        
        with col_a:
            if audio_path and os.path.exists(audio_path):
                st.markdown('<div id="so-tutor-audio-anchor"></div>', unsafe_allow_html=True)
                st.audio(audio_path, format="audio/mp3")

        with col_b:
            if audio_path and os.path.exists(audio_path):
                with open(audio_path, "rb") as af:
                    st.download_button(
                        label="⬇️ Download Tutor MP3",
                        data=af.read(),
                        file_name="accessible_tutor_lesson.mp3",
                        mime="audio/mp3",
                        use_container_width=True
                    )

        with col_c:
            if pdf_path and os.path.exists(pdf_path):
                with open(pdf_path, "rb") as pf:
                    st.download_button(
                        label="📄 Download Accessible PDF",
                        data=pf.read(),
                        file_name="accessible_study_notes.pdf",
                        mime="application/pdf",
                        use_container_width=True
                    )

        # Detailed Accordions
        tab1, tab2, tab3, tab4, tab5 = st.tabs([
            "🧭 1. Spatial Diagrams (Mental Map)",
            "📐 2. Spoken Formulas",
            "❓ 3. Review Quiz",
            "📜 4. Full Tutor Speech Script",
            "📷 5. Board Snapshots Gallery"
        ])

        with tab1:
            diagrams = data.get("spatial_diagrams", [])
            if diagrams:
                for idx, d in enumerate(diagrams, 1):
                    st.markdown(f"### Figure {idx}: {d.get('diagram_name')}")
                    st.markdown(f"**Canvas Overview:** {d.get('spatial_overview')}")
                    st.markdown("**Clock-Face Spatial Positions:**")
                    for step in d.get("clock_step_by_step", []):
                        st.write(f"- {step}")
                    st.success(f"**Tactile Tracing Guide:** {d.get('tactile_mental_walkthrough')}")
                    st.markdown("---")
            else:
                st.write("No whiteboard diagrams detected in this session.")

        with tab2:
            formulas = data.get("formulas_and_definitions", [])
            if formulas:
                for f_item in formulas:
                    st.markdown(f"### {f_item.get('concept_name')}")
                    st.code(f_item.get("written_notation"))
                    st.markdown(f"🔊 **Spoken Form:** *\"{f_item.get('spoken_accessible_form')}\"*")
                    for var in f_item.get("variable_breakdown", []):
                        st.write(f"- {var}")
                    st.markdown("---")
            else:
                st.write("No mathematical formulas recorded in this session.")

        with tab3:
            quiz = data.get("quiz_questions", [])
            if quiz:
                for idx, q in enumerate(quiz, 1):
                    st.markdown(f"**Q{idx}: {q.get('question')}**")
                    for opt in q.get("options", []):
                        st.write(f"- {opt}")
                    with st.expander(f"Reveal Answer for Q{idx}"):
                        st.write(f"**Answer:** {q.get('correct_answer')}")
                        st.write(f"**Explanation:** {q.get('audio_explanation')}")
                    st.markdown("---")
            else:
                st.write("No quiz questions generated.")

        with tab4:
            st.write(data.get("complete_audio_tutor_script", "No script available."))

        with tab5:
            # Whiteboard snapshots gallery (current lecture first)
            snap_files = [p for p in res.get("snapshot_paths", []) if p and os.path.exists(p)]
            if not snap_files:
                snaps_dir = os.path.join(RECORDINGS_DIR, "snapshots")
                if os.path.exists(snaps_dir):
                    snap_files = sorted(
                        [os.path.join(snaps_dir, f) for f in os.listdir(snaps_dir) if f.lower().endswith(('.jpg', '.jpeg', '.png'))]
                    )[-6:]
            if snap_files:
                st.write(f"Showing {len(snap_files)} whiteboard snapshot(s) from this session:")
                cols = st.columns(min(3, len(snap_files)))
                for i, sf_path in enumerate(snap_files):
                    with cols[i % 3]:
                        st.image(sf_path, caption=f"Snapshot #{i+1}", use_container_width=True)
            else:
                st.write("No recording snapshots available for this session.")

# ==============================================================================
# VIEW 2: MODEL 2 - KEYPAD PHONE STUDY LINE (IVR BRIDGE)
# ==============================================================================
else:
    st.title("📞 Model 2: Sight One 2G Keypad Phone Study Line")
    st.markdown("""
    **Zero-Internet, Zero-Smartphone Assistive Dial-In for Rural & Underprivileged Blind Students.**  
    *Teachers record the blackboard and audio, publish to the phone line, and students dial in from any basic $10 phone. Tapping dialpad **3** reads the lesson summary.*
    """)

    lesson_data = load_current_lesson()
    title = lesson_data.get("lesson_title", "Classroom Lecture")
    summary = lesson_data.get("two_sentence_summary", "")

    st.markdown(
        f'<div id="so-summary-text-data" data-summary="{html_lib.escape(summary, quote=True)}"></div>',
        unsafe_allow_html=True
    )

    # Live Server Release Status Banner
    st.markdown(f"""
    <div style="background-color: #0d3b2e; border: 2px solid #2ecc71; border-radius: 8px; padding: 12px 18px; margin: 10px 0 20px 0;">
        <span style="color: #2ecc71; font-weight: bold; font-size: 1.15em;">📢 LECTURE HAS BEEN RELEASED AT SERVER:</span>
        <span style="color: #ffffff; font-size: 1.05em;"> Active lesson for <strong>"{html_lib.escape(title)}"</strong> is LIVE: <strong>Key 1</strong> (Full Explanation) | <strong>Key 2</strong> (Shapes, Diagrams, Graphs &amp; Images) | <strong>Key 3</strong> (3–5 Min Summary).</span>
    </div>
    """, unsafe_allow_html=True)

    # Top Section: Teacher Live Capture & Upload to Server Line
    with st.expander("🎥 Teacher Section: Live Class Board & Audio Capture (Publish to Dialpad 3)", expanded=True):
        st.markdown("#### Record Class Live & Deploy Directly to Keypad Phone Line:")
        
        # Optional Tap-to-Speak Voice Bar (Always-On Hey Google bar is active at the top)
        render_tap_to_speak_bar(target_view="Model 2", current_publish_target="📞 Teacher Mode (Publish to 2G Phone Line - Summary on Dialpad 3)")

        # Safety Buffer & Disk Recovery inside Model 2 Teacher Section
        render_lecture_safety_buffer_panel(target_view="Model 2")
        render_disk_recovery_option(target_view="Model 2")

        if st.session_state.is_recording:
            elapsed = int(time.time() - st.session_state.recording_start_time)
            snaps_count = len(st.session_state.recorder.snapshot_paths)
            st.warning(f"🔴 **RECORDING ACTIVE (Model 2)** | Elapsed: {elapsed}s | Board Snapshots: {snaps_count}")
        else:
            st.info("⚪ **STANDBY** | Click below to start capturing the whiteboard and lecture audio.")

        m2_c1, m2_c2 = st.columns(2)
        with m2_c1:
            if st.button("▶ [1] START CLASS BOARD & AUDIO CAPTURE", key="m2_start", disabled=st.session_state.is_recording, use_container_width=True):
                st.session_state.recorder.start(
                    camera_index=0,
                    snapshot_interval=15,
                    enable_audio_cues=enable_cues
                )
                st.session_state.is_recording = True
                st.session_state.recording_start_time = time.time()
                st.rerun()

        with m2_c2:
            if st.button("■ [2] END & PUBLISH TO PHONE LINE (DIALPAD 3)", key="m2_stop", disabled=not st.session_state.is_recording, use_container_width=True):
                with st.spinner("Stopping capture and finalizing audio..."):
                    snaps, audio_file = st.session_state.recorder.stop(enable_audio_cues=enable_cues)
                    st.session_state.is_recording = False
                    st.session_state.recording_start_time = None
                
                # PRESERVE IN SAFETY BUFFER IMMEDIATELY BEFORE API CALL
                st.session_state.pending_lecture = {
                    "snapshots": snaps,
                    "audio_file": audio_file,
                    "publish_target": "📞 Teacher Mode (Publish to 2G Phone Line - Summary on Dialpad 3)",
                    "source": "Model 2: Live Teacher Capture",
                    "timestamp": time.time()
                }
                st.session_state.synthesis_error = None

                execute_buffered_synthesis(st.session_state.pending_lecture, selected_ai_model, deploy_ivr_flag=True)

        # Alternative: Photo upload for teachers who take manual pictures
        st.markdown("---")
        st.markdown("##### Or Upload Board Photo & Audio Manually:")
        t_col1, t_col2 = st.columns(2)
        with t_col1:
            teacher_board = st.file_uploader("Upload Blackboard Photo", type=["jpg", "png", "jpeg"], key="ivr_teacher_board")
        with t_col2:
            teacher_audio = st.file_uploader("Upload Lecture Audio (Optional)", type=["wav", "mp3"], key="ivr_teacher_audio")

        if st.button("⚙️ Process Photo & Publish to Dialpad 3", key="btn_gen_ivr"):
            if not teacher_board:
                st.error("Please upload a whiteboard photo.")
            else:
                os.makedirs(TEMP_UPLOAD_DIR, exist_ok=True)
                b_path = os.path.join(TEMP_UPLOAD_DIR, teacher_board.name)
                with open(b_path, "wb") as f:
                    f.write(teacher_board.getbuffer())

                a_path = None
                if teacher_audio:
                    a_path = os.path.join(TEMP_UPLOAD_DIR, teacher_audio.name)
                    with open(a_path, "wb") as f:
                        f.write(teacher_audio.getbuffer())

                # PRESERVE IN SAFETY BUFFER IMMEDIATELY BEFORE API CALL
                st.session_state.pending_lecture = {
                    "snapshots": [b_path],
                    "audio_file": a_path,
                    "publish_target": "📞 Teacher Mode (Publish to 2G Phone Line - Summary on Dialpad 3)",
                    "source": "Model 2: Manual Board Upload",
                    "timestamp": time.time()
                }
                st.session_state.synthesis_error = None

                execute_buffered_synthesis(st.session_state.pending_lecture, selected_ai_model, deploy_ivr_flag=True)

    st.markdown("---")

    # Bottom Section: Student Experience & Virtual Phone
    col_phone, col_info = st.columns([1, 1])

    with col_phone:
        st.markdown("### 📱 Virtual 2G Keypad Phone (Interactive)")
        
        # Phone LCD Screen
        call_status = "📞 CONNECTED: Sight One Study Line" if st.session_state.ivr_call_active else "📵 OFF-HOOK / READY TO DIAL"
        st.markdown(f"""
        <div style="background-color: #2b3a4a; color: #64ffda; padding: 15px; border-radius: 8px; font-family: monospace; border: 2px solid #52796f; margin-bottom: 15px;">
            <div><strong>STATUS:</strong> {call_status}</div>
            <div style="margin-top: 6px;"><strong>ACTIVE LESSON:</strong> {title[:40]}...</div>
            <div style="margin-top: 4px; font-size: 0.9em; color: #ffd166;"><strong>DIALPAD 3 READY:</strong> Spoken Summary Loaded</div>
        </div>
        """, unsafe_allow_html=True)

        greeting_summary = lesson_data.get("lecture_summary_3_to_5_min") or summary
        # Call / Hang-up Controls
        c_dial1, c_dial2 = st.columns(2)
        with c_dial1:
            if st.button("🟢 DIAL STUDY LINE", use_container_width=True, disabled=st.session_state.ivr_call_active):
                st.session_state.ivr_call_active = True
                greeting = (
                    f"Welcome to the Sight One Classroom Study Line for {title}. "
                    "For the complete, uncapped explanation of the entire class, press 1. "
                    "For explanations of important shapes, diagrams, graphs, and images, press 2. "
                    "For a focused 3 to 5 minute summary of the lecture, press 3. "
                    "To receive full study notes via SMS text message, press 9."
                )
                trigger_ivr_speech(greeting)
                st.rerun()

        with c_dial2:
            if st.button("🔴 HANG UP", use_container_width=True, disabled=not st.session_state.ivr_call_active):
                st.session_state.ivr_call_active = False
                st.session_state.ivr_audio_text = "Call terminated. Student hung up."
                st.session_state.ivr_audio_file = None
                st.rerun()

        # Keypad Buttons (3x4 Grid)
        st.markdown("#### 🔢 Physical Keypad (DTMF)")
        k_col1, k_col2, k_col3 = st.columns(3)
        
        disabled_keys = not st.session_state.ivr_call_active

        with k_col1:
            if st.button("⭐ 1\n[Full Explain]", use_container_width=True, disabled=disabled_keys, help="Complete, uncapped classroom explanation (no time limit)"):
                trigger_ivr_speech(format_dialpad1_explanation(lesson_data, include_nav_footer=True))
                st.rerun()

            if st.button("4\n[Speed 1.0x]", use_container_width=True, disabled=disabled_keys, help="Normal speech speed"):
                st.session_state.ivr_speed_multiplier = "+0%"
                trigger_ivr_speech("Audio speed set to normal 1.0x speed. Returning to main menu.", custom_rate="+0%")
                st.rerun()

            if st.button("7", use_container_width=True, disabled=disabled_keys):
                trigger_ivr_speech("Key 7 pressed. No assigned option.")
                st.rerun()

            if st.button("*", use_container_width=True, disabled=disabled_keys):
                trigger_ivr_speech("Returning to main menu.")
                st.rerun()

        with k_col2:
            if st.button("🧭 2\n[Shapes/Graphs]", use_container_width=True, disabled=disabled_keys, help="Important shapes, diagrams, graphs, and whiteboard images"):
                trigger_ivr_speech(format_dialpad2_visuals(lesson_data, include_nav_footer=True))
                st.rerun()

            if st.button("5\n[Speed 1.3x]", use_container_width=True, disabled=disabled_keys, help="Fast speech speed for screen reader users"):
                st.session_state.ivr_speed_multiplier = "+30%"
                trigger_ivr_speech("Audio speed set to fast 1.3x speed. Returning to main menu.", custom_rate="+30%")
                st.rerun()

            if st.button("8", use_container_width=True, disabled=disabled_keys):
                trigger_ivr_speech("Key 8 pressed.")
                st.rerun()

            if st.button("0", use_container_width=True, disabled=disabled_keys):
                trigger_ivr_speech("Operator assistance is currently unavailable.")
                st.rerun()

        with k_col3:
            if st.button("📝 3\n[3-5m Summary]", use_container_width=True, disabled=disabled_keys, help="Focused 3 to 5 minute lecture summary"):
                trigger_ivr_speech(format_dialpad3_summary(lesson_data, include_nav_footer=True))
                st.rerun()

            if st.button("6", use_container_width=True, disabled=disabled_keys):
                trigger_ivr_speech("Key 6 pressed.")
                st.rerun()

            if st.button("9\n[SMS Notes]", use_container_width=True, disabled=disabled_keys):
                resp = "Text message request registered. A link with your high-contrast study notes has been dispatched to your mobile phone via SMS."
                trigger_ivr_speech(resp)
                st.rerun()

            if st.button("#", use_container_width=True, disabled=disabled_keys):
                trigger_ivr_speech("Option confirmed.")
                st.rerun()

        # Dedicated Dialpad 1 / 2 / 3 Content Inspector
        st.markdown("---")
        with st.expander("📖 Stored Content Mapped to Dialpad Keys (1, 2, 3)", expanded=True):
            full_tutor = lesson_data.get("complete_audio_tutor_script", "")
            st.markdown(f"**Topic:** {title}")
            st.markdown(f"**Dialpad 3 (3–5 Min Summary):** {greeting_summary}")
            if full_tutor:
                st.markdown(f"**Dialpad 1 (Complete Uncapped Explanation):**\n\n> {full_tutor}")

            d1_audio = os.path.join(BASE_DIR, "model2_ivr_studyline", "dialpad1_explanation.mp3")
            d2_audio = os.path.join(BASE_DIR, "model2_ivr_studyline", "dialpad2_diagrams.mp3")
            d3_audio = os.path.join(BASE_DIR, "model2_ivr_studyline", "dialpad3_summary.mp3")
            if os.path.exists(d1_audio):
                st.markdown("🔊 **Dialpad 1 Audio (Full Explanation):**")
                st.markdown('<div id="so-tutor-audio-anchor"></div>', unsafe_allow_html=True)
                st.audio(d1_audio, format="audio/mp3")
            if os.path.exists(d2_audio):
                st.markdown("🔊 **Dialpad 2 Audio (Shapes, Diagrams, Graphs & Images):**")
                st.audio(d2_audio, format="audio/mp3")
            if os.path.exists(d3_audio):
                st.markdown("🔊 **Dialpad 3 Audio (3–5 Min Summary):**")
                st.audio(d3_audio, format="audio/mp3")

        # Phone Audio Output
        if st.session_state.ivr_audio_file and os.path.exists(st.session_state.ivr_audio_file):
            st.markdown("🔊 **Call Audio Heard by Student:**")
            st.audio(st.session_state.ivr_audio_file, format="audio/mp3", autoplay=True)

        if st.session_state.ivr_audio_text:
            st.info(f"💬 **Phone Voice Line:**\n\"{st.session_state.ivr_audio_text}\"")

    with col_info:
        st.markdown("### 🎙️ Dialpad Audio Previews (Keys 1, 2 & 3)")
        
        d1_preview_path = os.path.join(BASE_DIR, "model2_ivr_studyline", "dialpad1_explanation.mp3")
        d2_preview_path = os.path.join(BASE_DIR, "model2_ivr_studyline", "dialpad2_diagrams.mp3")
        d3_preview_path = os.path.join(BASE_DIR, "model2_ivr_studyline", "dialpad3_summary.mp3")

        if os.path.exists(d1_preview_path) or os.path.exists(d3_preview_path):
            if os.path.exists(d1_preview_path):
                st.write("**Keypad 1 — Full Class Explanation (Uncapped):**")
                st.audio(d1_preview_path, format="audio/mp3")
            if os.path.exists(d2_preview_path):
                st.write("**Keypad 2 — Shapes, Diagrams, Graphs & Images:**")
                st.audio(d2_preview_path, format="audio/mp3")
            if os.path.exists(d3_preview_path):
                st.write("**Keypad 3 — Short Lecture Summary (3–5 Min):**")
                st.markdown('<div id="so-summary-audio-anchor"></div>', unsafe_allow_html=True)
                st.audio(d3_preview_path, format="audio/mp3")
        else:
            if summary or lesson_data.get("complete_audio_tutor_script"):
                if st.button("🔊 Generate Dialpad 1, 2 & 3 Audio Previews Now", key="gen_d3_preview"):
                    deploy_lesson_to_ivr(lesson_data)
                    st.rerun()

        st.markdown("---")
        st.markdown("### 🏫 Live 2G Phone Deployment (Exotel & Twilio)")
        st.markdown("""
        To connect this to **real live telephone lines** so blind students can dial from actual 2G keypad phones:
        
        1. **Start the Flask Telephony Server:**
           ```bash
           cd model2_ivr_studyline
           python ivr_server.py
           ```
        2. **Create a public tunnel with ngrok:**
           ```bash
           ngrok http 5000
           ```
        3. **For Exotel (India):**
           - Set Passthru / Greeting URL to: `https://<your-subdomain>.ngrok-free.app/exotel`
           - **Key 1:** Complete, uncapped class explanation (no time limit — teaches until finished)
           - **Key 2:** Important shapes, diagrams, graphs &amp; whiteboard images
           - **Key 3:** Short 3 to 5 minute lecture summary
           
           > 💡 **CRUCIAL: Stop Call From Cutting Off After Playback (Exotel App Bazaar):**  
           > In Exotel App Bazaar, open the Greeting applet mapped to Keys 1, 2, or 3.  
           > Scroll to the bottom where it says **Next**:  
           > - If you leave "Next" empty, Exotel automatically hangs up as soon as audio finishes.  
           > - **To prevent the call from cutting off:** Connect the **Next** port back to your **IVR Menu** (or Greeting applet) so the student can replay or switch between Key 1, Key 2, and Key 3!
            
        4. **For Twilio:**
           - Set Voice webhook URL to: `https://<your-subdomain>.ngrok-free.app/voice` (POST).
        """)
