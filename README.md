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
- **Weekday series:** every day of the week is its own series (Money Monday, Mind Trick Tuesday, Wild Business Story Wednesday, Think Better Thursday, Fact or Fiction Friday, Strange Science Saturday, Story Sunday) with its own subject area, art direction, allowed formats and music moods. Edit `SERIES` in `autopilot/prompts.py` to change them.
- **Music:** the generated bed varies daily (chord progression, key, tempo, groove, lead voice, pad sound) and the style is logged in `history.json`. Real tracks in `music/` still take priority.
- **Variety:** each day uses a different format (story twist, myth buster, countdown, case study, pause-and-guess and so on), a different hook style and a different length. That keeps the channel clear of YouTube's "repetitive content" monetization rules and gives the learning loop real comparisons.

## The learning loop

`autopilot/learning.py` scores every Short that is at least 2 days old, using views, average % viewed and engagement. It then picks today's format, hook and length with an upper-confidence-bound rule: mostly the winners, while still testing options that haven't been tried much. Claude gets a per-option table plus the best and worst hooks and real viewer comments.

## Setup (everything on free tiers and your Claude plan)

Claude runs through the Claude Code CLI signed in with your **Claude subscription**, so there is no API key and no per-token bill. Everything else is free: GitHub Actions (free for public repos), the YouTube APIs, and the Edge voice.

1. **Claude token** (once, on your computer): `npm install -g @anthropic-ai/claude-code`, then `claude setup-token`. Approve in the browser, copy the token it prints (`sk-ant-oat...`) into the repo secret `CLAUDE_CODE_OAUTH_TOKEN`. Do not also add an `ANTHROPIC_API_KEY`: a key overrides the subscription and bills per token.
2. **YouTube token** (once; fixes the 7-day token expiry):
   - Google Cloud > Google Auth Platform > Audience: set Publishing status to **In production**.
   - Create a *Desktop app* OAuth client, download it as `client_secrets.json`, run `python scripts/auth_setup.py`, sign in as ByteShift Media.
   - Paste `token.json` into the secret `YOUTUBE_TOKEN_JSON`.
3. Run the workflow with **dry_run** ticked and watch the video in the run's artifacts.
4. Optional: `ELEVENLABS_API_KEY` for a more human voice; repo variables `UPLOAD_PRIVACY`, `CLAUDE_MODEL` (default `claude-sonnet-5-5` on the subscription; Opus uses your plan's limits faster).

Usage note: each day uses a few Claude requests (research, script, animation, one review) from your plan's usage limit, shared with your normal Claude use. If the limit is hit before the script is written, that day's run stops and the workflow shows as failed. If it is hit during the animation, a simpler backup animation is used so the Short still posts.

## Local preview

```bash
pip install -r requirements.txt && npm install && python -m playwright install chromium
python scripts/render_example.py            # renders engine/examples/anchoring.html with a real voice
CLAUDE_CODE_OAUTH_TOKEN=... DRY_RUN=1 python pipeline.py   # the full pipeline, without uploading (needs the claude CLI installed)
```
