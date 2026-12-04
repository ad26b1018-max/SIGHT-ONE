"""
Teacher Post-Class Lesson Generator for Sight One IVR Study Line (Model 2).
Converts classroom whiteboard photos and audio recordings into structured JSON knowledge
specifically formatted for telephony IVR playback over 2G keypad phones.
"""

import os
import sys
import json
import argparse
from typing import Optional, Callable, List

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BASE_DIR not in sys.path:
    sys.path.append(BASE_DIR)

from shared.gemini_client import analyze_multimodal_lecture
from shared.spatial_descriptor import get_multimodal_analysis_prompt
from shared.audio_feedback import play_success_tone, play_error_tone

def generate_ivr_lesson_data(
    board_image_path: str,
    audio_path: Optional[str] = None,
    output_json_path: str = "lesson_data.json",
    api_key: Optional[str] = None,
    model_name: str = "gemini-3.5-flash-lite",
    fallback_models: Optional[List[str]] = None,
    status_callback: Optional[Callable[[str], None]] = None
) -> dict:
    """
    Generate structured lesson JSON for the IVR study line.
    """
    if not os.path.exists(board_image_path):
        raise FileNotFoundError(f"Board image not found at: {board_image_path}")

    print(f"\n[Teacher Pipeline] Processing board image: {board_image_path}")
    if audio_path and os.path.exists(audio_path):
        print(f"[Teacher Pipeline] Processing lecture audio: {audio_path}")
    else:
        print("[Teacher Pipeline] No audio provided; performing visual board analysis.")

    prompt = get_multimodal_analysis_prompt()
    print(f"[Teacher Pipeline] Sending to {model_name} for zero-visual spatial translation...")
    
    try:
        data = analyze_multimodal_lecture(
            image_paths=[board_image_path],
            audio_path=audio_path,
            prompt=prompt,
            api_key=api_key,
            model_name=model_name,
            fallback_models=fallback_models,
            status_callback=status_callback
        )
    except Exception as e:
        play_error_tone()
        raise RuntimeError(f"Failed to generate IVR lesson data: {e}")

    os.makedirs(os.path.dirname(os.path.abspath(output_json_path)), exist_ok=True)
    with open(output_json_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

    print(f"[Teacher Pipeline] Successfully saved IVR lesson data to: {output_json_path}")
    play_success_tone()
    return data

def main():
    parser = argparse.ArgumentParser(description="Sight One IVR Lesson Generator for Teachers")
    parser.add_argument("--board", type=str, default="sample_data/sample_board.jpg", help="Path to whiteboard image")
    parser.add_argument("--audio", type=str, default=None, help="Path to lecture audio recording (optional)")
    parser.add_argument("--output", type=str, default="lesson_data.json", help="Path to output JSON")
    parser.add_argument("--api-key", type=str, default=None, help="Gemini API Key")
    
    args = parser.parse_args()
    
    # Check default path existence
    board_path = args.board
    if not os.path.isabs(board_path):
        board_path = os.path.join(os.path.dirname(__file__), board_path)

    generate_ivr_lesson_data(
        board_image_path=board_path,
        audio_path=args.audio,
        output_json_path=args.output,
        api_key=args.api_key
    )

if __name__ == "__main__":
    main()
