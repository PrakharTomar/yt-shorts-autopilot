"""Voiceover with word-level timings.

Uses ElevenLabs when ELEVENLABS_API_KEY is set (much more natural), and the
free Microsoft Edge voices otherwise. Either way it returns the words with
their start/end times so the animation and captions can sync to speech.
"""
from __future__ import annotations

import asyncio
import base64
import os
import re
import subprocess
from pathlib import Path

import requests

EDGE_VOICE = os.environ.get("EDGE_VOICE", "en-US-AndrewNeural")
EDGE_RATE = os.environ.get("EDGE_RATE", "+6%")
ELEVEN_VOICE = os.environ.get("ELEVENLABS_VOICE_ID", "pNInz6obpgDQGcFmaJgB")
ELEVEN_MODEL = os.environ.get("ELEVENLABS_MODEL", "eleven_multilingual_v2")


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9$%]+", "", s.lower())


def probe_duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=True,
    )
    return float(out.stdout.strip())


def align_to_script(script: str, bounds: list[dict]) -> list[dict]:
    """Map TTS word boundaries back onto the script tokens.

    TTS engines drop punctuation, which we need for caption breaks and
    sentence detection, so we walk the script and borrow the times.
    """
    tokens = [t for t in script.split() if _norm(t)]
    out, j = [], 0
    for tok in tokens:
        if j >= len(bounds):
            break
        nt = _norm(tok)
        acc, k = "", j
        start, end = bounds[j]["start"], bounds[j]["end"]
        while k < len(bounds):
            acc += _norm(bounds[k]["text"])
            end = bounds[k]["end"]
            k += 1
            if len(acc) >= len(nt):
                break
        if not (acc == nt or acc.startswith(nt) or nt.startswith(acc)):
            k = j + 1
            end = bounds[j]["end"]
        out.append({"text": tok, "start": round(start, 3), "end": round(end, 3)})
        j = k
    if len(out) < 0.8 * len(tokens):
        return [{"text": b["text"], "start": b["start"], "end": b["end"]} for b in bounds]
    return out


def even_timings(script: str, duration: float, lead: float = 0.05) -> list[dict]:
    """Fallback: spread words over the audio by character length."""
    tokens = [t for t in script.split() if _norm(t)]
    weights = [len(_norm(t)) + 2 + (4 if re.search(r"[.!?]$", t) else 0) for t in tokens]
    total = sum(weights) or 1
    span = max(0.5, duration - lead - 0.2)
    t, out = lead, []
    for tok, w in zip(tokens, weights):
        d = span * w / total
        out.append({"text": tok, "start": round(t, 3), "end": round(t + d * 0.85, 3)})
        t += d
    return out


async def _edge(script: str, mp3: Path) -> list[dict]:
    import edge_tts

    comm = edge_tts.Communicate(script, voice=EDGE_VOICE, rate=EDGE_RATE, boundary="WordBoundary")
    audio, bounds = bytearray(), []
    async for chunk in comm.stream():
        if chunk["type"] == "audio":
            audio.extend(chunk["data"])
        elif chunk["type"] == "WordBoundary":
            s = chunk["offset"] / 1e7
            bounds.append({"text": chunk["text"], "start": s, "end": s + chunk["duration"] / 1e7})
    mp3.write_bytes(bytes(audio))
    return bounds


def _eleven(script: str, mp3: Path) -> list[dict]:
    r = requests.post(
        f"https://api.elevenlabs.io/v1/text-to-speech/{ELEVEN_VOICE}/with-timestamps",
        headers={"xi-api-key": os.environ["ELEVENLABS_API_KEY"], "Content-Type": "application/json"},
        json={
            "text": script,
            "model_id": ELEVEN_MODEL,
            "voice_settings": {"stability": 0.45, "similarity_boost": 0.8, "style": 0.35, "use_speaker_boost": True},
        },
        timeout=120,
    )
    r.raise_for_status()
    data = r.json()
    mp3.write_bytes(base64.b64decode(data["audio_base64"]))
    al = data["alignment"]
    chars, starts, ends = al["characters"], al["character_start_times_seconds"], al["character_end_times_seconds"]
    bounds, cur, cs, last_e = [], "", None, 0.0
    for ch, s, e in zip(chars, starts, ends):
        if ch.isspace():
            if cur:
                bounds.append({"text": cur, "start": cs, "end": last_e})
            cur, cs = "", None
            continue
        if cs is None:
            cs = s
        cur += ch
        last_e = e
    if cur:
        bounds.append({"text": cur, "start": cs, "end": last_e})
    return bounds


def synthesize(script: str, out_dir: Path) -> dict:
    """Returns {"audio": path, "duration": s, "words": [...], "engine": name}."""
    mp3 = out_dir / "voice.mp3"
    bounds, engine = [], None
    if os.environ.get("ELEVENLABS_API_KEY"):
        try:
            bounds = _eleven(script, mp3)
            engine = "elevenlabs"
        except Exception as e:  # fall back to the free voice rather than miss a day
            print("ElevenLabs failed, falling back to Edge TTS:", e)
    if engine is None:
        for attempt in range(3):
            try:
                bounds = asyncio.run(_edge(script, mp3))
                engine = "edge"
                break
            except Exception as e:
                print(f"Edge TTS attempt {attempt + 1} failed: {e}")
        if engine is None:
            raise RuntimeError("No TTS engine worked")
    duration = probe_duration(mp3)
    words = align_to_script(script, bounds) if bounds else even_timings(script, duration)
    # the service's own word times can be off by 0.5 s+ (and drop the last words): re-time from the audio
    from . import align
    words, method = align.refine(script, mp3, words, duration)
    print(f"Voice: {engine}, word timing: {method}, {len(words)} words, speech ends {words[-1]['end']:.2f}s of {duration:.2f}s")
    return {"audio": mp3, "duration": duration, "words": words, "engine": engine, "timing": method}


def sentences_from_words(words: list[dict]) -> list[dict]:
    out, first = [], 0
    for i, w in enumerate(words):
        if re.search(r"[.!?]['\"”’)]*$", w["text"]) or i == len(words) - 1:
            out.append({
                "text": " ".join(x["text"] for x in words[first:i + 1]),
                "start": words[first]["start"], "end": w["end"], "first": first, "last": i,
            })
            first = i + 1
    return out
