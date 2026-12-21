"""Private character roster and seeded role assignment for game setup."""

from enum import StrEnum
from random import Random

from pydantic import BaseModel, ConfigDict


class Role(StrEnum):
    LIBERAL = "liberal"
    FASCIST = "fascist"
    HITLER = "hitler"


class Character(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    namesake: str
    role: Role


class SeatAssignment(BaseModel):
    model_config = ConfigDict(frozen=True)

    seat: int
    character: Character


# Public table names are positional, not drawn from the secret character roster.
# Keep this order stable for replay version 2.
PUBLIC_NAMES = ("William", "Clara", "Arthur", "Helen", "Oscar", "Alice", "Henry", "Nora", "Hugo", "Rose")


LIBERAL_CHARACTERS = (
    Character(name="Winston", namesake="Winston Churchill", role=Role.LIBERAL),
    Character(name="Eleanor", namesake="Eleanor Roosevelt", role=Role.LIBERAL),
    Character(name="Franklin", namesake="Franklin D. Roosevelt", role=Role.LIBERAL),
    Character(name="John", namesake="John Stuart Mill", role=Role.LIBERAL),
    Character(name="William", namesake="William Ewart Gladstone", role=Role.LIBERAL),
    Character(name="Mary", namesake="Mary Wollstonecraft", role=Role.LIBERAL),
)

FASCIST_CHARACTERS = (
    Character(name="Benito", namesake="Benito Mussolini", role=Role.FASCIST),
    Character(name="Oswald", namesake="Oswald Mosley", role=Role.FASCIST),
    Character(name="Vidkun", namesake="Vidkun Quisling", role=Role.FASCIST),
)

HITLER_CHARACTER = Character(name="Hitler", namesake="Adolf Hitler", role=Role.HITLER)

# Starting player count -> (Liberals, ordinary Fascists)
_ROLE_COUNTS = {5: (3, 1), 6: (4, 1), 7: (4, 2), 8: (5, 2), 9: (5, 3), 10: (6, 3)}


def assign_roles(player_count: int, *, seed: int) -> tuple[SeatAssignment, ...]:
    """Draw the required characters and shuffle them into seats numbered from 1.

    The result is for trusted setup code only. These character names and
    namesakes reveal faction; public table names are independent of assignment.
    """
    if player_count not in _ROLE_COUNTS:
        raise ValueError("Secret Hitler requires 5–10 players")

    liberal_count, fascist_count = _ROLE_COUNTS[player_count]
    rng = Random(seed)
    characters = rng.sample(LIBERAL_CHARACTERS, liberal_count)
    characters.extend(rng.sample(FASCIST_CHARACTERS, fascist_count))
    characters.append(HITLER_CHARACTER)
    rng.shuffle(characters)
    return tuple(
        SeatAssignment(seat=seat, character=character)
        for seat, character in enumerate(characters, start=1)
    )
