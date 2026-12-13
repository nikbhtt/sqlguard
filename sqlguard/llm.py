"""LLM back-ends. Anything with a `complete(system, user) -> str` method works."""
from __future__ import annotations

import os
import re
from typing import Callable, Protocol


class LLM(Protocol):
    def complete(self, system: str, user: str) -> str: ...


def extract_sql(text: str) -> str:
    """Pull SQL out of a reply that may wrap it in ``` fences or add chatter."""
    m = re.search(r"```(?:sql)?\s*(.*?)```", text, re.S | re.I)
    return (m.group(1) if m else text).strip()


class OpenAILLM:
    def __init__(self, model: str = "gpt-4o-mini", api_key: str | None = None):
        from openai import OpenAI  # optional dependency

        self.client = OpenAI(api_key=api_key or os.environ["OPENAI_API_KEY"])
        self.model = model

    def complete(self, system: str, user: str) -> str:
        resp = self.client.chat.completions.create(
            model=self.model, temperature=0,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}])
        return resp.choices[0].message.content or ""


class ScriptedLLM:
    """Deterministic stand-in for tests and offline demos.

    `script` is either a list of replies returned in order, or a function of the user prompt.
    """

    def __init__(self, script: list[str] | Callable[[str], str]):
        self.script = script
        self.calls: list[str] = []

    def complete(self, system: str, user: str) -> str:
        self.calls.append(user)
        if callable(self.script):
            return self.script(user)
        return self.script[min(len(self.calls), len(self.script)) - 1]
