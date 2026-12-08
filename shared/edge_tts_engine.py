"""
Microsoft Edge-TTS Neural Speech Engine.
Generates human-like speech for assistive tutoring with Indian English, Hindi, and US English voices,
along with speech rate acceleration and resilient chunked fallback.
"""

import asyncio
import os
import re
import time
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


def _split_tts_chunks(text: str, max_chars: int = 2400):
    clean = (text or "").strip()
    if len(clean) <= max_chars:
        return [clean] if clean else []
    sentences = re.split(r"(?<=[.!?])\s+", clean)
    chunks = []
    cur = ""
    for s in sentences:
        if len(s) > max_chars:
            if cur:
                chunks.append(cur.strip())
                cur = ""
            for i in range(0, len(s), max_chars):
                chunks.append(s[i : i + max_chars].strip())
        elif len(cur) + len(s) + 1 <= max_chars:
            cur = f"{cur} {s}".strip()
        else:
            if cur:
                chunks.append(cur.strip())
            cur = s
    if cur:
        chunks.append(cur.strip())
    return chunks


async def _synthesize_async(text: str, output_path: str, voice: str = DEFAULT_VOICE, rate: str = "+0%"):
    """Internal async coroutine for edge-tts with chunking & timeout safety."""
    chunks = _split_tts_chunks(text, max_chars=3500)
    if len(chunks) <= 1:
        communicate = edge_tts.Communicate(text, voice, rate=rate)
        await asyncio.wait_for(communicate.save(output_path), timeout=40.0)
        return

    with open(output_path, "wb") as out_f:
        for chunk in chunks:
            communicate = edge_tts.Communicate(chunk, voice, rate=rate)
            async def _collect():
                buf = bytearray()
                async for msg in communicate.stream():
                    if msg.get("type") == "audio":
                        buf.extend(msg["data"])
                return bytes(buf)
            audio_bytes = await asyncio.wait_for(_collect(), timeout=35.0)
            out_f.write(audio_bytes)


def _run_async(coro):
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            import concurrent.futures
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                pool.submit(asyncio.run, coro).result()
        else:
            loop.run_until_complete(coro)
    except RuntimeError:
        asyncio.run(coro)


def synthesize_speech(text: str, output_path: str, voice: str = DEFAULT_VOICE, rate: str = "+0%") -> bool:
    """Synthesize text into an .mp3 file using edge-tts with secondary voice and chunked gTTS fallback."""
    if not text or not text.strip():
        return False

    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    voice_candidates = [voice]
    if voice != "en-US-AvaNeural":
        voice_candidates.append("en-US-AvaNeural")

    for v in voice_candidates:
        for attempt in range(2):
            try:
                _run_async(_synthesize_async(text, output_path, v, rate))
                if os.path.exists(output_path) and os.path.getsize(output_path) > 0:
                    return True
            except Exception as e:
                print(f"[Edge-TTS Error ({v} attempt {attempt + 1})] {e}")
                if attempt == 0:
                    time.sleep(0.4)

    # Chunked gTTS fallback
    try:
        from gtts import gTTS
        lang = "hi" if "hi-" in voice else "en"
        tld = "co.in" if "en-IN" in voice else "com"
        chunks = _split_tts_chunks(text, max_chars=2200)
        with open(output_path, "wb") as out_f:
            for ch in chunks:
                tts = gTTS(text=ch, lang=lang, tld=tld, slow=False)
                tts.write_to_fp(out_f)
        return os.path.exists(output_path) and os.path.getsize(output_path) > 0
    except Exception as e2:
        print(f"[gTTS Fallback Error] {e2}")
        return False
