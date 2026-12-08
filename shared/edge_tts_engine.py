"""
Microsoft Edge-TTS Neural Speech Engine.
Generates human-like speech for assistive tutoring with Indian English, Hindi, and US English voices,
along with speech rate acceleration (crucial for visually impaired screen-reader listeners).
"""

import asyncio
import os
import edge_tts

AVAILABLE_VOICES = {
    "en-IN-NeerjaNeural": "Indian English (Female - Neerja)",
    "en-IN-PrabhatNeural": "Indian English (Male - Prabhat)",
    "hi-IN-SwaraNeural": "Hindi (Female - Swara)",
    "hi-IN-MadhurNeural": "Hindi (Male - Madhur)",
    "en-US-AndrewNeural": "US English (Male - Andrew)",
    "en-US-AvaNeural": "US English (Female - Ava)",
    "en-GB-SoniaNeural": "UK English (Female - Sonia)",
}

DEFAULT_VOICE = "en-IN-NeerjaNeural"

async def _synthesize_async(text: str, output_path: str, voice: str = DEFAULT_VOICE, rate: str = "+0%"):
    """Internal async coroutine for edge-tts."""
    communicate = edge_tts.Communicate(text, voice, rate=rate)
    await communicate.save(output_path)

def synthesize_speech(text: str, output_path: str, voice: str = DEFAULT_VOICE, rate: str = "+0%") -> bool:
    """
    Synthesize text into an audio file (.mp3) using edge-tts.
    
    Args:
        text: The text to speak.
        output_path: Destination path (.mp3).
        voice: Neural voice key (e.g. 'en-IN-NeerjaNeural').
        rate: Speed modifier, e.g. '+0%', '+25%', '+50%'.
    
    Returns:
        True if successful, False otherwise.
    """
    if not text or not text.strip():
        return False
        
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    
    try:
        # Run async coroutine in the current thread or event loop
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                # If already in an active event loop (e.g. inside tornado/streamlit)
                import concurrent.futures
                with concurrent.futures.ThreadPoolExecutor() as pool:
                    future = pool.submit(asyncio.run, _synthesize_async(text, output_path, voice, rate))
                    future.result()
            else:
                loop.run_until_complete(_synthesize_async(text, output_path, voice, rate))
        except RuntimeError:
            asyncio.run(_synthesize_async(text, output_path, voice, rate))
        return os.path.exists(output_path) and os.path.getsize(output_path) > 0
    except Exception as e:
        print(f"[Edge-TTS Error] {e}. Attempting fallback...")
        # Fallback to gTTS if edge-tts fails (e.g. offline)
        try:
            from gtts import gTTS
            lang = "hi" if "hi-" in voice else "en"
            tld = "co.in" if "en-IN" in voice else "com"
            tts = gTTS(text=text, lang=lang, tld=tld, slow=False)
            tts.save(output_path)
            return os.path.exists(output_path) and os.path.getsize(output_path) > 0
        except Exception as e2:
            print(f"[gTTS Fallback Error] {e2}")
            return False
