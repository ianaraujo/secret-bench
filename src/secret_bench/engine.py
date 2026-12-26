"""Seeded rules engine. Players receive observations, never the Game itself."""

from collections import deque
from random import Random
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from .actions import (
    Action, ActionStage, CallSpecialElection, DiscardPolicy, EnactPolicy, ExecutePlayer,
    InvestigateLoyalty, Nominate, PassDiscussion, PeekPolicies, PostMessage, RequestVeto,
    RespondToVeto, Vote, action_types_for_stage,
)
from .board import (
    Board, BoardEvent, ChancellorNominated, ElectionRevealed, ExecutiveActionTaken, GameResult,
    Government, Phase, Policy, PolicyEnacted, PublicMessage, RevealedBallot, RoundNumber, SeatId,
    VetoRequested, VetoResolved, WinReason,
)
from .roles import PUBLIC_NAMES, Role, SeatAssignment, assign_roles, draw_names

DiscussionSchedule = Literal["current", "short-reply", "open"]
_OPEN_EXTRA_TURNS = 2
_SHORT_BASE_TURNS = 4
_SHORT_REPLY_TURNS = 2


class PrivateRecord(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    round_number: RoundNumber


class PoliciesSeen(PrivateRecord):
    kind: Literal["policies_seen"] = "policies_seen"
    source: Literal["president_draw", "chancellor_hand", "policy_peek"]
    policies: tuple[Policy, ...]


class LoyaltySeen(PrivateRecord):
    kind: Literal["loyalty_seen"] = "loyalty_seen"
    target: SeatId
    party: Literal["liberal", "fascist"]


class PrivateChoice(PrivateRecord):
    kind: Literal["private_choice"] = "private_choice"
    action: Vote | DiscardPolicy | EnactPolicy


PrivateEvent = Annotated[PoliciesSeen | LoyaltySeen | PrivateChoice, Field(discriminator="kind")]


class KnownRole(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    seat: SeatId
    role: Role


class Observation(BaseModel):
    """A self-contained decision context, independent of any provider session."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    board: Board
    player_names: tuple[str, ...]
    seat: SeatId
    role: Role
    known_roles: tuple[KnownRole, ...]
    private_history: tuple[PrivateEvent, ...]
    policy_hand: tuple[Policy, ...] = ()
    # The input stage is only needed by a seat that can act.
    stage: ActionStage | None = None
    legal_actions: tuple[Action, ...] = ()
    # The finite actions above can't enumerate free-text messages.
    can_post_message: bool = False
    eligible_replies: tuple[SeatId, ...] = Field(default=(), exclude_if=lambda value: not value)
    reply_requested_by: SeatId | None = Field(default=None, exclude_if=lambda value: value is None)
    next_president: SeatId | None = Field(default=None, exclude_if=lambda value: value is None)
    eligible_nominees: tuple[SeatId, ...] = Field(default=(), exclude_if=lambda value: not value)
    remaining_speakers: tuple[SeatId, ...] = Field(default=(), exclude_if=lambda value: not value)


class IllegalAction(ValueError):
    """The action is not available to that seat now; the game is unchanged."""


class Game:
    def __init__(self, player_count: int, *, seed: int, opening_discussion: bool = False,
                 discussion_schedule: DiscussionSchedule = "current",
                 public_names: tuple[str, ...] | None = None) -> None:
        self._discussion_schedule = discussion_schedule
        self._rng = Random(seed)
        self._assignments = assign_roles(player_count, seed=self._rng.getrandbits(64))
        self._player_names = draw_names(player_count) if public_names is None else tuple(public_names)
        if (len(self._player_names) != player_count or len(set(self._player_names)) != player_count
                or not set(self._player_names).issubset(PUBLIC_NAMES)):
            raise ValueError("Expected a distinct public character for each seat")
        self._roles = {item.seat: item.role for item in self._assignments}
        self._hitler = next(seat for seat, role in self._roles.items() if role is Role.HITLER)
        self._private: dict[int, list[PrivateEvent]] = {seat: [] for seat in self._roles}
        self._deck = [Policy.LIBERAL] * 6 + [Policy.FASCIST] * 11
        self._rng.shuffle(self._deck)
        self._discard: list[Policy] = []
        self._hand: list[Policy] = []
        self._ballots: dict[int, bool] = {}
        self._investigated: set[int] = set()
        self._board = Board.initial(
            player_count, first_presidential_candidate=self._rng.choice(tuple(self._roles))
        )
        self._stage = ActionStage.NOMINATION
        self._speakers: deque[int] = deque()
        self._invited: dict[int, int] = {}
        self._extra_speakers: set[int] = set()
        self._last_opener: int | None = None
        if opening_discussion:
            self._discuss(ActionStage.NOMINATION_DISCUSSION, self.board.living_seats)

    @property
    def board(self) -> Board:
        return self._board

    @property
    def player_names(self) -> tuple[str, ...]:
        return self._player_names

    @property
    def private_roster(self) -> tuple[SeatAssignment, ...]:
        """Trusted replay metadata; never include this roster in observations."""
        return self._assignments

    @property
    def stage(self) -> ActionStage:
        return self._stage

    @property
    def acting_seats(self) -> tuple[int, ...]:
        if self._speakers:
            return (self._speakers[0],)
        if self._stage is ActionStage.VOTING:
            return tuple(seat for seat in self.board.living_seats if seat not in self._ballots)
        if self._stage in (ActionStage.NOMINATION, ActionStage.PRESIDENT_DISCARD,
                           ActionStage.VETO_RESPONSE, ActionStage.EXECUTIVE_ACTION):
            return (self.board.presidential_candidate,)
        if self._stage in (ActionStage.CHANCELLOR_CHOICE, ActionStage.CHANCELLOR_ENACT_AFTER_DENIAL):
            return (self._government().chancellor,)
        return ()

    def observe(self, seat: int) -> Observation:
        if type(seat) is not int or seat not in self._roles:
            raise ValueError("Unknown seat")
        role = self._roles[seat]
        knows_team = role is Role.FASCIST or (role is Role.HITLER and self.board.starting_player_count <= 6)
        known = tuple(
            KnownRole(seat=other, role=other_role) for other, other_role in self._roles.items()
            if knows_team and other != seat and other_role is not Role.LIBERAL
        )
        acting = seat in self.acting_seats
        hand = self._hand if acting and self._stage in (
            ActionStage.PRESIDENT_DISCARD, ActionStage.CHANCELLOR_CHOICE,
            ActionStage.CHANCELLOR_ENACT_AFTER_DENIAL,
        ) else ()
        open_turn = acting and self._discussion_schedule == "open" and self._can_post_message()
        preview = (open_turn and self.stage is ActionStage.POST_POLICY_DISCUSSION
                   and self.board.pending_power is None)
        next_president = self._next_president() if preview else None
        return Observation(
            board=self.board, player_names=self.player_names, seat=seat, role=role, known_roles=known,
            private_history=tuple(self._private[seat]), policy_hand=tuple(hand),
            stage=self._stage if acting else None,
            legal_actions=self._legal_actions(seat) if acting else (),
            can_post_message=acting and self._can_post_message(),
            eligible_replies=self._eligible_replies(seat) if acting else (),
            reply_requested_by=self._invited.get(seat) if acting and self._can_post_message() else None,
            remaining_speakers=tuple(self._speakers)[1:] if open_turn else (),
            next_president=next_president,
            eligible_nominees=self._nominees(next_president) if next_president is not None else (),
        )

    def _can_post_message(self) -> bool:
        return PostMessage in action_types_for_stage(self._stage, pending_power=self.board.pending_power)

    def _eligible_replies(self, seat: int) -> tuple[int, ...]:
        if self._discussion_schedule == "open" and self._can_post_message():
            if seat in self._invited:  # A priority reply cannot start a chain.
                return ()
            return tuple(target for target in self.board.living_seats
                         if target != seat and target not in self._extra_speakers
                         and (target in self._speakers or len(self._extra_speakers) < _OPEN_EXTRA_TURNS))
        if (self._discussion_schedule != "short-reply" or not self._can_post_message()
                or len(self._invited) >= _SHORT_REPLY_TURNS):
            return ()
        return tuple(target for target in self.board.living_seats
                     if target != seat and target not in self._speakers and target not in self._invited)

    def _nominees(self, president: int) -> tuple[int, ...]:
        limited = self.board.term_limited_seats
        return tuple(target for target in self.board.living_seats if target != president and target not in limited)

    def _legal_actions(self, seat: int) -> tuple[Action, ...]:
        options: list[Action] = []
        living = self.board.living_seats
        for kind in action_types_for_stage(
            self._stage, veto_unlocked=self.board.veto_unlocked, pending_power=self.board.pending_power
        ):
            if kind is PassDiscussion:
                options.append(PassDiscussion())
            elif kind is Nominate:
                options.extend(Nominate(chancellor=target) for target in self._nominees(seat))
            elif kind is Vote:
                options.extend((Vote(yes=True), Vote(yes=False)))
            elif kind is DiscardPolicy:
                options.extend(DiscardPolicy(policy_index=i) for i in range(len(self._hand)))
            elif kind is EnactPolicy:
                options.extend(EnactPolicy(policy_index=i) for i in range(len(self._hand)))
            elif kind is RequestVeto:
                options.append(RequestVeto())
            elif kind is RespondToVeto:
                options.extend((RespondToVeto(approve=True), RespondToVeto(approve=False)))
            elif kind is InvestigateLoyalty:
                options.extend(InvestigateLoyalty(target=target) for target in living
                               if target not in self._investigated)
            elif kind is CallSpecialElection:
                options.extend(CallSpecialElection(target=target) for target in living if target != seat)
            elif kind is PeekPolicies:
                options.append(PeekPolicies())
            elif kind is ExecutePlayer:
                options.extend(ExecutePlayer(target=target) for target in living)
        return tuple(options)

    def apply(self, seat: int, action: Action) -> None:
        """Apply an action only if it is available in this seat's observation."""
        if type(seat) is not int or seat not in self.acting_seats or not (
            (isinstance(action, PostMessage) and self._can_post_message())
            or action in self._legal_actions(seat)
        ):
            raise IllegalAction("Action is not available to this seat at this stage")

        match action:
            case PostMessage(text=text, reply_from=reply_from):
                if reply_from is not None and reply_from not in self._eligible_replies(seat):
                    raise IllegalAction("Reply target is not available in this discussion window")
                phase = self.board.phase
                assert phase in (Phase.NOMINATION, Phase.VOTING, Phase.POST_POLICY_DISCUSSION, Phase.EXECUTIVE)
                priority = self._discussion_schedule == "open"
                self._update(PublicMessage(round_number=self._round, phase=phase, author=seat, text=text,
                                           reply_from=reply_from if priority else None))
                if reply_from is not None:
                    self._invited[reply_from] = seat
                    if priority:
                        if reply_from in self._speakers:
                            self._speakers.remove(reply_from)
                        else:
                            self._extra_speakers.add(reply_from)
                        self._speakers.insert(1, reply_from)
                    else:
                        self._speakers.append(reply_from)
                self._advance_discussion()
            case PassDiscussion():
                self._advance_discussion()
            case Nominate(chancellor=chancellor):
                government = Government(president=seat, chancellor=chancellor)
                self._update(ChancellorNominated(round_number=self._round, government=government),
                             chancellor_candidate=chancellor, phase=Phase.VOTING)
                self._discuss(ActionStage.GOVERNMENT_DISCUSSION, self.board.living_seats)
            case Vote(yes=yes):
                self._ballots[seat] = yes
                self._remember_choice(seat, action)
                if not self.acting_seats:
                    self._resolve_election()
            case DiscardPolicy(policy_index=index):
                self._remember_choice(seat, action)
                self._discard.append(self._hand.pop(index))
                self._see_policies(self._government().chancellor, "chancellor_hand", self._hand)
                self._stage = ActionStage.CHANCELLOR_CHOICE
            case EnactPolicy(policy_index=index):
                self._remember_choice(seat, action)
                policy = self._hand.pop(index)
                self._discard.extend(self._hand)
                self._hand.clear()
                self._enact(policy, source="government")
            case RequestVeto():
                self._update(VetoRequested(round_number=self._round, chancellor=seat))
                self._stage = ActionStage.VETO_RESPONSE
            case RespondToVeto(approve=approve):
                self._update(VetoResolved(round_number=self._round, president=seat, approved=approve))
                if approve:
                    self._discard.extend(self._hand)
                    self._hand.clear()
                    self._advance_tracker()
                else:
                    self._stage = ActionStage.CHANCELLOR_ENACT_AFTER_DENIAL
            case InvestigateLoyalty(target=target):
                self._investigated.add(target)
                self._private[seat].append(LoyaltySeen(
                    round_number=self._round, target=target,
                    party="liberal" if self._roles[target] is Role.LIBERAL else "fascist",
                ))
                self._record_power(seat, target)
                self._next_round()
            case PeekPolicies():
                self._see_policies(seat, "policy_peek", self._deck[:3])
                self._record_power(seat)
                self._next_round()
            case CallSpecialElection(target=target):
                self._record_power(seat, target)
                self._next_round(special_candidate=target)
            case ExecutePlayer(target=target):
                self._record_power(seat, target)
                if target == self._hitler:
                    self._finish(WinReason.HITLER_EXECUTED, hitler=target)
                else:
                    self._next_round()

    @property
    def _round(self) -> int:
        return self.board.round_number

    def _government(self) -> Government:
        chancellor = self.board.chancellor_candidate
        assert chancellor is not None
        return Government(president=self.board.presidential_candidate, chancellor=chancellor)

    def _update(self, *events: BoardEvent, **changes: object) -> None:
        # Construct a validated snapshot from stored fields only (not computed fields).
        fields = {name: getattr(self.board, name) for name in Board.model_fields}
        self._board = Board(**(fields | changes | {"events": self.board.events + events}))

    def _discuss(self, stage: ActionStage, speakers: tuple[int, ...]) -> None:
        self._stage = stage
        self._invited.clear()
        if self._discussion_schedule == "open":
            self._extra_speakers.clear()
            living = self.board.living_seats
            anchor = self._last_opener or self.board.presidential_candidate
            opener = self._after(anchor)
            self._last_opener = opener
            offset = living.index(opener)
            speakers = living[offset:] + living[:offset]
        elif self._discussion_schedule == "short-reply":
            living = self.board.living_seats
            offset = (self._round - 1) % len(living)
            rotation = living[offset:] + living[:offset]
            president = self.board.presidential_candidate
            officeholders = (president,) if stage is ActionStage.NOMINATION_DISCUSSION else (
                president, self._government().chancellor,
            )
            others = tuple(seat for seat in rotation if seat not in officeholders)
            others = others[:_SHORT_BASE_TURNS - len(officeholders)]
            speakers = (officeholders + others if stage is ActionStage.POST_POLICY_DISCUSSION
                        else others + officeholders)
        self._speakers = deque(speakers)

    def _advance_discussion(self) -> None:
        self._speakers.popleft()
        if self._speakers:
            return
        match self._stage:
            case ActionStage.NOMINATION_DISCUSSION:
                self._stage = ActionStage.NOMINATION
            case ActionStage.GOVERNMENT_DISCUSSION:
                self._stage = ActionStage.VOTING
            case ActionStage.POST_POLICY_DISCUSSION:
                if self.board.pending_power is None:
                    self._next_round(already_discussed=self._discussion_schedule == "open")
                else:
                    self._update(phase=Phase.EXECUTIVE)
                    if self._discussion_schedule in ("short-reply", "open"):
                        self._stage = ActionStage.EXECUTIVE_ACTION
                    else:
                        self._discuss(ActionStage.EXECUTIVE_DISCUSSION, self.board.living_seats)
            case ActionStage.EXECUTIVE_DISCUSSION:
                self._stage = ActionStage.EXECUTIVE_ACTION

    def _resolve_election(self) -> None:
        government = self._government()
        ballots = tuple(RevealedBallot(seat=seat, yes=self._ballots[seat]) for seat in self.board.living_seats)
        self._ballots.clear()
        elected = sum(ballot.yes for ballot in ballots) * 2 > len(ballots)
        check = government.chancellor == self._hitler if elected and self.board.fascist_policy_count >= 3 else None
        reveal = ElectionRevealed(round_number=self._round, government=government,
                                  ballots=ballots, chancellor_is_hitler=check)
        if not elected:
            self._update(reveal)
            self._advance_tracker()
        elif check:
            self._update(reveal, term_limit_government=government)
            self._finish(WinReason.HITLER_ELECTED_CHANCELLOR, hitler=government.chancellor)
        else:
            self._update(reveal, phase=Phase.LEGISLATIVE, term_limit_government=government)
            self._hand, self._deck = self._deck[:3], self._deck[3:]
            self._see_policies(government.president, "president_draw", self._hand)
            self._stage = ActionStage.PRESIDENT_DISCARD

    def _advance_tracker(self) -> None:
        if self.board.election_tracker == 2:
            if not self._deck:
                self._replenish()
            self._enact(self._deck.pop(0), source="chaos")
        else:
            self._update(election_tracker=self.board.election_tracker + 1)
            self._replenish()
            self._next_round()

    def _enact(self, policy: Policy, *, source: Literal["government", "chaos"]) -> None:
        event = PolicyEnacted(round_number=self._round, policy=policy, source=source)
        self._update(event, election_tracker=0,
                     term_limit_government=self.board.term_limit_government if source == "government" else None)
        if self.board.liberal_policy_count == 5:
            self._finish(WinReason.FIVE_LIBERAL_POLICIES)
        elif self.board.fascist_policy_count == 6:
            self._finish(WinReason.SIX_FASCIST_POLICIES)
        else:
            self._replenish()
            if source == "chaos":
                self._next_round()
                return
            power = (self.board.fascist_power_schedule[self.board.fascist_policy_count - 1]
                     if policy is Policy.FASCIST else None)
            self._update(phase=Phase.POST_POLICY_DISCUSSION, pending_power=power)
            government = self._government()
            officeholders = (government.president, government.chancellor)
            others = tuple(seat for seat in self.board.living_seats if seat not in officeholders)
            self._discuss(ActionStage.POST_POLICY_DISCUSSION, officeholders + others + officeholders)

    def _replenish(self) -> None:
        if len(self._deck) < 3:
            self._deck.extend(self._discard)
            self._discard.clear()
            self._rng.shuffle(self._deck)

    def _see_policies(self, seat: int, source: Literal["president_draw", "chancellor_hand", "policy_peek"],
                      policies: list[Policy]) -> None:
        self._private[seat].append(PoliciesSeen(round_number=self._round, source=source, policies=tuple(policies)))

    def _remember_choice(self, seat: int, action: Vote | DiscardPolicy | EnactPolicy) -> None:
        self._private[seat].append(PrivateChoice(round_number=self._round, action=action))

    def _record_power(self, president: int, target: int | None = None) -> None:
        power = self.board.pending_power
        assert power is not None
        self._update(ExecutiveActionTaken(round_number=self._round, power=power, president=president, target=target))

    def _after(self, anchor: int) -> int:
        rotation = self.board.rotation
        index = rotation.index(anchor) + 1
        return next(seat for seat in rotation[index:] + rotation[:index] if seat in self.board.living_seats)

    def _next_president(self) -> int:
        return self._after(self.board.special_election_called_by or self.board.presidential_candidate)

    def _next_round(self, *, special_candidate: int | None = None, already_discussed: bool = False) -> None:
        caller = self.board.presidential_candidate if special_candidate is not None else None
        candidate = special_candidate or self._next_president()
        self._update(round_number=self._round + 1, phase=Phase.NOMINATION,
                     presidential_candidate=candidate, chancellor_candidate=None,
                     special_election_called_by=caller, pending_power=None)
        if already_discussed:
            self._stage = ActionStage.NOMINATION
        else:
            self._discuss(ActionStage.NOMINATION_DISCUSSION, self.board.living_seats)

    def _finish(self, reason: WinReason, *, hitler: int | None = None) -> None:
        self._update(phase=Phase.FINISHED, pending_power=None, result=GameResult(reason=reason, revealed_hitler=hitler))
        self._stage = ActionStage.FINISHED
        self._speakers.clear()
