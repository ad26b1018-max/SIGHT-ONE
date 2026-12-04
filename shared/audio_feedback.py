"""
Audio Feedback / Earcon Generator for Visually Impaired Users.
Generates immediate audio cues (earcons) using sine waves via sounddevice,
allowing completely blind users to know system states (start, stop, snapshot, success, error)
without needing to look at any screen or read text.
"""

import threading
import numpy as np

try:
    import sounddevice as sd
except Exception:
    sd = None

SAMPLE_RATE = 44100

def _play_waveform(samples: np.ndarray):
    """Play a 1D float32 numpy array asynchronously in a background thread."""
    if sd is None:
        return
    def _worker():
        try:
            sd.play(samples.astype(np.float32), samplerate=SAMPLE_RATE, blocking=True)
        except Exception:
            # Silently pass if sound device is not accessible in current environment
            pass
    threading.Thread(target=_worker, daemon=True).start()

def _generate_tone(freq: float, duration: float, volume: float = 0.3) -> np.ndarray:
    """Generate a smoothed sine wave tone with attack and decay to prevent clicking."""
    t = np.linspace(0, duration, int(SAMPLE_RATE * duration), False)
    wave = np.sin(2 * np.pi * freq * t) * volume
    
    # Apply fade-in and fade-out envelope (5ms)
    envelope_len = int(SAMPLE_RATE * 0.005)
    if len(wave) > 2 * envelope_len:
        fade_in = np.linspace(0, 1, envelope_len)
        fade_out = np.linspace(1, 0, envelope_len)
        wave[:envelope_len] *= fade_in
        wave[-envelope_len:] *= fade_out
    return wave

def play_start_tone():
    """Rising two-tone chime (440Hz -> 880Hz) to signal 'Recording Started'."""
    t1 = _generate_tone(440, 0.12, 0.3)
    silence = np.zeros(int(SAMPLE_RATE * 0.04))
    t2 = _generate_tone(880, 0.18, 0.35)
    _play_waveform(np.concatenate([t1, silence, t2]))

def play_stop_tone():
    """Falling two-tone chime (880Hz -> 440Hz) to signal 'Recording Stopped'."""
    t1 = _generate_tone(880, 0.12, 0.35)
    silence = np.zeros(int(SAMPLE_RATE * 0.04))
    t2 = _generate_tone(440, 0.20, 0.3)
    _play_waveform(np.concatenate([t1, silence, t2]))

def play_snapshot_tone():
    """Soft, brief camera shutter/ping (1200Hz, 40ms) when a board photo is auto-captured."""
    t = _generate_tone(1200, 0.04, 0.15)
    _play_waveform(t)

def play_success_tone():
    """Major triad chord (C5 - E5 - G5) signaling successful lesson & audio generation."""
    c = _generate_tone(523.25, 0.10, 0.25)
    e = _generate_tone(659.25, 0.10, 0.25)
    g = _generate_tone(783.99, 0.25, 0.30)
    gap = np.zeros(int(SAMPLE_RATE * 0.02))
    _play_waveform(np.concatenate([c, gap, e, gap, g]))

def play_error_tone():
    """Low warning buzz (180Hz) for error notification."""
    buzz = _generate_tone(180, 0.25, 0.4)
    _play_waveform(buzz)
