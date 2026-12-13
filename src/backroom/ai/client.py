"""Bring-your-own-key chat client for any OpenAI-compatible endpoint (Gemini, OpenRouter, Ollama, OmniRoute)."""

import json
import re
import socket
import urllib.error
import urllib.request

PRESETS = {
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai/",
    "groq": "https://api.groq.com/openai/v1",
    "openrouter": "https://openrouter.ai/api/v1",
    "ollama": "http://localhost:11434/v1",
}


class ProviderError(Exception):
    """The AI provider could not be reached or gave an unusable answer. Never contains the API key."""


class ProviderBusy(ProviderError):
    """The provider is overloaded (HTTP 502/503/529)."""


class ProviderTimeout(ProviderError):
    """Connected (or tried to) but no answer arrived in time."""


class AuthError(ProviderError):
    """The API key was rejected or is malformed."""


class RequestTooLarge(ProviderError):
    """One request is bigger than the provider allows (HTTP 413, e.g. Groq's tokens-per-minute cap)."""

    def __init__(self, message: str, limit: int | None = None, requested: int | None = None):
        super().__init__(message)
        self.limit, self.requested = limit, requested


class QuotaExceeded(ProviderError):
    """The provider's rate limit or daily quota was hit."""

    def __init__(self, message: str, retry_after: int | None = None):
        super().__init__(message)
        self.retry_after = retry_after


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # never follow: a redirect would re-send the Authorization header elsewhere


_opener = urllib.request.build_opener(_NoRedirect)


def _provider_message(raw: bytes) -> str:
    try:
        err = json.loads(raw).get("error")
    except (ValueError, AttributeError):
        return raw[:200].decode("utf-8", "replace")
    if isinstance(err, dict):
        return str(err.get("message", err))
    return str(err)


class ChatClient:
    def __init__(self, base_url: str, api_key: str | None, model: str, timeout: float = 60):
        key = api_key.strip() if api_key else None
        if key and any(ord(c) < 33 for c in key):
            raise AuthError("API key contains spaces or line breaks; paste it again")
        self.base = base_url.rstrip("/")
        self.api_key = key or None
        self.model = model
        self.timeout = timeout

    def _request(self, method: str, path: str, body: dict | None = None) -> bytes:
        headers = {"Content-Type": "application/json", "User-Agent": "TheChalkboard/0.3", "Accept": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, headers=headers, method=method)
        try:
            with _opener.open(req, timeout=self.timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as e:
            msg = _provider_message(e.read())
            if e.code == 429:
                retry = e.headers.get("retry-after")
                raise QuotaExceeded("AI quota reached", int(retry) if retry and retry.isdigit() else None) from None
            if e.code == 413:
                m = re.search(r"Limit (\d+), Requested (\d+)", msg)
                raise RequestTooLarge("Request too large for this model's limit",
                                      *(int(g) for g in m.groups()) if m else ()) from None
            if e.code in (502, 503, 529):
                raise ProviderBusy("The provider is overloaded right now") from None
            if e.code == 403 and ("error code: 10" in msg.lower() or "cloudflare" in msg.lower()):
                raise ProviderError("The provider's firewall blocked this request (not a key problem)") from None
            if e.code in (401, 403) or (e.code == 400 and "api key" in msg.lower()):
                raise AuthError("API key was rejected") from None
            raise ProviderError(f"AI provider error {e.code}: {msg}") from None
        except (TimeoutError, socket.timeout):
            raise ProviderTimeout("The AI provider did not answer in time") from None
        except urllib.error.URLError as e:
            if isinstance(e.reason, (TimeoutError, socket.timeout)):
                raise ProviderTimeout("The AI provider did not answer in time") from None
            raise ProviderError(f"Could not reach the AI provider ({e.reason})") from None
        except OSError as e:
            raise ProviderError(f"Could not reach the AI provider ({e})") from None

    def complete(self, messages: list[dict]) -> str:
        raw = self._request("POST", "/chat/completions", {"model": self.model, "messages": messages})
        try:
            choice = json.loads(raw)["choices"][0]
            content = choice["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError):
            raise ProviderError(f"Unexpected AI provider response: {_provider_message(raw)}") from None
        if not isinstance(content, str):
            raise ProviderError("AI provider returned an empty answer")
        if choice.get("finish_reason") == "length":
            content += "\n\n(The AI ran out of room and this answer was cut off. Ask for a shorter answer or one part of it.)"
        return content

    def list_models(self) -> list[str]:
        """Model ids the key can use (quick: no generation). 'models/' prefixes removed."""
        raw = self._request("GET", "/models")
        try:
            items = json.loads(raw)["data"]
            return [str(m["id"]).removeprefix("models/") for m in items]
        except (ValueError, KeyError, TypeError):
            raise ProviderError(f"Unexpected AI provider response: {_provider_message(raw)}") from None


def export_prompt_bundle(system: str, context: str, question: str) -> str:
    return f"{system}\n\n## Context (JSON)\n{context}\n\n## Question\n{question}\n"
