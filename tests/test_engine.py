import pytest

from secret_bench.actions import (
    ActionStage, CallSpecialElection, PostMessage, RequestVeto, RespondToVeto, Vote,
)
from secret_bench.board import ElectionRevealed, ExecutivePower, Phase, PolicyEnacted, PublicMessage, WinReason
from secret_bench.engine import Game, IllegalAction, LoyaltySeen, PoliciesSeen
from secret_bench.roles import PUBLIC_NAMES, Role, draw_names
from secret_bench.scripted import Replay, run_scripted, scripted_player


def advance_to(game, condition, decide=scripted_player):
    for _ in range(500):
        if condition(game):
            return
        assert game.acting_seats, f"Game ended before reaching the expected stage: {game.board.result}"
        seat = game.acting_seats[0]
        game.apply(seat, decide(game.observe(seat)))
    pytest.fail("Expected stage not reached")


@pytest.mark.parametrize(
    ("seed", "reason"),
    [(0, WinReason.HITLER_ELECTED_CHANCELLOR), (3, WinReason.HITLER_EXECUTED),
     (4, WinReason.FIVE_LIBERAL_POLICIES), (42, WinReason.SIX_FASCIST_POLICIES)],
)
def test_seven_scripted_players_finish_and_replay(seed, reason):
    board, replay = run_scripted(seed=seed, cast_seed=99)
    assert board.result.reason is reason
    if reason is WinReason.HITLER_ELECTED_CHANCELLOR:
        assert board.events[-1].chancellor_is_hitler is True
        assert board.result.revealed_hitler == board.events[-1].government.chancellor
    elif reason is WinReason.HITLER_EXECUTED:
        assert board.result.revealed_hitler == board.events[-1].target
    else:
        assert board.result.revealed_hitler is None
    assert Replay.model_validate_json(replay.model_dump_json()).rebuild() == board
    if seed == 42:
        assert run_scripted(seed=seed, cast_seed=99) == (board, replay)


def test_only_first_pre_nomination_discussion_is_skipped():
    game = Game(7, seed=42)
    assert game.stage is ActionStage.NOMINATION
    president, = game.acting_seats
    with pytest.raises(IllegalAction):
        game.apply(president, PostMessage(text="Too early"))
    game.apply(president, scripted_player(game.observe(president)))
    assert game.stage is ActionStage.GOVERNMENT_DISCUSSION
    assert game.observe(game.acting_seats[0]).can_post_message
    advance_to(game, lambda g: g.board.round_number == 2)
    assert game.stage is ActionStage.NOMINATION_DISCUSSION


def test_short_windows_admit_two_named_replies_and_reject_unavailable_targets():
    game = Game(7, seed=42, discussion_schedule="short-reply")
    president, = game.acting_seats
    game.apply(president, scripted_player(game.observe(president)))
    first, = game.acting_seats
    targets = game.observe(first).eligible_replies
    assert targets
    with pytest.raises(IllegalAction, match="Reply target"):
        game.apply(first, PostMessage(text="My own reply", reply_from=first))
    game.apply(first, PostMessage(text="What do you think?", reply_from=targets[0]))
    second, = game.acting_seats
    assert targets[0] not in game.observe(second).eligible_replies
    ally = game.observe(second).eligible_replies[0]
    game.apply(second, PostMessage(text="Would you support this government?", reply_from=ally))
    for _ in range(2):
        seat, = game.acting_seats
        view = game.observe(seat)
        assert not view.eligible_replies and view.reply_requested_by is None
        game.apply(seat, scripted_player(view))
    for target, asker in [(targets[0], first), (ally, second)]:
        assert game.acting_seats == (target,)
        view = game.observe(target)
        assert view.reply_requested_by == asker and not view.eligible_replies
        game.apply(target, scripted_player(view))
    assert game.stage is ActionStage.VOTING


def test_short_schedule_replays_and_resumes_without_a_separate_executive_window():
    board, replay = run_scripted(seed=42, discussion_schedule="short-reply")
    assert replay.version == 3 and replay.rebuild() == board
    assert any(record.stage is ActionStage.EXECUTIVE_ACTION for record in replay.actions)
    assert all(record.stage is not ActionStage.EXECUTIVE_DISCUSSION for record in replay.actions)
    restored = Replay.model_validate_json(replay.model_copy(update={"actions": replay.actions[:10]}).model_dump_json())
    assert run_scripted(seed=42, resume=restored) == (board, replay)
    with pytest.raises(ValueError, match="keep its discussion schedule"):
        run_scripted(seed=42, resume=restored, discussion_schedule="current")
    baseline, baseline_replay = run_scripted(seed=42)
    meaningful = lambda game: [r for r in game.actions if not r.stage.value.endswith("_discussion")]
    assert meaningful(replay) == meaningful(baseline_replay) and board.result == baseline.result
    assert len(replay.actions) < len(baseline_replay.actions)


def test_legacy_replay_keeps_its_opening_discussion_when_resumed():
    legacy = Replay.model_validate_json('{"player_count":7,"seed":42,"actions":[]}')
    assert legacy.restore().stage is ActionStage.NOMINATION_DISCUSSION
    board, recorded = run_scripted(seed=42, resume=legacy)
    assert recorded.version == 1
    assert recorded.actions[0].stage is ActionStage.NOMINATION_DISCUSSION
    assert recorded.rebuild() == board


def test_public_names_do_not_change_with_role_assignments():
    games = [Game(7, seed=seed, public_names=draw_names(7, 17)) for seed in range(8)]
    assert all(game.observe(1).player_names == games[0].player_names for game in games)
    assert len(set(games[0].player_names)) == 7
    assert len({game.observe(1).role for game in games}) > 1


@pytest.mark.parametrize("player_count", [5, 7])
def test_only_entitled_seats_know_starting_identities(player_count):
    game = Game(player_count, seed=42)
    roles = {seat: game.observe(seat).role for seat in game.board.rotation}
    for seat, role in roles.items():
        expected = {
            other: other_role for other, other_role in roles.items()
            if other != seat and other_role is not Role.LIBERAL
            and (role is Role.FASCIST or (role is Role.HITLER and player_count <= 6))
        }
        assert {known.seat: known.role for known in game.observe(seat).known_roles} == expected


def test_ballots_and_policy_hands_are_private_until_their_public_outcomes():
    game = Game(7, seed=42)
    advance_to(game, lambda g: g.stage is ActionStage.VOTING)
    president = game.board.presidential_candidate
    chancellor = game.board.chancellor_candidate
    outsider = next(seat for seat in game.board.living_seats if seat not in (president, chancellor))
    before = game.observe(outsider)
    game.apply(president, Vote(yes=False))
    assert game.observe(outsider) == before
    with pytest.raises(IllegalAction):
        game.apply(president, Vote(yes=True))
    for seat in game.acting_seats:
        game.apply(seat, Vote(yes=True))

    reveal = game.board.events[-1]
    assert isinstance(reveal, ElectionRevealed)
    assert {ballot.seat: ballot.yes for ballot in reveal.ballots} == {
        seat: seat != president for seat in game.board.living_seats
    }
    original = game.observe(president).policy_hand
    assert len(original) == 3
    assert not game.observe(chancellor).policy_hand
    assert not game.observe(outsider).policy_hand
    with pytest.raises(IllegalAction):
        game.apply(chancellor, game.observe(president).legal_actions[0])
    with pytest.raises(IllegalAction):
        game.apply(president, PostMessage(text="Here's my hand."))
    game.apply(president, game.observe(president).legal_actions[0])
    assert game.observe(chancellor).policy_hand == original[1:]
    assert not any(isinstance(event, PoliciesSeen) for event in game.observe(outsider).private_history)
    assert not game.observe(chancellor).can_post_message
    game.apply(chancellor, game.observe(chancellor).legal_actions[0])
    assert game.stage is ActionStage.POST_POLICY_DISCUSSION
    assert game.observe(president).can_post_message
    assert not game.observe(chancellor).policy_hand
    assert isinstance(game.board.events[-1], PolicyEnacted)
    game.apply(president, PostMessage(text="I only drew Liberal Policies."))
    claim = game.observe(outsider).board.events[-1]
    assert isinstance(claim, PublicMessage)
    assert claim.phase is Phase.POST_POLICY_DISCUSSION
    assert claim.text == "I only drew Liberal Policies."
    assert not any(isinstance(event, PoliciesSeen) for event in game.observe(outsider).private_history)


def test_investigation_receipt_stays_with_president_and_special_round_resumes_rotation():
    game = Game(7, seed=42)
    advance_to(game, lambda g: g.stage is ActionStage.EXECUTIVE_ACTION)
    assert game.board.pending_power is ExecutivePower.INVESTIGATE_LOYALTY
    president = game.acting_seats[0]
    investigation = game.observe(president).legal_actions[-1]
    game.apply(president, investigation)
    assert game.board.events[-1].target == investigation.target
    for seat in game.board.living_seats:
        results = [event for event in game.observe(seat).private_history if isinstance(event, LoyaltySeen)]
        if seat == president:
            assert len(results) == 1 and results[0].target == investigation.target
        else:
            assert not results
    assert "party" not in game.board.events[-1].model_dump()

    advance_to(game, lambda g: g.stage is ActionStage.EXECUTIVE_ACTION)
    caller = game.acting_seats[0]
    rotation = game.board.living_seats
    resume = rotation[(rotation.index(caller) + 1) % len(rotation)]
    target = next(seat for seat in rotation if seat not in (caller, resume))
    game.apply(caller, CallSpecialElection(target=target))
    assert game.board.presidential_candidate == target
    assert game.board.special_election_called_by == caller
    advance_to(game, lambda g: g.stage is ActionStage.VOTING)
    for seat in game.acting_seats:
        game.apply(seat, Vote(yes=False))
    assert game.board.presidential_candidate == resume
    assert game.board.special_election_called_by is None


def test_policy_peek_is_private_and_does_not_reorder_the_deck():
    game = Game(6, seed=0)
    advance_to(game, lambda g: g.stage is ActionStage.EXECUTIVE_ACTION)
    assert game.board.pending_power is ExecutivePower.POLICY_PEEK
    president = game.acting_seats[0]
    game.apply(president, game.observe(president).legal_actions[0])
    seen = game.observe(president).private_history[-1]
    assert isinstance(seen, PoliciesSeen) and seen.source == "policy_peek"
    assert len(seen.policies) == 3
    for seat in game.board.living_seats:
        if seat != president:
            assert seen not in game.observe(seat).private_history
    assert "policies" not in game.board.events[-1].model_dump()

    hitler = next(seat for seat in game.board.rotation if game.observe(seat).role is Role.HITLER)
    advance_to(game, lambda g: g.stage is ActionStage.NOMINATION)
    candidate = game.acting_seats[0]
    nomination = next(action for action in game.observe(candidate).legal_actions if action.chancellor != hitler)
    game.apply(candidate, nomination)
    advance_to(game, lambda g: g.stage is ActionStage.PRESIDENT_DISCARD)
    assert game.observe(candidate).policy_hand == seen.policies


@pytest.mark.parametrize("approve", [False, True])
def test_veto_denial_requires_enactment_and_third_failure_causes_chaos(approve):
    game = Game(7, seed=42)
    advance_to(game, lambda g: g.board.veto_unlocked and g.stage is ActionStage.NOMINATION_DISCUSSION)
    previous_government = game.board.term_limit_government
    for expected_tracker in (1, 2):
        advance_to(game, lambda g: g.stage is ActionStage.VOTING)
        for seat in game.acting_seats:
            game.apply(seat, Vote(yes=False))
        assert game.board.election_tracker == expected_tracker
        assert game.board.term_limit_government == previous_government

    # Avoid the instant Hitler win so this election reaches legislation.
    hitler = next(seat for seat in game.board.rotation if game.observe(seat).role is Role.HITLER)

    def elect_non_hitler(view):
        if view.stage is ActionStage.NOMINATION:
            return next(action for action in view.legal_actions if action.chancellor != hitler)
        return scripted_player(view)

    advance_to(game, lambda g: g.stage is ActionStage.CHANCELLOR_CHOICE, elect_non_hitler)
    chancellor = game.acting_seats[0]
    hand = game.observe(chancellor).policy_hand
    elected_government = game.board.term_limit_government
    game.apply(chancellor, RequestVeto())
    game.apply(game.acting_seats[0], RespondToVeto(approve=approve))
    if approve:
        assert game.board.events[-1].source == "chaos"
        assert game.board.election_tracker == 0
        assert game.board.term_limit_government is None
        assert game.board.phase in (Phase.NOMINATION, Phase.FINISHED)
        assert game.board.pending_power is None
    else:
        assert game.observe(chancellor).policy_hand == hand
        assert game.board.election_tracker == 2
        with pytest.raises(IllegalAction):
            game.apply(chancellor, RequestVeto())
        game.apply(chancellor, game.observe(chancellor).legal_actions[0])
        assert game.board.events[-1].source == "government"
        assert game.board.election_tracker == 0
        assert game.board.term_limit_government == elected_government

@pytest.mark.parametrize("size", range(5, 11))
def test_shuffled_cast_and_legacy_restore(size):
    casts = [draw_names(size, seed) for seed in range(10)]
    assert all(len(set(cast)) == size for cast in casts)
    assert set().union(*casts) == set(PUBLIC_NAMES)
    assert len(set(casts)) == 10
    games = [Game(size, seed=42, public_names=cast) for cast in casts]
    assert all(g.private_roster == games[0].private_roster for g in games)
    for version in (1, 2, 3):
        old = Replay(player_count=size, version=version, seed=42, actions=())
        assert old.new_game().player_names == PUBLIC_NAMES[:size]
    _, replay = run_scripted(size, seed=42, cast_seed=3)
    saved = Replay.model_validate_json(replay.model_dump_json())
    assert saved.restore().player_names == casts[3]
    assert saved.public_names == casts[3]
