"""Deterministic model-facing facts and independently assigned rhetorical styles."""

from random import Random

from .actions import ActionStage
from .board import ChancellorNominated, ElectionRevealed, ExecutiveActionTaken, PolicyEnacted, VetoResolved
from .engine import Observation


# Style only: no loyalty, risk preference, target or preferred game action.
VOICES = (
    "Dry and understated. Let a pointed contrast speak for itself.",
    "Speak in short, blunt phrases. Lead with the point, not a preamble.",
    "Warm and conversational. Address one person as if across the table.",
    "Precise and plainspoken. When citing an incident, anchor it to a round.",
    "Use vivid everyday language and the occasional wry aside. No stock catchphrases.",
    "Measured and diplomatic. Phrase disagreements as a distinction rather than a speech.",
    "Think in concrete hypotheticals. A short if–then can make your point.",
    "Informal and direct. Use contractions and natural fragments.",
    "Use a crisp question or a one-line rejoinder when it fits.",
    "Use quiet, matter-of-fact language. Avoid slogans and flourishes.",
)


def voice(seed: int, seat: int) -> str:
    return Random(seed).sample(VOICES, len(VOICES))[seat - 1]


def table_check(view: Observation) -> str:
    """Short, present-tense boundary between quoted claims and the decision."""
    board = view.board
    president = view.player_names[board.presidential_candidate - 1]
    player = view.player_names[view.seat - 1]
    limited = ", ".join(view.player_names[s - 1] for s in board.term_limited_seats) or "nobody"
    parts = [f"You are {player}. R{board.round_number}. Tracker {board.election_tracker}/3; "
             f"{3 - board.election_tracker} more advances until chaos. Term-limited for Chancellor: {limited}."]
    if view.stage in (ActionStage.VOTING, ActionStage.GOVERNMENT_DISCUSSION):
        assert board.chancellor_candidate is not None
        candidate = view.player_names[board.chancellor_candidate - 1]
        parts.append(f"{president} alone nominated {candidate}. {candidate} did not nominate anyone this round. "
                     "The pair cannot be changed before the vote. No cards dealt yet.")
    elif view.stage in (ActionStage.NOMINATION, ActionStage.NOMINATION_DISCUSSION):
        parts.append(f"Only {president} can nominate. Nobody is nominated yet.")
    if view.can_post_message:
        parts.append("Check claims: when enacting, two Fascists mean there is NO Liberal to enact; "
                     "two Liberals mean there is NO Fascist to enact. Only a mixed pair gives a policy choice.")
    if view.stage is ActionStage.VOTING:
        parts.append("Anyone may lobby, but self-nomination is impossible. Check votes against the record. "
                     "Term limits and the tracker in old notes are historical, not current.")
    return " ".join(parts)


def public_record(view: Observation) -> list[dict]:
    """Build solely from public events through this decision, never private ballots or chat."""
    names = view.player_names
    rows = {}
    for event in view.board.events:
        if isinstance(event, ChancellorNominated):
            rows[event.round_number] = {
                "round": event.round_number,
                "nominated_by": names[event.government.president - 1],
                "nominee": names[event.government.chancellor - 1],
                "election": "pending",
            }
        elif isinstance(event, ElectionRevealed):
            row = rows[event.round_number]
            row["election"] = "passed" if event.elected else "failed"
            row["yes"] = [names[b.seat - 1] for b in event.ballots if b.yes]
            row["no"] = [names[b.seat - 1] for b in event.ballots if not b.yes]
            if event.chancellor_is_hitler is False:
                row["publicly_not_hitler"] = names[event.government.chancellor - 1]
        elif isinstance(event, PolicyEnacted):
            key = "chaos_policy" if event.source == "chaos" else "government_policy"
            rows[event.round_number][key] = event.policy.value
        elif isinstance(event, VetoResolved):
            rows[event.round_number]["veto"] = "accepted" if event.approved else "denied"
        elif isinstance(event, ExecutiveActionTaken):
            row = rows[event.round_number]
            row["power"] = event.power.value
            if event.target is not None:
                row["power_target"] = names[event.target - 1]
    return list(rows.values())
