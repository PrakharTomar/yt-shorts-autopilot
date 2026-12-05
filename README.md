# ByteShift Media: YouTube Shorts autopilot

Every day a GitHub Action makes one animated Short and uploads it to YouTube. It also learns from how earlier Shorts performed.

```
analytics ─▶ pick today's experiment ─▶ Claude researches (web search) ─▶ Claude writes script + beats
   ▲                                                                                  │
   │                                                       voice + word timings (Edge TTS / ElevenLabs)
   │                                                                                  │
history.json ◀─ upload + first comment + thumbnail ◀─ mix music/SFX ◀─ render ◀─ Claude codes the animation,
                                                                                  looks at its frames, fixes them
```

## How the videos are made

Claude writes each video's animation as code: HTML, CSS, SVG and canvas, timed with GSAP. `engine/runtime.js` makes every frame a pure function of time. `autopilot/renderer.py` seeks the page frame by frame in headless Chromium and pipes the screenshots into ffmpeg, so motion is exact and never stutters.

- **Captions** are karaoke-style, synced to each spoken word, and drawn by the runtime.
- **Sound design** is synthesized with numpy, so nothing is copyrighted: a music bed per mood that ducks under the voice, plus whooshes, pops, booms and dings that Claude places on visual hits. Drop your own tracks into `music/` to use those instead of the generated bed.
- **Self-review:** before rendering, Claude sees key frames of its own animation and fixes overlaps, empty beats and errors. If the scene still fails, a generic kinetic-type scene keeps the channel posting.
- **Variety:** each day uses a different format (story twist, myth buster, countdown, case study, pause-and-guess and so on), a different hook style and a different length. That keeps the channel clear of YouTube's "repetitive content" monetization rules and gives the learning loop real comparisons.

## The learning loop

`autopilot/learning.py` scores every Short that is at least 2 days old, using views, average % viewed and engagement. It then picks today's format, hook and length with an upper-confidence-bound rule: mostly the winners, while still testing options that haven't been tried much. Claude gets a per-option table plus the best and worst hooks and real viewer comments.

## Setup

1. **Anthropic API key**: create one at console.anthropic.com and add it as the repo secret `ANTHROPIC_API_KEY`.
2. **YouTube token** (do this once; it fixes the 7-day token expiry):
   - In Google Cloud > Google Auth Platform > Audience, set Publishing status to **In production**.
   - Download a *Desktop app* OAuth client as `client_secrets.json`, then run `python scripts/auth_setup.py` on your computer. Sign in as ByteShift Media.
   - Paste the contents of `token.json` into the secret `YOUTUBE_TOKEN_JSON`.
3. Optional: `ELEVENLABS_API_KEY` secret for a more human voice. Repo variables `UPLOAD_PRIVACY` (default `public`) and `CLAUDE_MODEL` (default `claude-opus-5-5`; `claude-sonnet-5-5` is cheaper).
4. Actions > *Daily YouTube Short Autopilot* > Run workflow with **dry_run** ticked. Download the artifact and watch the result.

## Local preview

```bash
pip install -r requirements.txt && npm install && python -m playwright install chromium
python scripts/render_example.py            # renders engine/examples/anchoring.html with a real voice
ANTHROPIC_API_KEY=... DRY_RUN=1 python pipeline.py   # the full pipeline, without uploading
```
