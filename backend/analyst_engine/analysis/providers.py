"""Provider interchange, bounded requests and deterministic scripted tests."""

from __future__ import annotations
import json
import os
import re
import time
from collections import deque
from decimal import Decimal
from typing import Protocol
import httpx
from ..errors import EngineError


class Provider(Protocol):
    name: str
    model: str

    def complete(self, messages: list[dict], json_schema: dict) -> str: ...


class FakeProvider:
    name = "fake"
    model = "scripted"

    def __init__(self, answers):
        self.answers = deque(answers)
        self.sent = []

    def complete(self, messages, json_schema):
        self.sent.append({"messages": messages, "json_schema": json_schema})
        if not self.answers:
            raise EngineError("Fake provider script exhausted.")
        value = self.answers.popleft()
        if isinstance(value, Exception):
            raise value
        return value if isinstance(value, str) else json.dumps(value)


class SecondProviderStub:
    name = "second-provider"
    model = "unconfigured-stub"

    def complete(self, messages, json_schema):
        raise EngineError("Second provider is a swappable stub; configure an implementation first.")


class GeminiProvider:
    name = "gemini"

    def __init__(
        self,
        *,
        model=None,
        timeout=20.0,
        retries=2,
        token_budget=32000,
        max_output_tokens=4096,
        cost_budget=None,
        input_price=None,
        output_price=None,
        client=None,
        sleeper=time.sleep,
    ):
        self.key = os.getenv("GEMINI_API_KEY")
        self.model = model or os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
        if not re.fullmatch(r"[a-zA-Z0-9._-]+", self.model):
            raise EngineError("Invalid Gemini model identifier.")
        if not (
            0 < timeout <= 120 and 0 <= retries <= 4 and token_budget > 0 and max_output_tokens > 0
        ):
            raise EngineError("Invalid provider limits.")
        if cost_budget is not None and (input_price is None or output_price is None):
            raise EngineError(
                "Cost budgets require explicitly configured token prices; no price is assumed."
            )
        self.timeout, self.retries = timeout, retries
        self.remaining, self.output_limit = token_budget, max_output_tokens
        self.cost_remaining = Decimal(str(cost_budget)) if cost_budget is not None else None
        self.input_price = Decimal(str(input_price or 0))
        self.output_price = Decimal(str(output_price or 0))
        if min(self.input_price, self.output_price) < 0 or (
            self.cost_remaining is not None and self.cost_remaining < 0
        ):
            raise EngineError("Budgets and prices must be nonnegative.")
        self.client = client
        self.sleep = sleeper
        self.usage = []

    def complete(self, messages, json_schema):
        if not self.key:
            raise EngineError(
                "GEMINI_API_KEY is missing. Offline tests use FakeProvider; no data was sent."
            )
        # UTF-8 bytes are a deliberately conservative input token bound, including the schema.
        bound = len(json.dumps([messages, json_schema], ensure_ascii=False).encode())
        reserve = bound + self.output_limit
        if reserve > self.remaining:
            raise EngineError("Request exceeds the remaining token budget.")
        maximum_cost = bound * self.input_price + self.output_limit * self.output_price
        if self.cost_remaining is not None and maximum_cost > self.cost_remaining:
            raise EngineError("Request exceeds the remaining configured cost budget.")
        system = "\n".join(m["content"] for m in messages if m["role"] == "system")
        contents = [
            {
                "role": "model" if m["role"] == "assistant" else "user",
                "parts": [{"text": m["content"]}],
            }
            for m in messages
            if m["role"] != "system"
        ]
        payload = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": contents,
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseJsonSchema": json_schema,
                "maxOutputTokens": self.output_limit,
            },
        }
        deadline = time.monotonic() + self.timeout
        # Reserve BEFORE each HTTP attempt: ambiguous timeouts may still have been billed.
        own_client = self.client is None
        client = self.client or httpx.Client()
        try:
            for attempt in range(self.retries + 1):
                if reserve > self.remaining or (
                    self.cost_remaining is not None and maximum_cost > self.cost_remaining
                ):
                    raise EngineError("Retry would exceed the request budget.")
                self.remaining -= reserve
                if self.cost_remaining is not None:
                    self.cost_remaining -= maximum_cost
                remaining_time = deadline - time.monotonic()
                if remaining_time <= 0:
                    raise EngineError("Gemini request timed out; no result was committed.")
                try:
                    response = client.post(
                        f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent",
                        headers={"x-goog-api-key": self.key},
                        json=payload,
                        timeout=remaining_time,
                    )
                except httpx.HTTPError as exc:
                    raise EngineError(
                        "Gemini network or timeout error; retry explicitly. No result was committed."
                    ) from exc
                if response.status_code in (429, 503):
                    delay = min(2**attempt, 8)
                    if attempt == self.retries or time.monotonic() + delay >= deadline:
                        raise EngineError(
                            "Gemini is rate limited or unavailable; retry later. Data is unchanged."
                        )
                    self.sleep(delay)
                    continue
                if response.status_code != 200:
                    # Never include response text: upstream errors may echo keys or sensitive requests.
                    raise EngineError(
                        f"Gemini returned HTTP {response.status_code}; no result was committed."
                    )
                if len(response.content) > 2000000:
                    raise EngineError("Provider response exceeds the output limit.")
                try:
                    value = response.json()
                    usage = value.get("usageMetadata", {})
                    self.usage.append(usage)
                    count = usage.get("totalTokenCount", reserve)
                    if count > reserve:
                        self.remaining -= count - reserve
                        raise EngineError("Provider exceeded its reserved token allowance.")
                    return "".join(
                        p.get("text", "") for p in value["candidates"][0]["content"]["parts"]
                    )
                except EngineError:
                    raise
                except (KeyError, IndexError, TypeError, ValueError, AttributeError) as exc:
                    raise EngineError("Gemini returned an incomplete or invalid response.") from exc
        finally:
            if own_client:
                client.close()


class OpenAICompatibleProvider:
    """Second real provider: any OpenAI-style /chat/completions endpoint with JSON-schema output.

    Configure with OPENAI_API_KEY, OPENAI_MODEL and optionally OPENAI_BASE_URL (default
    https://api.openai.com/v1). The same token budget, bounded retry and no-echo error rules
    as GeminiProvider apply. Offline tests inject a client; no network call is made there.
    """

    name = "openai-compatible"

    def __init__(
        self,
        *,
        model=None,
        base_url=None,
        timeout=20.0,
        retries=2,
        token_budget=32000,
        max_output_tokens=4096,
        client=None,
        sleeper=time.sleep,
    ):
        self.key = os.getenv("OPENAI_API_KEY")
        self.model = model or os.getenv("OPENAI_MODEL", "gpt-4.1-mini")
        if not re.fullmatch(r"[a-zA-Z0-9._:/-]+", self.model):
            raise EngineError("Invalid model identifier.")
        self.base_url = (
            base_url or os.getenv("OPENAI_BASE_URL") or "https://api.openai.com/v1"
        ).rstrip("/")
        if not self.base_url.startswith("https://") and not self.base_url.startswith(
            "http://localhost"
        ):
            raise EngineError("Provider base URL must use HTTPS (or http://localhost).")
        if not (
            0 < timeout <= 120 and 0 <= retries <= 4 and token_budget > 0 and max_output_tokens > 0
        ):
            raise EngineError("Invalid provider limits.")
        self.timeout, self.retries = timeout, retries
        self.remaining, self.output_limit = token_budget, max_output_tokens
        self.client = client
        self.sleep = sleeper
        self.usage = []

    def complete(self, messages, json_schema):
        if not self.key:
            raise EngineError(
                "OPENAI_API_KEY is missing. Offline tests use FakeProvider; no data was sent."
            )
        bound = len(json.dumps([messages, json_schema], ensure_ascii=False).encode())
        reserve = bound + self.output_limit
        if reserve > self.remaining:
            raise EngineError("Request exceeds the remaining token budget.")
        payload = {
            "model": self.model,
            "messages": [{"role": m["role"], "content": m["content"]} for m in messages],
            "max_tokens": self.output_limit,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "engine_response", "schema": json_schema},
            },
        }
        deadline = time.monotonic() + self.timeout
        own_client = self.client is None
        client = self.client or httpx.Client()
        try:
            for attempt in range(self.retries + 1):
                if reserve > self.remaining:
                    raise EngineError("Retry would exceed the request budget.")
                self.remaining -= reserve
                remaining_time = deadline - time.monotonic()
                if remaining_time <= 0:
                    raise EngineError("Provider request timed out; no result was committed.")
                try:
                    response = client.post(
                        f"{self.base_url}/chat/completions",
                        headers={"Authorization": f"Bearer {self.key}"},
                        json=payload,
                        timeout=remaining_time,
                    )
                except httpx.HTTPError as exc:
                    raise EngineError(
                        "Provider network or timeout error; retry explicitly. No result was committed."
                    ) from exc
                if response.status_code in (429, 503):
                    delay = min(2**attempt, 8)
                    if attempt == self.retries or time.monotonic() + delay >= deadline:
                        raise EngineError(
                            "Provider is rate limited or unavailable; retry later. Data is unchanged."
                        )
                    self.sleep(delay)
                    continue
                if response.status_code != 200:
                    # Never include response text: upstream errors may echo keys or requests.
                    raise EngineError(
                        f"Provider returned HTTP {response.status_code}; no result was committed."
                    )
                if len(response.content) > 2000000:
                    raise EngineError("Provider response exceeds the output limit.")
                try:
                    value = response.json()
                    usage = value.get("usage", {})
                    self.usage.append(usage)
                    count = usage.get("total_tokens", reserve)
                    if count > reserve:
                        self.remaining -= count - reserve
                        raise EngineError("Provider exceeded its reserved token allowance.")
                    return value["choices"][0]["message"]["content"] or ""
                except EngineError:
                    raise
                except (KeyError, IndexError, TypeError, ValueError, AttributeError) as exc:
                    raise EngineError(
                        "Provider returned an incomplete or invalid response."
                    ) from exc
        finally:
            if own_client:
                client.close()


def default_provider():
    """Choose the live provider from ANALYST_PROVIDER (gemini by default, or openai)."""
    choice = os.getenv("ANALYST_PROVIDER", "gemini").strip().lower()
    if choice in ("gemini", ""):
        return GeminiProvider()
    if choice in ("openai", "openai-compatible"):
        return OpenAICompatibleProvider()
    raise EngineError("ANALYST_PROVIDER must be 'gemini' or 'openai'.")
