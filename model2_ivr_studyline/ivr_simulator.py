"""
Sight One Interactive IVR Telephone Call Simulator (Model 2).
Allows instant testing of the 2G keypad phone dial-in study line from the terminal
without needing a Twilio account, phone line, or ngrok tunnel!
Supports real-time audio playback using Edge-TTS or print mode.
"""

import os
import sys
import time

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BASE_DIR not in sys.path:
    sys.path.append(BASE_DIR)

from model2_ivr_studyline.ivr_server import (
    load_current_lesson,
    format_dialpad1_explanation,
    format_dialpad2_visuals,
    format_dialpad3_summary,
)
from shared.edge_tts_engine import synthesize_speech, DEFAULT_VOICE

def speak_or_print(text: str, voice_enabled: bool = True):
    """Print text and optionally speak it aloud using Edge-TTS."""
    print(f"\n[📞 SIGHT ONE PHONE LINE]:\n\"{text}\"\n")
    if voice_enabled:
        temp_audio = os.path.join(os.path.dirname(__file__), "temp_call_audio.mp3")
        success = synthesize_speech(text, temp_audio, voice=DEFAULT_VOICE, rate="+15%")
        if success:
            try:
                import pygame
                pygame.mixer.init()
                pygame.mixer.music.load(temp_audio)
                pygame.mixer.music.play()
                while pygame.mixer.music.get_busy():
                    time.sleep(0.1)
                pygame.mixer.quit()
            except Exception:
                pass

def run_phone_simulator():
    print("=" * 65)
    print("📞 SIGHT ONE BASIC KEYPAD PHONE SIMULATOR (MODEL 2)")
    print("Simulating incoming phone call from a blind student on a 2G keypad phone...")
    print("=" * 65)

    voice_choice = input("Do you want spoken audio playback during the call? (Y/n): ").strip().lower()
    voice_enabled = voice_choice != 'n'

    lesson = load_current_lesson()
    title = lesson.get("lesson_title", "Today's Lecture")
    summary = lesson.get("two_sentence_summary", "")

    # Phone Ringing simulation
    print("\n* Ring... Ring... Call connected! *")
    time.sleep(0.5)

    while True:
        menu_text = (
            f"Welcome to the Sight One Classroom Study Line for {title}. "
            "For the complete, uncapped explanation of the entire class, press 1. "
            "For explanations of important shapes, diagrams, graphs, and images, press 2. "
            "For a focused 3 to 5 minute summary of the lecture, press 3. "
            "To receive full study notes via SMS text message, press 9. "
            "Or press Q to hang up."
        )
        speak_or_print(menu_text, voice_enabled=voice_enabled)

        print("-" * 50)
        user_key = input("👉 Tap Keypad Button [1, 2, 3, 9, or Q to hang up]: ").strip()
        print("-" * 50)

        if user_key == "1":
            resp = format_dialpad1_explanation(lesson, include_nav_footer=True)
            speak_or_print(resp, voice_enabled=voice_enabled)

        elif user_key == "2":
            resp = format_dialpad2_visuals(lesson, include_nav_footer=True)
            speak_or_print(resp, voice_enabled=voice_enabled)

        elif user_key == "3":
            resp = format_dialpad3_summary(lesson, include_nav_footer=True)
            speak_or_print(resp, voice_enabled=voice_enabled)

        elif user_key == "9":
            resp = "Text message request registered. A link with high-contrast study notes has been sent to your phone."
            speak_or_print(resp, voice_enabled=voice_enabled)

        elif user_key.lower() == "q":
            print("\n* Call terminated. Student hung up. *")
            break

        else:
            speak_or_print("Invalid keypad input. Let's return to the main menu.", voice_enabled=voice_enabled)

if __name__ == "__main__":
    run_phone_simulator()
