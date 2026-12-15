"""Optional LLM access (Groq, OpenAI-compatible). Without GROQ_API_KEY everything falls back to templates."""
from __future__ import annotations
import os

import httpx


def available() -> bool:
    return bool(os.environ.get("GROQ_API_KEY"))


def generate(system: str, prompt: str, max_tokens: int = 600) -> str | None:
    key = os.environ.get("GROQ_API_KEY")
    if not key:
        return None
    try:
        r = httpx.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {key}"},
            json={"model": os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile"),
                  "temperature": 0.3, "max_tokens": max_tokens,
                  "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]},
            timeout=40)
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"].strip()
    except Exception:  # noqa: BLE001
        return None
