from collections import Counter

import pytest

from secret_bench.roles import (
    FASCIST_CHARACTERS,
    HITLER_CHARACTER,
    LIBERAL_CHARACTERS,
    Role,
    assign_roles,
)


@pytest.mark.parametrize(
    ("count", "liberals", "fascists"),
    [(5, 3, 1), (6, 4, 1), (7, 4, 2), (8, 5, 2), (9, 5, 3), (10, 6, 3)],
)
def test_assignments_follow_the_starting_player_counts(
    count: int, liberals: int, fascists: int
) -> None:
    assignments = assign_roles(count, seed=42)
    assert [assignment.seat for assignment in assignments] == list(range(1, count + 1))
    characters = [assignment.character for assignment in assignments]
    assert len({character.name for character in characters}) == count
    assert Counter(character.role for character in characters) == {
        Role.LIBERAL: liberals,
        Role.FASCIST: fascists,
        Role.HITLER: 1,
    }
    assert HITLER_CHARACTER in characters


def test_full_game_uses_every_character() -> None:
    characters = {assignment.character for assignment in assign_roles(10, seed=42)}
    assert characters == {*LIBERAL_CHARACTERS, *FASCIST_CHARACTERS, HITLER_CHARACTER}


def test_hitlers_seat_varies_by_seed() -> None:
    hitler_seats = {
        assignment.seat
        for seed in range(5)
        for assignment in assign_roles(7, seed=seed)
        if assignment.character.role is Role.HITLER
    }
    assert len(hitler_seats) > 1


@pytest.mark.parametrize("count", [4, 11])
def test_invalid_player_counts(count: int) -> None:
    with pytest.raises(ValueError, match="requires 5–10 players"):
        assign_roles(count, seed=42)
