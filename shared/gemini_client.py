"""
Robust Google Gemini Multimodal Client.
Features:
- Persistent project-root .env API key loading and saving.
- Automatic exponential retry on 503 (Heavy Server) / 429 transient errors.
- Active fallback model chain: ["gemini-3.5-flash-lite", "gemini-3.8-flash"].
- Clean audio MIME normalization (strips ';codecs=opus' etc.) for browser MediaRecorder uploads.
- Detailed per-model error reporting across the entire fallback chain.
"""

import os
import json
import time
import random
import re
from typing import List, Dict, Any, Optional, Callable
from dotenv import load_dotenv

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
ENV_FILE_PATH = os.path.join(BASE_DIR, ".env")
ENV_EXAMPLE_PATH = os.path.join(BASE_DIR, ".env.example")

ACTIVE_MODEL_CHAIN = ["gemini-3.5-flash-lite", "gemini-3.8-flash"]
EMERGENCY_FALLBACK_MODELS = [
    "gemini-3.1-flash-lite",
    "gemini-3.5-flash",
    "gemini-3.6-flash",
    "gemini-3.7-flash",
    "gemini-2.5-flash",
]
_CLIENT_CACHE: Dict[str, Any] = {}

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
    model_name: str = "gemini-3.5-flash-lite",
    max_retries: int = 2,
    fallback_models: Optional[List[str]] = None,
    status_callback: Optional[Callable[[str], None]] = None,
    audio_mime: Optional[str] = None,
    max_output_tokens: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Send board snapshots and classroom audio to Gemini for structured analysis.
    Uses active fallback chain ["gemini-3.5-flash-lite", "gemini-3.8-flash"]
    and collects exact error details from every attempted model.
    """
    resolved_key = get_api_key(api_key)
    if not resolved_key:
        raise ValueError(
            "Missing Gemini API Key. Set GEMINI_API_KEY in environment variables or .env."
        )

    if not model_name:
        model_name = "gemini-3.5-flash-lite"

    if fallback_models is None:
        fallback_models = list(ACTIVE_MODEL_CHAIN)

    model_chain = [model_name] + [m for m in fallback_models if m != model_name]

    model_errors: List[str] = []
    idx = 0
    emergency_appended = False
    while idx < len(model_chain):
        active_model = model_chain[idx]
        msg = f"Attempting synthesis with model: '{active_model}' (priority #{idx+1}/{len(model_chain)})..."
        print(f"[Gemini Client] {msg}")
        if status_callback:
            status_callback(msg)

        for attempt in range(1, max_retries + 1):
            try:
                sdk_kwargs: Dict[str, Any] = {"audio_mime": audio_mime}
                if max_output_tokens is not None:
                    sdk_kwargs["max_output_tokens"] = max_output_tokens
                result = _call_with_genai_sdk(
                    resolved_key,
                    active_model,
                    image_paths,
                    audio_path,
                    prompt,
                    **sdk_kwargs,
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

                is_model_gone = ("404" in err_lower or "not found" in err_lower)
                is_quota_zero = ("429" in err_lower or "quota" in err_lower or "resource_exhausted" in err_lower)
                is_transient_503 = any(k in err_lower for k in [
                    "503", "overloaded", "unavailable", "heavy",
                    "deadline", "busy", "timeout", "internal", "500", "504",
                ])
                is_server_heavy = is_transient_503 or is_quota_zero or is_model_gone
                warn_msg = f"Model '{active_model}' attempt {attempt}/{max_retries} failed: {err_str}"
                print(f"[Gemini API Attempt {attempt}/{max_retries} with {active_model} Failed]: {err_str}")
                if status_callback:
                    status_callback(warn_msg)

                if is_server_heavy and not emergency_appended:
                    for extra_m in EMERGENCY_FALLBACK_MODELS:
                        if extra_m not in model_chain:
                            model_chain.append(extra_m)
                    emergency_appended = True

                # 404 NOT_FOUND or 429 quota limit on a pool -> immediately fail over to the next model
                if is_model_gone or is_quota_zero or not is_transient_503:
                    break

                if is_transient_503 and attempt < max_retries:
                    wait_secs = 1.1 * attempt + random.uniform(0.1, 0.45)
                    wait_msg = f"Server busy on '{active_model}'. Retrying attempt {attempt+1}/{max_retries} in {wait_secs:.1f} seconds..."
                    print(f"[Retry] {wait_msg}")
                    if status_callback:
                        status_callback(wait_msg)
                    time.sleep(wait_secs)

        idx += 1
        if idx < len(model_chain):
            switch_msg = f"Model '{active_model}' failed. Failing over to '{model_chain[idx]}'..."
            print(f"[Gemini Client] {switch_msg}")
            if status_callback:
                status_callback(switch_msg)

    # Final cool-down recovery pass if transient 503 spikes hit across models
    if max_retries >= 2 and any("503" in e or "unavailable" in e.lower() for e in model_errors):
        time.sleep(2.5)
        for recovery_model in ("gemini-3.1-flash-lite", "gemini-3.5-flash-lite", "gemini-3.5-flash"):
            if recovery_model not in model_chain:
                continue
            try:
                sdk_kwargs = {"audio_mime": audio_mime}
                if max_output_tokens is not None:
                    sdk_kwargs["max_output_tokens"] = max_output_tokens
                result = _call_with_genai_sdk(
                    resolved_key,
                    recovery_model,
                    image_paths,
                    audio_path,
                    prompt,
                    **sdk_kwargs,
                )
                print(f"[Gemini Client] Cool-down recovery succeeded with '{recovery_model}'!")
                return result
            except Exception as rec_err:
                model_errors.append(f"{recovery_model} (recovery): {rec_err}")

    raise RuntimeError(
        f"All Gemini models in fallback chain ({model_chain}) failed. "
        f"Model errors: {' | '.join(model_errors)}"
    )

def _get_genai_client(api_key: str):
    """Reuse google-genai Client instances per API key to reduce connection overhead."""
    client = _CLIENT_CACHE.get(api_key)
    if client is None:
        from google import genai
        client = genai.Client(api_key=api_key)
        _CLIENT_CACHE[api_key] = client
    return client

def _prepare_optimized_images(image_paths: List[str], max_frames: int = 16, max_dim: int = 1280) -> List[bytes]:
    """
    Deduplicate near-identical consecutive board snapshots and resize oversized images
    to compressed JPEG bytes so Gemini receives distinct, crisp frames without bloat.
    """
    import io
    from PIL import Image

    valid_imgs = [p for p in image_paths if p and os.path.exists(p)]
    if not valid_imgs:
        return []

    if len(valid_imgs) > 32:
        step = (len(valid_imgs) - 1) / 31.0
        valid_imgs = [valid_imgs[i] for i in sorted({int(round(i * step)) for i in range(32)})]

    kept_jpegs: List[bytes] = []
    last_sig: Optional[bytes] = None

    for img_path in valid_imgs:
        try:
            with Image.open(img_path) as raw_img:
                rgb_img = raw_img.convert("RGB") if raw_img.mode != "RGB" else raw_img.copy()
            sig = rgb_img.convert("L").resize((16, 16)).tobytes()
            if last_sig is not None:
                diff = sum(abs(a - b) for a, b in zip(sig, last_sig)) / float(len(sig))
                if diff < 4.0:
                    continue
            last_sig = sig
            if max(rgb_img.size) > max_dim:
                rgb_img.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            rgb_img.save(buf, format="JPEG", quality=78, optimize=True)
            kept_jpegs.append(buf.getvalue())
        except Exception as img_err:
            print(f"[Warning] Could not load image {img_path}: {img_err}")

    if len(kept_jpegs) > max_frames:
        step = (len(kept_jpegs) - 1) / float(max_frames - 1)
        kept_jpegs = [kept_jpegs[i] for i in sorted({int(round(i * step)) for i in range(max_frames)})]

    return kept_jpegs

def _call_with_genai_sdk(
    api_key: str,
    model_name: str,
    image_paths: List[str],
    audio_path: Optional[str],
    prompt: str,
    audio_mime: Optional[str] = None,
    max_output_tokens: Optional[int] = None,
) -> Dict[str, Any]:
    from google.genai import types

    # Use default API version (do not force v1)
    client = _get_genai_client(api_key)
    contents: List[Any] = [prompt]

    # Attach deduplicated, resized JPEG frames for fast Gemini vision inference
    for img_bytes in _prepare_optimized_images(image_paths):
        contents.append(types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg"))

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
            for _ in range(45):
                state_val = str(getattr(uploaded_file_ref, "state", ""))
                if "PROCESSING" not in state_val.upper():
                    break
                time.sleep(1)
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
    if max_output_tokens is not None:
        config_kwargs["max_output_tokens"] = max_output_tokens
    elif any(v in model_name for v in ["2.5", "3.1", "3.5", "3.6", "3.7", "3.8", "4"]):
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
    parsed = json.loads(clean_text)
    if isinstance(parsed, list) and parsed and isinstance(parsed[0], dict):
        parsed = parsed[0]
    if not isinstance(parsed, dict):
        raise ValueError(f"Expected JSON object from Gemini, got {type(parsed).__name__}")
    return parsed
