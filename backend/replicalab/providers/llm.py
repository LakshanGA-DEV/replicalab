"""Optional language model behind one small interface.

Any server with POST {base_url}/chat/completions works, including local ones. With nothing
configured the platform runs on its deterministic extractor alone.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from replicalab.core.config import get_settings
from replicalab.core.errors import Unavailable


@dataclass(frozen=True)
class Completion:
    data: dict[str, Any]
    provider: str
    model: str
    input_tokens: int
    output_tokens: int
    cached_tokens: int
    reported_cost: float | None


class LanguageModel(Protocol):
    def complete_json(self, system: str, user: str, max_tokens: int) -> Completion: ...


class ChatCompletions:
    def __init__(self, client: httpx.Client | None = None) -> None:
        s = get_settings()
        if not s.llm_configured:
            raise Unavailable("No language model is configured.", code="not_configured")
        self.base = s.llm_base_url.rstrip("/")
        self.model = s.llm_model
        key = s.llm_api_key.get_secret_value()
        self._headers = {"Authorization": f"Bearer {key}"} if key else {}
        self._client = client or httpx.Client(timeout=s.llm_timeout_seconds)

    def complete_json(self, system: str, user: str, max_tokens: int = 4000) -> Completion:
        body = {
            "model": self.model,
            "temperature": 0,
            "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        try:
            r = self._client.post(f"{self.base}/chat/completions", json=body, headers=self._headers)
        except httpx.TimeoutException as exc:
            raise Unavailable("The language model did not answer in time.", code="timeout") from exc
        except httpx.HTTPError as exc:
            raise Unavailable("The language model could not be reached.", code="network") from exc
        if r.status_code >= 400:
            raise Unavailable(f"The language model returned HTTP {r.status_code}.")
        try:
            answer = r.json()
            text = answer["choices"][0]["message"]["content"]
            data = json.loads(text)
            if not isinstance(data, dict):
                raise ValueError("not an object")
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise Unavailable(
                "The language model did not return valid JSON.", code="invalid_output"
            ) from exc
        usage = answer.get("usage") or {}
        cost = usage.get("cost")
        return Completion(
            data=data,
            provider=httpx.URL(self.base).host,
            model=str(answer.get("model") or self.model),
            input_tokens=int(usage.get("prompt_tokens") or 0),
            output_tokens=int(usage.get("completion_tokens") or 0),
            cached_tokens=int((usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0),
            reported_cost=float(cost) if isinstance(cost, int | float) else None,
        )
