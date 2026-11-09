"""Streaming chat with the local language model over loopback HTTP.

Backends (both local, no internet):
  * "mlx":    mlx_lm.server with the trained JOSUÉ adapter (OpenAI-compatible API).
  * "ollama": the Ollama service already used by the JOSUÉ CLI.
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from datetime import datetime
from typing import Dict, Iterable, Iterator, List, Optional

from .persona import example_messages, system_prompt, to_usted

LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
DEFAULT_URLS = {"mlx": "http://127.0.0.1:8765", "ollama": "http://127.0.0.1:11434",
                "openjarvis": "http://127.0.0.1:8766"}


def ensure_loopback(url: str) -> str:
    host = urllib.parse.urlparse(url).hostname
    if host not in LOOPBACK_HOSTS:
        raise ValueError("Voice mode only talks to local model servers (loopback)")
    return url.rstrip("/")


def parse_openai_sse(lines: Iterable[bytes]) -> Iterator[str]:
    """Yield text deltas from an OpenAI-style server-sent event stream."""
    for raw in lines:
        line = raw.decode("utf-8", errors="replace").strip()
        if not line.startswith("data:"):
            continue
        data = line[len("data:"):].strip()
        if data == "[DONE]":
            return
        try:
            choice = json.loads(data)["choices"][0]
        except (ValueError, KeyError, IndexError):
            continue
        text = (choice.get("delta") or {}).get("content") or ""
        if text:
            yield text


def parse_ollama_ndjson(lines: Iterable[bytes]) -> Iterator[str]:
    """Yield text deltas from Ollama's newline-delimited JSON stream."""
    for raw in lines:
        raw = raw.strip()
        if not raw:
            continue
        try:
            item = json.loads(raw)
        except ValueError:
            continue
        text = (item.get("message") or {}).get("content") or ""
        if text:
            yield text
        if item.get("done"):
            return


class Brain:
    """Holds a short conversation history and streams answers token by token."""

    def __init__(self, backend: str = "mlx", url: Optional[str] = None, model: str = "",
                 max_tokens: int = 120, temperature: float = 0.4, history_turns: int = 4,
                 repetition_penalty: float = 1.05, examples: bool = True, timeout: float = 120.0):
        if backend not in DEFAULT_URLS:
            raise ValueError(f"Unknown backend: {backend}")
        self.backend = backend
        self.url = ensure_loopback(url or DEFAULT_URLS[backend])
        self.model = model
        self.max_tokens = max_tokens
        self.temperature = temperature
        self.history_turns = history_turns
        self.repetition_penalty = repetition_penalty
        self.examples = examples
        self.timeout = timeout
        self.history: List[Dict[str, str]] = []

    def reset(self) -> None:
        """Forget the current conversation (called when TONY goes back to sleep)."""
        self.history = []

    def remember(self, user: str, assistant: str) -> None:
        self.history += [{"role": "user", "content": user},
                         {"role": "assistant", "content": assistant}]
        self.history = self.history[-2 * self.history_turns:]

    def messages(self, user_text: str, now: Optional[datetime] = None) -> List[Dict[str, str]]:
        return ([{"role": "system", "content": system_prompt(now)}]
                + (example_messages() if self.examples else [])
                + self.history + [{"role": "user", "content": user_text}])

    def _request(self, messages: List[Dict[str, str]], max_tokens: int):
        if self.backend in ("mlx", "openjarvis"):
            body = {"messages": messages, "stream": True, "max_tokens": max_tokens,
                    "temperature": self.temperature,
                    "repetition_penalty": self.repetition_penalty,
                    "repetition_context_size": 64}
            if self.model:
                body["model"] = self.model
            endpoint = "/v1/chat/completions"
        else:
            body = {"model": self.model or "qwen2.5-coder:3b", "messages": messages,
                    "stream": True, "keep_alive": "30m",
                    "options": {"num_predict": max_tokens, "temperature": self.temperature,
                                "repeat_penalty": self.repetition_penalty}}
            endpoint = "/api/chat"
        request = urllib.request.Request(self.url + endpoint, data=json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json"})
        return urllib.request.urlopen(request, timeout=self.timeout)

    def stream(self, user_text: str, now: Optional[datetime] = None) -> Iterator[str]:
        """Stream the answer; the full text is added to the history at the end."""
        answer: List[str] = []
        with self._request(self.messages(user_text, now), self.max_tokens) as response:
            parser = parse_openai_sse if self.backend in ("mlx", "openjarvis") else parse_ollama_ndjson
            for token in parser(response):
                answer.append(token)
                yield token
        # Keep the history in usted, or the model copies its own slips next turn.
        self.remember(user_text, to_usted("".join(answer).strip()))

    def warmup(self) -> None:
        """Load the model and process the system prompt before the first question."""
        with self._request(self.messages("Hola."), 1) as response:
            for _ in response:
                pass

    def available(self) -> bool:
        probe = "/v1/models" if self.backend in ("mlx", "openjarvis") else "/api/tags"
        try:
            with urllib.request.urlopen(self.url + probe, timeout=2):
                return True
        except OSError:
            return False
