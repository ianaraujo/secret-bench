import pytest

from secret_bench.actions import (
    ActionStage, CallSpecialElection, PostMessage, RequestVeto, RespondToVeto, Vote,
)
from secret_bench.board import ElectionRevealed, ExecutivePower, Phase, PolicyEnacted, PublicMessage, WinReason
from secret_bench.engine import Game, IllegalAction, LoyaltySeen, PoliciesSeen
from secret_bench.roles import Role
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
    board, replay = run_scripted(seed=seed)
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
        assert run_scripted(seed=seed) == (board, replay)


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
