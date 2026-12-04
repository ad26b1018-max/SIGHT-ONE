"""
Robust Google Gemini Multimodal Client.
Features:
- Persistent project-root .env API key loading and saving.
- Automatic exponential retry on 503 (Heavy Server) / 429 transient errors.
- Active fallback model chain: ["gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.0-flash"].
- Clean audio MIME normalization (strips ';codecs=opus' etc.) for browser MediaRecorder uploads.
- Detailed per-model error reporting across the entire fallback chain.
"""

import os
import json
import time
import re
from typing import List, Dict, Any, Optional, Callable
from dotenv import load_dotenv

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
ENV_FILE_PATH = os.path.join(BASE_DIR, ".env")
ENV_EXAMPLE_PATH = os.path.join(BASE_DIR, ".env.example")

ACTIVE_MODEL_CHAIN = ["gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.0-flash"]

# Load root .env if present
if os.path.exists(ENV_FILE_PATH):
    load_dotenv(ENV_FILE_PATH, override=False)
else:
    load_dotenv()

def get_api_key(explicit_key: Optional[str] = None) -> Optional[str]:
    """Retrieve Gemini API key from explicit arg, env, or root .env file."""
    if explicit_key and explicit_key.strip() and explicit_key.strip() != "your_gemini_api_key_here":
        return explicit_key.strip()

    if os.path.exists(ENV_FILE_PATH):
        load_dotenv(ENV_FILE_PATH, override=False)

    env_val = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if env_val and env_val.strip() and env_val.strip() != "your_gemini_api_key_here":
        return env_val.strip()
    return None

def save_api_key_permanently(api_key: str) -> bool:
    """
    Save the Gemini API key permanently to the project root .env file
    and update the current process environment so it persists across restarts.
    """
    cleaned = (api_key or "").strip()
    if not cleaned or cleaned == "your_gemini_api_key_here":
        return False

    try:
        lines: List[str] = []
        if os.path.exists(ENV_FILE_PATH):
            with open(ENV_FILE_PATH, "r", encoding="utf-8") as f:
                lines = f.read().splitlines()
        elif os.path.exists(ENV_EXAMPLE_PATH):
            with open(ENV_EXAMPLE_PATH, "r", encoding="utf-8") as f:
                lines = f.read().splitlines()

        updated = False
        new_lines: List[str] = []
        for line in lines:
            if line.strip().startswith("GEMINI_API_KEY="):
                new_lines.append(f"GEMINI_API_KEY={cleaned}")
                updated = True
            else:
                new_lines.append(line)

        if not updated:
            new_lines.insert(0, f"GEMINI_API_KEY={cleaned}")

        with open(ENV_FILE_PATH, "w", encoding="utf-8") as f:
            f.write("\n".join(new_lines) + "\n")

        os.environ["GEMINI_API_KEY"] = cleaned
        return True
    except Exception as e:
        print(f"[Gemini Client Warning] Failed to save API key to .env: {e}")
        return False

def clear_saved_api_key() -> bool:
    """Clear the saved GEMINI_API_KEY from .env and current process env."""
    try:
        os.environ.pop("GEMINI_API_KEY", None)
        if os.path.exists(ENV_FILE_PATH):
            with open(ENV_FILE_PATH, "r", encoding="utf-8") as f:
                lines = f.read().splitlines()
            new_lines = [
                "GEMINI_API_KEY=your_gemini_api_key_here" if l.strip().startswith("GEMINI_API_KEY=") else l
                for l in lines
            ]
            with open(ENV_FILE_PATH, "w", encoding="utf-8") as f:
                f.write("\n".join(new_lines) + "\n")
        return True
    except Exception as e:
        print(f"[Gemini Client Warning] Failed to clear API key: {e}")
        return False

def clean_json_string(raw: Optional[str]) -> str:
    """Strip markdown code fences and extraneous text from JSON response."""
    if not raw:
        return "{}"
    text = raw.strip()
    match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text)
    if match:
        text = match.group(1).strip()
    else:
        first_brace = text.find("{")
        last_brace = text.rfind("}")
        if first_brace != -1 and last_brace != -1 and last_brace > first_brace:
            text = text[first_brace:last_brace + 1].strip()
    return text

def clean_audio_mime(audio_path: Optional[str], raw_mime: Optional[str] = None) -> str:
    """
    Normalize audio MIME types for Gemini API.
    Strips parameters like ';codecs=opus' so 'audio/webm;codecs=opus' becomes 'audio/webm'.
    """
    if raw_mime:
        stripped = raw_mime.split(";")[0].strip().lower()
        if stripped.startswith("audio/"):
            return stripped

    ext = os.path.splitext(audio_path or "")[1].lower()
    mime_map = {
        ".wav": "audio/wav",
        ".mp3": "audio/mp3",
        ".m4a": "audio/mp4",
        ".mp4": "audio/mp4",
        ".aac": "audio/aac",
        ".ogg": "audio/ogg",
        ".opus": "audio/ogg",
        ".webm": "audio/webm",
        ".flac": "audio/flac",
    }
    return mime_map.get(ext, "audio/mp3")

def analyze_multimodal_lecture(
    image_paths: List[str],
    audio_path: Optional[str],
    prompt: str,
    api_key: Optional[str] = None,
    model_name: str = "gemini-2.5-flash",
    max_retries: int = 3,
    fallback_models: Optional[List[str]] = None,
    status_callback: Optional[Callable[[str], None]] = None,
    audio_mime: Optional[str] = None
) -> Dict[str, Any]:
    """
    Send board snapshots and classroom audio to Gemini for structured analysis.
    Uses active fallback chain ["gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.0-flash"]
    and collects exact error details from every attempted model.
    """
    resolved_key = get_api_key(api_key)
    if not resolved_key:
        raise ValueError(
            "Missing Gemini API Key. Set GEMINI_API_KEY in environment variables or .env."
        )

    # Normalize deprecated model names if passed by older clients
    if not model_name or model_name in ("gemini-3.5-flash-lite", "gemini-1.5-flash"):
        model_name = "gemini-2.5-flash"

    if fallback_models is None:
        fallback_models = list(ACTIVE_MODEL_CHAIN)
    else:
        fallback_models = [m for m in fallback_models if m not in ("gemini-3.5-flash-lite", "gemini-1.5-flash")]
        if not fallback_models:
            fallback_models = list(ACTIVE_MODEL_CHAIN)

    model_chain = [model_name] + [m for m in fallback_models if m != model_name]

    model_errors: List[str] = []
    for model_idx, active_model in enumerate(model_chain):
        msg = f"Attempting synthesis with model: '{active_model}' (priority #{model_idx+1}/{len(model_chain)})..."
        print(f"[Gemini Client] {msg}")
        if status_callback:
            status_callback(msg)

        for attempt in range(1, max_retries + 1):
            try:
                result = _call_with_genai_sdk(
                    resolved_key,
                    active_model,
                    image_paths,
                    audio_path,
                    prompt,
                    audio_mime=audio_mime,
                )
                success_msg = f"Synthesis succeeded with model: '{active_model}'!"
                print(f"[Gemini Client] {success_msg}")
                if status_callback:
                    status_callback(success_msg)
                return result
            except Exception as e:
                err_str = str(e)
                err_lower = err_str.lower()
                model_errors.append(f"{active_model} (attempt {attempt}): {err_str}")

                if any(k in err_lower for k in ["api_key_invalid", "api key not valid", "invalid api key", "permission_denied", "401", "403"]):
                    raise ValueError(
                        f"Gemini API Key rejected on {active_model}: {err_str}"
                    )

                is_server_heavy = any(k in err_lower for k in [
                    "503", "429", "overloaded", "unavailable", "heavy", "quota",
                    "resource_exhausted", "deadline", "busy", "timeout", "internal", "500", "504"
                ])
                warn_msg = f"Model '{active_model}' attempt {attempt}/{max_retries} failed: {err_str}"
                print(f"[Gemini API Attempt {attempt}/{max_retries} with {active_model} Failed]: {err_str}")
                if status_callback:
                    status_callback(warn_msg)

                if is_server_heavy and attempt < max_retries:
                    wait_secs = 2 ** attempt
                    wait_msg = f"Server busy on '{active_model}'. Retrying attempt {attempt+1}/{max_retries} in {wait_secs} seconds..."
                    print(f"[Retry] {wait_msg}")
                    if status_callback:
                        status_callback(wait_msg)
                    time.sleep(wait_secs)
                elif not is_server_heavy:
                    break

        next_model_idx = model_idx + 1
        if next_model_idx < len(model_chain):
            switch_msg = f"Model '{active_model}' failed. Failing over to '{model_chain[next_model_idx]}'..."
            print(f"[Gemini Client] {switch_msg}")
            if status_callback:
                status_callback(switch_msg)

    raise RuntimeError(
        f"All Gemini models in fallback chain ({model_chain}) failed. "
        f"Model errors: {' | '.join(model_errors)}"
    )

def _call_with_genai_sdk(
    api_key: str,
    model_name: str,
    image_paths: List[str],
    audio_path: Optional[str],
    prompt: str,
    audio_mime: Optional[str] = None
) -> Dict[str, Any]:
    from google import genai
    from google.genai import types
    from PIL import Image

    # Use default API version (do not force v1)
    client = genai.Client(api_key=api_key)
    contents: List[Any] = [prompt]

    # Filter existing images and evenly sample up to 45 frames for multi-hour lectures
    valid_imgs = [p for p in image_paths if p and os.path.exists(p)]
    if len(valid_imgs) > 45:
        step = (len(valid_imgs) - 1) / 44.0
        sampled_indices = sorted({int(round(i * step)) for i in range(45)})
        valid_imgs = [valid_imgs[i] for i in sampled_indices]

    # Attach images
    for img_path in valid_imgs:
        try:
            with Image.open(img_path) as img:
                contents.append(img.copy())
        except Exception as img_err:
            print(f"[Warning] Could not load image {img_path}: {img_err}")

    # Attach audio with clean MIME type (no ';codecs=opus')
    uploaded_file_ref = None
    if audio_path and os.path.exists(audio_path):
        file_size_bytes = os.path.getsize(audio_path)
        clean_mime = clean_audio_mime(audio_path, audio_mime)
        if file_size_bytes > 12 * 1024 * 1024:
            print(f"[Gemini Client] Uploading large audio ({file_size_bytes / (1024*1024):.1f} MB, {clean_mime}) via Files API...")
            uploaded_file_ref = client.files.upload(
                file=audio_path,
                config={"mime_type": clean_mime}
            )
            for _ in range(30):
                state_val = str(getattr(uploaded_file_ref, "state", ""))
                if "PROCESSING" not in state_val.upper():
                    break
                time.sleep(2)
                uploaded_file_ref = client.files.get(name=uploaded_file_ref.name)
            contents.append(uploaded_file_ref)
        elif file_size_bytes > 0:
            with open(audio_path, "rb") as f:
                audio_bytes = f.read()
                contents.append(types.Part.from_bytes(data=audio_bytes, mime_type=clean_mime))

    config_kwargs: Dict[str, Any] = {
        "response_mime_type": "application/json",
        "temperature": 0.3,
    }
    if "2.5" in model_name:
        config_kwargs["max_output_tokens"] = 65536

    config = types.GenerateContentConfig(**config_kwargs)

    try:
        response = client.models.generate_content(
            model=model_name,
            contents=contents,
            config=config
        )
    finally:
        if uploaded_file_ref is not None:
            try:
                client.files.delete(name=uploaded_file_ref.name)
            except Exception:
                pass

    clean_text = clean_json_string(getattr(response, "text", None))
    return json.loads(clean_text)
