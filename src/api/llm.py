"""A small client for a local Ollama server, and nothing else.

The assistant features (reading a description of a household, explaining a result) are optional and run on the user's own
machine: no key, no cost, and the text never leaves it. They are off unless ``GOALWISE_OLLAMA_URL`` is set. The model only
ever handles language; every figure in a plan still comes from the optimiser, and the callers check the model's output
against the source text or the result before anything is shown (see ``intake.py`` and ``explain.py``).

Standard library only, so the API image needs no extra package.
"""
from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Protocol


DEFAULT_READ_MODEL = "qwen3:4b"       # chosen from the comparison in docs/ai-eval.md: best at reading a description, but it cannot write a summary
DEFAULT_WRITE_MODEL = "gemma3:4b"     # passes the number check on every English plan in about 12 s


class LLMError(Exception):
    """The model could not be reached or gave an unusable answer. The message is safe to show to a user."""


class LLM(Protocol):
    model: str

    def chat(self, system: str, user: str, schema: dict | None = None, examples: list[tuple[str, str]] | None = None,
             max_tokens: int = 700) -> str: ...

    def available(self) -> bool: ...


class OllamaClient:
    def __init__(self, url: str, model: str, timeout: float = 240.0, keep_alive: str = "30m"):
        self.url, self.model, self.timeout, self.keep_alive = url.rstrip("/"), model, timeout, keep_alive
        self._up: tuple[float, bool] = (0.0, False)
        self._lock = threading.Lock()

    @classmethod
    def from_env(cls, job: str = "read") -> "OllamaClient | None":
        """The client for one job. ``read`` (turning a description into a draft form) uses GOALWISE_OLLAMA_MODEL and ``write``
        (wording a plan summary) uses GOALWISE_OLLAMA_EXPLAIN_MODEL, which falls back to the first: the two jobs suit different models."""
        url = os.environ.get("GOALWISE_OLLAMA_URL", "").strip()
        if not url:
            return None
        read = os.environ.get("GOALWISE_OLLAMA_MODEL", "").strip() or DEFAULT_READ_MODEL
        write = os.environ.get("GOALWISE_OLLAMA_EXPLAIN_MODEL", "").strip() or (read if os.environ.get("GOALWISE_OLLAMA_MODEL", "").strip() else DEFAULT_WRITE_MODEL)
        return cls(url, read if job == "read" else write)

    def available(self) -> bool:
        """Is the server answering and does it hold the model? Cached for 20 s so a page load stays quick."""
        with self._lock:
            when, ok = self._up
            if time.time() - when < 20:
                return ok
        try:
            with urllib.request.urlopen(f"{self.url}/api/tags", timeout=1.5) as r:
                names = {m.get("name", "") for m in json.load(r).get("models", [])}
            ok = self.model in names or f"{self.model}:latest" in names
        except (OSError, ValueError):
            ok = False
        with self._lock:
            self._up = (time.time(), ok)
        return ok

    def chat(self, system: str, user: str, schema: dict | None = None, examples: list[tuple[str, str]] | None = None,
             max_tokens: int = 700) -> str:
        messages: list[dict[str, str]] = [{"role": "system", "content": system}]
        for q, a in examples or []:
            messages += [{"role": "user", "content": q}, {"role": "assistant", "content": a}]
        if schema is None and self.model.startswith("qwen3"):
            user += " /no_think"                          # Qwen's switch for answering without a written-out reasoning pass
        messages.append({"role": "user", "content": user})
        body: dict[str, Any] = {"model": self.model, "messages": messages, "stream": False, "keep_alive": self.keep_alive,
                                "options": {"temperature": 0, "num_predict": max_tokens, "num_ctx": 4096}}
        if schema is not None:
            body["format"] = schema                       # the server only lets the model write JSON of this shape
        if self.model.startswith("qwen3"):
            body["think"] = False                         # a reasoning pass would only add minutes on a CPU
        req = urllib.request.Request(f"{self.url}/api/chat", data=json.dumps(body).encode(), headers={"content-type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                payload = json.load(r)
        except urllib.error.HTTPError as exc:
            raise LLMError(f"The local model refused the request (HTTP {exc.code}).") from None
        except (OSError, ValueError):
            raise LLMError("The local model did not answer. Check that Ollama is running and the model is installed.") from None
        text = (payload.get("message") or {}).get("content", "")
        if not isinstance(text, str) or not text.strip():
            raise LLMError("The local model returned an empty answer.")
        return text.strip()
