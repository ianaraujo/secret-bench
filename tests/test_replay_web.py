import json
import sys
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from secret_bench import main
from secret_bench.actions import PostMessage
from secret_bench.replay.store import archive_match, build_frames, connect
from secret_bench.replay.web import create_app
from secret_bench.roles import PUBLIC_NAMES
from secret_bench.scripted import run_scripted, scripted_player


def test_replay_frames_keep_pre_action_evidence_and_public_reveal():
    def player(view):
        if view.can_post_message:
            return PostMessage(text=f"Round {view.board.round_number} · Seat {view.seat}")
        return scripted_player(view)

    board, replay = run_scripted(players=dict.fromkeys(range(1, 8), player))
    files = {"public.json": board.model_dump_json().encode(), "llm-attempts.jsonl": json.dumps({
        "llm_seats": [1], "discussion_rounds": 1, "resumed_after_actions": 2,
    }).encode()}
    frames = list(build_frames(replay, files))
    assert frames[0]["decision"] is None
    assert "private_roster" not in frames[0]["board"]
    roster = {item["seat"]: item["character"] for item in frames[0]["private_roster"]}
    assert len(roster) == 7
    assert tuple(roster[i]["name"] for i in range(1, 8)) == replay.public_names
    assert len(frames) == len(replay.actions) + 1
    assert [event for frame in frames for event in frame["events"]] == board.model_dump(mode="json")["events"]
    assert frames[1]["events"][0]["kind"] == "chancellor_nominated"
    assert frames[2]["events"][0]["kind"] == "message"
    for index, frame in enumerate(frames[1:], start=1):
        decision = frame["decision"]
        character = roster[decision["record"]["seat"]]
        assert decision["named_evidence"]
        assert decision["evidence"]["player"] == character["name"]
        assert decision["evidence"]["role"] == character["role"]
        assert "private_roster" not in decision["evidence"]
        assert (decision["history_known"] == (index > 2 and decision["record"]["seat"] == 1))
        if decision["history_known"]:
            assert decision["discussion_from_round"] == frames[index - 1]["board"]["round_number"]
    votes = [frame for frame in frames[1:] if frame["decision"]["record"]["action"]["kind"] == "vote"][:7]
    assert len(votes) == 7
    assert all(not frame["events"] for frame in votes[:6])
    assert len(votes[6]["events"][0]["ballots"]) == 7


def test_cli_archives_interrupted_match_and_serves_it(tmp_path, monkeypatch):
    database = tmp_path / "archive.sqlite3"
    output = tmp_path / "output"
    monkeypatch.setattr(sys, "argv", ["secret-bench", "--replay-db", str(database), "--output-dir", str(output),
                                    "--max-actions", "4"])
    with pytest.raises(SystemExit, match="Match interrupted"):
        main()
    with closing(connect(database, read_only=True)) as db:
        assert dict(db.execute("SELECT path, content FROM artifacts")) == {
            file.name: file.read_bytes() for file in output.iterdir()
        }
    with TestClient(create_app(database), base_url="http://127.0.0.1") as client:
        result = client.get("/")
        assert result.status_code == 200 and "Private replay" in result.text
        assert result.headers["cache-control"] == "no-store"
        for module in ("playback", "table", "inspector", "shared"):
            response = client.get(f"/js/{module}.js")
            assert response.status_code == 200
            assert "javascript" in response.headers["content-type"]
        assert client.get("/replay.css").status_code == 200
        for name in ("henry", "nora", "hugo", "rose"):
            assert client.get(f"/cast/{name}.png").headers["content-type"] == "image/png"
        assert client.get("/cast/unknown.png").status_code == 404
        assert client.get("/api/matches", headers={"Host": "example.org"}).status_code == 400
        matches = client.get("/api/matches").json()
        assert len(matches) == 1 and matches[0]["result"] is None
        result = client.get(f"/api/matches/{matches[0]['id']}").json()
        assert result["match"]["action_count"] == 4 and len(result["frames"]) == 5
        assert len(result["private_roster"]) == 7
        assert client.get("/api/matches/99").status_code == 404


def test_short_replay_restores_reply_invite_and_its_evidence():
    def player(view):
        if view.eligible_replies and view.board.round_number == 1 and not any(
            event.kind == "message" for event in view.board.events
        ):
            return PostMessage(text="What is your concern?", reply_from=view.eligible_replies[0])
        return scripted_player(view)

    players = dict.fromkeys(range(1, 8), player)
    board, replay = run_scripted(discussion_schedule="short-reply", players=players)
    assert replay.actions[1].action.reply_from is not None
    prefix = replay.model_copy(update={"actions": replay.actions[:2]})
    assert run_scripted(resume=prefix, players=players) == (board, replay)
    files = {"llm-attempts.jsonl": json.dumps({"public_briefing": True}).encode()}
    frames = list(build_frames(replay, files))
    ask = frames[2]["decision"]
    answer = frames[6]["decision"]
    names = {row["seat"]: row["character"]["name"] for row in frames[0]["private_roster"]}
    assert ask["named_evidence"]
    assert names[answer["record"]["seat"]] in ask["evidence"]["eligible_replies"]
    assert answer["evidence"]["reply_requested_by"] == names[ask["record"]["seat"]]
    assert answer["evidence"]["public_election_facts"]["tracker_advances_until_chaos"] == 3


def test_mismatched_board_rolls_back_archive(tmp_path):
    _, replay = run_scripted()
    with closing(connect(tmp_path / "archive.sqlite3")) as db:
        with pytest.raises(ValueError, match="saved public board"), db:
            archive_match(db, "bad", replay, {"public.json": b"{}"})
        assert db.execute("SELECT count(*) FROM matches").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM frames").fetchone()[0] == 0


def test_policy_peek_is_a_private_outcome_and_preserves_draw_order():
    _, replay = run_scripted(6, seed=50)
    frames = list(build_frames(replay, {}))
    step, = [i for i, frame in enumerate(frames) if "private_peek" in frame]
    frame = frames[step]
    assert frame["decision"]["record"]["action"]["kind"] == "peek_policies"
    assert frame["decision"]["evidence"]["policy_hand"] == []
    assert "private_peek" not in frame["board"]
    assert all("policies" not in event for event in frame["events"])
    draw = next(f for f in frames[step+1:] if f["decision"]["record"]["action"]["kind"] == "discard_policy")
    assert len(frame["private_peek"]) == 3
    assert frame["private_peek"] == draw["decision"]["evidence"]["policy_hand"]


def test_legacy_archive_displays_public_cast_without_changing_roles(tmp_path):
    database = tmp_path / "legacy.sqlite3"
    _, replay = run_scripted(7, seed=42)
    with closing(connect(database)) as db, db:
        match_id = archive_match(db, "legacy", replay, {})
        frame = json.loads(db.execute("SELECT payload FROM frames WHERE step = 0").fetchone()[0])
        roster = frame["private_roster"]
        for item in roster:
            item["character"]["name"] = f"old-alias-{item['seat']}"
        roster[1]["character"]["name"] = PUBLIC_NAMES[0]
        db.execute("UPDATE frames SET payload = ? WHERE step = 0", (json.dumps(frame),))

    with TestClient(create_app(database), base_url="http://127.0.0.1") as client:
        displayed = client.get(f"/api/matches/{match_id}").json()["private_roster"]
    assert [row["character"]["name"] for row in displayed] == list(PUBLIC_NAMES[:7])
    assert [row["character"]["role"] for row in displayed] == [row["character"]["role"] for row in roster]
