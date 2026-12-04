"""
Assistive Voice Command Parser for Sight One.
Processes spoken audio from st.audio_input using active Gemini multimodal models.
"""

import os
import json
from typing import Dict, Any, Optional

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
from shared.gemini_client import get_api_key, clean_json_string, ACTIVE_MODEL_CHAIN

def parse_voice_command(audio_bytes: bytes, api_key: Optional[str] = None) -> Dict[str, Any]:
    """
    Transcribe and classify spoken audio commands for the Sight One platform.
    """
    key = get_api_key(api_key)
    if not key:
        return {
            "transcript": "No Gemini API key available for server-side audio parsing.",
            "command": "UNKNOWN"
        }

    from google import genai
    from google.genai import types

    client = genai.Client(api_key=key)
    prompt = (
        "You are an assistive voice command parser for Sight One, a classroom tool for blind learners and teachers. "
        "Listen to this audio command clip. Transcribe the spoken words and classify into one of the following exact command codes:\n"
        "- START_LECTURE (e.g. 'sight one start lecture', 'start recording', 'begin class', 'start the lec')\n"
        "- STOP_LECTURE (e.g. 'sight one stop lecture', 'stop recording', 'end class', 'finish lecture')\n"
        "- LISTEN_FILE (e.g. 'listen file', 'play tutor', 'play audio', 'listen to lecture')\n"
        "- READ_SUMMARY (e.g. 'read summary', 'what is the summary', 'play summary')\n"
        "- DOWNLOAD_PDF (e.g. 'download notes', 'download pdf', 'download study notes', 'download file')\n"
        "- DOWNLOAD_AUDIO (e.g. 'download audio', 'download mp3', 'download tutor')\n"
        "- EXPLAIN_DIAGRAM (e.g. 'explain diagram', 'spatial diagram', 'capture board')\n"
        "- READ_FORMULAS (e.g. 'read formulas', 'formulas', 'math')\n"
        "- RETRY (e.g. 'retry', 'retry synthesis', 'try again')\n"
        "- UNKNOWN\n\n"
        "Return strictly valid JSON:\n"
        "{\n"
        '  "transcript": "<exact words heard>",\n'
        '  "command": "<COMMAND_CODE>"\n'
        "}"
    )

    audio_part = types.Part.from_bytes(data=audio_bytes, mime_type="audio/wav")
    errors = []
    for model_name in ACTIVE_MODEL_CHAIN:
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=[prompt, audio_part],
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    temperature=0.1
                )
            )
            clean_text = clean_json_string(getattr(response, "text", None))
            return json.loads(clean_text)
        except Exception as e:
            errors.append(f"{model_name}: {e}")

    return {
        "transcript": f"Error parsing audio: {' | '.join(errors)}",
        "command": "UNKNOWN"
    }
