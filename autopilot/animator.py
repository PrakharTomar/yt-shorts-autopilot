"""Claude writes the animation, looks at its own frames, and fixes what it sees."""
from __future__ import annotations

import json
import os
from pathlib import Path

from PIL import Image

from . import claude_client as cc
from . import renderer
from .prompts import ANIMATOR, ANIMATOR_SYSTEM, REVIEW

CAP_Y = 1230
CAP_Y_END = 1430
REVIEW_ROUNDS = int(os.environ.get("REVIEW_ROUNDS", "3"))

RUNTIME_DOC = """W, H = 1080, 1920. DURATION (s). WORDS = [{text,start,end,i}]. SENTENCES = [{text,start,end,first,last}].
PALETTE = {bg,bg2,primary,accent,text,muted}.
tl                       master gsap timeline (paused, seeked by the renderer). tl.to(t, vars, timeSeconds)
at(i)                    start time of word i
atWord("phrase", n=1)    time to trigger a visual for the nth occurrence of a phrase: 0.08s BEFORE it is spoken (LEAD).
                         Case/punctuation-insensitive; prefix match for words >3 chars
endWord("phrase", n=1)   end of that phrase
onFrame(fn)              fn(t) every frame, after the timeline is seeked; read tweened values with gsap.getProperty
rand(seed)               returns a deterministic () => [0,1)
sfx(type, t, gain=1)     types: whoosh swipe pop click tick ding boom riser glitch cash
CAPTIONS                 {y:1230, accent:null, size:86, hidden:[[t0,t1]], maxWords:3}
FX                       {grain:0.045, vignette:0.45}  (set grain 0 for a flat clean look)
kit.el(tag, {id, cls, html, text, style, parent})   create + append element (parent defaults to #scene)
kit.split(el, "chars"|"words")                         wrap text into inline-block spans, returns them
kit.counter(el, from, to, t0, dur, {prefix, suffix, decimals, ease})
kit.typewriter(el, text, t0, cps=28)
kit.fit(el, maxW, maxH, {min, nowrap})                 shrink text until it fits a box; call it on all text in cards/badges
kit.shake(target, t0, dur=0.35, strength=18)
kit.pop(target, t, {rotate, duration})                 elastic scale-in
kit.out(target, t, {y, scale, duration})               fade + slide out"""


def _words_table(words: list[dict]) -> str:
    return "\n".join(f'{i}: {w["text"]} {w["start"]:.2f}-{w["end"]:.2f}' for i, w in enumerate(words))


def _beats_text(plan: dict) -> str:
    return "\n".join(f'- at "{b.get("phrase")}": {b.get("visual")} | motion: {b.get("motion")}' for b in plan.get("beats", []))


def write_scene(plan: dict, data: dict) -> str:
    example = (renderer.ENGINE / "examples" / "anchoring.html").read_text(encoding="utf-8")
    prompt = ANIMATOR.format(
        runtime_doc=RUNTIME_DOC, cap_y=CAP_Y, cap_y_end=CAP_Y_END,
        visual_style=plan.get("visual_style", ""), palette=json.dumps(plan.get("palette", {})),
        title=plan["title"], angle=plan.get("angle", ""), duration=data["duration"],
        beats=_beats_text(plan), words=_words_table(data["words"]), example=example,
    )
    answer = cc.ask(prompt, system=ANIMATOR_SYSTEM, model=cc.ANIMATION_MODEL, max_tokens=32000)
    return cc.extract_html(answer)


def review_times(plan: dict, data: dict) -> list[float]:
    times = [0.0]
    words = data["words"]
    for b in plan.get("beats", []):
        target = (b.get("phrase") or "").lower().split()[:2]
        for i, w in enumerate(words):
            if target and w["text"].lower().strip(".,!?\"'") == target[0].strip(".,!?\"'"):
                times.append(min(data["duration"] - 0.1, w["start"] + 0.6))
                break
    times.append(data["duration"] - 0.3)
    times = sorted(set(round(t, 2) for t in times))
    return times[:12]


def _shrink(paths: list[Path]) -> list[Path]:
    out = []
    for p in paths:
        im = Image.open(p).convert("RGB")
        im.thumbnail((540, 960))
        q = p.with_name(p.stem + "_s.jpg")
        im.save(q, quality=80)
        out.append(q)
    return out


def _contact_sheets(paths: list[Path], per: int = 6) -> list[Path]:
    sheets = []
    for k in range(0, len(paths), per):
        group = [Image.open(p) for p in paths[k:k + per]]
        w, h = group[0].size
        sheet = Image.new("RGB", (w * len(group), h), "black")
        for i, im in enumerate(group):
            sheet.paste(im, (i * w, 0))
        p = paths[k].with_name(f"sheet_{k // per}.jpg")
        sheet.save(p, quality=82)
        sheets.append(p)
    return sheets


def make_scene(plan: dict, data: dict, workdir: Path) -> tuple[Path, str]:
    """Returns (page_path, source) where source is 'claude', 'claude-reviewed' or 'fallback'."""
    attempts_errors: list[str] = []
    scene = ""
    for attempt in range(2):
        try:
            scene = write_scene(plan, data) if attempt == 0 else _repair(plan, data, scene, attempts_errors)
        except Exception as e:
            print("Animator call failed:", e, flush=True)
            attempts_errors = [str(e)]
            if attempt == 0:
                scene = ""
                continue
            break
        page = renderer.build_page(scene, data, workdir / "page.html")
        (workdir / "scene.html").write_text(scene, encoding="utf-8")
        try:
            times = review_times(plan, data)
            shots, errors = renderer.snapshot_frames(page, times, workdir / "review")
        except Exception as e:
            attempts_errors = [f"page failed to load/render: {e}"]
            continue
        fatal = [e for e in errors if "atWord" not in e]
        if len(fatal) > (0 if attempt == 0 else 2):
            attempts_errors = errors
            continue
        source = "claude"
        try:
            layout = renderer.analyze_layout(page, data["duration"])
        except Exception as e:
            print("Layout check failed:", e)
            layout = []
        print(f"Layout problems found: {len(layout)}")
        for rnd in range(REVIEW_ROUNDS):
            sheets = _contact_sheets(_shrink(shots))
            try:
                answer = cc.ask(
                    REVIEW.format(times=", ".join(f"{t:.1f}s" for t in times), errors=errors or "none",
                                  layout="\n".join("- " + x for x in layout) or "none found",
                                  cap_y=CAP_Y, cap_y_end=CAP_Y_END)
                    + "\n\nYour current code:\n```html\n" + scene + "\n```",
                    system=ANIMATOR_SYSTEM, model=cc.ANIMATION_MODEL, max_tokens=32000, images=sheets,
                )
            except Exception as e:  # out of time, timeout or limit: ship the scene we already have
                print(f"Review round {rnd + 1} skipped, keeping the current scene: {e}", flush=True)
                break
            if "APPROVED" in answer[:200] and "```html" not in answer:
                break
            try:
                revised = cc.extract_html(answer)
            except ValueError:
                break
            rpage = renderer.build_page(revised, data, workdir / "page_rev.html")
            try:
                rshots, rerrors = renderer.snapshot_frames(rpage, times, workdir / "review_rev")
                rlayout = renderer.analyze_layout(rpage, data["duration"])
            except Exception:
                break
            if len([e for e in rerrors if "atWord" not in e]) <= len(fatal) and len(rlayout) <= len(layout):
                scene, page, shots, errors, source, layout = revised, rpage, rshots, rerrors, "claude-reviewed", rlayout
                (workdir / "scene.html").write_text(scene, encoding="utf-8")
                print(f"Revision accepted; layout problems now: {len(layout)}")
                if not layout:
                    break
        return page, source
    print("Falling back to the generic scene. Errors:", attempts_errors[:5])
    fallback = (renderer.ENGINE / "fallback.html").read_text(encoding="utf-8")
    return renderer.build_page(fallback, data, workdir / "page.html"), "fallback"


def _repair(plan: dict, data: dict, scene: str, errors: list[str]) -> str:
    if not scene:
        return write_scene(plan, data)
    answer = cc.ask(
        "Your animation failed with these errors:\n" + "\n".join(errors[:20])
        + "\n\nWord list (index: word start-end):\n" + _words_table(data["words"])
        + "\n\nFix every error and return the complete scene as one ```html block.\n\n```html\n" + scene + "\n```",
        system=ANIMATOR_SYSTEM, model=cc.ANIMATION_MODEL, max_tokens=32000,
    )
    return cc.extract_html(answer)
