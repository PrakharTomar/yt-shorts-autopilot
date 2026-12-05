"""Thin wrapper around the Anthropic API."""
from __future__ import annotations

import base64
import json
import os
import re
from pathlib import Path

import anthropic

MODEL = os.environ.get("CLAUDE_MODEL", "claude-opus-5-5")
ANIMATION_MODEL = os.environ.get("CLAUDE_ANIMATION_MODEL", MODEL)

_client = None


def client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        _client = anthropic.Anthropic(max_retries=4, timeout=900)
    return _client


def _text(msg) -> str:
    return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")


def ask(prompt: str | list, system: str = "", model: str | None = None, max_tokens: int = 8000,
        web_search: int = 0, images: list[Path] | None = None) -> str:
    """One request, streamed (long outputs), returns the joined text."""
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
        kwargs = dict(model=model or MODEL, max_tokens=max_tokens, messages=messages)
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
