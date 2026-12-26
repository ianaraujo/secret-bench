"""Claude-compatible Messages API over a reusable HTTP connection."""

from dataclasses import dataclass
import json
from typing import Any, Callable

import httpx

from ..agents import Completion, Decision, ProviderError, ToolCall, Usage
from .claude_cache import cache_prefix

DEFAULT_MODEL = "claude-haiku-5-5"
DEFAULT_MAX_TOKENS = 768
THINKING_MAX_TOKENS = 4096


@dataclass(frozen=True)
class ClaudeCompatible:
    client: httpx.Client
    model: str = DEFAULT_MODEL
    effort: str | None = "low"
    max_tokens: int = DEFAULT_MAX_TOKENS
    prompt_cache: bool = False
    thinking: bool = False
    retry_effort: str | None = None
    strict_discussion: bool = False
    force_discussion_on_final_retry: bool = False
    reserve_request: Callable[[int, int], None] | None = None

    def complete(self, decision: Decision) -> Completion:
        content = [{"type": "text", "text": decision.observation}]
        if decision.retry:
            content.append({"type": "text", "text": "Decide now and submit exactly one current tool call with valid arguments. Do not write a separate answer."})
        effort = (self.retry_effort or self.effort) if decision.retry else self.effort
        force = (self.force_discussion_on_final_retry and decision.final_retry
                 and tuple(tool.name for tool in decision.tools) == ("discuss",))
        payload: dict[str, Any] = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "system": decision.system,
            "messages": [{"role": "user", "content": content}],
            "thinking": {"type": "adaptive" if self.thinking else "disabled"},
            "tools": [{"name": tool.name, "description": tool.description, "input_schema": tool.parameters,
                       **({"strict": True} if self.strict_discussion and tool.name == "discuss" else {})}
                      for tool in decision.tools],
            # Forcing a tool call can suppress thinking. The harness still validates exactly one.
            "tool_choice": {"type": "auto" if self.thinking else "any", "disable_parallel_tool_use": True},
        }
        if force:
            # This asks the model to format a post or pass; it does not choose either for it.
            # Forcing the tool can suppress adaptive thinking, so keep it to the final recovery attempt.
            payload["tool_choice"].update(type="tool", name="discuss")
        if self.prompt_cache:
            cache_prefix(payload, decision)
        if effort is not None:
            payload["output_config"] = {"effort": effort}
        if self.reserve_request is not None:
            self.reserve_request(len(json.dumps(payload).encode()), self.max_tokens)
        try:
            response = self.client.post("messages", headers={"anthropic-version": "2023-06-01"}, json=payload)
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise ProviderError(f"provider HTTP {exc.response.status_code}") from None
        except httpx.RequestError as exc:
            raise ProviderError(f"provider request failed ({type(exc).__name__})") from None
        try:
            data = response.json()
            blocks = data["content"]
            if not isinstance(blocks, list):
                raise ValueError("invalid content")
            calls = tuple(_tool_call(block) for block in blocks if block["type"] == "tool_use")
        except (KeyError, TypeError, ValueError):
            raise ProviderError("invalid Claude Messages response") from None
        reason = data.get("stop_reason")
        stop_reason = reason if isinstance(reason, str) and reason in {
            "end_turn", "max_tokens", "stop_sequence", "tool_use", "pause_turn", "refusal", "model_context_window_exceeded",
        } else None
        return Completion(calls, _usage(data.get("usage")), stop_reason, effort, forced_tool=force)


def _tool_call(block: dict[str, Any]) -> ToolCall:
    name, arguments = block["name"], block["input"]
    if not isinstance(name, str) or not isinstance(arguments, dict):
        raise ValueError("invalid tool use")
    return ToolCall(name, json.dumps(arguments))


def _usage(raw: Any) -> Usage:
    if not isinstance(raw, dict):
        return Usage()

    def count(value: Any) -> int | None:
        return value if type(value) is int and value >= 0 else None

    # Claude reports the uncached input, cache reads and cache writes separately.
    # Keep the shared prompt_tokens metric inclusive; only reads count as cache hits.
    uncached = count(raw.get("input_tokens"))
    reads = count(raw.get("cache_read_input_tokens"))
    writes = count(raw.get("cache_creation_input_tokens"))
    total = None if uncached is None else uncached + (reads or 0) + (writes or 0)
    details = raw.get("output_tokens_details")
    thinking = count(details.get("thinking_tokens")) if isinstance(details, dict) else None
    return Usage(prompt_tokens=total, completion_tokens=count(raw.get("output_tokens")),
                 cached_prompt_tokens=reads, reasoning_tokens=thinking, cache_write_prompt_tokens=writes)
