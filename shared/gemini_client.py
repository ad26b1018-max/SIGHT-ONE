"""
Robust Google Gemini Multimodal Client.
Features:
- Persistent project-root .env API key loading and saving (so users never re-enter keys).
- Automatic exponential retry on 503 (Heavy Server) / 429 transient errors.
- Automatic fallback model chain (gemini-3.5-flash-lite -> gemini-2.5-flash -> gemini-2.5-flash-lite -> gemini-2.0-flash -> gemini-1.5-flash).
- Safe JSON parsing and multimodal image + audio support.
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

# Load root .env if present
if os.path.exists(ENV_FILE_PATH):
    load_dotenv(ENV_FILE_PATH, override=False)
else:
    load_dotenv()

def get_api_key(explicit_key: Optional[str] = None) -> Optional[str]:
    """Retrieve Gemini API key from explicit arg, env, or root .env file."""
    if explicit_key and explicit_key.strip() and explicit_key.strip() != "your_gemini_api_key_here":
        return explicit_key.strip()

    # Re-read .env in case key was saved during current session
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
    # Match ```json ... ``` or ``` ... ```
    match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text)
    if match:
        text = match.group(1).strip()
    else:
        # If no code fences, extract from first { to last }
        first_brace = text.find("{")
        last_brace = text.rfind("}")
        if first_brace != -1 and last_brace != -1 and last_brace > first_brace:
            text = text[first_brace:last_brace + 1].strip()
    return text

def analyze_multimodal_lecture(
    image_paths: List[str],
    audio_path: Optional[str],
    prompt: str,
    api_key: Optional[str] = None,
    model_name: str = "gemini-3.5-flash-lite",
    max_retries: int = 3,
    fallback_models: Optional[List[str]] = None,
    status_callback: Optional[Callable[[str], None]] = None
) -> Dict[str, Any]:
    """
    Send board snapshots and classroom audio to Gemini for structured analysis.
    Features automated retry loop with exponential backoff on 503 (Heavy Server) / 429 errors,
    and automatic fallback to alternative models if the primary model is overloaded.
    """
    resolved_key = get_api_key(api_key)
    if not resolved_key:
        raise ValueError(
            "Missing Gemini API Key. Please paste your API key once in the sidebar "
            "(it will be saved permanently in .env)."
        )

    if fallback_models is None:
        fallback_models = ["gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.0-flash", "gemini-1.5-flash"]

    # Model execution chain: primary model first, followed by fallbacks
    model_chain = [model_name] + [m for m in fallback_models if m != model_name]

    last_err = None
    for model_idx, active_model in enumerate(model_chain):
        msg = f"Attempting synthesis with model: '{active_model}' (priority #{model_idx+1}/{len(model_chain)})..."
        print(f"[Gemini Client] {msg}")
        if status_callback:
            status_callback(msg)

        for attempt in range(1, max_retries + 1):
            try:
                result = _call_with_genai_sdk(resolved_key, active_model, image_paths, audio_path, prompt)
                success_msg = f"Synthesis succeeded with model: '{active_model}'!"
                print(f"[Gemini Client] {success_msg}")
                if status_callback:
                    status_callback(success_msg)
                return result
            except Exception as e:
                err_str = str(e)
                err_lower = err_str.lower()
                last_err = e

                # Fail fast if the API key itself is invalid or rejected
                if any(k in err_lower for k in ["api_key_invalid", "api key not valid", "invalid api key", "permission_denied", "401", "403"]):
                    raise ValueError(
                        f"Gemini API Key was rejected ({err_str[:160]}). "
                        "Please update your Gemini API Key in the sidebar."
                    )

                is_server_heavy = any(k in err_lower for k in [
                    "503", "429", "overloaded", "unavailable", "heavy", "quota",
                    "resource_exhausted", "deadline", "busy", "timeout", "internal", "500", "504"
                ])
                warn_msg = f"Model '{active_model}' attempt {attempt}/{max_retries} encountered error: {err_str[:140]}"
                print(f"[Gemini API Attempt {attempt}/{max_retries} with {active_model} Failed]: {err_str}")
                if status_callback:
                    status_callback(warn_msg)

                if is_server_heavy and attempt < max_retries:
                    wait_secs = 2 ** attempt
                    wait_msg = f"503 Server Overload detected on '{active_model}'. Retrying attempt {attempt+1}/{max_retries} in {wait_secs} seconds..."
                    print(f"[503 Heavy Server / Rate Limit] {wait_msg}")
                    if status_callback:
                        status_callback(wait_msg)
                    time.sleep(wait_secs)
                elif not is_server_heavy:
                    # e.g., 404 NOT_FOUND on experimental model name -> immediately advance to fallback model
                    break

        next_model_idx = model_idx + 1
        if next_model_idx < len(model_chain):
            switch_msg = f"Model '{active_model}' unavailable. Automatically failing over to next model: '{model_chain[next_model_idx]}'..."
            print(f"[Gemini Client] {switch_msg}")
            if status_callback:
                status_callback(switch_msg)

    raise RuntimeError(
        f"All Gemini models in fallback chain ({model_chain}) failed due to heavy server load or API limits. "
        f"Your recorded lecture is safely preserved in the Safety Buffer. Last error: {last_err}"
    )

def _call_with_genai_sdk(api_key: str, model_name: str, image_paths: List[str], audio_path: Optional[str], prompt: str) -> Dict[str, Any]:
    from google import genai
    from google.genai import types
    from PIL import Image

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

    # Attach audio (use Files API automatically for long/large 1-2+ hour lectures > 12MB)
    uploaded_file_ref = None
    if audio_path and os.path.exists(audio_path):
        file_size_bytes = os.path.getsize(audio_path)
        if file_size_bytes > 12 * 1024 * 1024:
            print(f"[Gemini Client] Long lecture audio ({file_size_bytes / (1024*1024):.1f} MB) — uploading via Gemini Files API...")
            uploaded_file_ref = client.files.upload(file=audio_path)
            # Wait briefly if processing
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
                ext = os.path.splitext(audio_path)[1].lower()
                mime_map = {
                    ".wav": "audio/wav",
                    ".mp3": "audio/mp3",
                    ".m4a": "audio/mp4",
                    ".aac": "audio/aac",
                    ".ogg": "audio/ogg",
                    ".opus": "audio/ogg",
                    ".webm": "audio/webm",
                    ".flac": "audio/flac",
                }
                mime = mime_map.get(ext, "audio/mp3")
                contents.append(types.Part.from_bytes(data=audio_bytes, mime_type=mime))

    config_kwargs: Dict[str, Any] = {
        "response_mime_type": "application/json",
        "temperature": 0.3
    }
    if any(v in model_name for v in ["3.5", "2.5"]):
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

def _call_with_legacy_sdk(api_key: str, model_name: str, image_paths: List[str], audio_path: Optional[str], prompt: str) -> Dict[str, Any]:
    import google.generativeai as genai
    from PIL import Image

    genai.configure(api_key=api_key)
    legacy_model = "gemini-1.5-flash" if any(v in model_name for v in ["3.5", "2.5", "2.0"]) else model_name

    model = genai.GenerativeModel(legacy_model, generation_config={"response_mime_type": "application/json"})
    parts: List[Any] = [prompt]

    for img_path in image_paths:
        if img_path and os.path.exists(img_path):
            try:
                with Image.open(img_path) as img:
                    parts.append(img.copy())
            except Exception:
                pass

    if audio_path and os.path.exists(audio_path):
        audio_file = genai.upload_file(path=audio_path)
        parts.append(audio_file)

    response = model.generate_content(parts)
    clean_text = clean_json_string(getattr(response, "text", None))
    return json.loads(clean_text)
