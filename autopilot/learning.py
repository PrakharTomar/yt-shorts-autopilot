"""The feedback loop: score past videos, turn that into insights, pick today's experiment.

Every video records which format, hook style and length it used. Once a video
is at least two days old (YouTube Analytics lags), it gets a score from views
and retention. Each of those three choices is then picked with a simple
upper-confidence-bound rule: mostly the best-performing option, with
less-tested options tried often enough to keep learning.
"""
from __future__ import annotations

import datetime as dt
import math
import random

from .prompts import FORMATS, HOOKS, LENGTHS, series_for

MIN_AGE_DAYS = 2


def _age_days(v: dict) -> int:
    try:
        return (dt.date.today() - dt.date.fromisoformat(v["date"])).days
    except Exception:
        return 0


def score(v: dict) -> float | None:
    m = v.get("metrics") or {}
    if _age_days(v) < MIN_AGE_DAYS or "views" not in m:
        return None
    views = float(m.get("views", 0))
    retention = float(m.get("avg_view_percentage", 0) or 0)  # Shorts can exceed 100% because of loops
    engagement = (float(m.get("likes", 0)) + 3 * float(m.get("shares", 0)) + 5 * float(m.get("subscribers_gained", 0))) / max(views, 1)
    return math.log1p(views) * (0.5 + min(retention, 150) / 100) * (1 + min(engagement * 3, 0.3))


def scored(history: dict) -> list[tuple[float, dict]]:
    # Early test uploads (unlisted, or made before experiments were tracked) would only drag the averages down.
    out = [(score(v), v) for v in history.get("videos", [])
           if v.get("format") and v.get("privacy", "public") == "public"]
    return [(s, v) for s, v in out if s is not None]


def _ucb_pick(options: list[str], key: str, data: list[tuple[float, dict]], rng: random.Random, c: float = 1.2) -> str:
    total = len(data)
    if total == 0:
        return rng.choice(options)
    mean = sum(s for s, _ in data) / total
    best, best_val = None, -1e9
    for o in options:
        vals = [s for s, v in data if v.get(key) == o]
        n = len(vals)
        avg = (sum(vals) + mean) / (n + 1)  # shrink toward channel mean
        val = avg + c * mean * math.sqrt(math.log(total + 1) / (n + 1)) + rng.random() * 1e-3
        if val > best_val:
            best, best_val = o, val
    return best


def choose_experiment(history: dict, seed: str) -> dict:
    rng = random.Random(seed)
    data = scored(history)
    recent = [v.get("format") for v in history.get("videos", [])[-2:]]
    series = series_for(seed)
    allowed = [f for f in series["formats"] if f in FORMATS]
    formats = [f for f in allowed if f not in recent] or allowed  # never the same format 3 days running
    return {
        "series": series,
        "format": _ucb_pick(formats, "format", data, rng),
        "hook": _ucb_pick(list(HOOKS), "hook", data, rng),
        "length": _ucb_pick(list(LENGTHS), "length", data, rng, c=0.8),
    }


def insights(history: dict) -> str:
    data = scored(history)
    videos = history.get("videos", [])
    if not data:
        return (f"{len(videos)} videos posted so far, none old enough to judge yet. "
                "Optimise for retention: strong hook, constant visual change, satisfying payoff.")
    lines = [f"{len(data)} videos with data. Score = views x retention x engagement."]
    for key in ("series_name", "format", "hook", "length", "category"):
        groups: dict[str, list[float]] = {}
        for s, v in data:
            groups.setdefault(str(v.get(key, "?")), []).append(s)
        ranked = sorted(groups.items(), key=lambda kv: -sum(kv[1]) / len(kv[1]))
        lines.append(f"By {key}: " + ", ".join(f"{k} {sum(x)/len(x):.1f} (n={len(x)})" for k, x in ranked))
    data.sort(key=lambda x: -x[0])

    def fmt(v):
        m = v.get("metrics", {})
        hook = (v.get("script") or "").split(".")[0][:110]
        return (f'"{v.get("title")}" — {m.get("views", 0)} views, {m.get("avg_view_percentage", 0):.0f}% viewed, '
                f'{m.get("avg_view_duration", 0):.0f}s avg | hook: "{hook}"')

    lines.append("Best:\n  " + "\n  ".join(fmt(v) for _, v in data[:4]))
    if len(data) > 4:
        lines.append("Worst:\n  " + "\n  ".join(fmt(v) for _, v in data[-3:]))
    comments = [c for _, v in data[:6] for c in (v.get("top_comments") or [])[:2]]
    if comments:
        lines.append("Viewer comments: " + " | ".join(c[:140] for c in comments[:8]))
    return "\n".join(lines)
