"""Render the reference scene locally, to check the engine without any API keys.

    python scripts/render_example.py            # uses Edge TTS for the voice
    python scripts/render_example.py --no-voice # estimated timings, music + sfx only
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from autopilot import audio, renderer, voice  # noqa: E402

SCRIPT = (
    "That $200 steak on the menu? Nobody's supposed to order it. It's a trick called anchoring. "
    "Your brain judges prices by comparison, not by value. So once you've seen two hundred, "
    "the $45 pasta suddenly feels cheap. Menu designers call it a decoy. The dish they actually "
    "want you to buy is the reasonable one right below it. Some restaurants even remove the "
    "dollar signs, because seeing one reminds you that you're spending. So next time a price "
    "shocks you, ask: is that dish for me... or for the one next to it?"
)
PALETTE = {"bg": "#1a0f08", "primary": "#e8b04b", "accent": "#ffd23f", "text": "#ffffff"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-voice", action="store_true")
    ap.add_argument("--out", default="output/example")
    args = ap.parse_args()
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)

    if args.no_voice:
        duration = len(SCRIPT.split()) / 2.7 + 0.8
        words, voice_path = voice.even_timings(SCRIPT, duration), None
    else:
        v = voice.synthesize(SCRIPT, out)
        words, duration, voice_path = v["words"], v["duration"] + 0.6, v["audio"]

    data = {"duration": duration, "words": words, "sentences": voice.sentences_from_words(words), "palette": PALETTE}
    scene = (renderer.ENGINE / "examples" / "anchoring.html").read_text(encoding="utf-8")
    page = renderer.build_page(scene, data, out / "page.html")
    report = renderer.render_video(page, duration, out / "silent.mp4")
    print("errors:", report.errors, "| sfx cues:", len(report.sfx), "| frames:", report.frames)
    audio.mix(voice_path, duration, report.sfx, "curious", out / "mix.wav", seed_text="example")
    audio.mux(out / "silent.mp4", out / "mix.wav", out / "short.mp4")
    print("done:", out / "short.mp4")


if __name__ == "__main__":
    main()
