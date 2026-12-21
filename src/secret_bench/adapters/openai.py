"""OpenAI-compatible Chat Completions over a reusable HTTP connection."""

from dataclasses import asdict, dataclass
from hashlib import sha256
from typing import Any

import httpx

from ..agents import Completion, Decision, ProviderError, ToolCall, Usage


@dataclass(frozen=True)
class OpenAICompatible:
    client: httpx.Client
    model: str
    reasoning_effort: str | None = None
    max_completion_tokens: int | None = None
    prompt_cache: bool = False

    def complete(self, decision: Decision) -> Completion:
        messages = [
            {"role": "system", "content": decision.system},
            {"role": "user", "content": decision.observation},
        ]
        if decision.retry:
            messages.append({"role": "user", "content": "Submit exactly one current tool call with valid arguments."})
        # Default tool selection (auto) is more portable than required/strict mode.
        # The player still rejects zero calls, multiple calls, and illegal actions.
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "tools": [{"type": "function", "function": asdict(tool)} for tool in decision.tools],
        }
        if self.prompt_cache:
            # Route the same stable prefix together; exact prefix matching still controls cache hits.
            payload["prompt_cache_key"] = "secret-bench-" + sha256(decision.system.encode()).hexdigest()[:32]
        if self.reasoning_effort is not None:
            payload["reasoning_effort"] = self.reasoning_effort
        if self.max_completion_tokens is not None:
            payload["max_completion_tokens"] = self.max_completion_tokens
        try:
            response = self.client.post("chat/completions", json=payload)
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise ProviderError(f"provider HTTP {exc.response.status_code}") from None
        except httpx.RequestError as exc:
            raise ProviderError(f"provider request failed ({type(exc).__name__})") from None
        try:
            data = response.json()
            message = data["choices"][0]["message"]
            calls = tuple(_tool_call(item) for item in (message.get("tool_calls") or ()))
        except (AttributeError, IndexError, KeyError, TypeError, ValueError):
            raise ProviderError("invalid Chat Completions response") from None
        return Completion(calls, _usage(data.get("usage")))


def _tool_call(item: Any) -> ToolCall:
    name, arguments = item["function"]["name"], item["function"]["arguments"]
    if item.get("type") != "function" or not isinstance(name, str) or not isinstance(arguments, str):
        raise ValueError("invalid function call")
    return ToolCall(name, arguments)


def _usage(raw: Any) -> Usage:
    if not isinstance(raw, dict):
        return Usage()
    details = raw.get("prompt_tokens_details")
    cached = _token_count(details.get("cached_tokens")) if isinstance(details, dict) else None
    if cached is None:
        cached = _token_count(raw.get("prompt_cache_hit_tokens"))
    completion = raw.get("completion_tokens_details")
    reasoning = _token_count(completion.get("reasoning_tokens")) if isinstance(completion, dict) else None
    return Usage(_token_count(raw.get("prompt_tokens")), _token_count(raw.get("completion_tokens")), cached, reasoning)


def _token_count(value: Any) -> int | None:
    return value if type(value) is int and value >= 0 else None
