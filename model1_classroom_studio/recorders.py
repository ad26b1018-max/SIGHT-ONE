"""
Background Recording Engine for Sight One Classroom Studio.
Manages continuous 16kHz audio capture and periodic board snapshots (every 15s) in daemon threads,
with auditory confirmation cues for visually impaired users.
"""

import os
import time
import threading
import numpy as np
from typing import List, Tuple, Optional
import sys

try:
    import cv2
except Exception:
    cv2 = None

try:
    import sounddevice as sd
except Exception:
    sd = None

try:
    import soundfile as sf
except Exception:
    sf = None

# Ensure shared package is importable
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from shared.audio_feedback import play_start_tone, play_stop_tone, play_snapshot_tone, play_error_tone

class ClassroomRecorder:
    def __init__(self, output_dir: str = "temp_recording"):
        self.output_dir = os.path.abspath(output_dir)
        self.snapshots_dir = os.path.join(self.output_dir, "snapshots")
        self.audio_file = os.path.join(self.output_dir, "lecture_audio.wav")
        
        self.is_recording = False
        self.enable_audio_cues = True
        self.camera_thread: Optional[threading.Thread] = None
        self.audio_thread: Optional[threading.Thread] = None
        
        self.audio_frames: List[np.ndarray] = []
        self.snapshot_paths: List[str] = []
        self.snapshot_interval = 15  # seconds
        self.sample_rate = 16000     # 16kHz mono preferred for speech
        self.actual_sample_rate = 16000
        self.camera_index = 0
        self.lock = threading.Lock()

    def start(self, camera_index: int = 0, snapshot_interval: int = 15, enable_audio_cues: bool = True):
        """Start both audio and camera recording in background threads."""
        if self.is_recording:
            return

        os.makedirs(self.snapshots_dir, exist_ok=True)
        self.snapshot_paths.clear()
        self.audio_frames.clear()
        
        self.camera_index = camera_index
        self.snapshot_interval = max(5, snapshot_interval)
        self.enable_audio_cues = enable_audio_cues
        self.actual_sample_rate = self.sample_rate
        self.is_recording = True

        if self.enable_audio_cues:
            play_start_tone()

        # Start Camera Thread
        self.camera_thread = threading.Thread(target=self._camera_worker, daemon=True)
        self.camera_thread.start()

        # Start Audio Thread
        self.audio_thread = threading.Thread(target=self._audio_worker, daemon=True)
        self.audio_thread.start()

    def _camera_worker(self):
        """Periodically grab board frames and save them resized to 800x600."""
        if cv2 is None:
            return
        cap = None
        try:
            cap = cv2.VideoCapture(self.camera_index)
            # Short warm up
            time.sleep(0.8)
            
            snap_count = 0
            while self.is_recording:
                if cap and cap.isOpened():
                    ret, frame = cap.read()
                    if ret and frame is not None:
                        # Resize frame to 800x600 for token efficiency and low memory overhead
                        resized = cv2.resize(frame, (800, 600), interpolation=cv2.INTER_AREA)
                        snap_count += 1
                        snap_filename = f"board_snap_{snap_count:03d}_{int(time.time())}.jpg"
                        snap_path = os.path.join(self.snapshots_dir, snap_filename)
                        
                        cv2.imwrite(snap_path, resized, [cv2.IMWRITE_JPEG_QUALITY, 85])
                        with self.lock:
                            self.snapshot_paths.append(snap_path)
                        if self.enable_audio_cues:
                            play_snapshot_tone()
                
                # Sleep in small slices so stopping is responsive
                for _ in range(self.snapshot_interval * 10):
                    if not self.is_recording:
                        break
                    time.sleep(0.1)
        except Exception as e:
            print(f"[Camera Worker Warning] Camera capture issue: {e}")
        finally:
            if cap and cap.isOpened():
                cap.release()

    def _audio_worker(self):
        """Continuously record mono audio from default microphone with sample-rate fallback."""
        if sd is None:
            return
        def callback(indata, frames, time_info, status):
            if self.is_recording:
                self.audio_frames.append(indata.copy())

        rates_to_try = [self.sample_rate]
        try:
            dev_info = sd.query_devices(kind='input')
            default_sr = int(dev_info.get('default_samplerate', 44100))
            if default_sr not in rates_to_try:
                rates_to_try.append(default_sr)
        except Exception:
            rates_to_try.extend([44100, 48000])

        for sr in rates_to_try:
            if not self.is_recording:
                break
            try:
                self.actual_sample_rate = sr
                with sd.InputStream(samplerate=sr, channels=1, dtype='float32', callback=callback):
                    while self.is_recording:
                        sd.sleep(100)
                return
            except Exception as e:
                print(f"[Audio Worker Warning] Stream failed at {sr}Hz: {e}")

    def stop(self, enable_audio_cues: bool = True) -> Tuple[List[str], Optional[str]]:
        """
        Stop recording, flush audio to WAV file, and return captured snapshots + audio path.
        """
        if not self.is_recording:
            return list(self.snapshot_paths), (self.audio_file if os.path.exists(self.audio_file) else None)

        self.is_recording = False
        
        if enable_audio_cues:
            play_stop_tone()

        # Join threads briefly
        if self.camera_thread and self.camera_thread.is_alive():
            self.camera_thread.join(timeout=2.5)
        if self.audio_thread and self.audio_thread.is_alive():
            self.audio_thread.join(timeout=2.5)

        # Save audio if frames were captured
        saved_audio = None
        if self.audio_frames and sf is not None:
            try:
                os.makedirs(self.output_dir, exist_ok=True)
                audio_data = np.concatenate(self.audio_frames, axis=0)
                sf.write(self.audio_file, audio_data, self.actual_sample_rate)
                saved_audio = self.audio_file
            except Exception as e:
                print(f"[Audio Save Error] {e}")

        with self.lock:
            captured_snaps = list(self.snapshot_paths)

        return captured_snaps, saved_audio
