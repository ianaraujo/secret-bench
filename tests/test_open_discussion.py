import json
from pathlib import Path

import pytest

from secret_bench.actions import ActionStage as Stage, Nominate, PassDiscussion, PostMessage, Vote
from secret_bench.agents import PromptContext
from secret_bench.engine import Game, IllegalAction
from secret_bench.replay.store import build_frames
from secret_bench.scripted import Replay, scripted_player


def advance(game, stage):
    for _ in range(200):
        if game.stage == stage:
            return
        seat = game.acting_seats[0]
        game.apply(seat, scripted_player(game.observe(seat)))
    pytest.fail(f"Didn't reach {stage}")


def test_priority_moves_waiting_turn_and_limits_extra_turns():
    game = Game(7, seed=42, discussion_schedule="open")
    advance(game, Stage.GOVERNMENT_DISCUSSION)
    first, = game.acting_seats
    rest = game.observe(first).remaining_speakers
    last = rest[-1]
    with pytest.raises(IllegalAction):
        game.apply(first, PostMessage(text="Self?", reply_from=first))
    game.apply(first, PostMessage(text="What changed?", reply_from=last))
    assert game.board.events[-1].reply_from == last
    assert game.acting_seats == (last,)
    assert game.observe(last).reply_requested_by == first
    assert game.observe(last).remaining_speakers == rest[:-1]
    with pytest.raises(IllegalAction):
        game.apply(last, PostMessage(text="And you?", reply_from=first))
    game.apply(last, PassDiscussion())
    for asker, target in zip(rest[:2], (first, last)):
        game.apply(asker, PostMessage(text="Answer?", reply_from=target))
        assert game.acting_seats == (target,)
        assert game.observe(target).reply_requested_by == asker
        game.apply(target, PassDiscussion())
        assert target not in game.observe(game.acting_seats[0]).eligible_replies
    assert set(game.observe(rest[2]).eligible_replies) == set(rest[3:-1])
    with pytest.raises(IllegalAction):
        game.apply(rest[2], PostMessage(text="Third extra?", reply_from=rest[0]))
    for seat in rest[2:-1]:
        game.apply(seat, PassDiscussion())
    assert game.stage == Stage.VOTING
    assert not game.observe(first).can_post_message


def test_final_question_resume_live_context_and_rejection():
    replay = Replay(version=4, seed=42, player_count=7, actions=())
    game = replay.new_game()
    records = []

    def apply(action):
        seat, = game.acting_seats
        records.append(dict(round_number=1, stage=game.stage, seat=seat, action=action))
        game.apply(seat, action)

    apply(scripted_player(game.observe(game.acting_seats[0])))
    first, = game.acting_seats
    for _ in range(6):
        apply(PassDiscussion())
    asker, = game.acting_seats
    apply(PostMessage(text="Why?", reply_from=first))
    prefix = Replay.model_validate({**replay.model_dump(), "actions": records})
    restored = prefix.restore()
    last_frame = list(build_frames(prefix, {}))[-1]
    assert last_frame["events"][0]["reply_from"] == first
    assert game.player_names[first - 1] in last_frame["decision"]["evidence"]["eligible_replies"]
    view = restored.observe(first)
    assert view == game.observe(first) and view.reply_requested_by == asker
    context = PromptContext.load(Path(__file__).resolve().parents[1], discussion_schedule="open")
    data = json.loads(context.decision(view).observation)["observation"]
    assert data["live_discussion"][0]["reply_from"] == view.player_names[first - 1]
    assert data["reply_requested_by"] == view.player_names[asker - 1]
    assert not any(e["kind"] == "message" for e in data["board"]["events"])
    restored.apply(first, PassDiscussion())
    for seat in restored.acting_seats:
        restored.apply(seat, Vote(yes=False))
    assert restored.stage == Stage.NOMINATION_DISCUSSION
    assert restored.acting_seats == (first % 7 + 1,)


def test_merged_preview_matches_actual_nomination_and_power_reopens_floor():
    game = Game(7, seed=42, discussion_schedule="open")
    advance(game, Stage.POST_POLICY_DISCUSSION)
    view = game.observe(game.acting_seats[0])
    assert view.next_president and view.eligible_nominees
    context = PromptContext.load(Path(__file__).resolve().parents[1], discussion_schedule="open")
    visible = json.loads(context.decision(view).observation)["observation"]
    assert visible["next_president"] == view.player_names[view.next_president - 1]
    assert visible["eligible_nominees"] == [view.player_names[i - 1] for i in view.eligible_nominees]
    assert visible["remaining_speakers"] == [view.player_names[i - 1] for i in view.remaining_speakers]
    assert visible["live_discussion"] == []
    for seat in (view.seat, *view.remaining_speakers):
        game.apply(seat, PassDiscussion())
    assert game.stage == Stage.NOMINATION
    assert game.acting_seats == (view.next_president,)
    assert game.observe(view.next_president).legal_actions == tuple(Nominate(chancellor=i) for i in view.eligible_nominees)
    while True:
        advance(game, Stage.POST_POLICY_DISCUSSION)
        if game.board.pending_power:
            break
        advance(game, Stage.NOMINATION)
    before = game.observe(game.acting_seats[0])
    assert before.next_president is None and not before.eligible_nominees
    for seat in (before.seat, *before.remaining_speakers):
        game.apply(seat, PassDiscussion())
    assert game.stage == Stage.EXECUTIVE_ACTION
    seat, = game.acting_seats
    game.apply(seat, scripted_player(game.observe(seat)))
    assert game.stage == Stage.NOMINATION_DISCUSSION
    assert game.observe(game.acting_seats[0]).next_president is None
