"""
Sight One Study Line -- Robust Flask + Twilio + Exotel IVR Backend (Model 2).
Provides an interactive 2G keypad phone dial-in study service for blind and low-income students.
Dialpad Navigation:
- Press 1: Complete, uncapped classroom explanation (no time limit — full blind-accessible teaching).
- Press 2: Spatial explanation of important shapes, diagrams, graphs, and images from the lecture.
- Press 3: Short 3 to 5 minute structured lecture summary.
- Press 9: Send study notes link via SMS.
Features:
- XML-safe sanitization and multi-chunk <Say> splitting for unlimited-length explanations.
- Non-dropping Call Tree: All options wrapped in <Gather> with <Redirect method="GET"> to keep calls alive.
"""

import os
import gc
import sys
import json
import re
import io
import time
import shutil
import hashlib
import mimetypes
import tempfile
import threading
import urllib.request
from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
from typing import List, Dict, Any, Optional
from xml.sax.saxutils import escape
from flask import (
    Flask,
    request,
    Response,
    jsonify,
    render_template,
    send_file,
    send_from_directory,
    session,
    redirect,
)
from werkzeug.utils import secure_filename
from werkzeug.middleware.proxy_fix import ProxyFix

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
IVR_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.append(BASE_DIR)

try:
    from dotenv import load_dotenv
    _env_path = os.path.join(BASE_DIR, ".env")
    if os.path.exists(_env_path):
        load_dotenv(_env_path, override=False)
except Exception:
    pass

from shared.gemini_client import analyze_multimodal_lecture, get_api_key, clean_audio_mime
from shared.spatial_descriptor import get_multimodal_analysis_prompt
from shared.edge_tts_engine import synthesize_speech, DEFAULT_VOICE
from model1_classroom_studio.pdf_generator import AccessiblePDF, sanitize_pdf_text
from model2_ivr_studyline.user_store import UserStore, get_or_create_secret_key

# Read API key safely from environment variables (never hardcoded)
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")

app = Flask(
    __name__,
    template_folder=os.path.join(IVR_DIR, "templates"),
    static_folder=os.path.join(IVR_DIR, "static"),
)
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)
app.config["MAX_CONTENT_LENGTH"] = 100 * 1024 * 1024  # 100 MB max upload
ASSET_VERSION = "20261208d"

# Default lesson data paths (supports optional persistent disk SIGHT_ONE_DATA_DIR / DATA_DIR)
_CUSTOM_DATA_DIR = (os.environ.get("SIGHT_ONE_DATA_DIR") or os.environ.get("DATA_DIR") or "").strip()
if _CUSTOM_DATA_DIR:
    os.makedirs(_CUSTOM_DATA_DIR, exist_ok=True)
_DATA_ROOT = _CUSTOM_DATA_DIR or IVR_DIR

app.secret_key = get_or_create_secret_key(_DATA_ROOT)
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=30)

USER_DB_PATH = os.path.join(_DATA_ROOT, "sight_one_users.db")
USER_AUDIO_DIR = os.path.join(_DATA_ROOT, "user_audio")
USER_MEDIA_DIR = os.path.join(_DATA_ROOT, "user_media")
LATEST_MEDIA_DIR = os.path.join(_DATA_ROOT, "latest_media")
user_store = UserStore(USER_DB_PATH)

LESSON_DATA_PATH = os.path.join(_DATA_ROOT, "lesson_data.json")
DEFAULT_LESSON_FALLBACK_PATH = os.path.join(IVR_DIR, "lesson_data.json")
SAMPLE_DATA_PATH = os.path.join(IVR_DIR, "sample_data", "sample_lesson_data.json")
PRACTICE_DATA_PATH = os.path.join(_DATA_ROOT, "practice_questions.json")
STATIC_DIR = os.path.join(IVR_DIR, "static")

_LESSON_LOCK = threading.Lock()
_CLOUD_LAST_CHECK = 0.0
_USER_AUDIO_LOCKS: Dict[str, threading.Lock] = {}
_USER_AUDIO_LOCKS_GUARD = threading.Lock()

AUDIO_KEY_FILES = {
    "1": "dialpad1_explanation.mp3",
    "2": "dialpad2_diagrams.mp3",
    "3": "dialpad3_summary.mp3",
}

_TTS_EXECUTOR = ThreadPoolExecutor(max_workers=2)
_AUDIO_KEY_LOCKS = {k: threading.Lock() for k in AUDIO_KEY_FILES}
_PRACTICE_MP3_LOCK = threading.Lock()

AUDIO_DOWNLOAD_NAMES = {
    "1": "SightOne_AI_Full_Explanation.mp3",
    "2": "SightOne_AI_Image_Explanation.mp3",
    "3": "SightOne_AI_Short_Summary.mp3",
}

PDF_DOWNLOAD_NAMES = {
    "1": "SightOne_AI_Full_Explanation.pdf",
    "2": "SightOne_AI_Image_Explanation.pdf",
    "3": "SightOne_AI_Short_Summary.pdf",
    "all": "SightOne_Complete_Lecture_Pack.pdf",
}

def sanitize_twiml(text: str) -> str:
    """Sanitize text to guarantee 100% valid XML and prevent Twilio call termination."""
    if not text:
        return ""
    t = text.replace("²", " squared").replace("³", " cubed").replace("√", "square root of ")
    t = t.replace("±", "plus or minus ").replace("≈", "approximately equals ")
    t = t.replace("×", " times ").replace("÷", " divided by ").replace("°", " degrees")
    return escape(t)

def split_speech_chunks(text: str, max_chars: int = 2800) -> List[str]:
    """Split long explanations cleanly at sentence boundaries for Twilio <Say> limits."""
    clean = (text or "").strip()
    if not clean:
        return [""]
    if len(clean) <= max_chars:
        return [clean]

    sentences = re.split(r'(?<=[.!?])\s+', clean)
    chunks: List[str] = []
    current = ""
    for s in sentences:
        if len(s) > max_chars:
            if current:
                chunks.append(current.strip())
                current = ""
            for i in range(0, len(s), max_chars):
                chunks.append(s[i:i + max_chars].strip())
        elif len(current) + len(s) + 1 <= max_chars:
            current = f"{current} {s}".strip()
        else:
            if current:
                chunks.append(current.strip())
            current = s
    if current:
        chunks.append(current.strip())
    return chunks or [clean]

def build_say_tags(text: str, voice: str = "Polly.Aditi", language: str = "en-IN") -> str:
    """Build one or more <Say> elements so unlimited-length lectures never hit Twilio TTS caps."""
    chunks = split_speech_chunks(text)
    return "\n        ".join(
        f'<Say voice="{voice}" language="{language}">{sanitize_twiml(chunk)}</Say>'
        for chunk in chunks if chunk
    )

def _no_cache(response):
    """Attach strict no-cache headers so devices and proxies never serve stale lessons."""
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return response

def _upstash_config():
    """Return optional (rest_url, rest_token) if Upstash Redis persistence is configured."""
    url = (os.environ.get("UPSTASH_REDIS_REST_URL") or "").strip().rstrip("/")
    token = (os.environ.get("UPSTASH_REDIS_REST_TOKEN") or "").strip()
    return (url, token) if (url and token) else None

def _cloud_save_lesson(lesson_data: dict) -> bool:
    """Optionally persist uploaded lesson JSON to Upstash Redis across restarts/redeploys."""
    cfg = _upstash_config()
    if not cfg:
        return False
    url, token = cfg
    try:
        body = json.dumps(lesson_data, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            f"{url}/set/sight_one:lesson_data",
            data=body,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=4) as resp:
            return resp.status == 200
    except Exception as e:
        print(f"[Cloud Sync Warning] Save failed: {e}")
        return False

def _cloud_load_lesson():
    """Optionally fetch persisted lesson JSON from Upstash Redis when configured."""
    cfg = _upstash_config()
    if not cfg:
        return None
    url, token = cfg
    try:
        req = urllib.request.Request(
            f"{url}/get/sight_one:lesson_data",
            headers={"Authorization": f"Bearer {token}"},
            method="GET",
        )
        with urllib.request.urlopen(req, timeout=3) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        val = raw.get("result")
        if isinstance(val, str) and val.strip():
            parsed = json.loads(val)
            if isinstance(parsed, dict) and parsed.get("lesson_title"):
                return parsed
    except Exception as e:
        print(f"[Cloud Sync Warning] Load failed: {e}")
    return None

def _audio_hash_path(audio_path: str) -> str:
    return f"{audio_path}.sha256"

def _text_sha256(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()

def _is_audio_current(audio_path: str, expected_text: str) -> bool:
    """Return True only when audio_path exists, is non-empty, and matches expected_text hash."""
    if not os.path.exists(audio_path) or os.path.getsize(audio_path) == 0:
        return False
    hash_path = _audio_hash_path(audio_path)
    if not os.path.exists(hash_path):
        return False
    try:
        with open(hash_path, "r", encoding="utf-8") as f:
            return f.read().strip() == _text_sha256(expected_text)
    except Exception:
        return False

def _invalidate_ivr_audio_cache(ivr_dir: str = None):
    """Remove stale Dialpad MP3s and hashes whenever the active lesson changes."""
    target_dir = ivr_dir or IVR_DIR
    for key_id, filename in AUDIO_KEY_FILES.items():
        lock = _AUDIO_KEY_LOCKS[key_id]
        with lock:
            mp3_path = os.path.join(target_dir, filename)
            for p in (mp3_path, _audio_hash_path(mp3_path)):
                if os.path.exists(p):
                    try:
                        os.remove(p)
                    except Exception:
                        pass

def _save_lesson_atomically(lesson_data: dict):
    """Write lesson_data.json atomically, invalidate stale MP3s, and sync to optional cloud persistence."""
    with _LESSON_LOCK:
        parent = os.path.dirname(os.path.abspath(LESSON_DATA_PATH))
        os.makedirs(parent, exist_ok=True)
        tmp_json_path = f"{LESSON_DATA_PATH}.{os.getpid()}.{threading.get_ident()}.tmp"
        with open(tmp_json_path, "w", encoding="utf-8") as f:
            json.dump(lesson_data, f, indent=2, ensure_ascii=False)
        os.replace(tmp_json_path, LESSON_DATA_PATH)
    _invalidate_ivr_audio_cache()
    _cloud_save_lesson(lesson_data)

def _get_lesson_version() -> int:
    """Return content-sensitive timestamp/hash version for cache-busting & cross-device sync."""
    if os.path.exists(LESSON_DATA_PATH):
        return int(os.path.getmtime(LESSON_DATA_PATH) * 1000)
    return int(time.time() * 1000)

def load_current_lesson() -> dict:
    """Load the latest lesson data generated by the teacher or fallback to sample."""
    global _CLOUD_LAST_CHECK
    if _upstash_config() and (time.monotonic() - _CLOUD_LAST_CHECK) > 5.0:
        _CLOUD_LAST_CHECK = time.monotonic()
        cloud_lesson = _cloud_load_lesson()
        if cloud_lesson:
            changed = False
            with _LESSON_LOCK:
                existing = None
                if os.path.exists(LESSON_DATA_PATH):
                    try:
                        with open(LESSON_DATA_PATH, "r", encoding="utf-8") as f:
                            existing = json.load(f)
                    except Exception:
                        existing = None
                if existing != cloud_lesson:
                    changed = True
                    tmp_json_path = f"{LESSON_DATA_PATH}.{os.getpid()}.{threading.get_ident()}.tmp"
                    with open(tmp_json_path, "w", encoding="utf-8") as f:
                        json.dump(cloud_lesson, f, indent=2, ensure_ascii=False)
                    os.replace(tmp_json_path, LESSON_DATA_PATH)
            if changed:
                _invalidate_ivr_audio_cache()
            return cloud_lesson

    target = LESSON_DATA_PATH if os.path.exists(LESSON_DATA_PATH) else (
        DEFAULT_LESSON_FALLBACK_PATH if os.path.exists(DEFAULT_LESSON_FALLBACK_PATH) else SAMPLE_DATA_PATH
    )
    try:
        with _LESSON_LOCK:
            with open(target, "r", encoding="utf-8") as f:
                return json.load(f)
    except Exception as e:
        print(f"[IVR Error] Failed to load lesson data: {e}")
        return {
            "lesson_title": "Classroom Lecture",
            "two_sentence_summary": "No active lesson recorded today. Please contact your instructor.",
            "lecture_summary_3_to_5_min": "No active lesson summary is currently available.",
            "complete_audio_tutor_script": "No active lesson explanation is currently available.",
            "spatial_diagrams": [],
            "formulas_and_definitions": []
        }

def format_dialpad1_explanation(lesson: dict, include_nav_footer: bool = True) -> str:
    """Dialpad 1: Complete, uncapped blind-accessible classroom explanation."""
    title = lesson.get("lesson_title", "today's class")
    full_script = (lesson.get("complete_audio_tutor_script") or "").strip()
    formulas = lesson.get("formulas_and_definitions", [])

    parts = [f"Dialpad 1: Complete Classroom Explanation for {title}."]
    if full_script:
        parts.append(full_script)
    else:
        summary_fallback = lesson.get("lecture_summary_3_to_5_min") or lesson.get("two_sentence_summary") or ""
        parts.append(summary_fallback or "No detailed explanation was recorded for this class.")

    if formulas:
        parts.append("Key Formulas and Definitions covered in this lecture:")
        for idx, f_item in enumerate(formulas, 1):
            concept = f_item.get("concept_name", f"Formula {idx}")
            spoken_form = f_item.get("spoken_accessible_form", "")
            variables = ". ".join(f_item.get("variable_breakdown", []))
            parts.append(f"{concept}: {spoken_form}. Where {variables}.")

    if include_nav_footer:
        parts.append(
            "You have reached the end of the complete classroom explanation. "
            "To replay this full explanation, press 1. "
            "For spatial explanations of important shapes, diagrams, graphs, and images, press 2. "
            "For the 3 to 5 minute lecture summary, press 3."
        )
    return " ".join(p for p in parts if p)

def format_dialpad2_visuals(lesson: dict, include_nav_footer: bool = True) -> str:
    """Dialpad 2: Explanations of all important shapes, diagrams, graphs, and images."""
    title = lesson.get("lesson_title", "today's class")
    diagrams = lesson.get("spatial_diagrams", [])
    if not diagrams:
        speech = f"No shapes, diagrams, graphs, or whiteboard images were recorded for {title}."
    else:
        parts = [f"Dialpad 2: Spatial Guide to Important Shapes, Diagrams, Graphs, and Images for {title}."]
        for idx, d in enumerate(diagrams, 1):
            fig_type = d.get("figure_type", "Figure")
            name = d.get("diagram_name", f"Item {idx}")
            overview = d.get("spatial_overview", "")
            steps = ". ".join(d.get("clock_step_by_step", []))
            tactile = d.get("tactile_mental_walkthrough", "")
            parts.append(
                f"{fig_type} {idx}: {name}. "
                f"Overall Layout: {overview}. "
                f"Clock-face spatial positions: {steps}. "
                f"Tactile mental walkthrough: {tactile}."
            )
        speech = " ".join(parts)

    if include_nav_footer:
        speech += " To hear the full classroom explanation, press 1. To replay shapes and graphs, press 2. For the 3 to 5 minute summary, press 3."
    return speech

def format_dialpad3_summary(lesson: dict, include_nav_footer: bool = True) -> str:
    """Dialpad 3: Focused 3 to 5 minute summary of the lecture."""
    title = lesson.get("lesson_title", "today's class")
    summary_3_5 = (lesson.get("lecture_summary_3_to_5_min") or "").strip()
    summary_short = (lesson.get("two_sentence_summary") or lesson.get("summary") or "").strip()

    if summary_3_5:
        body = summary_3_5
    elif summary_short:
        body = summary_short
    else:
        body = "Detailed summary notes are currently compiling at the server."

    speech = f"Dialpad 3: 3 to 5 Minute Lecture Summary for {title}. {body}"
    if include_nav_footer:
        speech += " For the complete uncapped classroom explanation, press 1. For shapes, diagrams, graphs, and images, press 2. To repeat this summary, press 3."
    return speech

def make_twiml_response(xml_content: str) -> Response:
    """Wrap TwiML XML string into a standard Flask Response."""
    return _no_cache(Response(
        f'<?xml version="1.0" encoding="UTF-8"?><Response>{xml_content}</Response>',
        mimetype="application/xml"
    ))

def _atomic_synthesize(text: str, out_path: str) -> bool:
    """Synthesize MP3 to a temporary path then atomically replace out_path + content hash."""
    parent_dir = os.path.dirname(os.path.abspath(out_path))
    if not os.path.isdir(parent_dir):
        return False
    tmp_path = f"{out_path}.{os.getpid()}.{threading.get_ident()}.tmp.mp3"
    hash_path = _audio_hash_path(out_path)
    tmp_hash = f"{hash_path}.{os.getpid()}.{threading.get_ident()}.tmp"
    try:
        ok = synthesize_speech(text, tmp_path, voice=DEFAULT_VOICE, rate="+15%")
        if ok and os.path.exists(tmp_path) and os.path.getsize(tmp_path) > 0 and os.path.isdir(parent_dir):
            os.replace(tmp_path, out_path)
            with open(tmp_hash, "w", encoding="utf-8") as hf:
                hf.write(_text_sha256(text))
            os.replace(tmp_hash, hash_path)
            return True
        return False
    except Exception:
        return False
    finally:
        for leftover in (tmp_path, tmp_hash):
            if os.path.exists(leftover):
                try:
                    os.remove(leftover)
                except Exception:
                    pass

def _synthesize_single_key(key_id: str, text: str, ivr_dir: str) -> bool:
    """Thread-safe TTS generation for one Dialpad key."""
    filename = AUDIO_KEY_FILES[key_id]
    out_path = os.path.join(ivr_dir, filename)
    lock = _AUDIO_KEY_LOCKS[key_id]
    with lock:
        try:
            return _atomic_synthesize(text, out_path)
        except Exception as tts_err:
            print(f"[IVR TTS Warning] Failed generating {filename}: {tts_err}")
            return False

def _synthesize_all_ivr_audio(lesson: dict, background: bool = True):
    """Synthesize MP3 audio files for Dialpad 3, 2, and 1 in parallel."""
    formatters = {
        "3": format_dialpad3_summary(lesson, include_nav_footer=False),
        "2": format_dialpad2_visuals(lesson, include_nav_footer=False),
        "1": format_dialpad1_explanation(lesson, include_nav_footer=False),
    }
    target_dir = IVR_DIR
    futures = [
        _TTS_EXECUTOR.submit(_synthesize_single_key, key_id, text, target_dir)
        for key_id, text in formatters.items()
    ]
    if not background:
        for fut in futures:
            try:
                fut.result()
            except Exception:
                pass

def _build_display_texts(lesson: dict):
    """Build clean human-readable display strings for the Student View."""
    summary_short = (lesson.get("two_sentence_summary") or "").strip()
    summary_3_5 = (lesson.get("lecture_summary_3_to_5_min") or "").strip()
    if summary_3_5 and summary_3_5 != summary_short:
        summary_display = f"{summary_short}\n\n{summary_3_5}" if summary_short else summary_3_5
    else:
        summary_display = summary_3_5 or summary_short or "No summary available yet."

    full_parts = [(lesson.get("complete_audio_tutor_script") or summary_display).strip()]
    formulas = lesson.get("formulas_and_definitions") or []
    if formulas:
        full_parts.append("\n\n--- Key Formulas & Definitions ---")
        for idx, f_item in enumerate(formulas, 1):
            concept = f_item.get("concept_name", f"Formula {idx}")
            spoken = f_item.get("spoken_accessible_form") or f_item.get("written_notation") or ""
            line = f"\n{idx}. {concept}: {spoken}"
            vars_list = f_item.get("variable_breakdown") or []
            if vars_list:
                line += f"\n   Where: {'; '.join(vars_list)}"
            full_parts.append(line)
    full_display = "".join(full_parts)
    return summary_display, full_display

def _current_user():
    """Return the signed-in user dict or None."""
    uid = session.get("user_id")
    if not uid:
        return None
    user = user_store.get_user_by_id(uid)
    if not user:
        session.pop("user_id", None)
    return user

def _get_user_audio_lock(cache_key: str) -> threading.Lock:
    """Return a per-file lock for personal lecture MP3 synthesis."""
    with _USER_AUDIO_LOCKS_GUARD:
        lock = _USER_AUDIO_LOCKS.get(cache_key)
        if lock is None:
            lock = threading.Lock()
            _USER_AUDIO_LOCKS[cache_key] = lock
        return lock

@app.route("/login", methods=["GET"])
def login_page():
    """Dedicated Sign In & Create Account page."""
    user = _current_user()
    if user and request.args.get("switch") != "1":
        return _no_cache(redirect("/"))
    resp = app.make_response(render_template(
        "login.html",
        current_user=user,
        mode=request.args.get("mode", "login"),
        error_msg=request.args.get("error", ""),
        asset_version=ASSET_VERSION,
    ))
    return _no_cache(resp)

@app.route("/auth/login", methods=["POST"])
def auth_login():
    """Authenticate an existing user via form submit or JSON."""
    data = request.get_json(silent=True) or request.form or {}
    ident = (data.get("identifier") or data.get("username") or data.get("email") or "").strip()
    password = data.get("password") or ""
    is_json_req = request.is_json or "application/json" in (request.headers.get("Accept") or "")

    user = user_store.authenticate(ident, password)
    if not user:
        if is_json_req:
            return _no_cache(jsonify({"success": False, "error": "Invalid username/email or password."})), 401
        return _no_cache(redirect("/login?mode=login&error=Invalid+username+or+password"))

    session.permanent = True
    session["user_id"] = user["id"]
    if is_json_req:
        return _no_cache(jsonify({"success": True, "user": user})), 200
    return _no_cache(redirect(f"/?v={int(time.time() * 1000)}"))

@app.route("/auth/register", methods=["POST"])
def auth_register():
    """Register a new Sight One user account with personal capture history."""
    data = request.get_json(silent=True) or request.form or {}
    username = (data.get("username") or "").strip()
    full_name = (data.get("full_name") or "").strip()
    email = (data.get("email") or "").strip()
    role = (data.get("role") or "Student").strip()
    password = data.get("password") or ""
    is_json_req = request.is_json or "application/json" in (request.headers.get("Accept") or "")

    try:
        user = user_store.create_user(
            username=username,
            password=password,
            full_name=full_name,
            email=email,
            role=role,
        )
    except ValueError as ve:
        if is_json_req:
            return _no_cache(jsonify({"success": False, "error": str(ve)})), 400
        from urllib.parse import quote_plus
        return _no_cache(redirect(f"/login?mode=register&error={quote_plus(str(ve))}"))

    session.permanent = True
    session["user_id"] = user["id"]
    if is_json_req:
        return _no_cache(jsonify({"success": True, "user": user})), 201
    return _no_cache(redirect(f"/?v={int(time.time() * 1000)}"))

@app.route("/auth/logout", methods=["GET", "POST"])
def auth_logout():
    """Sign out of the current Sight One session."""
    session.pop("user_id", None)
    is_json_req = request.is_json or "application/json" in (request.headers.get("Accept") or "")
    if is_json_req:
        return _no_cache(jsonify({"success": True})), 200
    return _no_cache(redirect("/login"))

@app.route("/api/me", methods=["GET"])
def api_me():
    """Return the signed-in user profile and capture stats (or null if guest)."""
    user = _current_user()
    stats = user_store.get_user_stats(user["id"]) if user else None
    return _no_cache(jsonify({"user": user, "stats": stats})), 200

@app.route("/api/my-lectures", methods=["GET"])
def api_list_my_lectures():
    """Return ONLY the signed-in user's captured lecture records."""
    user = _current_user()
    if not user:
        return jsonify({"success": False, "error": "Please sign in to access your saved lectures."}), 401
    q = request.args.get("q", "")
    lectures = user_store.list_lectures(user["id"], search_query=q)
    stats = user_store.get_user_stats(user["id"])
    return _no_cache(jsonify({"success": True, "lectures": lectures, "stats": stats})), 200

def _prewarm_personal_lecture_audio(user_id: int, lecture_id: int, lesson_data: dict):
    """Pre-synthesize Keys 3, 2, 1 in background for a user's saved lecture."""
    formatter_map = {
        "3": format_dialpad3_summary,
        "2": format_dialpad2_visuals,
        "1": format_dialpad1_explanation,
    }
    user_dir = os.path.join(USER_AUDIO_DIR, str(user_id))
    os.makedirs(user_dir, exist_ok=True)
    for key_str, formatter in formatter_map.items():
        audio_path = os.path.join(user_dir, f"lecture_{lecture_id}_key_{key_str}.mp3")
        expected_text = formatter(lesson_data, include_nav_footer=False)
        lock = _get_user_audio_lock(audio_path)

        def _task(p=audio_path, txt=expected_text, lk=lock):
            try:
                with lk:
                    if not _is_audio_current(p, txt):
                        _atomic_synthesize(txt, p)
            except Exception as err:
                print(f"[Personal TTS Warning] {err}")

        _TTS_EXECUTOR.submit(_task)

@app.route("/api/my-lectures/<int:lecture_id>", methods=["GET", "DELETE"])
def api_manage_my_lecture(lecture_id: int):
    """Fetch full lesson data or delete a specific lecture owned by the signed-in user."""
    user = _current_user()
    if not user:
        return jsonify({"success": False, "error": "Authentication required."}), 401

    if request.method == "DELETE":
        ok = user_store.delete_lecture(user["id"], lecture_id)
        if not ok:
            return jsonify({"success": False, "error": "Lecture not found."}), 404
        media_dir = os.path.join(USER_MEDIA_DIR, str(user["id"]), f"lecture_{lecture_id}")
        shutil.rmtree(media_dir, ignore_errors=True)
        return _no_cache(jsonify({"success": True, "stats": user_store.get_user_stats(user["id"])})), 200

    record = user_store.get_lecture(user["id"], lecture_id)
    if not record:
        return jsonify({"success": False, "error": "Lecture not found."}), 404
    _prewarm_personal_lecture_audio(user["id"], lecture_id, record["lesson_data"])
    return _no_cache(jsonify({"success": True, "lecture": record})), 200

def _latest_media_meta_path() -> str:
    return os.path.join(LATEST_MEDIA_DIR, "media.json")


def _load_latest_media_meta() -> Dict[str, Any]:
    path = _latest_media_meta_path()
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                return {
                    "original_audio": data.get("original_audio"),
                    "original_audio_mime": data.get("original_audio_mime") or "",
                    "images": data.get("images") if isinstance(data.get("images"), list) else [],
                }
        except Exception:
            pass
    return {"original_audio": None, "original_audio_mime": "", "images": []}


def _save_latest_media_meta(meta: Dict[str, Any]) -> None:
    os.makedirs(LATEST_MEDIA_DIR, exist_ok=True)
    tmp_path = _latest_media_meta_path() + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, _latest_media_meta_path())


def _persist_lecture_media(
    dest_dir: str,
    image_paths: List[str],
    audio_path: Optional[str],
    audio_mime: Optional[str],
    reset_dir: bool = False,
) -> Dict[str, Any]:
    """Persist captured board images and original audio file into dest_dir."""
    if reset_dir and os.path.isdir(dest_dir):
        for entry in os.listdir(dest_dir):
            if entry == "media.json":
                continue
            full_entry = os.path.join(dest_dir, entry)
            try:
                if os.path.isdir(full_entry):
                    shutil.rmtree(full_entry, ignore_errors=True)
                else:
                    os.remove(full_entry)
            except Exception:
                pass
    os.makedirs(dest_dir, exist_ok=True)

    saved_images: List[str] = []
    try:
        from PIL import Image as PILImage
    except Exception:
        PILImage = None

    for idx, src_img in enumerate(image_paths[:16], 1):
        if not src_img or not os.path.exists(src_img):
            continue
        ext = os.path.splitext(src_img)[1].lower() or ".jpg"
        if ext not in (".jpg", ".jpeg", ".png", ".webp"):
            ext = ".jpg"
        out_name = f"board_{idx:03d}.jpg" if PILImage else f"board_{idx:03d}{ext}"
        out_path = os.path.join(dest_dir, out_name)
        wrote_pil = False
        if PILImage is not None:
            try:
                with PILImage.open(src_img) as im:
                    rgb = im.convert("RGB")
                    rgb.thumbnail((1400, 1400))
                    rgb.save(out_path, format="JPEG", quality=84, optimize=True)
                wrote_pil = True
            except Exception:
                wrote_pil = False
        if not wrote_pil:
            out_name = f"board_{idx:03d}{ext}"
            out_path = os.path.join(dest_dir, out_name)
            shutil.copy2(src_img, out_path)
        saved_images.append(out_name)

    saved_audio_name = None
    saved_audio_mime = audio_mime or ""
    if audio_path and os.path.exists(audio_path) and os.path.getsize(audio_path) > 0:
        aud_ext = os.path.splitext(audio_path)[1].lower() or ".webm"
        if len(aud_ext) > 8 or not aud_ext.startswith("."):
            aud_ext = ".webm"
        saved_audio_name = f"original_audio{aud_ext}"
        shutil.copy2(audio_path, os.path.join(dest_dir, saved_audio_name))
        if not saved_audio_mime:
            saved_audio_mime = mimetypes.guess_type(saved_audio_name)[0] or "audio/webm"

    return {
        "original_audio": saved_audio_name,
        "original_audio_mime": saved_audio_mime,
        "images": saved_images,
    }


def _serve_raw_file_with_range(file_path: str, mimetype: Optional[str] = None):
    """Serve stored media (original audio or board image) cleanly with Range support and no-store."""
    if not file_path or not os.path.isfile(file_path):
        return jsonify({"error": "Media file not found."}), 404
    request.environ.pop("HTTP_IF_MODIFIED_SINCE", None)
    request.environ.pop("HTTP_IF_NONE_MATCH", None)
    resolved_mime = mimetype or mimetypes.guess_type(file_path)[0] or "application/octet-stream"
    resp = send_file(
        file_path,
        mimetype=resolved_mime,
        as_attachment=False,
        conditional=True,
        max_age=0,
    )
    return _no_cache(resp)


VALID_PAGES = {"dashboard", "studio", "library", "notes", "practice", "voice"}

def _render_dashboard_page(initial_page: str = "dashboard"):
    """Render the multi-page sidebar dashboard shell at any supported route."""
    if initial_page not in VALID_PAGES:
        initial_page = "dashboard"

    user = _current_user()
    user_lectures = user_store.list_lectures(user["id"]) if user else []
    user_stats = user_store.get_user_stats(user["id"]) if user else None
    active_lecture_id = None
    active_practice = None
    active_media = _load_latest_media_meta()

    requested_id = request.args.get("lecture")
    if user and requested_id and requested_id.isdigit():
        rec = user_store.get_lecture(user["id"], int(requested_id))
        if rec:
            lesson = rec["lesson_data"]
            active_lecture_id = rec["id"]
            active_practice = rec.get("practice_data")
            active_media = rec.get("media") or active_media
        else:
            lesson = load_current_lesson()
    elif user and user_lectures:
        latest_rec = user_store.get_lecture(user["id"], user_lectures[0]["id"])
        lesson = latest_rec["lesson_data"] if latest_rec else load_current_lesson()
        active_lecture_id = latest_rec["id"] if latest_rec else None
        active_practice = latest_rec.get("practice_data") if latest_rec else None
        if latest_rec and latest_rec.get("media"):
            active_media = latest_rec["media"]
    else:
        lesson = load_current_lesson()

    if user and active_lecture_id:
        _prewarm_personal_lecture_audio(user["id"], active_lecture_id, lesson)

    summary_display, full_display = _build_display_texts(lesson)
    version = _get_lesson_version()
    resp = app.make_response(render_template(
        "index.html",
        lesson=lesson,
        summary_display=summary_display,
        full_display=full_display,
        version=version,
        asset_version=ASSET_VERSION,
        current_user=user,
        user_lectures=user_lectures,
        user_stats=user_stats,
        active_lecture_id=active_lecture_id,
        active_practice=active_practice,
        active_media=active_media,
        initial_page=initial_page,
    ))
    return _no_cache(resp)

@app.route("/", methods=["GET"])
def index():
    """Root PWA Dashboard."""
    page_arg = (request.args.get("page") or "dashboard").strip().lower()
    return _render_dashboard_page(page_arg)

@app.route("/studio", methods=["GET"])
def page_studio():
    return _render_dashboard_page("studio")

@app.route("/library", methods=["GET"])
def page_library():
    return _render_dashboard_page("library")

@app.route("/notes", methods=["GET"])
def page_notes():
    return _render_dashboard_page("notes")

@app.route("/practice", methods=["GET"])
def page_practice():
    return _render_dashboard_page("practice")

@app.route("/voice-controls", methods=["GET"])
def page_voice():
    return _render_dashboard_page("voice")

@app.route("/manifest.json", methods=["GET"])
def pwa_manifest():
    """Serve the Web App Manifest for PWA installation."""
    return send_from_directory(STATIC_DIR, "manifest.json", mimetype="application/manifest+json")

@app.route("/sw.js", methods=["GET"])
def pwa_service_worker():
    """Serve the Service Worker at root scope '/'."""
    response = send_from_directory(STATIC_DIR, "sw.js", mimetype="application/javascript")
    response.headers["Service-Worker-Allowed"] = "/"
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return response

@app.route("/api/lesson", methods=["GET"])
def api_get_lesson():
    """Return the active lesson JSON without browser caching."""
    return _no_cache(jsonify(load_current_lesson())), 200

@app.route("/api/sync", methods=["GET"])
def api_sync_lesson():
    """Return active lesson + version + persistence status for cross-device live sync."""
    lesson = load_current_lesson()
    version = _get_lesson_version()
    return _no_cache(jsonify({
        "success": True,
        "lesson_data": lesson,
        "version": version,
        "persistent_storage": bool(_CUSTOM_DATA_DIR or _upstash_config()),
    })), 200

@app.route("/upload", methods=["POST"])
def upload_lecture():
    """
    Process teacher-uploaded board photo, lecture audio, or pasted notes via Gemini,
    update lesson_data.json and IVR MP3 audio files so Student View and Exotel Keys 1/2/3 update live.
    """
    lesson_title = (request.form.get("lesson_title") or "").strip()
    notes_text = (request.form.get("notes_text") or "").strip()
    model_name = (request.form.get("model_name") or "gemini-3.5-flash-lite").strip()

    # Support both multi-image live studio ('images') and single-file manual upload ('image')
    image_files = [f for f in request.files.getlist("images") if f and f.filename]
    single_image = request.files.get("image")
    if single_image and single_image.filename:
        image_files.append(single_image)

    audio_file = request.files.get("audio")
    has_images = len(image_files) > 0
    has_audio = bool(audio_file and audio_file.filename)

    if not has_images and not has_audio and not notes_text:
        return jsonify({
            "success": False,
            "error": "Please provide at least a board image, an audio recording, or pasted lecture notes."
        }), 400

    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or get_api_key()
    if not api_key:
        return jsonify({
            "success": False,
            "error": "Missing GEMINI_API_KEY environment variable on the server."
        }), 500

    prompt = get_multimodal_analysis_prompt()
    extra_sections: List[str] = []
    if lesson_title:
        extra_sections.append(f"Teacher-provided topic/title: {lesson_title}")
    if notes_text:
        extra_sections.append(f"Teacher-provided lecture notes / transcript:\n{notes_text}")
    if extra_sections:
        prompt = f"{prompt}\n\n### ADDITIONAL TEACHER INPUT:\n" + "\n\n".join(extra_sections)

    try:
        current_user = _current_user()
        publish_flag = (request.form.get("publish_to_ivr") or "true").strip().lower()
        should_publish_ivr = (current_user is None) or (publish_flag not in ("false", "0", "no"))
        source_type = (request.form.get("source_type") or ("live" if has_audio or len(image_files) > 1 else "manual")).strip()
        try:
            duration_sec = int(float(request.form.get("duration_sec") or 0))
        except Exception:
            duration_sec = 0
        snap_count = len(image_files)

        saved_lecture = None
        media_meta = {"original_audio": None, "original_audio_mime": "", "images": []}

        with tempfile.TemporaryDirectory() as tmpdir:
            image_paths: List[str] = []
            audio_path = None

            for idx, img_f in enumerate(image_files, 1):
                safe_img = secure_filename(img_f.filename) or f"board_{idx:03d}.jpg"
                img_path = os.path.join(tmpdir, f"{idx:03d}_{safe_img}")
                img_f.save(img_path)
                image_paths.append(img_path)

            resolved_audio_mime = None
            if has_audio:
                safe_aud = secure_filename(audio_file.filename) or "lecture.webm"
                audio_path = os.path.join(tmpdir, safe_aud)
                audio_file.save(audio_path)
                resolved_audio_mime = clean_audio_mime(audio_path, audio_file.content_type)

            lesson_data = analyze_multimodal_lecture(
                image_paths=image_paths,
                audio_path=audio_path,
                prompt=prompt,
                api_key=api_key,
                model_name=model_name,
                audio_mime=resolved_audio_mime,
            )

            if current_user is not None:
                saved_lecture = user_store.save_lecture(
                    user_id=current_user["id"],
                    lesson_data=lesson_data,
                    source_type=source_type,
                    duration_sec=duration_sec,
                    snap_count=snap_count,
                )
                user_media_dir = os.path.join(USER_MEDIA_DIR, str(current_user["id"]), f"lecture_{saved_lecture['id']}")
                media_meta = _persist_lecture_media(
                    user_media_dir,
                    image_paths=image_paths,
                    audio_path=audio_path,
                    audio_mime=resolved_audio_mime,
                    reset_dir=True,
                )
                user_store.update_lecture_media(current_user["id"], saved_lecture["id"], media_meta)
                saved_lecture = user_store.get_lecture(current_user["id"], saved_lecture["id"]) or saved_lecture
                _prewarm_personal_lecture_audio(current_user["id"], saved_lecture["id"], lesson_data)

            if should_publish_ivr:
                latest_meta = _persist_lecture_media(
                    LATEST_MEDIA_DIR,
                    image_paths=image_paths,
                    audio_path=audio_path,
                    audio_mime=resolved_audio_mime,
                    reset_dir=True,
                )
                _save_latest_media_meta(latest_meta)
                if current_user is None:
                    media_meta = latest_meta

        if should_publish_ivr:
            _save_lesson_atomically(lesson_data)
            # Kick off non-blocking parallel Dialpad 3/2/1 MP3 pre-generation
            _synthesize_all_ivr_audio(lesson_data, background=True)

        gc.collect()
        return _no_cache(jsonify({
            "success": True,
            "lesson_data": lesson_data,
            "version": _get_lesson_version(),
            "saved_lecture": saved_lecture,
            "media": media_meta,
            "published_to_ivr": should_publish_ivr,
        })), 200
    except Exception as e:
        print(f"[Upload Error] {e}")
        return jsonify({
            "success": False,
            "error": str(e),
        }), 500

def _pdf_to_bytes(pdf: AccessiblePDF) -> bytes:
    """Convert an AccessiblePDF instance safely into raw PDF bytes."""
    raw = pdf.output(dest="S")
    return raw.encode("latin-1") if isinstance(raw, str) else bytes(raw)

def _add_pdf_diagrams(pdf: AccessiblePDF, diagrams: List[Dict[str, Any]]):
    pdf.set_font("Arial", "B", 14)
    pdf.set_text_color(180, 50, 0)
    pdf.cell(0, 8, "Shapes, Diagrams, Graphs & Visual Walkthroughs", 0, 1)
    pdf.ln(2)
    if not diagrams:
        pdf.set_font("Arial", "", 11)
        pdf.set_text_color(40, 40, 40)
        pdf.multi_cell(0, 6, "No visual diagrams or graphs were recorded for this lecture.")
        pdf.ln(4)
        return
    for idx, d in enumerate(diagrams, 1):
        fig_type = sanitize_pdf_text(d.get("figure_type", "Figure"))
        d_name = sanitize_pdf_text(d.get("diagram_name", f"Diagram {idx}"))
        d_overview = sanitize_pdf_text(d.get("spatial_overview", ""))
        d_steps = d.get("clock_step_by_step", [])
        d_tactile = sanitize_pdf_text(d.get("tactile_mental_walkthrough", ""))

        pdf.set_font("Arial", "B", 12)
        pdf.set_text_color(20, 20, 20)
        pdf.multi_cell(0, 6, f"{fig_type} {idx}: {d_name}")
        if d_overview:
            pdf.set_font("Arial", "I", 10)
            pdf.set_text_color(60, 60, 60)
            pdf.multi_cell(0, 5, f"Overall Layout: {d_overview}")
            pdf.ln(1)
        if d_steps:
            pdf.set_font("Arial", "B", 10)
            pdf.set_text_color(40, 40, 40)
            pdf.cell(0, 5, "Clock-Face Spatial Positions:", 0, 1)
            pdf.set_font("Arial", "", 10)
            for step in d_steps:
                pdf.multi_cell(0, 5, f"  * {sanitize_pdf_text(step)}")
        if d_tactile:
            pdf.set_font("Arial", "I", 10)
            pdf.set_text_color(0, 102, 102)
            pdf.multi_cell(0, 5, f"Tactile Tracing Guide: {d_tactile}")
        pdf.ln(4)

def _add_pdf_formulas(pdf: AccessiblePDF, formulas: List[Dict[str, Any]]):
    if not formulas:
        return
    pdf.set_font("Arial", "B", 14)
    pdf.set_text_color(0, 102, 153)
    pdf.cell(0, 8, "Spoken Formulas & Definitions", 0, 1)
    pdf.ln(2)
    for idx, f_item in enumerate(formulas, 1):
        concept = sanitize_pdf_text(f_item.get("concept_name", f"Concept {idx}"))
        written = sanitize_pdf_text(f_item.get("written_notation", ""))
        spoken = sanitize_pdf_text(f_item.get("spoken_accessible_form", ""))
        vars_list = f_item.get("variable_breakdown", [])
        pdf.set_font("Arial", "B", 11)
        pdf.set_text_color(20, 20, 20)
        pdf.multi_cell(0, 6, f"{concept}: {written}" if written else concept)
        if spoken:
            pdf.set_font("Arial", "I", 10)
            pdf.set_text_color(0, 100, 0)
            pdf.multi_cell(0, 5, f'Spoken Form: "{spoken}"')
        if vars_list:
            pdf.set_font("Arial", "", 9)
            pdf.set_text_color(60, 60, 60)
            for v in vars_list:
                pdf.multi_cell(0, 4, f"  - {sanitize_pdf_text(v)}")
        pdf.ln(3)

def _render_lesson_pdf_bytes(lesson: dict, key_id: str) -> bytes:
    """Build accessible PDF bytes for Key 1 (Full), Key 2 (Images), Key 3 (Summary), or 'all'."""
    pdf = AccessiblePDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    title = sanitize_pdf_text(lesson.get("lesson_title", "Classroom Lecture Notes"))
    subject = sanitize_pdf_text(lesson.get("subject_area", "General"))
    summary_short = sanitize_pdf_text(lesson.get("two_sentence_summary", ""))
    summary_3_5 = sanitize_pdf_text(lesson.get("lecture_summary_3_to_5_min", ""))
    full_script = sanitize_pdf_text(lesson.get("complete_audio_tutor_script", ""))

    section_labels = {
        "1": "AI Full Lecture Explanation (Uncapped Blind-Accessible Guide)",
        "2": "AI Visual Guide: Shapes, Diagrams, Graphs & Whiteboard Images",
        "3": "AI Short Lecture Summary (3 to 5 Minute Review)",
        "all": "Complete Lecture Study Pack (Summary + Visuals + Full Explanation)",
    }

    pdf.set_font("Arial", "B", 17)
    pdf.set_text_color(10, 25, 47)
    pdf.multi_cell(0, 9, title)
    pdf.set_font("Arial", "I", 11)
    pdf.set_text_color(80, 80, 80)
    pdf.multi_cell(0, 6, f"Subject: {subject} | Section: {section_labels.get(key_id, '')}")
    pdf.ln(4)

    if key_id in ("3", "all"):
        pdf.set_fill_color(240, 244, 248)
        pdf.set_font("Arial", "B", 13)
        pdf.set_text_color(0, 51, 102)
        pdf.cell(0, 8, "AI Short Summary (Key 3)", 0, 1, "L", fill=True)
        pdf.set_font("Arial", "", 11)
        pdf.set_text_color(30, 30, 30)
        if summary_short:
            pdf.multi_cell(0, 6, summary_short, fill=True)
        if summary_3_5 and summary_3_5 != summary_short:
            pdf.ln(2)
            pdf.multi_cell(0, 6, summary_3_5, fill=True)
        pdf.ln(6)

    if key_id in ("2", "all"):
        _add_pdf_diagrams(pdf, lesson.get("spatial_diagrams", []))

    if key_id in ("1", "all"):
        pdf.set_font("Arial", "B", 14)
        pdf.set_text_color(10, 25, 47)
        pdf.cell(0, 8, "AI Full Lecture Explanation (Key 1)", 0, 1)
        pdf.ln(2)
        pdf.set_font("Arial", "", 11)
        pdf.set_text_color(30, 30, 30)
        pdf.multi_cell(0, 6, full_script or summary_3_5 or summary_short or "No full explanation available.")
        pdf.ln(5)
        _add_pdf_formulas(pdf, lesson.get("formulas_and_definitions", []))

    if key_id == "all":
        quiz = lesson.get("quiz_questions", [])
        if quiz:
            pdf.set_font("Arial", "B", 14)
            pdf.set_text_color(128, 0, 128)
            pdf.cell(0, 8, "Review & Comprehension Questions", 0, 1)
            pdf.ln(2)
            for idx, q in enumerate(quiz, 1):
                pdf.set_font("Arial", "B", 10)
                pdf.set_text_color(20, 20, 20)
                pdf.multi_cell(0, 5, f"Q{idx}: {sanitize_pdf_text(q.get('question', ''))}")
                pdf.set_font("Arial", "", 9)
                for opt in q.get("options", []):
                    pdf.multi_cell(0, 4, f"  {sanitize_pdf_text(opt)}")
                pdf.set_font("Arial", "I", 9)
                pdf.set_text_color(0, 102, 0)
                pdf.multi_cell(0, 4, f"Answer: {sanitize_pdf_text(q.get('correct_answer', ''))}")
                if q.get("audio_explanation"):
                    pdf.multi_cell(0, 4, f"Explanation: {sanitize_pdf_text(q.get('audio_explanation', ''))}")
                pdf.ln(3)

    return _pdf_to_bytes(pdf)

def _render_practice_pdf_bytes(practice_data: dict) -> bytes:
    """Build accessible PDF practice worksheet with hints and step-by-step solutions."""
    pdf = AccessiblePDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    topic = sanitize_pdf_text(practice_data.get("topic", "Sight One Practice Sheet"))
    diff = sanitize_pdf_text(practice_data.get("difficulty", "Medium"))
    q_type = sanitize_pdf_text(practice_data.get("question_type", "Mixed"))

    pdf.set_font("Arial", "B", 17)
    pdf.set_text_color(10, 25, 47)
    pdf.multi_cell(0, 9, f"Practice Questions: {topic}")
    pdf.set_font("Arial", "I", 11)
    pdf.set_text_color(80, 80, 80)
    pdf.cell(0, 6, f"Difficulty: {diff} | Question Format: {q_type}", 0, 1)
    pdf.ln(5)

    questions = practice_data.get("questions", [])
    if not questions:
        pdf.set_font("Arial", "", 11)
        pdf.multi_cell(0, 6, "No practice questions available yet. Generate practice questions first.")
        return _pdf_to_bytes(pdf)

    for idx, q in enumerate(questions, 1):
        q_num = q.get("number", idx)
        fmt = sanitize_pdf_text(q.get("type", ""))
        q_text = sanitize_pdf_text(q.get("question", ""))
        options = q.get("options") or []
        hint = sanitize_pdf_text(q.get("hint", ""))
        ans = sanitize_pdf_text(q.get("step_by_step_answer", ""))

        pdf.set_font("Arial", "B", 11)
        pdf.set_text_color(20, 20, 20)
        header_tag = f" ({fmt})" if fmt else ""
        pdf.multi_cell(0, 6, f"Question {q_num}{header_tag}: {q_text}")

        if options:
            pdf.set_font("Arial", "", 10)
            pdf.set_text_color(40, 40, 40)
            for opt in options:
                pdf.multi_cell(0, 5, f"   {sanitize_pdf_text(opt)}")

        if hint:
            pdf.set_font("Arial", "I", 10)
            pdf.set_text_color(0, 102, 153)
            pdf.multi_cell(0, 5, f"Hint: {hint}")

        if ans:
            pdf.set_font("Arial", "", 10)
            pdf.set_text_color(0, 102, 0)
            pdf.multi_cell(0, 5, f"Step-by-Step Solution: {ans}")

        pdf.ln(4)

    return _pdf_to_bytes(pdf)

def _format_practice_speech(practice_data: dict) -> str:
    """Format generated practice questions, options, hints, and solutions into clear speech."""
    topic = (practice_data.get("topic") or "Sight One Practice Questions").strip()
    diff = (practice_data.get("difficulty") or "Medium").strip()
    q_type = (practice_data.get("question_type") or "Mixed").strip()
    questions = practice_data.get("questions") or []

    parts = [f"Sight One Practice Questions for {topic}. Difficulty: {diff}. Format: {q_type}."]
    for idx, q in enumerate(questions, 1):
        q_num = q.get("number", idx)
        fmt = (q.get("type") or "").strip()
        q_text = (q.get("question") or "").strip()
        options = q.get("options") or []
        hint = (q.get("hint") or "").strip()
        ans = (q.get("step_by_step_answer") or "").strip()

        fmt_label = f", {fmt}" if fmt else ""
        parts.append(f"Question {q_num}{fmt_label}: {q_text}")
        if options:
            parts.append("Options are: " + ". ".join(str(opt).strip() for opt in options if opt) + ".")
        if hint:
            parts.append(f"Hint: {hint}")
        if ans:
            parts.append(f"Step-by-step solution: {ans}")

    return " ".join(p for p in parts if p)

def _serve_lesson_audio_file(lesson: dict, key_str: str, audio_path: str, lock: threading.Lock, download_flag: bool):
    """Shared helper to synthesize/cache and serve MP3 for any lesson + dialpad key."""
    formatter_map = {
        "1": format_dialpad1_explanation,
        "2": format_dialpad2_visuals,
        "3": format_dialpad3_summary,
    }
    expected_text = formatter_map[key_str](lesson, include_nav_footer=False)

    os.makedirs(os.path.dirname(os.path.abspath(audio_path)), exist_ok=True)
    with lock:
        if not _is_audio_current(audio_path, expected_text):
            ok = _atomic_synthesize(expected_text, audio_path)
            if not ok or not os.path.exists(audio_path):
                return jsonify({"error": "Audio synthesis is temporarily unavailable."}), 503

    # Keep HTTP Range (206 Partial Content) enabled for mobile/desktop <audio> playback without ever returning 304
    request.environ.pop("HTTP_IF_MODIFIED_SINCE", None)
    request.environ.pop("HTTP_IF_NONE_MATCH", None)
    response = send_file(
        audio_path,
        mimetype="audio/mpeg",
        as_attachment=download_flag,
        download_name=AUDIO_DOWNLOAD_NAMES[key_str],
        conditional=True,
        max_age=0,
    )
    return _no_cache(response)

def _serve_lesson_pdf_file(lesson: dict, key_str: str):
    """Shared helper to build and serve PDF notes for any lesson + key."""
    pdf_bytes = _render_lesson_pdf_bytes(lesson, key_str)
    response = send_file(
        io.BytesIO(pdf_bytes),
        mimetype="application/pdf",
        as_attachment=True,
        download_name=PDF_DOWNLOAD_NAMES[key_str],
    )
    return _no_cache(response)

@app.route("/audio/<key_id>", methods=["GET"])
def serve_dialpad_audio(key_id: str):
    """Serve AI-generated TTS explanation MP3 for Keys 1, 2, or 3 (supports ?download=1)."""
    key_str = str(key_id)
    filename = AUDIO_KEY_FILES.get(key_str)
    if not filename:
        return jsonify({"error": "Invalid audio key. Use 1, 2, or 3."}), 404

    lesson = load_current_lesson()
    audio_path = os.path.join(IVR_DIR, filename)
    download_flag = request.args.get("download", "").lower() in ("1", "true", "yes")
    return _serve_lesson_audio_file(lesson, key_str, audio_path, _AUDIO_KEY_LOCKS[key_str], download_flag)

@app.route("/api/my-lectures/<int:lecture_id>/audio/<key_id>", methods=["GET"])
def serve_personal_lecture_audio(lecture_id: int, key_id: str):
    """Serve/download MP3 explanation specifically for a logged-in user's saved lecture."""
    user = _current_user()
    if not user:
        return jsonify({"error": "Authentication required."}), 401

    key_str = str(key_id)
    if key_str not in AUDIO_KEY_FILES:
        return jsonify({"error": "Invalid audio key. Use 1, 2, or 3."}), 404

    record = user_store.get_lecture(user["id"], lecture_id)
    if not record:
        return jsonify({"error": "Lecture not found."}), 404

    user_dir = os.path.join(USER_AUDIO_DIR, str(user["id"]))
    audio_path = os.path.join(user_dir, f"lecture_{lecture_id}_key_{key_str}.mp3")
    lock = _get_user_audio_lock(audio_path)
    download_flag = request.args.get("download", "").lower() in ("1", "true", "yes")
    return _serve_lesson_audio_file(record["lesson_data"], key_str, audio_path, lock, download_flag)

@app.route("/download/pdf/<key_id>", methods=["GET"])
def download_lesson_pdf(key_id: str):
    """Download clean AI-generated study PDF for Key 1, Key 2, Key 3, or Complete Lecture ('all')."""
    key_str = str(key_id).lower()
    if key_str not in PDF_DOWNLOAD_NAMES:
        return jsonify({"error": "Invalid PDF key. Use 1, 2, 3, or all."}), 404
    return _serve_lesson_pdf_file(load_current_lesson(), key_str)

@app.route("/api/my-lectures/<int:lecture_id>/pdf/<key_id>", methods=["GET"])
def download_personal_lecture_pdf(lecture_id: int, key_id: str):
    """Download PDF notes specifically for a logged-in user's saved lecture."""
    user = _current_user()
    if not user:
        return jsonify({"error": "Authentication required."}), 401

    key_str = str(key_id).lower()
    if key_str not in PDF_DOWNLOAD_NAMES:
        return jsonify({"error": "Invalid PDF key. Use 1, 2, 3, or all."}), 404

    record = user_store.get_lecture(user["id"], lecture_id)
    if not record:
        return jsonify({"error": "Lecture not found."}), 404
    return _serve_lesson_pdf_file(record["lesson_data"], key_str)


@app.route("/api/my-lectures/<int:lecture_id>/original-audio", methods=["GET"])
def serve_personal_lecture_original_audio(lecture_id: int):
    """Stream the teacher/student's original recorded or uploaded lecture audio (playback only)."""
    user = _current_user()
    if not user:
        return jsonify({"error": "Authentication required."}), 401
    record = user_store.get_lecture(user["id"], lecture_id)
    if not record:
        return jsonify({"error": "Lecture not found."}), 404
    media = record.get("media") or {}
    audio_name = media.get("original_audio")
    if not audio_name:
        return jsonify({"error": "Original lecture audio is not available for this entry."}), 404
    safe_name = os.path.basename(audio_name)
    base_dir = os.path.abspath(os.path.join(USER_MEDIA_DIR, str(user["id"]), f"lecture_{lecture_id}"))
    target = os.path.abspath(os.path.join(base_dir, safe_name))
    if not target.startswith(base_dir + os.sep):
        return jsonify({"error": "Invalid audio path."}), 400
    return _serve_raw_file_with_range(target, media.get("original_audio_mime") or None)


@app.route("/api/my-lectures/<int:lecture_id>/images/<path:filename>", methods=["GET"])
def serve_personal_lecture_image(lecture_id: int, filename: str):
    """Serve a captured board image belonging strictly to the signed-in user's lecture."""
    user = _current_user()
    if not user:
        return jsonify({"error": "Authentication required."}), 401
    record = user_store.get_lecture(user["id"], lecture_id)
    if not record:
        return jsonify({"error": "Lecture not found."}), 404
    safe_name = secure_filename(os.path.basename(filename))
    media = record.get("media") or {}
    if not safe_name or safe_name not in (media.get("images") or []):
        return jsonify({"error": "Captured image not found."}), 404
    base_dir = os.path.abspath(os.path.join(USER_MEDIA_DIR, str(user["id"]), f"lecture_{lecture_id}"))
    target = os.path.abspath(os.path.join(base_dir, safe_name))
    if not target.startswith(base_dir + os.sep):
        return jsonify({"error": "Invalid image path."}), 400
    return _serve_raw_file_with_range(target)


@app.route("/api/latest-media", methods=["GET"])
def api_latest_media():
    """Return metadata about the latest public/guest captured media."""
    return _no_cache(jsonify({"success": True, "media": _load_latest_media_meta()})), 200


@app.route("/api/latest-media/original-audio", methods=["GET"])
def serve_latest_original_audio():
    """Stream the original recorded/uploaded audio for the active guest/public lecture."""
    media = _load_latest_media_meta()
    audio_name = media.get("original_audio")
    if not audio_name:
        return jsonify({"error": "Original lecture audio is not available."}), 404
    safe_name = os.path.basename(audio_name)
    base_dir = os.path.abspath(LATEST_MEDIA_DIR)
    target = os.path.abspath(os.path.join(base_dir, safe_name))
    if not target.startswith(base_dir + os.sep):
        return jsonify({"error": "Invalid audio path."}), 400
    return _serve_raw_file_with_range(target, media.get("original_audio_mime") or None)


@app.route("/api/latest-media/images/<path:filename>", methods=["GET"])
def serve_latest_image(filename: str):
    """Serve a captured board image for the active guest/public lecture."""
    media = _load_latest_media_meta()
    safe_name = secure_filename(os.path.basename(filename))
    if not safe_name or safe_name not in (media.get("images") or []):
        return jsonify({"error": "Captured image not found."}), 404
    base_dir = os.path.abspath(LATEST_MEDIA_DIR)
    target = os.path.abspath(os.path.join(base_dir, safe_name))
    if not target.startswith(base_dir + os.sep):
        return jsonify({"error": "Invalid image path."}), 400
    return _serve_raw_file_with_range(target)

def _practice_cache_paths(practice_json_path: str) -> str:
    """Return MP3 cache path paired with the active practice JSON path."""
    return f"{os.path.splitext(practice_json_path)[0]}.mp3"

def _get_or_build_practice_mp3(practice_data: dict, practice_json_path: str) -> bytes:
    """Synthesize or serve cached Practice Questions MP3 bytes across workers via disk hash."""
    spoken_text = _format_practice_speech(practice_data)
    mp3_path = _practice_cache_paths(practice_json_path)

    with _PRACTICE_MP3_LOCK:
        if not _is_audio_current(mp3_path, spoken_text):
            ok = _atomic_synthesize(spoken_text, mp3_path)
            if not ok or not os.path.exists(mp3_path):
                return b""

        with open(mp3_path, "rb") as f:
            return f.read()

@app.route("/practice", methods=["POST"])
def generate_practice_questions():
    """Generate 5 similar blind-accessible practice questions with hints & step-by-step answers."""
    payload = request.get_json(silent=True) or request.form or {}
    difficulty = (payload.get("difficulty") or "Medium").strip()
    question_type = (payload.get("question_type") or "Mixed").strip()
    custom_request = (payload.get("custom_request") or "").strip()
    model_name = (payload.get("model_name") or "gemini-3.5-flash-lite").strip()

    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or get_api_key()
    if not api_key:
        return jsonify({
            "success": False,
            "error": "Missing GEMINI_API_KEY environment variable on the server."
        }), 500

    lesson = load_current_lesson()
    target_lecture_id = payload.get("lecture_id")
    current_user = _current_user()
    if current_user and target_lecture_id:
        try:
            rec = user_store.get_lecture(current_user["id"], int(target_lecture_id))
            if rec and rec.get("lesson_data"):
                lesson = rec["lesson_data"]
        except Exception:
            pass
    title = lesson.get("lesson_title", "Classroom Lecture")
    subject = lesson.get("subject_area", "General")
    summary = lesson.get("lecture_summary_3_to_5_min") or lesson.get("two_sentence_summary") or ""
    explanation = (lesson.get("complete_audio_tutor_script") or "")[:3000]
    formulas = json.dumps(lesson.get("formulas_and_definitions", []), ensure_ascii=False)

    custom_block = f"\nCustom student request: {custom_request}" if custom_request else ""

    practice_prompt = f"""You are "Sight One", an accessible STEM & academic tutor for visually impaired and blind students.

Active Lecture Context:
- Topic: {title} ({subject})
- Summary: {summary}
- Key Formulas: {formulas}
- Lecture Explanation Excerpt: {explanation}

Task:
Generate EXACTLY 5 similar practice questions based on this lecture.
- Difficulty level: {difficulty}
- Question format: {question_type} (if Mixed, include a mix of MCQ and Short Answer questions)
- Accessibility rule: ZERO visual references ("look at", "shown above"). Read all mathematical expressions clearly in spoken words (e.g. "x squared", "fraction numerator a over denominator b").{custom_block}

Return strictly valid JSON with this exact structure:
{{
  "topic": "{title}",
  "difficulty": "{difficulty}",
  "question_type": "{question_type}",
  "questions": [
    {{
      "number": 1,
      "type": "MCQ or Short Answer",
      "question": "Clear, complete question text",
      "options": ["A) ...", "B) ...", "C) ...", "D) ..."],
      "hint": "Helpful conceptual hint without giving away the answer",
      "step_by_step_answer": "Full step-by-step accessible walkthrough leading clearly to the final answer."
    }}
  ]
}}
Note: For Short Answer questions, set "options" to an empty list [].
"""

    try:
        practice_data = analyze_multimodal_lecture(
            image_paths=[],
            audio_path=None,
            prompt=practice_prompt,
            api_key=api_key,
            model_name=model_name,
            fallback_models=["gemini-3.5-flash-lite", "gemini-3.8-flash"],
            max_output_tokens=4096,
        )

        questions = practice_data.get("questions") or []
        practice_data.setdefault("topic", title)
        practice_data.setdefault("difficulty", difficulty)
        practice_data.setdefault("question_type", question_type)
        practice_data["questions"] = questions[:5]

        if current_user and target_lecture_id:
            try:
                user_store.update_lecture_practice(current_user["id"], int(target_lecture_id), practice_data)
            except Exception:
                pass
        else:
            target_practice_path = PRACTICE_DATA_PATH
            tmp_practice = f"{target_practice_path}.tmp"
            with open(tmp_practice, "w", encoding="utf-8") as f:
                json.dump(practice_data, f, indent=2, ensure_ascii=False)
            os.replace(tmp_practice, target_practice_path)
            _TTS_EXECUTOR.submit(_get_or_build_practice_mp3, practice_data, target_practice_path)

        return jsonify({"success": True, "practice": practice_data}), 200
    except Exception as e:
        print(f"[Practice Error] {e}")
        return jsonify({"success": False, "error": str(e)}), 500

def _load_practice_payload():
    """Load practice questions from POST JSON body or saved practice_questions.json."""
    practice_data = request.get_json(silent=True) if request.method == "POST" else None
    if not practice_data and os.path.exists(PRACTICE_DATA_PATH):
        try:
            with open(PRACTICE_DATA_PATH, "r", encoding="utf-8") as f:
                practice_data = json.load(f)
        except Exception:
            practice_data = None
    return practice_data

@app.route("/download/practice-pdf", methods=["GET", "POST"])
def download_practice_pdf():
    """Download the generated practice questions worksheet as an accessible PDF."""
    practice_data = _load_practice_payload()
    if not practice_data or not practice_data.get("questions"):
        return jsonify({"error": "No practice questions generated yet. Generate 5 questions first."}), 400

    pdf_bytes = _render_practice_pdf_bytes(practice_data)
    response = send_file(
        io.BytesIO(pdf_bytes),
        mimetype="application/pdf",
        as_attachment=True,
        download_name="SightOne_Practice_Sheet.pdf",
    )
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return response

@app.route("/download/practice-mp3", methods=["GET", "POST"])
def download_practice_mp3():
    """Download the generated practice questions, hints, and solutions as an MP3 audio file."""
    practice_data = _load_practice_payload()
    if not practice_data or not practice_data.get("questions"):
        return jsonify({"error": "No practice questions generated yet. Generate 5 questions first."}), 400

    mp3_bytes = _get_or_build_practice_mp3(practice_data, PRACTICE_DATA_PATH)
    if not mp3_bytes:
        return jsonify({"error": "Audio synthesis is temporarily unavailable."}), 503

    response = send_file(
        io.BytesIO(mp3_bytes),
        mimetype="audio/mpeg",
        as_attachment=True,
        download_name="SightOne_Practice_Questions.mp3",
    )
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return response

@app.route("/voice", methods=["GET", "POST"])
def voice():
    """Entry point when a student dials the Twilio phone number."""
    lesson = load_current_lesson()
    title = lesson.get("lesson_title", "today's class")

    intro = (
        f"Welcome to the Sight One Classroom Study Line for {title}. "
        "For the complete, detailed explanation of the entire class from start to finish, press 1. "
        "For spatial explanations of important shapes, diagrams, graphs, and whiteboard images, press 2. "
        "For a focused 3 to 5 minute summary of the lecture, press 3. "
        "To receive full study notes via SMS text message, press 9."
    )
    say_intro = build_say_tags(intro)

    xml = f"""
    <Gather numDigits="1" action="/gather" method="POST" timeout="15">
        {say_intro}
    </Gather>
    <Say voice="Polly.Aditi" language="en-IN">We did not receive any key press. Repeating the options.</Say>
    <Redirect method="GET">/voice</Redirect>
    """
    return make_twiml_response(xml)

@app.route("/gather", methods=["POST"])
def gather():
    """Handle keypad digit pressed by the student."""
    digit = request.values.get("Digits", "").strip()
    lesson = load_current_lesson()

    if digit == "1":
        speech = format_dialpad1_explanation(lesson, include_nav_footer=True)
        say_tags = build_say_tags(speech)
        xml = f"""
        <Gather numDigits="1" action="/gather" method="POST" timeout="15">
            {say_tags}
        </Gather>
        <Redirect method="GET">/voice</Redirect>
        """
        return make_twiml_response(xml)

    elif digit == "2":
        speech = format_dialpad2_visuals(lesson, include_nav_footer=True)
        say_tags = build_say_tags(speech)
        xml = f"""
        <Gather numDigits="1" action="/gather" method="POST" timeout="15">
            {say_tags}
        </Gather>
        <Redirect method="GET">/voice</Redirect>
        """
        return make_twiml_response(xml)

    elif digit == "3":
        speech = format_dialpad3_summary(lesson, include_nav_footer=True)
        say_tags = build_say_tags(speech)
        xml = f"""
        <Gather numDigits="1" action="/gather" method="POST" timeout="15">
            {say_tags}
        </Gather>
        <Redirect method="GET">/voice</Redirect>
        """
        return make_twiml_response(xml)

    elif digit == "9":
        caller_phone = request.values.get("From", "")
        speech = (
            "We have processed your request. If your mobile carrier supports SMS, "
            "you will receive a link to download your high-contrast study notes. "
            "Returning to main menu."
        )

        account_sid = os.environ.get("TWILIO_ACCOUNT_SID")
        auth_token = os.environ.get("TWILIO_AUTH_TOKEN")
        from_phone = os.environ.get("TWILIO_PHONE_NUMBER")

        if account_sid and auth_token and from_phone and caller_phone:
            try:
                from twilio.rest import Client
                client = Client(account_sid, auth_token)
                title = lesson.get("lesson_title", "Today's Lesson")
                client.messages.create(
                    body=f"Sight One Study Notes for '{title}': Your lecture notes and spatial diagrams are ready.",
                    from_=from_phone,
                    to=caller_phone
                )
            except Exception as e:
                print(f"[Twilio SMS Error] {e}")

        xml = f"""
        <Gather numDigits="1" action="/gather" method="POST" timeout="10">
            {build_say_tags(speech)}
        </Gather>
        <Redirect method="GET">/voice</Redirect>
        """
        return make_twiml_response(xml)

    else:
        speech = "Option not recognized. Let us return to the main menu."
        xml = f"""
        {build_say_tags(speech)}
        <Redirect method="GET">/voice</Redirect>
        """
        return make_twiml_response(xml)

@app.route("/exotel", methods=["GET", "POST"])
def exotel_ivr():
    """Dynamic Exotel Passthru & Greeting handler for Indian telephony integration."""
    digit = (
        request.values.get("digits") or
        request.values.get("Digits") or
        request.values.get("digit") or
        request.values.get("Digits_selected") or ""
    )
    digit = str(digit).replace('"', '').replace("'", "").strip()
    if digit.endswith("#"):
        digit = digit[:-1].strip()

    lesson = load_current_lesson()
    title = lesson.get("lesson_title", "today's class")

    if digit == "1":
        # Complete, uncapped classroom explanation
        text = format_dialpad1_explanation(lesson, include_nav_footer=False)

    elif digit == "2":
        # Important shapes, diagrams, graphs, and images
        text = format_dialpad2_visuals(lesson, include_nav_footer=False)

    elif digit == "3":
        # Focused 3 to 5 minute lecture summary
        text = format_dialpad3_summary(lesson, include_nav_footer=False)

    else:
        text = (
            f"Welcome to the Sight One Classroom Study Line for {title}. "
            "Press 1 for the complete uncapped explanation of the class. "
            "Press 2 for explanations of important shapes, diagrams, graphs, and images. "
            "Press 3 for a focused 3 to 5 minute summary of the lecture."
        )

    if request.headers.get("Accept") == "application/xml" or request.values.get("format") == "xml":
        return make_twiml_response(build_say_tags(text))

    return _no_cache(Response(text, mimetype="text/plain; charset=utf-8"))

@app.route("/health", methods=["GET"])
def health_check():
    """Render health check endpoint."""
    return jsonify({"status": "ok", "service": "sight-one-ivr"}), 200

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    print(f"\n=======================================================")
    print(f"📞 Sight One IVR Study Line Running on http://0.0.0.0:{port}")
    print(f"=======================================================\n")
    app.run(host="0.0.0.0", port=port, debug=False)
