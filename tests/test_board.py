import pytest
from pydantic import ValidationError

from secret_bench.board import Board, ElectionRevealed, Government, RevealedBallot


def test_board_rejects_private_fields_at_the_root_and_in_public_events():
    with pytest.raises(ValidationError) as error:
        Board.model_validate({
            "rotation": (1, 2, 3, 4, 5, 6, 7),
            "presidential_candidate": 1,
            "seed": 42,
            "pending_ballots": {1: False},
            "events": [{
                "kind": "executive_action", "round_number": 1, "power": "investigate_loyalty",
                "president": 1, "target": 2, "party": "fascist",
            }],
        })
    assert {item["loc"][-1] for item in error.value.errors()} == {"seed", "pending_ballots", "party"}
    assert all(item["type"] == "extra_forbidden" for item in error.value.errors())


def test_board_rejects_partial_ballot_reveals():
    incomplete = ElectionRevealed(
        round_number=1,
        government=Government(president=1, chancellor=2),
        ballots=tuple(RevealedBallot(seat=i, yes=True) for i in range(1, 6)),
    )
    with pytest.raises(ValidationError, match="complete set"):
        Board(rotation=(1, 2, 3, 4, 5, 6), presidential_candidate=1, events=(incomplete,))
