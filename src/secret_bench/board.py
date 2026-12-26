"""Public snapshots and events. Never serialize the engine's private state here."""

from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, computed_field, model_validator

SeatId = Annotated[int, Field(strict=True, ge=1, le=10)]
RoundNumber = Annotated[int, Field(strict=True, ge=1)]


class Phase(StrEnum):
    NOMINATION = "nomination"
    VOTING = "voting"
    LEGISLATIVE = "legislative"
    POST_POLICY_DISCUSSION = "post_policy_discussion"
    EXECUTIVE = "executive"
    FINISHED = "finished"


class Policy(StrEnum):
    LIBERAL = "liberal"
    FASCIST = "fascist"


class ExecutivePower(StrEnum):
    INVESTIGATE_LOYALTY = "investigate_loyalty"
    CALL_SPECIAL_ELECTION = "call_special_election"
    POLICY_PEEK = "policy_peek"
    EXECUTION = "execution"


class WinReason(StrEnum):
    FIVE_LIBERAL_POLICIES = "five_liberal_policies"
    SIX_FASCIST_POLICIES = "six_fascist_policies"
    HITLER_ELECTED_CHANCELLOR = "hitler_elected_chancellor"
    HITLER_EXECUTED = "hitler_executed"


class PublicModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Government(PublicModel):
    president: SeatId
    chancellor: SeatId

    @model_validator(mode="after")
    def distinct_officeholders(self) -> Self:
        if self.president == self.chancellor:
            raise ValueError("The President and Chancellor must be different seats")
        return self


class PublicEvent(PublicModel):
    round_number: RoundNumber


class PublicMessage(PublicEvent):
    kind: Literal["message"] = "message"
    phase: Literal[Phase.NOMINATION, Phase.VOTING, Phase.POST_POLICY_DISCUSSION, Phase.EXECUTIVE]
    author: SeatId
    text: str
    reply_from: SeatId | None = Field(default=None, exclude_if=lambda value: value is None)


class ChancellorNominated(PublicEvent):
    kind: Literal["chancellor_nominated"] = "chancellor_nominated"
    government: Government


class RevealedBallot(PublicModel):
    seat: SeatId
    yes: bool


class ElectionRevealed(PublicEvent):
    kind: Literal["election_revealed"] = "election_revealed"
    government: Government
    ballots: tuple[RevealedBallot, ...]
    # None means no public Hitler check took place; False is a confirmed non-Hitler.
    chancellor_is_hitler: bool | None = None

    @computed_field
    @property
    def elected(self) -> bool:
        return sum(ballot.yes for ballot in self.ballots) * 2 > len(self.ballots)

    @model_validator(mode="after")
    def check_election(self) -> Self:
        seats = {ballot.seat for ballot in self.ballots}
        if len(seats) != len(self.ballots):
            raise ValueError("Each voter must have exactly one ballot")
        if not {self.government.president, self.government.chancellor} <= seats:
            raise ValueError("Both candidates must vote")
        if self.chancellor_is_hitler is not None and not self.elected:
            raise ValueError("A rejected government cannot trigger a Hitler check")
        return self


class PolicyEnacted(PublicEvent):
    kind: Literal["policy_enacted"] = "policy_enacted"
    policy: Policy
    source: Literal["government", "chaos"]


class VetoRequested(PublicEvent):
    kind: Literal["veto_requested"] = "veto_requested"
    chancellor: SeatId


class VetoResolved(PublicEvent):
    kind: Literal["veto_resolved"] = "veto_resolved"
    president: SeatId
    approved: bool


class ExecutiveActionTaken(PublicEvent):
    kind: Literal["executive_action"] = "executive_action"
    power: ExecutivePower
    president: SeatId
    target: SeatId | None = None

    @model_validator(mode="after")
    def check_target(self) -> Self:
        if (self.power is ExecutivePower.POLICY_PEEK) != (self.target is None):
            raise ValueError("Policy Peek has no target; other powers require one")
        return self


class GameResult(PublicModel):
    reason: WinReason
    revealed_hitler: SeatId | None = None

    @computed_field
    @property
    def winner(self) -> Literal["liberal", "fascist"]:
        if self.reason in (WinReason.FIVE_LIBERAL_POLICIES, WinReason.HITLER_EXECUTED):
            return "liberal"
        return "fascist"

    @model_validator(mode="after")
    def check_reveal(self) -> Self:
        reveals_hitler = self.reason in (WinReason.HITLER_EXECUTED, WinReason.HITLER_ELECTED_CHANCELLOR)
        if reveals_hitler != (self.revealed_hitler is not None):
            raise ValueError("Reveal Hitler's seat only for a Hitler-related win")
        return self


BoardEvent = Annotated[
    PublicMessage | ChancellorNominated | ElectionRevealed | PolicyEnacted
    | VetoRequested | VetoResolved | ExecutiveActionTaken,
    Field(discriminator="kind"),
]


class Board(PublicModel):
    """One shared view, independent of the observing seat.

    ``events`` is the complete, append-only public history in chronological
    order. A new snapshot carries that history forward, not earlier board
    snapshots. The engine owns transitions, action legality, private state,
    and the timing of event publication.
    """

    rotation: tuple[SeatId, ...] = Field(min_length=5, max_length=10)
    round_number: RoundNumber = 1
    phase: Phase = Phase.NOMINATION
    # The candidates stay visible while their government's round resolves.
    presidential_candidate: SeatId
    chancellor_candidate: SeatId | None = None
    # Last elected pair that sets term limits; None initially and after chaos.
    term_limit_government: Government | None = None
    election_tracker: Annotated[int, Field(strict=True, ge=0, le=2)] = 0
    # The calling President anchors ordinary rotation after a special round.
    special_election_called_by: SeatId | None = None
    pending_power: ExecutivePower | None = None
    events: tuple[BoardEvent, ...] = ()
    result: GameResult | None = None

    @classmethod
    def initial(cls, player_count: int, *, first_presidential_candidate: int) -> Self:
        if not 5 <= player_count <= 10:
            raise ValueError("Secret Hitler requires 5–10 players")
        return cls(
            rotation=tuple(range(1, player_count + 1)),
            presidential_candidate=first_presidential_candidate,
        )

    @computed_field
    @property
    def starting_player_count(self) -> int:
        return len(self.rotation)

    @computed_field
    @property
    def living_seats(self) -> tuple[SeatId, ...]:
        executed = {
            event.target for event in self.events
            if isinstance(event, ExecutiveActionTaken) and event.power is ExecutivePower.EXECUTION
        }
        return tuple(seat for seat in self.rotation if seat not in executed)

    @computed_field
    @property
    def term_limited_seats(self) -> tuple[SeatId, ...]:
        government = self.term_limit_government
        if government is None:
            return ()
        if len(self.living_seats) <= 5:
            return (government.chancellor,)
        return (government.president, government.chancellor)

    @computed_field
    @property
    def enacted_policies(self) -> tuple[Policy, ...]:
        return tuple(event.policy for event in self.events if isinstance(event, PolicyEnacted))

    @computed_field
    @property
    def liberal_policy_count(self) -> int:
        return self.enacted_policies.count(Policy.LIBERAL)

    @computed_field
    @property
    def fascist_policy_count(self) -> int:
        return self.enacted_policies.count(Policy.FASCIST)

    @computed_field
    @property
    def fascist_power_schedule(self) -> tuple[ExecutivePower | None, ...]:
        """Entry zero is the first Fascist Policy; the sixth grants no power."""
        count = self.starting_player_count
        investigate = ExecutivePower.INVESTIGATE_LOYALTY
        return (
            investigate if count >= 9 else None,
            investigate if count >= 7 else None,
            ExecutivePower.CALL_SPECIAL_ELECTION if count >= 7 else ExecutivePower.POLICY_PEEK,
            ExecutivePower.EXECUTION,
            ExecutivePower.EXECUTION,
            None,
        )

    @computed_field
    @property
    def veto_unlocked(self) -> bool:
        return self.fascist_policy_count >= 5

    @model_validator(mode="after")
    def check_public_state(self) -> Self:
        living = set(self.rotation)
        if len(living) != len(self.rotation):
            raise ValueError("Rotation must contain distinct seats")
        public_seats = (
            self.presidential_candidate,
            self.chancellor_candidate,
            self.special_election_called_by,
            self.result.revealed_hitler if self.result else None,
        )
        if any(seat is not None and seat not in living for seat in public_seats):
            raise ValueError("Candidate, caller, and revealed seats must be in rotation")
        if self.presidential_candidate == self.chancellor_candidate:
            raise ValueError("The candidates must be different seats")
        if (self.phase is Phase.FINISHED) != (self.result is not None):
            raise ValueError("Only a finished game has a result")
        if self.phase is Phase.EXECUTIVE and self.pending_power is None:
            raise ValueError("The executive phase requires a pending power")
        if self.pending_power is not None and self.phase not in (
            Phase.POST_POLICY_DISCUSSION, Phase.EXECUTIVE
        ):
            raise ValueError("A power can be pending only during post-Policy discussion or the executive phase")

        last_round = 0
        revealed_rounds: set[int] = set()
        for event in self.events:
            if not last_round <= event.round_number <= self.round_number:
                raise ValueError("Public events must be ordered by round")
            last_round = event.round_number
            if isinstance(event, ElectionRevealed):
                if event.round_number in revealed_rounds or {b.seat for b in event.ballots} != living:
                    raise ValueError("Reveal exactly one complete set of living players' ballots per election")
                revealed_rounds.add(event.round_number)
            if isinstance(event, ExecutiveActionTaken) and event.power is ExecutivePower.EXECUTION:
                if event.target not in living:
                    raise ValueError("Execution target must be a living seat")
                living.remove(event.target)
        return self
