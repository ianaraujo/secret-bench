"""Public cast and seeded role assignment for game setup."""

from enum import StrEnum
from random import Random

from pydantic import BaseModel, ConfigDict


class Role(StrEnum):
    LIBERAL = "liberal"
    FASCIST = "fascist"
    HITLER = "hitler"


class SeatAssignment(BaseModel):
    model_config = ConfigDict(frozen=True)

    seat: int
    role: Role


# Preserve order for legacy replays.
PUBLIC_NAMES = ("William", "Clara", "Arthur", "Helen", "Oscar", "Alice", "Henry", "Nora", "Hugo", "Rose")


def draw_names(player_count: int, cast_seed: int | None = None) -> tuple[str, ...]:
    """Sample without replacement using randomness independent of the hidden game seed."""
    if player_count not in _ROLE_COUNTS:
        raise ValueError("Secret Hitler requires 5–10 players")
    return tuple(Random(cast_seed).sample(PUBLIC_NAMES, player_count))


# Starting player count -> (Liberals, ordinary Fascists)
_ROLE_COUNTS = {5: (3, 1), 6: (4, 1), 7: (4, 2), 8: (5, 2), 9: (5, 3), 10: (6, 3)}


def assign_roles(player_count: int, *, seed: int) -> tuple[SeatAssignment, ...]:
    """Assign private roles independently of the public cast."""
    if player_count not in _ROLE_COUNTS:
        raise ValueError("Secret Hitler requires 5–10 players")

    liberal_count, fascist_count = _ROLE_COUNTS[player_count]
    rng = Random(seed)
    # Preserve the original pool sizes and draws so saved seeds replay identically.
    roles = rng.sample([Role.LIBERAL] * 6, liberal_count)
    roles.extend(rng.sample([Role.FASCIST] * 3, fascist_count))
    roles.append(Role.HITLER)
    rng.shuffle(roles)
    return tuple(SeatAssignment(seat=seat, role=role) for seat, role in enumerate(roles, 1))
