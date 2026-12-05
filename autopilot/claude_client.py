"""Talks to Claude. Two interchangeable backends:

  cli  - runs the Claude Code CLI headless (`claude -p`) and authenticates with your Claude
         subscription via CLAUDE_CODE_OAUTH_TOKEN (made with `claude setup-token`).
         Uses your plan's included usage, no API billing. This is the default in CI.
  api  - the Anthropic API with ANTHROPIC_API_KEY (pay per token).

Choose with CLAUDE_BACKEND=cli|api. If unset: api when ANTHROPIC_API_KEY is set, else cli.
"""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path


def backend() -> str:
    forced = os.environ.get("CLAUDE_BACKEND", "").strip().lower()
    if forced in ("api", "cli"):
        return forced
    return "api" if os.environ.get("ANTHROPIC_API_KEY") else "cli"


def default_model() -> str:
    return os.environ.get("CLAUDE_MODEL") or "claude-opus-5-5"


MODEL = default_model()
ANIMATION_MODEL = os.environ.get("CLAUDE_ANIMATION_MODEL", MODEL)


class UsageLimitError(RuntimeError):
    pass


# ------------------------------------------------------------------ CLI backend
_LIMIT_HINTS = ("usage limit", "limit reached", "rate limit", "limit will reset", "out of extra usage")
_AUTH_HINTS = ("authentication error", "not signed in", "invalid api key", "oauth token", "please run /login")


def _ask_cli(prompt: str, system: str, model: str, max_tokens: int, web_search: int,
             images: list[Path] | None) -> str:
    if not shutil.which("claude"):
        raise RuntimeError("The `claude` CLI is not installed (npm install -g @anthropic-ai/claude-code)")
    env = dict(os.environ)
    env.pop("ANTHROPIC_API_KEY", None)  # an API key would override the subscription login and bill per token
    env["CLAUDE_CODE_MAX_OUTPUT_TOKENS"] = str(min(max_tokens, 32000))
    env.setdefault("CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC", "1")

    tools: list[str] = []
    cmd = ["claude", "-p", "--model", model, "--effort", os.environ.get("CLAUDE_EFFORT", "high"), "--output-format", "text",
           "--no-session-persistence", "--disable-slash-commands"]
    with tempfile.TemporaryDirectory(prefix="byteshift_claude_") as cwd:  # empty dir: no repo files or CLAUDE.md loaded
        body = prompt
        if images:
            tools.append("Read")
            img_dir = Path(cwd) / "images"
            img_dir.mkdir()
            names = []
            for i, p in enumerate(images):
                dest = img_dir / f"{i:02d}_{Path(p).name}"
                shutil.copy(p, dest)
                names.append(str(dest))
            cmd += ["--add-dir", str(img_dir)]
            body = ("Use the Read tool to look at each of these image files before answering:\n"
                    + "\n".join(names) + "\n\n" + prompt)
        if web_search:
            tools += ["WebSearch", "WebFetch"]
        cmd += ["--tools", ",".join(tools)]
        if tools:
            cmd += ["--allowedTools", ",".join(tools), "--permission-mode", "dontAsk"]
        if system:
            cmd += ["--append-system-prompt" if tools else "--system-prompt", system]

        last = ""
        for attempt in range(3):
            try:
                proc = subprocess.run(cmd, input=body, text=True, capture_output=True, cwd=cwd, env=env, timeout=1500)
            except subprocess.TimeoutExpired:
                last = "timed out"
                continue
            out = (proc.stdout or "").strip()
            low = (out + " " + (proc.stderr or "")).lower()
            # only treat the text as an error message when the run failed or the reply is tiny
            suspicious = proc.returncode != 0 or len(out) < 400
            if suspicious and (proc.returncode != 0 or not out or any(h in low for h in _AUTH_HINTS + _LIMIT_HINTS)):
                last = (out or proc.stderr or "no output")[:300]
                if any(h in low for h in _LIMIT_HINTS):
                    raise UsageLimitError("Claude plan usage limit reached: " + last)
                if any(h in low for h in _AUTH_HINTS):
                    raise RuntimeError("Claude CLI authentication failed (check CLAUDE_CODE_OAUTH_TOKEN): " + last)
                time.sleep(20 * (attempt + 1))
                continue
            return out
        raise RuntimeError("claude CLI failed: " + last)


# ------------------------------------------------------------------ API backend
_client = None


def client():
    global _client
    if _client is None:
        import anthropic
        _client = anthropic.Anthropic(max_retries=4, timeout=900)
    return _client


def _text(msg) -> str:
    return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")


def _ask_api(prompt: str, system: str, model: str, max_tokens: int, web_search: int,
             images: list[Path] | None) -> str:
    content: list = []
    for img in images or []:
        content.append({
            "type": "image",
            "source": {"type": "base64", "media_type": "image/jpeg",
                       "data": base64.b64encode(Path(img).read_bytes()).decode()},
        })
    content.append({"type": "text", "text": prompt})
    messages = [{"role": "user", "content": content}]
    tools = [{"type": "web_search_20250305", "name": "web_search", "max_uses": web_search}] if web_search else None

    out = ""
    for _ in range(4):  # web search can pause long turns; continue them
        kwargs = dict(model=model, max_tokens=max_tokens, messages=messages)
        if system:
            kwargs["system"] = system
        if tools:
            kwargs["tools"] = tools
        with client().messages.stream(**kwargs) as stream:
            msg = stream.get_final_message()
        out += _text(msg)
        if msg.stop_reason != "pause_turn":
            break
        messages = messages + [{"role": "assistant", "content": msg.content}]
    return out


# ------------------------------------------------------------------ public API
def ask(prompt: str, system: str = "", model: str | None = None, max_tokens: int = 8000,
        web_search: int = 0, images: list[Path] | None = None) -> str:
    fn = _ask_cli if backend() == "cli" else _ask_api
    return fn(prompt, system, model or MODEL, max_tokens, web_search, images)


def extract_json(text: str) -> dict:
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    raw = m.group(1) if m else text[text.find("{"): text.rfind("}") + 1]
    return json.loads(raw)


def extract_html(text: str) -> str:
    blocks = re.findall(r"```html\s*(.*?)```", text, re.S)
    if blocks:
        return max(blocks, key=len).strip()
    if "<script" in text:
        return text[text.find("<"):].strip()
    raise ValueError("No HTML block in Claude's answer")
