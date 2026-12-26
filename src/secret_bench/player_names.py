"""Render engine references as public player names at the model boundary."""

from typing import Any

# Only these structured fields hold player references. Counts, policy indices,
# and free-text claims are deliberately not interpreted or rewritten.
PLAYER_FIELDS = frozenset({
    "seat", "president", "chancellor", "presidential_candidate", "chancellor_candidate",
    "special_election_called_by", "revealed_hitler", "author", "target", "reply_from", "reply_requested_by", "next_president",
})
PLAYER_LIST_FIELDS = frozenset({
    "rotation", "living_seats", "term_limited_seats", "eligible_replies", "eligible_nominees", "remaining_speakers",
})
FIELD_LABELS = {"seat": "player", "living_seats": "living_players", "term_limited_seats": "term_limited_players"}


def named_references(data: Any, names: tuple[str, ...]) -> Any:
    if isinstance(data, list):
        return [named_references(value, names) for value in data]
    if not isinstance(data, dict):
        return data
    result = {}
    for field, value in data.items():
        if field in PLAYER_FIELDS:
            label = names[value - 1] if value is not None else None
        elif field in PLAYER_LIST_FIELDS:
            label = [names[player - 1] for player in value]
        else:
            label = named_references(value, names)
        result[FIELD_LABELS.get(field, field)] = label
    return result
