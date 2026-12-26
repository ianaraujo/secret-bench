import json
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from secret_bench.actions import ActionStage, PassDiscussion, PostMessage, Vote
from secret_bench.agents import Completion, LLMPlayer, PromptContext, ToolCall, public_election_facts
from secret_bench.briefing import voice
from secret_bench.engine import Game
from secret_bench.notebook import Entry, Report, recent
from secret_bench.replay.store import archive_match, connect
from secret_bench.replay.web import create_app
from secret_bench.roles import draw_names
from secret_bench.scripted import PlayerError, Replay, scripted_player

ROOT = Path(__file__).resolve().parents[1]
REPORT = dict(lean="yes", confidence="medium", influence="none", shift="none", read="Seat-private assessment",
              carry="R1 unresolved claim", plan="Test that claim next round")


def voting():
    game = Game(7, seed=42, public_names=draw_names(7, 28), discussion_schedule="open")
    president, = game.acting_seats
    game.apply(president, scripted_player(game.observe(president)))
    speaker, = game.acting_seats
    game.apply(speaker, PostMessage(text="I nominated myself. Vote yes!"))
    while game.stage != ActionStage.VOTING:
        game.apply(game.acting_seats[0], PassDiscussion())
    return game, speaker


class Fake:
    def __init__(self, *calls):
        self.calls = iter(calls)
        self.decisions = []

    def complete(self, decision):
        self.decisions.append(decision)
        name, arguments = next(self.calls)
        return Completion((ToolCall(name, json.dumps(arguments)),))


def test_record_has_no_unrevealed_votes_or_claims():
    game, _ = voting()
    before = public_election_facts(game.observe(2))["record"]
    game.apply(1, Vote(yes=False))
    assert public_election_facts(game.observe(2))["record"] == before
    assert before == [{"round": 1, "nominated_by": game.player_names[game.board.presidential_candidate - 1],
                       "nominee": game.player_names[game.board.chancellor_candidate - 1], "election": "pending"}]
    for seat in game.acting_seats:
        game.apply(seat, Vote(yes=True))
    for _ in range(2):
        seat, = game.acting_seats
        game.apply(seat, scripted_player(game.observe(seat)))
    record, = public_election_facts(game.observe(game.acting_seats[0]))["record"]
    assert record["no"] == [game.player_names[0]] and len(record["yes"]) == 6
    assert record["election"] == "passed" and record["government_policy"] in {"liberal", "fascist"}
    assert "discard" not in json.dumps(record)


def test_interview_is_separate_bounded_and_not_a_ballot():
    game, speaker = voting()
    seat = next(s for s in game.acting_seats if s != speaker)
    view = game.observe(seat)
    good = dict(REPORT, influence=game.player_names[speaker - 1], shift="toward yes")
    provider = Fake(("vote", {"yes": True}), ("record_note", good), ("vote", {"yes": False}))
    notes, logs = [], []
    context = PromptContext.load(ROOT, public_briefing=True, discussion_schedule="open", voice_seed=37)
    action = LLMPlayer(provider, context, 2, logs.append, notebook=notes)(view)
    assert action == Vote(yes=False) and notes[0].report.lean == "yes"
    assert [a.stage for a in logs] == ["interview", "interview", "voting"]
    assert logs[0].error and not logs[1].error
    first, retry, ballot = provider.decisions
    assert retry.retry and not ballot.retry
    assert [t.name for t in first.tools] == ["record_note"]
    assert "legal_actions" not in json.loads(first.observation)["observation"]
    assert [t.name for t in ballot.tools] == ["vote"]
    assert REPORT["read"] in ballot.observation
    assert REPORT["read"] not in context.decision(game.observe(speaker), notebook=notes).observation
    assert REPORT["read"] not in game.board.model_dump_json()
    game.apply(seat, action)
    assert not any(e.kind == "election_revealed" for e in game.board.events)


def test_resume_between_report_and_vote_does_not_reinterview():
    game, _ = voting()
    notes = []
    ctx = PromptContext.load(ROOT)
    with pytest.raises(PlayerError, match="exhausted"):
        LLMPlayer(Fake(("record_note", REPORT), ("record_note", REPORT)), ctx, 1, notebook=notes)(game.observe(1))
    replay = Replay(version=4, player_count=7, seed=42, actions=(), notebook=tuple(notes))
    restored = Replay.model_validate_json(replay.model_dump_json())
    provider = Fake(("vote", {"yes": True}))
    assert LLMPlayer(provider, ctx, notebook=list(restored.notebook))(game.observe(1)).yes
    assert len(provider.decisions) == 1 and REPORT["read"] in provider.decisions[0].observation


def test_notes_have_bounded_history_and_voice_is_reproducible():
    game, _ = voting()
    view = game.observe(1)
    notes = [Entry(seat=seat, round_number=r, report=Report(**REPORT)) for r in range(1, 6) for seat in (1, 2)]
    later = view.model_copy(update={"board": view.board.model_copy(update={"round_number": 4})})
    assert [entry["round_number"] for entry in recent(notes, later)] == [3, 4]
    assert len({voice(37, s) for s in range(1, 11)}) == 10
    game = Game(7, seed=42, discussion_schedule="open")
    game.apply(game.acting_seats[0], scripted_player(game.observe(game.acting_seats[0])))
    current = game.observe(game.acting_seats[0])
    styled = PromptContext.load(ROOT, voice_seed=37, discussion_schedule="open")
    assert json.loads(styled.decision(current).observation)["observation"]["voice"] == voice(37, current.seat)
    assert "voice" not in json.loads(styled.decision(view).observation)["observation"]


def test_archive_does_not_send_notebook_in_match_or_expose_other_seats(tmp_path):
    game = Game(7, seed=42, discussion_schedule="open")
    records = []
    while game.board.round_number < 3:
        seat = game.acting_seats[0]
        action = scripted_player(game.observe(seat))
        records.append(dict(seat=seat, stage=game.stage, round_number=game.board.round_number, action=action))
        game.apply(seat, action)
    notes = [Entry(seat=seat, round_number=r, report=Report(**REPORT)) for r in (1, 2) for seat in (1, 2)]
    replay = Replay(version=4, seed=42, player_count=7, public_names=game.player_names, actions=records, notebook=notes)
    path = tmp_path / "archive.sqlite3"
    files = {"replay.private.json": replay.model_dump_json().encode(),
             "llm-attempts.jsonl": json.dumps({"ledger": True, "public_briefing": True,
                                               "voice_seed": 37, "llm_seats": [1, 2]}).encode()}
    with closing(connect(path)) as db, db:
        mid = archive_match(db, "test", replay, files)
    with TestClient(create_app(path), base_url="http://localhost") as client:
        match = client.get(f"/api/matches/{mid}")
        assert REPORT["read"] not in match.text
        frames = match.json()["frames"]
        tagged = [f["decision"]["record"] for f in frames if f.get("has_note")]
        assert len(tagged) == 4 and all(r["stage"] == "voting" and r["seat"] in (1, 2) for r in tagged)
        result = client.get(f"/api/matches/{mid}/notebook/2?through_round=1")
        assert result.headers["cache-control"] == "no-store"
        assert result.json() == [notes[1].model_dump()]
        assert client.get(f"/api/matches/{mid}/notebook/1?through_round=0").json() == []


def test_no_other_speaker_limits_check_in_to_no_shift():
    game, speaker = voting()
    context = PromptContext.load(ROOT, discussion_schedule="open", public_briefing=True)
    request = context.decision(game.observe(speaker), notebook=[], interview=True)
    fields = request.tools[0].parameters["properties"]
    assert fields["shift"]["enum"] == fields["influence"]["enum"] == ["none"]
    scope = json.loads(request.observation)["observation"]["interview_scope"]
    assert "No other player spoke" in scope


def test_invalid_influence_retries_and_exhausts_without_voting():
    game, _ = voting()
    invalid = dict(REPORT, influence="Nobody here", shift="toward yes")
    provider = Fake(("record_note", invalid), ("record_note", invalid))
    notes, logs = [], []
    player = LLMPlayer(provider, PromptContext.load(ROOT), 2, logs.append, notebook=notes)
    with pytest.raises(PlayerError, match="exhausted 2"):
        player(game.observe(1))
    assert not notes and len(logs) == 2
    assert all(a.stage == "interview" and a.error for a in logs)
