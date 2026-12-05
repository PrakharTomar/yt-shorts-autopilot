"""Measures how well the voice service's word timings match the real audio. Run in CI (needs internet)."""
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from autopilot import voice  # noqa: E402
from render_example import SCRIPT  # noqa: E402

out = Path(tempfile.mkdtemp())
v = voice.synthesize(SCRIPT, out)
words = v["words"]
print(f"timing_method={v.get('timing')}")
print(f"engine={v['engine']} audio_duration={v['duration']:.2f}s script_words={len(SCRIPT.split())} timed_words={len(words)}")
print(f"first word start={words[0]['start']:.2f}  last word end={words[-1]['end']:.2f}  (audio ends {v['duration']:.2f})")

# real speech segments from the audio itself
log = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(v["audio"]), "-af", "silencedetect=noise=-38dB:d=0.18", "-f", "null", "-"],
                     capture_output=True, text=True).stderr
starts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", log)]
ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", log)]
speech, t = [], 0.0
for s, e in zip(starts, ends):
    if s - t > 0.05:
        speech.append((t, s))
    t = e
if v["duration"] - t > 0.05:
    speech.append((t, v["duration"]))
print(f"\n{len(speech)} speech segments found by silence detection:")
for a, b in speech:
    print(f"  {a:6.2f} - {b:6.2f}")

print("\nsentence timings from the voice service vs nearest real speech segment start:")
sents = voice.sentences_from_words(words)
for s in sents:
    near = min(speech, key=lambda seg: abs(seg[0] - s["start"])) if speech else (0, 0)
    print(f"  svc {s['start']:6.2f}-{s['end']:6.2f}  nearest real start {near[0]:6.2f}  diff {s['start'] - near[0]:+.2f}s  | {s['text'][:48]}")
print("\nfirst 6 and last 6 words:")
for w in words[:6] + words[-6:]:
    print(f"  {w['start']:6.2f}-{w['end']:6.2f} {w['text']}")
