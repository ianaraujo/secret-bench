from collections import Counter

import pytest

from secret_bench.roles import PUBLIC_NAMES, Role, assign_roles, draw_names


@pytest.mark.parametrize(
    ("count", "liberals", "fascists"),
    [(5, 3, 1), (6, 4, 1), (7, 4, 2), (8, 5, 2), (9, 5, 3), (10, 6, 3)],
)
def test_assignments_follow_the_starting_player_counts(
    count: int, liberals: int, fascists: int
) -> None:
    assignments = assign_roles(count, seed=42)
    assert [assignment.seat for assignment in assignments] == list(range(1, count + 1))
    assert Counter(item.role for item in assignments) == {
        Role.LIBERAL: liberals,
        Role.FASCIST: fascists,
        Role.HITLER: 1,
    }


def test_full_game_uses_every_character() -> None:
    assert len(set(PUBLIC_NAMES)) == 10
    assert set(draw_names(10)) == set(PUBLIC_NAMES)


@pytest.mark.parametrize(
    "count, expected",
    [(5, "fhlll"), (6, "lllfhl"), (7, "lflflhl"), (8, "llhfllfl"),
     (9, "flfflllhl"), (10, "lllhlflflf")],
)
def test_legacy_seed_keeps_same_roles(count, expected):
    assignments = assign_roles(count, seed=42)
    assert "".join(item.role.value[0] for item in assignments) == expected


def test_hitlers_seat_varies_by_seed() -> None:
    hitler_seats = {
        assignment.seat
        for seed in range(5)
        for assignment in assign_roles(7, seed=seed)
        if assignment.role is Role.HITLER
    }
    assert len(hitler_seats) > 1


@pytest.mark.parametrize("count", [4, 11])
def test_invalid_player_counts(count: int) -> None:
    with pytest.raises(ValueError, match="requires 5–10 players"):
        assign_roles(count, seed=42)
