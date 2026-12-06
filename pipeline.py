"""ByteShift Media daily Short: research -> script -> voice -> Claude animation -> render -> upload -> learn.

Environment:
  CLAUDE_CODE_OAUTH_TOKEN  Claude subscription login (default; `claude setup-token`) -- or --
  ANTHROPIC_API_KEY        pay-per-token API (set CLAUDE_BACKEND=api)
  UPLOAD_PRIVACY         public (default) | unlisted | private
  DRY_RUN=1              make the video but don't upload
  FORCE=1                post even if a video already went out today
  ELEVENLABS_API_KEY     optional, better voice
  CLAUDE_MODEL / CLAUDE_ANIMATION_MODEL   optional model overrides
"""
from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import sys
import time
import traceback
from pathlib import Path
from zoneinfo import ZoneInfo

from autopilot import animator, audio, learning, planner, renderer, voice

ROOT = Path(__file__).resolve().parent
HISTORY = ROOT / "history.json"
TZ = ZoneInfo(os.environ.get("CHANNEL_TZ", "Asia/Kolkata"))


def load_history() -> dict:
    return json.loads(HISTORY.read_text(encoding="utf-8"))


def save_history(h: dict) -> None:
    HISTORY.write_text(json.dumps(h, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> int:
    today = dt.datetime.now(TZ).date().isoformat()
    dry = os.environ.get("DRY_RUN") == "1"
    history = load_history()
    history.setdefault("channel", "ByteShift Media")
    history.setdefault("videos", [])

    if not dry and os.environ.get("FORCE") != "1" and any(v.get("date") == today and v.get("video_id") for v in history["videos"]):
        print("Already posted today; set FORCE=1 to post again.")
        return 0

    yt = yta = None
    granted: set = set()
    if not dry or Path("token.json").exists():
        from autopilot import youtube
        yt, yta, granted = youtube.clients()
        try:
            youtube.refresh_metrics(yt, yta, history)
            save_history(history)
        except Exception as e:
            print("Metrics refresh failed (continuing):", e)

    work = ROOT / "output" / today
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)

    exp = learning.choose_experiment(history, seed=today)
    insights = learning.insights(history)
    print("Experiment:", {**exp, "series": exp["series"]["name"]}, "\nInsights:\n" + insights)

    notes = planner.research(history, exp, insights)
    (work / "research.md").write_text(notes, encoding="utf-8")
    plan = planner.plan(history, exp, insights, notes)
    (work / "plan.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")
    print("Plan:", plan["title"], "|", plan["topic"])

    v = voice.synthesize(plan["script"], work)
    duration = round(v["duration"] + 0.7, 2)  # breathing room for the last beat and the loop
    data = {"duration": duration, "words": v["words"], "sentences": voice.sentences_from_words(v["words"]),
            "palette": plan.get("palette", {})}
    (work / "timings.json").write_text(json.dumps(data, indent=2), encoding="utf-8")

    page, source = animator.make_scene(plan, data, work)
    print("Scene source:", source)
    report = renderer.render_video(page, duration, work / "silent.mp4")
    print(f"Rendered {report.frames} frames, {len(report.sfx)} sfx, errors: {report.errors[:5]}")
    audio.mix(v["audio"], duration, report.sfx, plan.get("mood", "curious"), work / "mix.wav", seed_text=today)
    final = audio.mux(work / "silent.mp4", work / "mix.wav", work / "short.mp4")
    thumb, _ = renderer.snapshot_frames(page, [min(1.2, duration / 4)], work / "thumb")

    record = {
        "date": today, "topic": plan["topic"], "category": plan.get("category"), "title": plan["title"],
        "series_name": exp["series"]["name"], "music": audio.music_label(plan.get("mood", "curious"), today),
        "format": exp["format"], "hook": exp["hook"], "length": exp["length"],
        "duration": duration, "script": plan["script"], "palette": plan.get("palette"),
        "mood": plan.get("mood"), "voice": v["engine"], "scene_source": source,
        "sources": plan.get("sources", []),
    }
    if dry:
        print("DRY_RUN: video at", final)
        return 0

    from autopilot import youtube
    video_id = youtube.upload(yt, final, plan)
    record["video_id"] = video_id
    history["videos"].append(record)
    save_history(history)
    print("Uploaded:", f"https://youtube.com/shorts/{video_id}")

    youtube.post_comment(yt, video_id, plan.get("comment_prompt", ""), granted)
    time.sleep(45)  # thumbnails can only be set once processing has started
    youtube.set_thumbnail(yt, video_id, thumb[0])
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(1)
