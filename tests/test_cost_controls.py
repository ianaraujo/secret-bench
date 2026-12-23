import json
import sys
from pathlib import Path

import httpx
import pytest

from secret_bench import main
from secret_bench.agents import LLMPlayer, PromptContext
from secret_bench.board import PublicMessage
from secret_bench.engine import Game, PoliciesSeen
from secret_bench.player_names import named_references
from secret_bench.scripted import Replay, run_scripted

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("style", ["original", "grounded"])
def test_compact_history_keeps_all_structured_events_and_private_view(style):
    _, replay = run_scripted(seed=42)
    game = Game(7, seed=42)
    for step in replay.actions:
        if step.round_number >= 5:
            break
        game.apply(step.seat, step.action)
    view = game.observe(game.acting_seats[0])
    full = PromptContext.load(ROOT, style=style).decision(view)
    compact = PromptContext.load(ROOT, style=style, discussion_rounds=2).decision(view)
    assert compact.discussion_from_round == 4
    assert compact.omitted_public_messages > 0
    assert full.tools == compact.tools

    def observation(decision):
        data = json.loads(decision.observation)
        return data.get("observation", data)

    complete = observation(full)
    expected = [named_references(event.model_dump(mode="json"), view.player_names) for event in view.board.events
                if not isinstance(event, PublicMessage) or event.round_number >= 4]
    assert len(complete["board"]["events"]) - len(expected) == compact.omitted_public_messages
    complete["board"]["events"] = expected
    assert observation(compact) == complete


def test_forced_policy_peek_bypasses_provider_but_records_private_result():
    _, replay = run_scripted(5, seed=0)
    game = Game(5, seed=0)
    for step in replay.actions:
        if step.action.kind == "peek_policies":
            break
        game.apply(step.seat, step.action)
    else:
        pytest.fail("No forced peek in fixture")

    class UnusedProvider:
        def complete(self, decision):
            pytest.fail("Forced action called provider")

    events = []
    player = LLMPlayer(UnusedProvider(), PromptContext.load(ROOT), log_forced=events.append)
    action = player(game.observe(step.seat))
    assert action == step.action
    assert len(events) == 1 and events[0].action_kind == "peek_policies"
    game.apply(step.seat, action)
    peek = game.observe(step.seat).private_history[-1]
    assert isinstance(peek, PoliciesSeen) and peek.source == "policy_peek" and len(peek.policies) == 3
    assert all(peek not in game.observe(seat).private_history for seat in game.board.rotation if seat != step.seat)


@pytest.mark.parametrize("provider", ["openai", "claude"])
@pytest.mark.parametrize("legal", [False, True])
def test_cost_limit_blocks_next_request_and_preserves_accepted_action(monkeypatch, tmp_path, provider, legal):
    calls = []

    def handle(request):
        calls.append(request)
        assert len(calls) == 1
        payload = json.loads(request.content)
        if provider == "openai":
            assert payload["prompt_cache_key"].startswith("secret-bench-")
            target = payload["tools"][0]["function"]["parameters"]["properties"]["chancellor"]["enum"][0]
            tool = {"type": "function", "function": {"name": "nominate", "arguments": json.dumps({"chancellor": target})}}
            return httpx.Response(200, json={
                "choices": [{"message": {"tool_calls": [tool] if legal else []}}],
                "usage": {"prompt_tokens": 5000, "completion_tokens": 20,
                          "prompt_tokens_details": {"cached_tokens": 1000}},
            })
        assert payload["system"][0]["cache_control"] == {"type": "ephemeral"}
        target = payload["tools"][0]["input_schema"]["properties"]["chancellor"]["enum"][0]
        return httpx.Response(200, json={
            "content": [{"type": "tool_use", "name": "nominate", "input": {"chancellor": target}}] if legal else [],
            "usage": {"input_tokens": 3000, "cache_creation_input_tokens": 1000,
                      "cache_read_input_tokens": 1000, "output_tokens": 20},
        })

    client = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: client(transport=httpx.MockTransport(handle), **kwargs))
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.delenv("OPENAI_BASE_URL", raising=False)
    monkeypatch.delenv("ANTHROPIC_BASE_URL", raising=False)
    model = "claude-haiku-5-5" if provider == "claude" else "gpt-5.4-nano"
    monkeypatch.setattr(sys, "argv", ["secret-bench", "--provider", provider, "--model", model,
                                     "--all-llm", "--prompt-cache", "--max-cost-usd", "0.0001",
                                     "--output-dir", str(tmp_path), "--context-dir", str(ROOT)])
    with pytest.raises(SystemExit, match="Estimated provider cost reached"):
        main()
    replay = Replay.model_validate_json((tmp_path / "replay.private.json").read_text())
    assert len(replay.actions) == int(legal)
    assert replay.restore().board.result is None
    summary = json.loads((tmp_path / "llm-cost.json").read_text())
    total = summary["total"]
    assert total["calls"] == 1 and total["failed_calls"] == int(not legal)
    assert total["estimated_cost_usd"] == pytest.approx(0.000445 if provider == "claude" else 0.000845)
    assert summary["by_stage"]["nomination"] == total
    assert summary["retries"]["calls"] == 0


def test_mixed_claude_models_route_and_price_each_seat(monkeypatch, tmp_path):
    requests = []

    def handle(request):
        payload = json.loads(request.content)
        player = json.loads(payload["messages"][0]["content"][0]["text"])["decision_facts"]["your_name"]
        requests.append((player, payload["model"]))
        tool, = payload["tools"]
        assert tool["name"] == ("nominate" if len(requests) == 1 else "discuss")
        args = {"chancellor": tool["input_schema"]["properties"]["chancellor"]["enum"][0]} if len(requests) == 1 else {"text": ""}
        return httpx.Response(200, json={"content": [{"type": "tool_use", "name": tool["name"], "input": args}],
                                         "usage": {"input_tokens": 5000, "output_tokens": 20}})

    client = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: client(transport=httpx.MockTransport(handle), **kwargs))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.delenv("ANTHROPIC_BASE_URL", raising=False)
    monkeypatch.setattr(sys, "argv", ["secret-bench", "--provider", "claude", "--model", "claude-haiku-5-5",
                                     "--all-llm", "--seat-model", "1=claude-sonnet-4-6", "--max-actions", "8",
                                     "--max-cost-usd", "1",
                                     "--output-dir", str(tmp_path), "--context-dir", str(ROOT)])
    with pytest.raises(SystemExit, match="did not finish within 8 actions"):
        main()
    assert dict(requests) == {player: "claude-sonnet-4-6" if index == 0 else "claude-haiku-5-5"
                              for index, player in enumerate(json.loads((tmp_path / "replay.private.json").read_text())["public_names"])}
    report = json.loads((tmp_path / "llm-cost.json").read_text())
    assert report["by_seat"]["1"]["estimated_cost_usd"] == pytest.approx(0.0153)
    assert report["by_seat"]["2"]["estimated_cost_usd"] == pytest.approx(0.00051)
    assert report["total"]["estimated_cost_usd"] == pytest.approx(0.0153 + 7 * 0.00051)
