import json
from pathlib import Path

import httpx
import pytest

from secret_bench.actions import ActionStage, PassDiscussion, PostMessage
from secret_bench.adapters.claude import ClaudeCompatible
from secret_bench.agents import Attempt, Completion, PromptContext, ToolCall, Usage, parse_action
from secret_bench.costs import MatchCosts, official_pricing
from secret_bench.engine import Game
from secret_bench.notebook import Entry, Report
from secret_bench.scripted import PlayerError, scripted_player

ROOT = Path(__file__).resolve().parents[1]
OPUS = "claude-opus-5-6"


def capture(decisions):
    payloads = []

    def respond(request):
        payloads.append(json.loads(request.content))
        return httpx.Response(200, json={"content": [], "usage": {}})

    with httpx.Client(transport=httpx.MockTransport(respond), base_url="https://api.anthropic.com/v1") as client:
        provider = ClaudeCompatible(client, model=OPUS, prompt_cache=True, strict_discussion=True,
                                    thinking=True, effort="medium", max_tokens=8192)
        for decision in decisions:
            provider.complete(decision)
    return payloads


def debate():
    game = Game(7, seed=42, discussion_schedule="open")
    president, = game.acting_seats
    game.apply(president, scripted_player(game.observe(president)))
    return game, PromptContext.load(ROOT, discussion_schedule="open", public_briefing=True, voice_seed=37)


def test_dynamic_speaker_names_do_not_fragment_cache_or_change_game_choices():
    game, context = debate()
    seat, = game.acting_seats
    view = game.observe(seat)
    first = context.decision(view)
    game.apply(seat, PostMessage(text="First claim"))
    second = context.decision(game.observe(game.acting_seats[0]))
    game.apply(game.acting_seats[0], PostMessage(text="Second claim"))
    third = context.decision(game.observe(game.acting_seats[0]))
    a, b, c = capture([first, second, third])
    assert a["tools"] == b["tools"] == c["tools"]
    assert a["system"] == b["system"] == c["system"]
    assert a["tools"][0]["strict"]
    assert a["messages"][0]["content"][0] == b["messages"][0]["content"][0]
    assert b["messages"][0]["content"][1]["text"] == c["messages"][0]["content"][1]["text"]
    assert "Second claim" not in json.dumps(b)
    tail = json.loads(a["messages"][0]["content"][-1]["text"])["observation"]
    assert tail["allowed_arguments"]["reply_from"] == first.tools[0].parameters["properties"]["reply_from"]["enum"]
    assert view.player_names[seat - 1] not in tail["allowed_arguments"]["reply_from"]
    invalid = json.dumps({"text": "Me?", "reply_from": view.player_names[seat - 1]})
    with pytest.raises(ValueError):
        parse_action(Completion((ToolCall("discuss", invalid),)), view, first.tools)


@pytest.mark.parametrize("interview", [False, True])
def test_ballot_prefix_is_identical_across_seats_and_excludes_private_material(interview):
    game, context = debate()
    while game.stage != ActionStage.VOTING:
        game.apply(game.acting_seats[0], PassDiscussion())
    private = Entry(seat=1, round_number=1, report=Report(lean="no", confidence="low", influence="none",
                    shift="none", read="PRIVATE READ", carry="PRIVATE CLAIM", plan="PRIVATE PLAN"))
    a, b = capture([context.decision(game.observe(i), notebook=[private], interview=interview) for i in (1, 2)])
    assert a["system"] == b["system"] and a["tools"] == b["tools"]
    public, role, seat = a["messages"][0]["content"]
    assert public == b["messages"][0]["content"][0] and public["cache_control"] == {"type": "ephemeral"}
    assert "cache_control" not in role and "cache_control" not in seat
    assert "PRIVATE PLAN" in seat["text"] and "PRIVATE PLAN" not in json.dumps(b)
    assert not ({"private_history", "role", "known_roles", "policy_hand", "table_check"} & set(json.loads(public["text"])))
    assert a["thinking"] == {"type": "adaptive"} and a["output_config"] == {"effort": "medium"}


def test_reserve_blocks_unaffordable_requests_and_retains_unreported_usage():
    pricing = official_pricing("api.anthropic.com", "claude", OPUS)
    assert pricing.estimate(Usage(prompt_tokens=3000, cached_prompt_tokens=1000, cache_write_prompt_tokens=1000,
                                  completion_tokens=500, reasoning_tokens=200)) == pytest.approx(0.0192)
    costs = MatchCosts(pricing, 0.35)
    costs.reserve_opus(10_000, 8192)
    costs.add(Attempt(1, 1, "voting", 1, 200, "timeout", Usage()))
    assert costs.unreported_reserve > 0
    with pytest.raises(PlayerError, match="Not enough budget"):
        costs.reserve_opus(10_000, 8192)
