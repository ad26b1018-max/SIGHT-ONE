"""
Lecture Processing Orchestrator for Sight One Classroom Studio.
Filters noise, invokes Gemini multimodal analysis, generates Edge-TTS speech and accessible PDF.
"""

import os
import sys
import json
from typing import List, Dict, Any, Optional, Callable

# Ensure base paths are importable
BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BASE_DIR not in sys.path:
    sys.path.append(BASE_DIR)

from shared.spatial_descriptor import get_multimodal_analysis_prompt
from shared.gemini_client import analyze_multimodal_lecture
from shared.edge_tts_engine import synthesize_speech, DEFAULT_VOICE
from shared.audio_feedback import play_success_tone, play_error_tone
from model1_classroom_studio.pdf_generator import create_accessible_pdf
from model2_ivr_studyline.ivr_server import (
    format_dialpad1_explanation,
    format_dialpad2_visuals,
    format_dialpad3_summary,
)

def process_classroom_lecture(
    snapshot_paths: List[str],
    audio_path: Optional[str],
    output_dir: str,
    api_key: Optional[str] = None,
    tts_voice: str = DEFAULT_VOICE,
    tts_rate: str = "+0%",
    enable_audio_cues: bool = True,
    model_name: str = "gemini-3.5-flash-lite",
    deploy_to_ivr: bool = False,
    fallback_models: Optional[List[str]] = None,
    status_callback: Optional[Callable[[str], None]] = None
) -> Dict[str, Any]:
    """
    Run complete end-of-class synthesis pipeline:
    1. Send snapshots + audio to Gemini with zero-visual spatial prompt and automatic 503 fallback.
    2. Synthesize audio tutor lecture via Edge-TTS (.mp3).
    3. Generate accessible PDF study notes (.pdf).
    4. Save JSON lesson data.
    """
    output_dir = os.path.abspath(output_dir)
    os.makedirs(output_dir, exist_ok=True)

    valid_snaps = [p for p in (snapshot_paths or []) if p and os.path.exists(p)]
    valid_audio = audio_path if (audio_path and os.path.exists(audio_path)) else None
    if not valid_snaps and not valid_audio:
        raise ValueError("No whiteboard snapshots or audio recording found. Please verify camera/microphone or upload files.")
    
    # 1. Gemini Multimodal Analysis
    prompt = get_multimodal_analysis_prompt()
    try:
        lesson_data = analyze_multimodal_lecture(
            image_paths=valid_snaps,
            audio_path=valid_audio,
            prompt=prompt,
            api_key=api_key,
            model_name=model_name,
            fallback_models=fallback_models,
            status_callback=status_callback
        )
    except Exception as e:
        if enable_audio_cues:
            play_error_tone()
        raise RuntimeError(f"Classroom Lecture Analysis failed: {e}")

    # Save JSON structure
    json_path = os.path.join(output_dir, "lesson_data.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(lesson_data, f, indent=2, ensure_ascii=False)

    # 2. Synthesize Speech with Edge-TTS
    audio_script = lesson_data.get("complete_audio_tutor_script", "")
    if not audio_script:
        # Fallback to summary and diagram walkthroughs if script was omitted
        audio_script = lesson_data.get("two_sentence_summary", "No audio script available.")

    audio_tutor_path = os.path.join(output_dir, "accessible_tutor_lesson.mp3")
    try:
        synthesize_speech(
            text=audio_script,
            output_path=audio_tutor_path,
            voice=tts_voice,
            rate=tts_rate
        )
    except Exception as tts_err:
        print(f"[TTS Warning] Audio lesson generation failed: {tts_err}")

    # 3. Generate Accessible PDF
    pdf_path = os.path.join(output_dir, "accessible_study_notes.pdf")
    try:
        create_accessible_pdf(lesson_data, pdf_path)
    except Exception as pdf_err:
        print(f"[PDF Warning] PDF generation failed: {pdf_err}")

    # 4. Optional: Deploy directly to Model 2 IVR Study Line
    # Dialpad 1 = Full uncapped explanation | Dialpad 2 = Shapes/Diagrams/Graphs/Images | Dialpad 3 = 3-5 Min Summary
    dialpad1_audio_path = None
    dialpad2_audio_path = None
    dialpad3_audio_path = None
    if deploy_to_ivr:
        try:
            ivr_dir = os.path.join(BASE_DIR, "model2_ivr_studyline")
            os.makedirs(ivr_dir, exist_ok=True)
            ivr_json_path = os.path.join(ivr_dir, "lesson_data.json")
            with open(ivr_json_path, "w", encoding="utf-8") as ivr_f:
                json.dump(lesson_data, ivr_f, indent=2, ensure_ascii=False)

            dialpad1_audio_path = os.path.join(ivr_dir, "dialpad1_explanation.mp3")
            synthesize_speech(
                text=format_dialpad1_explanation(lesson_data),
                output_path=dialpad1_audio_path,
                voice=tts_voice,
                rate=tts_rate
            )

            dialpad2_audio_path = os.path.join(ivr_dir, "dialpad2_diagrams.mp3")
            synthesize_speech(
                text=format_dialpad2_visuals(lesson_data),
                output_path=dialpad2_audio_path,
                voice=tts_voice,
                rate=tts_rate
            )

            dialpad3_audio_path = os.path.join(ivr_dir, "dialpad3_summary.mp3")
            synthesize_speech(
                text=format_dialpad3_summary(lesson_data),
                output_path=dialpad3_audio_path,
                voice=tts_voice,
                rate=tts_rate
            )
        except Exception as ivr_err:
            print(f"[IVR Deployment Warning] {ivr_err}")

    if enable_audio_cues:
        play_success_tone()

    return {
        "lesson_data": lesson_data,
        "json_path": json_path,
        "audio_path": audio_tutor_path if os.path.exists(audio_tutor_path) else None,
        "pdf_path": pdf_path if os.path.exists(pdf_path) else None,
        "snapshot_paths": valid_snaps,
        "ivr_deployed": deploy_to_ivr,
        "dialpad1_audio_path": dialpad1_audio_path if dialpad1_audio_path and os.path.exists(dialpad1_audio_path) else None,
        "dialpad2_audio_path": dialpad2_audio_path if dialpad2_audio_path and os.path.exists(dialpad2_audio_path) else None,
        "dialpad3_audio_path": dialpad3_audio_path if dialpad3_audio_path and os.path.exists(dialpad3_audio_path) else None
    }
