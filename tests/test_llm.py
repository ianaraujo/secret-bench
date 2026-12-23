import json
import sys
from pathlib import Path

import httpx
import pytest

from secret_bench import main
from secret_bench.actions import PostMessage
from secret_bench.agents import Completion, PromptContext, ToolCall, legal_tools, parse_action, public_election_facts
from secret_bench.board import Board, ElectionRevealed
from secret_bench.engine import Game, Observation
from secret_bench.player_names import FIELD_LABELS, PLAYER_FIELDS, PLAYER_LIST_FIELDS, named_references
from secret_bench.scripted import Replay, run_scripted, scripted_player

ROOT = Path(__file__).resolve().parents[1]


def model_view(content: str) -> Observation:
    payload = json.loads(content)
    data = payload.get("observation", payload)
    data.pop("discussion_format", None)
    names = tuple(data["board"]["rotation"])
    originals = {label: field for field, label in FIELD_LABELS.items()}

    def numbered(value):
        if isinstance(value, list):
            return [numbered(item) for item in value]
        if not isinstance(value, dict):
            return value
        result = {}
        for label, item in value.items():
            field = originals.get(label, label)
            if field in PLAYER_FIELDS:
                result[field] = names.index(item) + 1 if item is not None else None
            elif field in PLAYER_LIST_FIELDS:
                result[field] = [names.index(player) + 1 for player in item]
            else:
                result[field] = numbered(item)
        return result

    data = numbered(data)
    data["player_names"] = names
    for field in Board.model_computed_fields:
        del data["board"][field]
    for event in data["board"]["events"]:
        if event["kind"] == "election_revealed":
            for field in ElectionRevealed.model_computed_fields:
                del event[field]
    return Observation.model_validate(data)


def tool_reply(action, names):
    if action.kind in {"post_message", "pass_discussion"}:
        return "discuss", {"text": getattr(action, "text", "")}
    return action.kind, named_references(action.model_dump(mode="json", exclude={"kind"}), names)


def test_tools_follow_concrete_choices_and_hide_posting_after_discussion():
    game = Game(7, seed=42)
    president = game.acting_seats[0]
    view = game.observe(president)
    assert not legal_tools(game.observe(president % 7 + 1))
    tools = legal_tools(view)
    assert [tool.name for tool in tools] == ["nominate"]
    assert tools[0].parameters["properties"]["chancellor"] == {
        "type": "string", "enum": [view.player_names[action.chancellor - 1] for action in view.legal_actions],
    }
    with pytest.raises(ValueError, match="not legal"):
        parse_action(Completion((ToolCall("nominate", json.dumps({"chancellor": view.player_names[president - 1]})),)),
                     view, tools)
    with pytest.raises(ValueError, match="not available"):
        parse_action(Completion((ToolCall("discuss", '{"text":"not now"}'),)), view, tools)
    with pytest.raises(ValueError, match="invalid tool arguments"):
        parse_action(Completion((ToolCall("nominate", '{"chancellor":2}'),)), view, tools)
    chosen = view.legal_actions[0]
    name, args = tool_reply(chosen, view.player_names)
    assert parse_action(Completion((ToolCall(name, json.dumps(args)),)), view, tools) == chosen


def test_discuss_maps_to_existing_engine_actions():
    game = Game(7, seed=42)
    president = game.acting_seats[0]
    game.apply(president, scripted_player(game.observe(president)))
    view = game.observe(game.acting_seats[0])
    single = legal_tools(view)
    assert [tool.name for tool in single] == ["discuss"]
    assert "The board prints the author" in single[0].parameters["properties"]["text"]["description"]
    decision = PromptContext.load(ROOT).decision(view)
    assert "Do not copy old posts' formatting" in json.loads(decision.observation)["observation"]["discussion_format"]
    for arguments, kind in [(' {"text":""}', "pass_discussion"), ('{"text":"Elect William"}', "post_message"),
                            ('{"text":"You asked my role: I am a Liberal."}', "post_message")]:
        assert parse_action(Completion((ToolCall("discuss", arguments),)), view, single).kind == kind
    for arguments in ['{"text":null}', '{}', '{"text":"", "vote":true}']:
        with pytest.raises(ValueError, match="invalid tool arguments"):
            parse_action(Completion((ToolCall("discuss", arguments),)), view, single)
    while view.can_post_message:
        game.apply(view.seat, scripted_player(view))
        view = game.observe(game.acting_seats[0])
    with pytest.raises(ValueError, match="invalid tool arguments"):
        parse_action(Completion((ToolCall("discuss", '{"text":""}'),)), view, single)


@pytest.mark.parametrize("style", ["original", "grounded"])
def test_context_matches_view_and_only_its_role_briefing(style):
    game = Game(7, seed=42)
    context = PromptContext.load(ROOT, style=style)
    for seat in game.board.rotation:
        view = game.observe(seat)
        decision = context.decision(view)
        assert decision.system.endswith(context.briefings[view.role])
        assert all(briefing not in decision.system for role, briefing in context.briefings.items() if role != view.role)
        assert decision.system.startswith(context.shared)
        assert "The message board adds your name automatically" in decision.system
        assert "you may still make a truthful or false claim" in decision.system
        assert model_view(decision.observation) == view
        payload = json.loads(decision.observation)
        assert "seed" not in payload.get("observation", payload)
        if style == "grounded":
            assert "influence the table's next decision in your team's favor" in decision.system
            assert "Pass when you have nothing useful to add" in decision.system
            for stage in ("nomination_discussion", "government_discussion", "post_policy_discussion",
                          "executive_discussion"):
                assert f"- `{stage}`:" in decision.system
            assert payload["decision_facts"] == {
                "your_name": view.player_names[seat - 1], "round": 1, "stage": view.stage,
                "presidential_candidate": view.player_names[view.board.presidential_candidate - 1],
                "chancellor_candidate": None, "liberal_policies": 0, "fascist_policies": 0,
                "veto_unlocked": False,
            }
        else:
            assert "# Public discussion goals" not in decision.system
            assert "decision_facts" not in payload


@pytest.mark.parametrize("exhaust", [False, True])
def test_cli_one_llm_seat_with_compatible_endpoint(monkeypatch, tmp_path, capsys, exhaust):
    requests = []

    def handle(request):
        payload = json.loads(request.content)
        requests.append(payload)
        assert request.url == "https://example.test/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer test-key"
        assert request.extensions["timeout"]["read"] == 240.0
        assert payload["model"] == "test/model"
        assert payload["reasoning_effort"] == "low"
        assert payload["max_completion_tokens"] == 768
        system, observation, *_ = payload["messages"]
        assert system == requests[0]["messages"][0]
        view = model_view(observation["content"])
        assert view.seat == 1
        assert {entry["function"]["name"] for entry in payload["tools"]} == {tool.name for tool in legal_tools(view)}
        if len(requests) == 2:
            events = [json.loads(line) for line in (tmp_path / "public-events.jsonl").read_text().splitlines()]
            event = next(entry for entry in events if entry["kind"] == "message")
            assert (event["kind"], event["author"], event["text"]) == ("message", 1, "First post")
            return httpx.Response(503, text="untrusted provider response")
        usage = {"prompt_tokens": 2200, "completion_tokens": 9,
                 "prompt_tokens_details": {"cached_tokens": 2048 if len(requests) > 1 else 0},
                 "completion_tokens_details": {"reasoning_tokens": 4}}
        if len(requests) == 3 or (exhaust and len(requests) > 1):
            return httpx.Response(200, json={"choices": [{"message": {"content": "no tool"}}], "usage": usage})
        action = PostMessage(text="First post") if len(requests) == 1 else scripted_player(view)
        name, arguments = tool_reply(action, view.player_names)
        tool_call = {"type": "function", "function": {"name": name, "arguments": json.dumps(arguments)}}
        return httpx.Response(200, json={"choices": [{"message": {"tool_calls": [tool_call]}}], "usage": usage})

    client = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: client(transport=httpx.MockTransport(handle), **kwargs))
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://example.test/v1")
    monkeypatch.setattr(sys, "argv", ["secret-bench", "--provider", "openai", "--llm-seat", "1", "--model", "test/model",
                                     "--output-dir", str(tmp_path), "--context-dir", str(ROOT),
                                     "--request-timeout", "240", "--reasoning-effort", "low",
                                     "--max-completion-tokens", "768"])
    if exhaust:
        with pytest.raises(SystemExit, match="exhausted 3 attempts"):
            main()
        assert len(requests) == 4
    else:
        main()
    log = (tmp_path / "llm-attempts.jsonl").read_text()
    _, *attempts = [json.loads(line) for line in log.splitlines()]
    assert [item["attempt"] for item in attempts[:4]] == [1, 1, 2, 3]
    assert attempts[1]["error"] == "provider HTTP 503"
    assert attempts[2]["error"] == "expected exactly one tool call"
    assert attempts[2]["usage"]["cached_prompt_tokens"] == 2048
    assert attempts[2]["usage"]["reasoning_tokens"] == 4
    assert requests[1]["messages"] == requests[2]["messages"][:2] == requests[3]["messages"][:2]
    assert "untrusted provider response" not in log
    assert "Cached prompt tokens:" in capsys.readouterr().out
    public = json.loads((tmp_path / "public.json").read_text())
    stream = [json.loads(line) for line in (tmp_path / "public-events.jsonl").read_text().splitlines()]
    assert stream == public["events"]
    replay = Replay.model_validate_json((tmp_path / "replay.private.json").read_text())
    if exhaust:
        assert public["result"] is None
        assert replay.actions
    else:
        assert replay.rebuild().model_dump(mode="json") == public
        assert len([step for step in replay.actions if step.seat == 1]) == len(attempts) - 2


@pytest.mark.parametrize("provider", ["openai", "claude"])
@pytest.mark.parametrize("all_llm", [False, True])
def test_lineup_requests_match_each_seats_exact_view(monkeypatch, tmp_path, all_llm, provider):
    seats = list(range(1, 8)) if all_llm else [1, 3, 4]
    flags = ["--all-llm"] if all_llm else [part for seat in seats for part in ("--llm-seat", str(seat))]
    _, replay = run_scripted(seed=42, cast_seed=17)
    game = replay.new_game()
    expected = []
    for step in replay.actions:
        if step.seat in seats:
            expected.append((game.observe(step.seat), step.action))
        game.apply(step.seat, step.action)
    views = iter(expected)
    context = PromptContext.load(ROOT)

    def handle(request):
        view, action = next(views)
        payload = json.loads(request.content)
        decision = context.decision(view)
        name, arguments = tool_reply(action, view.player_names)
        if provider == "claude":
            assert request.url == "https://api.anthropic.com/v1/messages"
            assert request.headers["x-api-key"] == "test-claude-key"
            assert request.headers["anthropic-version"] == "2023-06-01"
            assert "authorization" not in request.headers
            assert payload == {
                "model": "claude-haiku-5-5", "max_tokens": 768,
                "system": decision.system,
                "messages": [{"role": "user", "content": [{"type": "text", "text": decision.observation}]}],
                "tools": [{"name": tool.name, "description": tool.description, "input_schema": tool.parameters}
                          for tool in decision.tools],
                "tool_choice": {"type": "any", "disable_parallel_tool_use": True},
                "thinking": {"type": "disabled"}, "output_config": {"effort": "low"},
            }
            return httpx.Response(200, json={"content": [{"type": "tool_use", "name": name,
                "input": arguments}], "usage": {
                    "input_tokens": 20, "cache_read_input_tokens": 100, "cache_creation_input_tokens": 10,
                    "output_tokens": 4,
                }})
        assert payload["messages"] == [
            {"role": "system", "content": decision.system},
            {"role": "user", "content": decision.observation},
        ]
        assert "reasoning_effort" not in payload
        assert "max_completion_tokens" not in payload
        call = {"type": "function", "function": {"name": name, "arguments": json.dumps(arguments)}}
        return httpx.Response(200, json={"choices": [{"message": {"tool_calls": [call]}}]})

    client = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: client(transport=httpx.MockTransport(handle), **kwargs))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-claude-key")
    monkeypatch.setenv("OPENAI_API_KEY", "different-key")
    monkeypatch.delenv("ANTHROPIC_MODEL", raising=False)
    monkeypatch.delenv("ANTHROPIC_BASE_URL", raising=False)
    monkeypatch.setenv("OPENAI_MODEL", "test/model")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://example.test/v1")
    provider_flags = [] if provider == "claude" else ["--provider", "openai"]
    monkeypatch.setattr(sys, "argv", ["secret-bench", "--cast-seed", "17", *flags, *provider_flags, "--full-history",
                                     "--output-dir", str(tmp_path), "--context-dir", str(ROOT)])
    main()
    assert next(views, None) is None
    metadata, *calls = [json.loads(line) for line in (tmp_path / "llm-attempts.jsonl").read_text().splitlines()]
    assert metadata["llm_seats"] == seats
    assert metadata["provider"] == provider
    if provider == "claude":
        assert metadata["reasoning_effort"] == "low" and metadata["thinking_disabled"] is True
        assert calls[0]["usage"] == {"prompt_tokens": 130, "cached_prompt_tokens": 100,
                                    "completion_tokens": 4, "reasoning_tokens": None,
                                    "cache_write_prompt_tokens": 10}
    assert [call["seat"] for call in calls] == [view.seat for view, _ in expected]
    assert Replay.model_validate_json((tmp_path / "replay.private.json").read_text()) == replay


def test_short_discussion_tool_uses_public_name_and_verified_facts():
    game = Game(7, seed=42, discussion_schedule="short-reply")
    president, = game.acting_seats
    nomination = scripted_player(game.observe(president))
    game.apply(president, nomination)
    view = game.observe(game.acting_seats[0])
    context = PromptContext.load(ROOT, discussion_schedule="short-reply", public_briefing=True)
    decision = context.decision(view)
    assert "Short reply windows" in decision.system
    tool, = decision.tools
    names = [view.player_names[i - 1] for i in view.eligible_replies]
    assert tool.parameters["properties"]["reply_from"]["enum"] == names
    assert tool.parameters["required"] == ["text"]
    proposal = {"text": f"{names[0]}, why vote yes?", "reply_from": names[0]}
    assert parse_action(Completion((ToolCall("discuss", json.dumps(proposal)),)), view, decision.tools) == PostMessage(
        text=proposal["text"], reply_from=view.eligible_replies[0])
    for patch in ({"reply_from": view.player_names[view.seat - 1]}, {"text": ""}, {"reply_from": None}):
        with pytest.raises(ValueError, match="invalid tool arguments"):
            parse_action(Completion((ToolCall("discuss", json.dumps(proposal | patch)),)), view, decision.tools)
    assert public_election_facts(view) == json.loads(decision.observation)["observation"]["public_election_facts"]
    assert not public_election_facts(view)["living_confirmed_not_hitler"]
    assert view.player_names[president - 1] not in public_election_facts(view)["eligible_chancellors"]


@pytest.mark.parametrize("force_last", [False, True])
def test_claude_retries_at_low_effort_and_logs_stop_reason(monkeypatch, tmp_path, force_last):
    payloads = []

    def handle(request):
        payload = json.loads(request.content)
        payloads.append(payload)
        assert payload["thinking"] == {"type": "adaptive"}
        tool, = payload["tools"]
        output = {"usage": {"input_tokens": 3, "output_tokens": 4}}
        if tool["name"] == "nominate":
            name = tool["input_schema"]["properties"]["chancellor"]["enum"][0]
            arguments = {"chancellor": name}
        else:
            assert tool["strict"] is True
            arguments = {"text": ""}
        if len(payloads) == 2 or (force_last and len(payloads) == 3):
            return httpx.Response(200, json=output | {"content": [], "stop_reason": "max_tokens"})
        return httpx.Response(200, json=output | {"content": [
            {"type": "tool_use", "name": tool["name"], "input": arguments},
        ], "stop_reason": "tool_use"})

    client = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kw: client(transport=httpx.MockTransport(handle), **kw))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.delenv("ANTHROPIC_BASE_URL", raising=False)
    monkeypatch.setattr(sys, "argv", ["secret-bench", "--all-llm", "--thinking", "--reasoning-effort", "medium",
                                     "--retry-low-effort", "--strict-discussion", "--max-actions", "3",
                                     "--output-dir", str(tmp_path), "--context-dir", str(ROOT),
                                     *(["--force-discussion-on-final-retry"] if force_last else [])])
    with pytest.raises(SystemExit, match="did not finish within 3 actions"):
        main()
    header, *rows = map(json.loads, (tmp_path / "llm-attempts.jsonl").read_text().splitlines())
    assert header["retry_reasoning_effort"] == "low"
    efforts = ["medium", "medium", "low"] + (["low"] if force_last else []) + ["medium"]
    assert [p["output_config"]["effort"] for p in payloads] == efforts
    assert [r["reasoning_effort"] for r in rows] == efforts
    assert [r["stop_reason"] for r in rows] == ["tool_use"] + ["max_tokens"] * (1 + force_last) + ["tool_use"] * 2
    assert [r["attempt"] for r in rows] == [1, 1, 2] + ([3] if force_last else []) + [1]
    assert [p["tool_choice"]["type"] for p in payloads] == ["auto"] * 3 + (["tool"] if force_last else []) + ["auto"]
    assert [r["forced_tool"] for r in rows] == [False] * 3 + ([True] if force_last else []) + [False]
    assert all(p["thinking"] == {"type": "adaptive"} for p in payloads)


def test_claude_adaptive_thinking_logs_usage_without_recording_content(monkeypatch, tmp_path):
    def handle(request):
        payload = json.loads(request.content)
        assert payload["thinking"] == {"type": "adaptive"}
        assert payload["tool_choice"] == {"type": "auto", "disable_parallel_tool_use": True}
        assert payload["output_config"] == {"effort": "medium"}
        assert payload["max_tokens"] == 4096
        name = payload["tools"][0]["input_schema"]["properties"]["chancellor"]["enum"][0]
        return httpx.Response(200, json={"content": [
            {"type": "thinking", "thinking": "private contents must not be logged"},
            {"type": "tool_use", "name": "nominate", "input": {"chancellor": name}},
        ], "usage": {"input_tokens": 1000, "output_tokens": 200,
                     "output_tokens_details": {"thinking_tokens": 150}}})

    client = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kw: client(transport=httpx.MockTransport(handle), **kw))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.delenv("ANTHROPIC_BASE_URL", raising=False)
    monkeypatch.setattr(sys, "argv", ["secret-bench", "--model", "claude-haiku-5-5", "--all-llm", "--thinking",
                                     "--max-actions", "1", "--output-dir", str(tmp_path),
                                     "--context-dir", str(ROOT)])
    with pytest.raises(SystemExit, match="did not finish within 1 actions"):
        main()
    log = (tmp_path / "llm-attempts.jsonl").read_text()
    assert "private contents" not in log
    header, attempt = map(json.loads, log.splitlines())
    assert header["thinking_disabled"] is False
    assert attempt["usage"]["reasoning_tokens"] == 150
    totals = json.loads((tmp_path / "llm-cost.json").read_text())["total"]
    assert totals["output_tokens"] == 200 and totals["reasoning_tokens"] == 150
    assert totals["calls_with_reasoning_breakdown"] == 1
    assert totals["estimated_cost_usd"] == pytest.approx(0.0002)


def test_action_limit_keeps_partial_public_stream_and_replay(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "argv", ["secret-bench", "--cast-seed", "17", "--max-actions", "8", "--output-dir", str(tmp_path)])
    with pytest.raises(SystemExit, match="did not finish within 8 actions"):
        main()
    replay = Replay.model_validate_json((tmp_path / "replay.private.json").read_text())
    board = json.loads((tmp_path / "public.json").read_text())
    events = [json.loads(line) for line in (tmp_path / "public-events.jsonl").read_text().splitlines()]
    assert len(replay.actions) == 8
    assert board["result"] is None
    assert events == board["events"] and events[0]["kind"] == "chancellor_nominated"

    resumed = tmp_path / "resumed"
    monkeypatch.setattr(sys, "argv", ["secret-bench", "--resume", str(tmp_path / "replay.private.json"),
                                     "--output-dir", str(resumed)])
    main()
    expected_board, expected_replay = run_scripted(seed=42, cast_seed=17)
    assert Replay.model_validate_json((resumed / "replay.private.json").read_text()) == expected_replay
    resumed_events = [json.loads(line) for line in (resumed / "public-events.jsonl").read_text().splitlines()]
    assert resumed_events == expected_board.model_dump(mode="json")["events"]
    assert resumed_events[:len(events)] == events
