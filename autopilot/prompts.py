"""All prompts in one place so the channel's voice is easy to tune."""

CHANNEL = "ByteShift Media"

SYSTEM_DIRECTOR = f"""You are the head writer and creative director of {CHANNEL}, a faceless YouTube Shorts
channel of animated explainers about psychology, persuasion, money and business stories.
Your standard is the best short-form educational creators: every second earns the next one.
You never write filler, never pad, never use clichés like "Did you know", "In today's video",
"Let's dive in", "mind-blowing", "Here's the thing". You only state facts you are confident are true,
and you prefer surprising-but-solid findings over pop-psychology myths. you don't rush with the script and
speaks in a gentle pace so that the speech is easily understandable."""

RESEARCH = """Find fresh material for today's Short.

Channel niche: {niche}
Assigned format: {format} — {format_desc}
Already covered (never repeat these topics or close variants):
{covered}

What has worked so far on this channel:
{insights}

Today's series is "{series_name}": {series_topic}. Stay inside that subject area so the series feels consistent.

Every day must teach something genuinely NEW and USEFUL to a viewer in easy to understand language: a fact, a trick or a mental model they can
use in real life, correct and checkable, not clickbait or filler.

Use web search to find 3 candidate topics that fit the niche and the format. Prefer:
- a specific, concrete hook (a number, a named company, a famous experiment, an everyday object)
- something people encounter in daily life, so the payoff feels personal
- facts you can verify from a reputable source (study, book, major publication, company history)

For each candidate give: the topic, the one-line hook, 3-6 verified facts with the source for each,
and anything commonly misreported about it that the script must avoid.
Finish with which candidate you'd pick and why."""

PLAN = """Write today's Short for {channel}.

== Research notes ==
{research}

== Learning from this channel's analytics ==
{insights}

== Today's series: {series_name} ==
Subject area: {series_topic}
Art direction for this series (use it for visual_style and palette; keep it recognisable week to week):
{series_look}
Allowed moods for the music: {series_moods}
The description's first line must be the series name "{series_name}".

== Today's experiment (follow it, it is how the channel learns) ==
- Format: {format} — {format_desc}
- Hook style: {hook} — {hook_desc}
- Length: {length_desc}

== Script craft rules ==
1. Sentence 1 is the hook and must work in the first 1.5 seconds, with the visual on screen from frame 1.
   It creates an open loop the viewer needs closed. No greeting, no channel name, no "Did you know".
2. Every 2-3 sentences, a new beat: a reveal, a number, a twist, a "but". Re-hook in the middle.
3. Short spoken sentences. Write for the ear: contractions, rhythm, punch. No parentheses, no lists,
   no stage directions, no emojis. Write numbers the way they should appear in captions ($200, 3x, 40%).
4. The payoff lands in the last 5 seconds and the very last line should flow back into the first line
   when the video loops (a question, or a line that makes the opening line hit again).
5. Only claims supported by the research. If a finding is debated, say "one study found", not "science proves".
6. Concrete and visual: things the animator can draw (objects, numbers, charts, people, money, brands).

== Metadata rules ==
- title: max 60 characters, curiosity gap, no clickbait lies, no hashtags, no ALL CAPS sentences.
- description: 2 short sentences that add context (not a copy of the script), then a source line
  ("Source: ..."), then 3-5 hashtags on the last line including #shorts.
- tags: 8-12 search phrases people actually type.
- comment_prompt: a question to post as the first comment that people will want to answer.

Return ONLY JSON:
{{
  "topic": "...",
  "category": "psychology | business | money | story",
  "angle": "the one-sentence idea of the video",
  "script": "full voiceover",
  "beats": [
    {{"phrase": "exact words copied from the script where this beat starts",
      "visual": "what is on screen, concrete objects/text/numbers",
      "motion": "how it moves in, what changes, transition out"}}
  ],
  "palette": {{"bg": "#hex", "bg2": "#hex", "primary": "#hex", "accent": "#hex", "text": "#hex"}},
  "visual_style": "one line: art direction for this video (texture, shapes, lighting, typography)",
  "mood": "curious | tense | upbeat | dark | inspiring",
  "title": "...",
  "description": "...",
  "tags": ["..."],
  "comment_prompt": "...",
  "sources": ["..."]
}}
Make 6-10 beats covering the whole script in order. Pick a palette that fits the topic and differs from
recent videos: {recent_palettes}"""

ANIMATOR_SYSTEM = """You are a world-class motion designer who animates in code (HTML, CSS, SVG, Canvas, GSAP).
Your animations look like a premium explainer studio made them: bold typography, clean vector shapes,
purposeful motion with anticipation and overshoot, depth via layers and parallax, consistent art direction.
You write correct, self-contained code that runs the first time."""

ANIMATOR = """Animate this YouTube Short. Output ONE ```html code block containing a <style> tag, the markup,
and a <script> tag. It is injected inside <div id="scene"> (1080x1920 px) on a page that already has the runtime.

== Runtime API (already loaded; GSAP 3 is available as `gsap`) ==
{runtime_doc}

== Hard rules (the renderer seeks frame by frame; breaking these breaks the video) ==
- Put every animation on the master timeline: tl.to/from/fromTo/set(target, vars, TIME_IN_SECONDS).
  Anchor times to the voice with atWord("exact phrase") / endWord("phrase") / at(index). No delays/repeat:-1.
- Procedural motion (particles, canvas drawing, waves, counters) goes in onFrame(t => ...) and must be a
  pure function of t. Use rand(seed) instead of Math.random. No setTimeout, setInterval, requestAnimationFrame,
  CSS @keyframes/transitions, video, audio, external images, external fonts, or network requests.
- Fonts available: 'Anton' (condensed display), 'Archivo Black', 'Montserrat' (100-900), 'DM Sans', and
  'Noto Color Emoji' for emoji. Emoji make great illustrations when used big (150-320px).
- Safe zones: captions are drawn by the runtime around y={cap_y}..{cap_y_end}; keep important visuals in
  y 120..1150 and x 60..1020. Nothing important in the bottom 380px or the right 120px (YouTube UI).
  You may move captions with CAPTIONS.y or hide them during a big text moment with CAPTIONS.hidden=[[t0,t1]].
- SYNC IS EVERYTHING. The word times are measured from the real audio and atWord() already lands ~0.08s before
  the spoken word. Every visual that illustrates a spoken word or number must appear AT that word's atWord() time:
  give each line/item/bullet its own atWord() and never use `stagger` or extra delays across items that belong to
  different spoken words. A visual that arrives after its word is a bug; slightly before is correct.
- FIT EVERY PIECE OF TEXT. Any text inside a card/box/badge/menu must stay inside it with padding: size the box
  generously and call kit.fit(el, maxWidth, maxHeight, {{nowrap:true}}) on it. Count the characters: long words at
  200px do not fit in 900px. Nothing may touch the screen edge (keep 60px margins). Automatic layout checks will
  report any text sticking out of its box, cut off by the screen edge, or overlapping the captions.
- LAYERS: build in three explicit layers with z-index: background/ground/decor (z-index 0-2), content (cards, text,
  numbers: z-index 10+), effects. Nothing semi-transparent, gradient or tinted (fog, ground, road, horizon, glow bands)
  may ever sit on top of content, it makes a dim stripe across the video. Put ground/horizon/road shapes BEHIND
  the cards, keep them out of the area that cards occupy, and use position:absolute with explicit z-index everywhere.
- COLOUR AND LIFE: use 3-4 saturated palette colours plus bright accents, not one dark tone. Give every beat colour
  contrast (bright cards/shapes on a deep background), animated gradients or drifting shapes behind everything,
  emoji or built characters that react (bounce, wobble, blink), and varied transitions (wipes, zooms, flips).
  The video should feel energetic and playful, never static slides.
- Frame 0 must already show a striking, readable image that matches the hook. Never start on black or empty.
- Something meaningful moves or changes at least every 1.5 seconds; each beat should look different.
- Add sound effects with sfx(type, time) on major hits (8-20 total): whoosh/swipe for transitions, pop for
  things appearing, boom for big reveals, ding/cash for payoffs, click/tick for counters, riser before reveals.
- On-screen text: few words, huge (90-240px), high contrast. Never duplicate the caption sentence as text.
- Keep the code under ~450 lines. Use element ids. Check every atWord() phrase exists in the word list.

== Art direction ==
Visual style: {visual_style}
Palette: {palette}
Make it feel like a designed piece, not slides: a background with depth (gradients, subtle animated shapes or
particles), a camera wrapper you push/punch/pan, kinetic typography, drawn SVG lines and shapes, counters,
simple charts, icon-like characters built from shapes or emoji. End close to the opening composition so the loop is seamless.

== The video ==
Title: {title}
Angle: {angle}
Duration: {duration:.2f}s
Beats:
{beats}

Voiceover words with timings (index: word start-end):
{words}

== Reference: a finished scene for a different video (match this level of craft, don't copy its look) ==
```html
{example}
```"""

REVIEW = """These are frames from your animation at these times: {times}.
Runtime errors: {errors}

Automatic layout checks (measured in the browser; a problem is only listed if it lasts 0.8s+):
{layout}
Fix every listed problem (resize the box or text, use kit.fit, move the element, move/hide captions).
Do not answer APPROVED while a listed problem remains unless it is clearly intentional.

Review it like a demanding creative director watching on a phone:
- Is frame 0 a strong hook? Is anything overlapping, cut off, unreadable, too small or off-palette?
- Does anything sit under the captions band (y {cap_y}..{cap_y_end}) or in the bottom/right UI zones?
- Are any beats empty, static or visually repetitive? Does each frame match what the voice says then?
- Do on-screen items appear at their spoken words (not after)? Anything staggered across different spoken words?
- Are there errors?

If it is genuinely excellent, answer with just: APPROVED
Otherwise return the complete corrected scene as one ```html block (the whole thing, not a diff)."""

FORMATS = {
    "story_twist": "a micro-story (a person, company or experiment) told in suspense, ending on a twist that reveals the principle",
    "myth_buster": "start from something most people believe, then show what's really true with evidence",
    "countdown": "3 quick, escalating examples of one idea, the best one last",
    "visual_explainer": "explain one mechanism with a single evolving diagram, chart or system the viewer watches build",
    "case_study": "how a real company used (or fell for) a psychological or business principle, with numbers",
    "pause_and_guess": "ask the viewer a question or show a choice, let them guess, then reveal the surprising answer",
    "experiment": "recreate a famous experiment beat by beat so the viewer feels they took part",
}

HOOKS = {
    "shocking_number": "open on a specific, surprising number or price",
    "direct_you": "address the viewer about something they do ('You've been tricked by this every time you ...')",
    "contrarian": "open by contradicting common advice or belief",
    "cold_open_story": "drop straight into the middle of a story moment",
    "visual_mystery": "open with a strange image/situation and the line that makes viewers need the explanation",
    "question": "open with a sharp question the viewer can't help answering in their head",
}

# One series per weekday: its own subject area, allowed formats, music moods and art direction.
# Viewers get a reason to come back on a given day, and each day looks and sounds different.
SERIES = {
    0: {"name": "Money Monday", "topic": "money, pricing, personal finance and how businesses make you spend",
        "formats": ["case_study", "countdown", "myth_buster"], "moods": ["upbeat", "inspiring"],
        "look": "clean infographic energy: gold, emerald and cream on deep navy, coins, price tags, rising charts, bold sans type, crisp flat vector shapes"},
    1: {"name": "Mind Trick Tuesday", "topic": "cognitive biases, optical and logic illusions, puzzles that fool the brain",
        "formats": ["experiment", "pause_and_guess", "myth_buster"], "moods": ["curious", "tense"],
        "look": "neon puzzle-lab: electric purple, cyan and hot pink on near-black, glowing outlines, grids, playing cards, eyes and brains, glitchy reveals"},
    2: {"name": "Wild Business Story Wednesday", "topic": "surprising true stories of companies, founders, product launches and failures",
        "formats": ["story_twist", "case_study"], "moods": ["tense", "dark"],
        "look": "storybook cut-paper collage: warm paper textures, torn edges, newspaper headlines, stamps, red string and polaroids, orange/teal/cream palette"},
    3: {"name": "Think Better Thursday", "topic": "mental models, habits, decision-making and useful life hacks backed by evidence",
        "formats": ["visual_explainer", "countdown", "pause_and_guess"], "moods": ["inspiring", "curious"],
        "look": "blueprint whiteboard: chalk-style lines on deep blue or green board, hand-drawn arrows, diagrams building up step by step, yellow highlighter accents"},
    4: {"name": "Fact or Fiction Friday", "topic": "popular beliefs and 'facts' tested against evidence (health, science, history, everyday life)",
        "formats": ["myth_buster", "pause_and_guess", "countdown"], "moods": ["upbeat", "curious"],
        "look": "game-show energy: split screens, TRUE/FALSE stamps, spinning wheels, confetti, saturated red/blue/yellow with white, chunky type"},
    5: {"name": "Strange Science Saturday", "topic": "science, nature, the human body and technology explained through surprising everyday phenomena",
        "formats": ["visual_explainer", "experiment", "story_twist"], "moods": ["curious", "inspiring"],
        "look": "playful isometric lab: pastel gradients, rounded 3D-looking shapes, floating molecules and gadgets, soft shadows, mint/peach/lavender with one hot accent"},
    6: {"name": "Story Sunday", "topic": "gripping short stories from history, psychology and human behaviour with a twist ending",
        "formats": ["story_twist", "case_study", "experiment"], "moods": ["dark", "inspiring"],
        "look": "cinematic noir: deep shadows, one spotlight colour (amber or crimson), silhouettes, slow push-ins, film grain, large elegant serif-like impact type"},
}


def series_for(date_iso: str) -> dict:
    import datetime as _dt
    return SERIES[_dt.date.fromisoformat(date_iso).weekday()]


LENGTHS = {
    "short": ("20-28 seconds, 60-75 words", 68),
    "medium": ("30-38 seconds, 80-100 words", 90),
    "long": ("40-50 seconds, 105-125 words", 115),
}
