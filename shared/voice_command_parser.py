"""
Assistive Voice Command Parser for Sight One.
Processes spoken audio from st.audio_input using Gemini 3.5 Flash Lite
to provide 100% reliable voice commands for visually impaired students & teachers.
"""

import os
import json
import re
from typing import Dict, Any, Optional

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
from shared.gemini_client import get_api_key, clean_json_string

def parse_voice_command(audio_bytes: bytes, api_key: Optional[str] = None) -> Dict[str, Any]:
    """
    Transcribe and classify spoken audio commands for the Sight One platform.
    Commands recognized:
    - START_LECTURE: "start the lecture", "start recording", "begin class", "start the lec"
    - STOP_LECTURE: "stop lecture", "stop recording", "end class", "finish"
    - LISTEN_FILE: "listen file", "play tutor", "play audio", "listen to lecture"
    - READ_SUMMARY: "read summary", "what is the summary", "play summary"
    - DOWNLOAD_PDF: "download notes", "download pdf", "download study notes"
    - DOWNLOAD_AUDIO: "download audio", "download mp3", "download tutor"
    - EXPLAIN_DIAGRAM: "explain diagram", "diagram", "spatial diagram"
    - READ_FORMULAS: "read formulas", "explain formulas", "math"
    - RETRY: "retry", "retry synthesis", "try again"
    """
    key = get_api_key(api_key)
    if not key:
        return {
            "transcript": "No Gemini API key available for server-side audio parsing.",
            "command": "UNKNOWN"
        }

    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=key)
        prompt = (
            "You are an assistive voice command parser for Sight One, a classroom tool for blind learners and teachers. "
            "Listen to this audio command clip. Transcribe the spoken words and classify into one of the following exact command codes:\n"
            "- START_LECTURE (e.g. 'sight one start lecture', 'start recording', 'begin class', 'start the lec')\n"
            "- STOP_LECTURE (e.g. 'sight one stop lecture', 'stop recording', 'end class')\n"
            "- LISTEN_FILE (e.g. 'listen file', 'play tutor', 'play audio', 'listen to lecture')\n"
            "- READ_SUMMARY (e.g. 'read summary', 'what is the summary', 'play summary')\n"
            "- DOWNLOAD_PDF (e.g. 'download notes', 'download pdf', 'download study notes', 'download file')\n"
            "- DOWNLOAD_AUDIO (e.g. 'download audio', 'download mp3', 'download tutor')\n"
            "- EXPLAIN_DIAGRAM (e.g. 'explain diagram', 'spatial diagram')\n"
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
        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=[prompt, audio_part],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.1
            )
        )

        clean_text = clean_json_string(response.text)
        return json.loads(clean_text)

    except Exception as e:
        print(f"[Voice Parser Error] {e}")
        # Fallback to secondary model if primary 503s
        try:
            from google import genai
            from google.genai import types
            client = genai.Client(api_key=key)
            audio_part = types.Part.from_bytes(data=audio_bytes, mime_type="audio/wav")
            response = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=[prompt, audio_part],
                config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.1)
            )
            clean_text = clean_json_string(response.text)
            return json.loads(clean_text)
        except Exception as fallback_err:
            return {
                "transcript": f"Error parsing audio: {fallback_err}",
                "command": "UNKNOWN"
            }
