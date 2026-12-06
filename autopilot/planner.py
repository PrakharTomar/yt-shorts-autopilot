"""Topic research + script + metadata, written by Claude."""
from __future__ import annotations

import json
import os

from . import claude_client as cc
from .prompts import CHANNEL, FORMATS, HOOKS, LENGTHS, PLAN, RESEARCH, SYSTEM_DIRECTOR


def research(history: dict, exp: dict, insights: str) -> str:
    covered = [v.get("topic") for v in history.get("videos", []) if v.get("topic")]
    prompt = RESEARCH.format(
        niche=history.get("niche", ""), format=exp["format"], format_desc=FORMATS[exp["format"]],
        series_name=exp["series"]["name"], series_topic=exp["series"]["topic"],
        covered=json.dumps(covered[-120:]), insights=insights,
    )
    searches = int(os.environ.get("WEB_SEARCHES", "5"))
    try:
        return cc.ask(prompt, system=SYSTEM_DIRECTOR, max_tokens=6000, web_search=searches)
    except cc.UsageLimitError:
        raise
    except Exception as e:  # web search unavailable on the account: research from knowledge
        print("Web search research failed, continuing without it:", e)
        return cc.ask(prompt + "\n(Web search is unavailable: use well-established facts only.)",
                      system=SYSTEM_DIRECTOR, max_tokens=6000)


def plan(history: dict, exp: dict, insights: str, notes: str) -> dict:
    recent_palettes = [v.get("palette") for v in history.get("videos", [])[-5:] if v.get("palette")]
    prompt = PLAN.format(
        channel=CHANNEL, research=notes, insights=insights,
        format=exp["format"], format_desc=FORMATS[exp["format"]],
        hook=exp["hook"], hook_desc=HOOKS[exp["hook"]], length_desc=LENGTHS[exp["length"]][0],
        recent_palettes=json.dumps(recent_palettes),
        series_name=exp["series"]["name"], series_topic=exp["series"]["topic"],
        series_look=exp["series"]["look"], series_moods=" | ".join(exp["series"]["moods"]),
    )
    last_err = None
    for _ in range(3):
        try:
            p = cc.extract_json(cc.ask(prompt, system=SYSTEM_DIRECTOR, max_tokens=6000))
            for key in ("topic", "script", "beats", "title", "description"):
                if not p.get(key):
                    raise ValueError(f"plan missing {key}")
            words = len(p["script"].split())
            target = LENGTHS[exp["length"]][1]
            if not (0.6 * target <= words <= 1.4 * target):
                raise ValueError(f"script is {words} words, target ~{target}")
            p.setdefault("palette", {})
            if p.get("mood") not in exp["series"]["moods"]:
                p["mood"] = exp["series"]["moods"][0]
            return p
        except cc.UsageLimitError:
            raise
        except Exception as e:
            last_err = e
            print("Plan attempt failed:", e)
            prompt += f"\n\nYour previous answer was rejected: {e}. Return valid JSON only."
    raise RuntimeError(f"Planning failed: {last_err}")
