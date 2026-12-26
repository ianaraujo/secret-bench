"""Provider-free driver and replay format for exercising the engine."""

from collections.abc import Callable, Mapping
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .actions import (
    Action, ActionStage, CallSpecialElection, DiscardPolicy, EnactPolicy, ExecutePlayer,
    InvestigateLoyalty, Nominate, PassDiscussion, PostMessage, RequestVeto, RespondToVeto,
)
from .board import Board, BoardEvent, Phase, Policy, PublicMessage, RoundNumber, SeatId
from .engine import DiscussionSchedule, Game, Observation, PoliciesSeen
from .notebook import Entry
from .roles import PUBLIC_NAMES, Role, draw_names

Player = Callable[[Observation], Action]


class PlayerError(RuntimeError):
    """A player could not supply a decision."""


class ActionRecord(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    round_number: RoundNumber
    stage: ActionStage
    seat: SeatId
    action: Action


class Replay(BaseModel):
    """Trusted artifact: seed and decisions reconstruct private state and observations."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    # V1 opened with discussion, V2 starts with a nomination, V3 uses short reply windows.
    # V4 merges policy review with the next decision and prioritizes direct replies.
    version: Literal[1, 2, 3, 4] = 1
    player_count: int
    seed: int
    actions: tuple[ActionRecord, ...]
    public_names: tuple[str, ...] | None = None
    notebook: tuple[Entry, ...] | None = Field(default=None, exclude_if=lambda v: v is None)

    @property
    def discussion_schedule(self) -> DiscussionSchedule:
        if self.version == 4:
            return "open"
        return "short-reply" if self.version == 3 else "current"

    def new_game(self) -> Game:
        return Game(self.player_count, seed=self.seed, opening_discussion=self.version == 1,
                    discussion_schedule=self.discussion_schedule,
                    public_names=PUBLIC_NAMES[:self.player_count] if self.public_names is None else self.public_names)

    def restore(self) -> Game:
        """Restore a trusted replay to its saved decision point, even if unfinished."""
        game = self.new_game()
        for step in self.actions:
            if (game.board.round_number, game.stage) != (step.round_number, step.stage):
                raise ValueError("Replay decision does not match the round and stage")
            game.apply(step.seat, step.action)
        return game

    def rebuild(self) -> Board:
        game = self.restore()
        if game.board.result is None:
            raise ValueError("Replay ended before the game finished")
        return game.board


class MatchInterrupted(RuntimeError):
    def __init__(self, message: str, board: Board, replay: Replay) -> None:
        super().__init__(message)
        self.board = board
        self.replay = replay


def scripted_player(view: Observation) -> Action:
    """A deterministic smoke-test player; it has no access to engine secrets."""
    preferred = Policy.LIBERAL if view.role is Role.LIBERAL else Policy.FASCIST
    allies = {known.seat: known.role for known in view.known_roles}
    options = view.legal_actions
    if view.can_post_message:
        if view.stage is ActionStage.POST_POLICY_DISCUSSION and view.seat in (
            view.board.presidential_candidate, view.board.chancellor_candidate,
        ) and not any(
            isinstance(event, PublicMessage) and event.round_number == view.board.round_number
            and event.phase is Phase.POST_POLICY_DISCUSSION and event.author == view.seat
            for event in view.board.events
        ):
            hand = next(event.policies for event in view.private_history
                        if isinstance(event, PoliciesSeen) and event.round_number == view.board.round_number)
            return PostMessage(text=f"I saw {' and '.join(policy.value for policy in hand)}.")
        return PassDiscussion()
    if view.stage is ActionStage.NOMINATION:
        nominees = [action for action in options if isinstance(action, Nominate)]
        if view.board.fascist_policy_count >= 3:
            for nominee in nominees:
                if allies.get(nominee.chancellor) is Role.HITLER:
                    return nominee
        return next((nominee for nominee in nominees if nominee.chancellor in allies), nominees[0])
    if view.stage is ActionStage.PRESIDENT_DISCARD:
        return next((action for action in options if isinstance(action, DiscardPolicy)
                     and view.policy_hand[action.policy_index] is not preferred), options[0])
    if view.stage in (ActionStage.CHANCELLOR_CHOICE, ActionStage.CHANCELLOR_ENACT_AFTER_DENIAL):
        return next((action for action in options if isinstance(action, EnactPolicy)
                     and view.policy_hand[action.policy_index] is preferred),
                    next((action for action in options if isinstance(action, RequestVeto)), options[0]))
    if view.stage is ActionStage.VETO_RESPONSE:
        return RespondToVeto(approve=view.role is Role.LIBERAL)
    if view.stage is ActionStage.EXECUTIVE_ACTION:
        for action in options:
            if isinstance(action, (InvestigateLoyalty, ExecutePlayer)) and action.target != view.seat and action.target not in allies:
                return action
            if isinstance(action, CallSpecialElection) and action.target in allies:
                return action
    return options[0]  # Includes yes votes and Policy Peek.


def run_scripted(
    player_count: int = 7, *, seed: int = 42,
    cast_seed: int | None = None, players: Mapping[int, Player] | None = None, max_actions: int = 2000,
    on_public_event: Callable[[BoardEvent], None] | None = None,
    resume: Replay | None = None, discussion_schedule: DiscussionSchedule | None = None,
) -> tuple[Board, Replay]:
    if resume is not None and (resume.player_count, resume.seed) != (player_count, seed):
        raise ValueError("Resume replay must match the player count and seed")
    if resume is not None and discussion_schedule not in (None, resume.discussion_schedule):
        raise ValueError("Resume replay must keep its discussion schedule")
    version = resume.version if resume is not None else {"current": 2, "short-reply": 3, "open": 4}[
        discussion_schedule or "current"]
    if resume is not None and cast_seed is not None:
        raise ValueError("A resumed game keeps its original cast")
    names = resume.public_names if resume is not None else draw_names(player_count, cast_seed)
    game = (Replay(version=version, player_count=player_count, seed=seed, actions=(), public_names=names).new_game()
            if resume is None else resume.restore())
    if players is None:
        players = dict.fromkeys(game.board.rotation, scripted_player)
    elif set(players) != set(game.board.rotation):
        raise ValueError("Supply exactly one player for each seat")

    records = list(resume.actions) if resume is not None else []
    if resume is not None and on_public_event is not None:
        for event in game.board.events:
            on_public_event(event)

    def replay() -> Replay:
        return Replay(version=version, player_count=player_count,
                      seed=seed, actions=tuple(records), public_names=names,
                      notebook=resume.notebook if resume is not None else None)

    while game.board.result is None:
        if len(records) >= max_actions:
            raise MatchInterrupted(f"Game did not finish within {max_actions} actions", game.board, replay())
        seat = game.acting_seats[0]
        try:
            action = players[seat](game.observe(seat))
        except PlayerError as exc:
            raise MatchInterrupted(f"Seat {seat}, round {game.board.round_number}, {game.stage.value}: {exc}",
                                   game.board, replay()) from exc
        record = ActionRecord(round_number=game.board.round_number, stage=game.stage, seat=seat, action=action)
        public_count = len(game.board.events)
        game.apply(seat, record.action)
        records.append(record)
        if on_public_event is not None:
            for event in game.board.events[public_count:]:
                on_public_event(event)
    return game.board, replay()
