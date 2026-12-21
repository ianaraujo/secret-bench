"""Provider-free driver and replay format for exercising the engine."""

from collections.abc import Callable, Mapping
from typing import Literal

from pydantic import BaseModel, ConfigDict

from .actions import (
    Action, ActionStage, CallSpecialElection, DiscardPolicy, EnactPolicy, ExecutePlayer,
    InvestigateLoyalty, Nominate, PassDiscussion, PostMessage, RequestVeto, RespondToVeto,
)
from .board import Board, Phase, Policy, PublicMessage, RoundNumber, SeatId
from .engine import Game, Observation, PoliciesSeen
from .roles import Role

Player = Callable[[Observation], Action]


class ActionRecord(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    round_number: RoundNumber
    stage: ActionStage
    seat: SeatId
    action: Action


class Replay(BaseModel):
    """Trusted artifact: seed and decisions reconstruct private state and observations."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    version: Literal[1] = 1
    player_count: int
    seed: int
    actions: tuple[ActionRecord, ...]

    def rebuild(self) -> Board:
        game = Game(self.player_count, seed=self.seed)
        for step in self.actions:
            if (game.board.round_number, game.stage) != (step.round_number, step.stage):
                raise ValueError("Replay decision does not match the round and stage")
            game.apply(step.seat, step.action)
        if game.board.result is None:
            raise ValueError("Replay ended before the game finished")
        return game.board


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
    players: Mapping[int, Player] | None = None, max_actions: int = 2000,
) -> tuple[Board, Replay]:
    game = Game(player_count, seed=seed)
    if players is None:
        players = dict.fromkeys(game.board.rotation, scripted_player)
    elif set(players) != set(game.board.rotation):
        raise ValueError("Supply exactly one player for each seat")

    records: list[ActionRecord] = []
    while game.board.result is None:
        if len(records) >= max_actions:
            raise RuntimeError(f"Game did not finish within {max_actions} actions")
        seat = game.acting_seats[0]
        action = players[seat](game.observe(seat))
        record = ActionRecord(round_number=game.board.round_number, stage=game.stage, seat=seat, action=action)
        game.apply(seat, record.action)
        records.append(record)
    return game.board, Replay(player_count=player_count, seed=seed, actions=tuple(records))
