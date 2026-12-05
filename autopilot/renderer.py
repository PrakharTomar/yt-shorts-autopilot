"""Turns a Claude-written HTML scene into frames and then into an MP4.

The page is loaded once in headless Chromium. For every frame we call
window.__seek(t) and take a screenshot, which makes the render exact and
repeatable regardless of how slow the machine is.
"""
from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
ENGINE = ROOT / "engine"
W, H, FPS = 1080, 1920, 30


def _gsap_source() -> str:
    candidates = [
        ROOT / "node_modules" / "gsap" / "dist" / "gsap.min.js",
        Path(os.environ.get("GSAP_PATH", "/nonexistent")),
    ]
    for c in candidates:
        if c.exists():
            return c.read_text(encoding="utf-8")
    raise FileNotFoundError("GSAP not found. Run `npm install` in the repo root.")


BASE_CSS = """
@font-face{font-family:'Anton';src:url('fonts/Anton.ttf')}
@font-face{font-family:'Archivo Black';src:url('fonts/ArchivoBlack.ttf')}
@font-face{font-family:'DM Sans';src:url('fonts/DMSans.ttf');font-weight:100 1000}
@font-face{font-family:'Montserrat';src:url('fonts/Montserrat.ttf');font-weight:100 900}
*{box-sizing:border-box}
html,body{margin:0;width:1080px;height:1920px;overflow:hidden;background:#000;
  -webkit-font-smoothing:antialiased;text-rendering:geometricPrecision}
body{font-family:'Montserrat','Noto Color Emoji',sans-serif;color:#fff}
#scene{position:absolute;inset:0;overflow:hidden}
#captions{position:absolute;left:50%;width:1000px;text-align:center;z-index:50;
  font-family:'Montserrat','Noto Color Emoji',sans-serif;font-weight:900;line-height:1.08;
  letter-spacing:-1px;color:#fff;transform-origin:50% 50%;
  paint-order:stroke fill;-webkit-text-stroke:14px #000;
  text-shadow:0 8px 0 rgba(0,0,0,.55),0 0 40px rgba(0,0,0,.35)}
#captions .cw{display:inline-block}
#fx{position:absolute;inset:0;pointer-events:none;z-index:60}
#fx .grain{position:absolute;inset:0;width:100%;height:100%;mix-blend-mode:overlay;image-rendering:pixelated}
#fx .vignette{position:absolute;inset:0;
  background:radial-gradient(ellipse 75% 60% at 50% 45%,transparent 55%,rgba(0,0,0,.9) 100%)}
"""


def build_page(scene_html: str, data: dict, out_html: Path) -> Path:
    """Assemble the full page: fonts, GSAP, runtime, data, then the scene."""
    runtime = (ENGINE / "runtime.js").read_text(encoding="utf-8")
    page = f"""<!doctype html>
<html><head><meta charset="utf-8">
<base href="{ENGINE.as_uri()}/">
<style>{BASE_CSS}</style>
<script>{_gsap_source()}</script>
<script>window.__DATA = {json.dumps(data)};</script>
<script>{runtime}</script>
</head>
<body>
<div id="scene">
{scene_html}
</div>
<div id="captions"></div>
<div id="fx"></div>
<script>window.__finalize();</script>
</body></html>"""
    out_html.write_text(page, encoding="utf-8")
    return out_html


@dataclass
class RenderReport:
    errors: list = field(default_factory=list)
    sfx: list = field(default_factory=list)
    frames: int = 0
    blank_frames: int = 0


def _open(pw, html_path: Path):
    exe = os.environ.get("CHROME_PATH")
    browser = pw.chromium.launch(
        executable_path=exe or None,
        args=["--disable-gpu", "--font-render-hinting=none", "--disable-lcd-text", "--hide-scrollbars"],
    )
    page = browser.new_page(viewport={"width": W, "height": H}, device_scale_factor=1)
    page_errors: list[str] = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    page.on("console", lambda m: page_errors.append("console.error: " + m.text) if m.type == "error" else None)
    page.goto(html_path.resolve().as_uri())
    page.wait_for_function("window.__READY === true", timeout=60_000)
    return browser, page, page_errors


def snapshot_frames(html_path: Path, times: list[float], out_dir: Path) -> tuple[list[Path], list[str]]:
    """Screenshots at chosen times (used for Claude's self-review)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    with sync_playwright() as pw:
        browser, page, errs = _open(pw, html_path)
        for i, t in enumerate(times):
            page.evaluate("t => window.__seek(t)", t)
            p = out_dir / f"review_{i:02d}.jpg"
            page.screenshot(path=str(p), type="jpeg", quality=82)
            paths.append(p)
        errs += page.evaluate("window.__ERRORS")
        browser.close()
    return paths, sorted(set(errs))


def _encoder(out_mp4: Path) -> subprocess.Popen:
    return subprocess.Popen(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "image2pipe", "-framerate", str(FPS), "-c:v", "mjpeg", "-i", "-",
            "-c:v", "libx264", "-preset", os.environ.get("X264_PRESET", "medium"),
            "-crf", os.environ.get("X264_CRF", "19"), "-pix_fmt", "yuv420p", "-r", str(FPS),
            "-movflags", "+faststart", str(out_mp4),
        ],
        stdin=subprocess.PIPE,
    )


def _render_chunk(args) -> dict:
    """Worker: render frames [f0, f1) of the page into one mp4 chunk."""
    html_path, f0, f1, out_mp4 = args
    ff = _encoder(Path(out_mp4))
    out = {"errors": [], "sfx": [], "frames": 0, "static": 0}
    with sync_playwright() as pw:
        browser, page, errs = _open(pw, Path(html_path))
        last = None
        for f in range(f0, f1):
            page.evaluate("t => window.__seek(t)", f / FPS)
            jpg = page.screenshot(type="jpeg", quality=92)
            if f % 15 == 0:
                if last is not None and jpg == last:
                    out["static"] += 15
                last = jpg
            ff.stdin.write(jpg)
            out["frames"] += 1
        out["errors"] = errs + page.evaluate("window.__ERRORS")
        out["sfx"] = page.evaluate("window.__SFX")
        browser.close()
    ff.stdin.close()
    if ff.wait() != 0:
        raise RuntimeError("ffmpeg failed while encoding frames")
    return out


def analyze_layout(html_path: Path, duration: float, step: float = 0.4) -> list[str]:
    """Seek through the timeline and report text that stays cut off, sticks out of its box or hits the captions.

    A problem only counts when it persists for two samples in a row, so elements that are merely
    sliding into place don't trigger false alarms.
    """
    runs: dict[str, dict] = {}
    with sync_playwright() as pw:
        browser, page, _ = _open(pw, html_path)
        t, prev = 0.0, set()
        while t < duration - 0.05:
            page.evaluate("t => window.__seek(t)", t)
            issues = page.evaluate("window.__layoutIssues()")
            now = set()
            for it in issues:
                k = it["key"]
                now.add(k)
                r = runs.setdefault(k, {"msg": it["msg"], "first": t, "last": t, "streak": 0, "max": 0})
                r["streak"] = r["streak"] + 1 if k in prev else 1
                r["last"] = t
                r["max"] = max(r["max"], r["streak"])
            for k in list(runs):
                if k not in now:
                    runs[k]["streak"] = 0
            prev = now
            t += step
        browser.close()
    found = [f"t={r['first']:.1f}-{r['last'] + step:.1f}s: {r['msg']}" for r in runs.values() if r["max"] >= 2]
    return sorted(found, key=lambda x: float(x.split("-")[0][2:]))[:25]


def render_video(html_path: Path, duration: float, out_mp4: Path) -> RenderReport:
    """Render every frame (split across parallel browser workers) into a silent mp4."""
    from concurrent.futures import ProcessPoolExecutor

    report = RenderReport()
    n_frames = int(round(duration * FPS))
    workers = max(1, int(os.environ.get("RENDER_WORKERS", os.cpu_count() or 2)))
    bounds = [round(i * n_frames / workers) for i in range(workers + 1)]
    chunks = [
        (str(html_path), bounds[i], bounds[i + 1], str(out_mp4.with_name(f"chunk_{i}.mp4")))
        for i in range(workers) if bounds[i + 1] > bounds[i]
    ]
    with ProcessPoolExecutor(max_workers=len(chunks)) as ex:
        results = list(ex.map(_render_chunk, chunks))
    lst = out_mp4.with_name("chunks.txt")
    lst.write_text("".join(f"file '{c[3]}'\n" for c in chunks))
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
                    "-c", "copy", "-movflags", "+faststart", str(out_mp4)], check=True)
    for c in chunks:
        Path(c[3]).unlink(missing_ok=True)
    errs = []
    for r in results:
        errs += r["errors"]
        report.frames += r["frames"]
        report.blank_frames += r["static"]
    report.errors = sorted(set(errs))
    report.sfx = results[0]["sfx"]  # cues are registered at load time, identical in every worker
    return report


def read_sfx(html_path: Path) -> list[dict]:
    with sync_playwright() as pw:
        browser, page, _ = _open(pw, html_path)
        cues = page.evaluate("window.__SFX")
        browser.close()
    return cues
