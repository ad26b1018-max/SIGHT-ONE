"""
Python Background Voice Command Listener for Sight One.
Provides an optional OS-level background microphone listener for blind users.
Can listen for hotwords 'Sight One' and spoken commands, triggering callbacks and audio cues.
"""

import os
import sys
import time
import threading
from typing import Callable, Optional

# Ensure shared package is importable
BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BASE_DIR not in sys.path:
    sys.path.append(BASE_DIR)

from shared.audio_feedback import play_start_tone, play_stop_tone, play_success_tone, play_error_tone

COMMAND_BRIDGE_FILE = os.path.join(BASE_DIR, "model1_classroom_studio", "voice_command_event.json")

class VoiceCommandListener:
    def __init__(self, on_command_callback: Optional[Callable[[str], None]] = None):
        self.on_command = on_command_callback
        self.is_listening = False
        self.thread: Optional[threading.Thread] = None

    def start(self):
        """Start background microphone voice listener."""
        if self.is_listening:
            return
        self.is_listening = True
        self.thread = threading.Thread(target=self._worker, daemon=True)
        self.thread.start()
        print("[Voice Listener] Background voice command listener started.")

    def stop(self):
        """Stop background voice listener."""
        self.is_listening = False
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=1.5)
        print("[Voice Listener] Background voice command listener stopped.")

    def _worker(self):
        try:
            import speech_recognition as sr
        except ImportError:
            print("[Voice Listener] speech_recognition not installed. In-browser Web Speech API is active.")
            return

        recognizer = sr.Recognizer()
        recognizer.dynamic_energy_threshold = True
        recognizer.pause_threshold = 0.8

        try:
            mic = sr.Microphone()
        except Exception as mic_err:
            print(f"[Voice Listener] Microphone error: {mic_err}. In-browser Web Speech is recommended.")
            return

        with mic as source:
            try:
                recognizer.adjust_for_ambient_noise(source, duration=1.0)
            except Exception:
                pass

        while self.is_listening:
            try:
                with mic as source:
                    audio = recognizer.listen(source, timeout=3.0, phrase_time_limit=5.0)
                try:
                    text = recognizer.recognize_google(audio).lower()
                    print(f"[Voice Command Heard]: {text}")
                    self._dispatch_command(text)
                except sr.UnknownValueError:
                    pass
                except Exception as rec_err:
                    time.sleep(0.5)
            except Exception:
                time.sleep(0.5)

    def _dispatch_command(self, text: str):
        # 1. Start lecture
        if any(k in text for k in ["start lecture", "start recording", "start the lec", "start class"]):
            play_start_tone()
            if self.on_command:
                self.on_command("START_LECTURE")

        # 2. Stop lecture
        elif any(k in text for k in ["stop lecture", "stop recording", "end class", "process lecture"]):
            play_stop_tone()
            if self.on_command:
                self.on_command("STOP_LECTURE")

        # 3. Play tutor / listen file
        elif any(k in text for k in ["listen file", "play tutor", "play audio", "listen lecture"]):
            play_success_tone()
            if self.on_command:
                self.on_command("PLAY_AUDIO")

        # 4. Summary
        elif any(k in text for k in ["summary", "read summary"]):
            play_success_tone()
            if self.on_command:
                self.on_command("READ_SUMMARY")

        # 5. Download
        elif any(k in text for k in ["download pdf", "download notes", "download file"]):
            play_success_tone()
            if self.on_command:
                self.on_command("DOWNLOAD_PDF")
