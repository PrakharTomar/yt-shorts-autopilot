"""Word timings measured from the real audio.

The voice services report word times that can be wrong by half a second or more (and can drop the last
words), so we time the words ourselves:

  1. whisper : transcribe the generated audio with faster-whisper (word timestamps) and match the
               recognised words to the script. Accurate to ~0.1 s.
  2. pauses  : no model available -> find real pauses with ffmpeg and anchor each punctuation-delimited
               phrase of the script to one speech segment (only when the counts agree).
  3. service : keep whatever the voice service reported.
"""
from __future__ import annotations

import difflib
import os
import re
import subprocess
from pathlib import Path

PUNCT_END = re.compile(r"[.,!?;:…—–]+[\"'”’)]*$")


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def _weight(tok: str) -> float:
    n = len(norm(tok)) or 1
    if re.search(r"\d", tok):  # "$200" is spoken as "two hundred dollars"
        n += 8
    return n + 1.5


def _fill(tokens: list[str], t0: float, t1: float) -> list[tuple[float, float]]:
    """Spread tokens over [t0, t1] by estimated spoken length."""
    t1 = max(t1, t0 + 0.08 * len(tokens))
    ws = [_weight(t) for t in tokens]
    total = sum(ws) or 1
    out, t = [], t0
    for w in ws:
        d = (t1 - t0) * w / total
        out.append((t, t + d * 0.9))
        t += d
    return out


def _finish(tokens: list[str], spans: list[tuple[float, float]], duration: float) -> list[dict]:
    words = []
    prev_end = 0.0
    for tok, (s, e) in zip(tokens, spans):
        s = max(s, prev_end - 0.02)
        e = max(e, s + 0.06)
        words.append({"text": tok, "start": round(s, 3), "end": round(min(e, duration), 3)})
        prev_end = e
    for i in range(len(words) - 1):  # no overlaps
        if words[i]["end"] > words[i + 1]["start"]:
            words[i]["end"] = round(max(words[i]["start"] + 0.04, words[i + 1]["start"]), 3)
    return words


# ------------------------------------------------------------------ whisper
def whisper_words(audio: Path) -> list[dict]:
    try:
        from faster_whisper import WhisperModel
    except Exception as e:
        print("faster-whisper not available:", e)
        return []
    try:
        model = WhisperModel(os.environ.get("WHISPER_MODEL", "base.en"), device="cpu", compute_type="int8")
        # Decode with ffmpeg ourselves: faster-whisper's own decoder breaks on some PyAV versions.
        import subprocess
        import numpy as np
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(audio), "-f", "f32le", "-ac", "1", "-ar", "16000", "-"],
                             capture_output=True, check=True).stdout
        samples = np.frombuffer(raw, dtype=np.float32)
        segments, _ = model.transcribe(samples, language="en", word_timestamps=True, beam_size=1,
                                       vad_filter=False, condition_on_previous_text=False)
        out = []
        for seg in segments:
            for w in seg.words or []:
                if norm(w.word):
                    out.append({"text": w.word.strip(), "start": float(w.start), "end": float(w.end)})
        return out
    except Exception as e:
        print("Whisper timing failed:", e)
        return []


def match_to_script(script: str, heard: list[dict], duration: float) -> list[dict] | None:
    tokens = [t for t in script.split() if norm(t)]
    if not tokens or len(heard) < 0.6 * len(tokens):
        return None
    a = [norm(t) for t in tokens]
    b = [norm(w["text"]) for w in heard]
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    spans: list[tuple[float, float] | None] = [None] * len(tokens)
    matched = 0
    for blk in sm.get_matching_blocks():
        for k in range(blk.size):
            h = heard[blk.b + k]
            spans[blk.a + k] = (h["start"], h["end"])
            matched += 1
    if matched < 0.6 * len(tokens):
        return None
    # fill the gaps between matched words
    i = 0
    while i < len(tokens):
        if spans[i] is not None:
            i += 1
            continue
        j = i
        while j < len(tokens) and spans[j] is None:
            j += 1
        t0 = spans[i - 1][1] if i > 0 else 0.0
        t1 = spans[j][0] if j < len(tokens) else duration
        gap_tokens = tokens[i:j]
        for (s, e), idx in zip(_fill(gap_tokens, t0, t1), range(i, j)):
            spans[idx] = (s, e)
        i = j
    return _finish(tokens, spans, duration)  # type: ignore[arg-type]


# ------------------------------------------------------------------ pauses
def speech_segments(audio: Path, duration: float, noise: str = "-38dB", min_pause: float = 0.18) -> list[tuple[float, float]]:
    log = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(audio), "-af", f"silencedetect=noise={noise}:d={min_pause}",
                          "-f", "null", "-"], capture_output=True, text=True).stderr
    starts = [float(x) for x in re.findall(r"silence_start: (-?[\d.]+)", log)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", log)]
    segs, t = [], 0.0
    for s, e in zip(starts, ends):
        if s - t > 0.05:
            segs.append((t, max(t, s)))
        t = e
    if starts and len(starts) > len(ends):  # trailing silence with no end
        if starts[-1] - t > 0.05 and (t, starts[-1]) not in segs:
            segs.append((t, starts[-1]))
    elif duration - t > 0.05:
        segs.append((t, duration))
    return segs


def phrases(tokens: list[str]) -> list[list[int]]:
    out, cur = [], []
    for i, t in enumerate(tokens):
        cur.append(i)
        if PUNCT_END.search(t):
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return out


def anchor_by_pauses(script: str, audio: Path, duration: float) -> list[dict] | None:
    tokens = [t for t in script.split() if norm(t)]
    segs = speech_segments(audio, duration)
    ph = phrases(tokens)
    if not tokens or len(segs) != len(ph):
        return None
    spans: list[tuple[float, float]] = [(0, 0)] * len(tokens)
    for idxs, (s, e) in zip(ph, segs):
        for (ws, we), i in zip(_fill([tokens[i] for i in idxs], s, e), idxs):
            spans[i] = (ws, we)
    return _finish(tokens, spans, duration)


# ------------------------------------------------------------------ entry point
def refine(script: str, audio: Path, service_words: list[dict], duration: float) -> tuple[list[dict], str]:
    mode = os.environ.get("TIMING_METHOD", "auto")
    # Pauses between sentences are measured exactly from the audio, so they win when they line up with the script.
    if mode in ("auto", "pauses"):
        words = anchor_by_pauses(script, audio, duration)
        if words:
            return words, "pauses"
    if mode in ("auto", "whisper"):
        heard = whisper_words(audio)
        if heard:
            words = match_to_script(script, heard, duration)
            if words:
                return words, "whisper"
    return service_words, "service"
