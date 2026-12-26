"""Seat-private, pre-ballot self-reports. These are beliefs, not engine events."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .board import Phase, PublicMessage, RoundNumber, SeatId
from .engine import Observation

Line = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=360)]


class Report(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    lean: Literal["yes", "no", "undecided"]
    confidence: Literal["low", "medium", "high"]
    influence: str
    shift: Literal["toward yes", "toward no", "none"]
    read: Line
    carry: Line
    plan: Line


class Entry(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    seat: SeatId
    round_number: RoundNumber
    report: Report


def speakers(view: Observation) -> list[str]:
    return list(dict.fromkeys(
        view.player_names[e.author - 1] for e in view.board.events
        if isinstance(e, PublicMessage) and e.round_number == view.board.round_number
        and e.phase is Phase.VOTING and e.author != view.seat
    ))


def interview_schema(view: Observation) -> dict:
    fields = Report.model_json_schema()["properties"]
    eligible = speakers(view)
    fields["influence"]["enum"] = ["none", *eligible]
    if not eligible:
        fields["shift"]["enum"] = ["none"]
    for key, description in {
        "influence": "Whose intervention in this slate debate most changed your lean? Use none if unchanged.",
        "shift": "Reported effect on your lean, or none if unchanged.",
        "read": "One specific trust or risk assessment. Distinguish a claim from an observed fact.",
        "carry": "One unresolved claim, promise or suspicion worth remembering. Name the source and round. No board recap.",
        "plan": "One intended move or contingency for your team, including a bluff to maintain if applicable.",
    }.items():
        fields[key]["description"] = description
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


def parse_report(arguments: str, view: Observation) -> Report:
    try:
        report = Report.model_validate_json(arguments)
    except ValueError:
        raise ValueError("invalid interview fields") from None
    if report.influence not in ("none", *speakers(view)) or (report.influence == "none") != (report.shift == "none"):
        raise ValueError("inconsistent interview influence")
    return report


def recent(entries: list[Entry], view: Observation) -> list[dict]:
    own = [entry for entry in entries if entry.seat == view.seat and entry.round_number <= view.board.round_number]
    return [entry.model_dump(mode="json", exclude={"seat"}) for entry in own[-2:]]
