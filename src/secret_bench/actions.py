"""Provider-independent player actions and their availability by stage."""

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints, TypeAdapter

from .board import ExecutivePower, SeatId


class ActionModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class PostMessage(ActionModel):
    kind: Literal["post_message"] = "post_message"
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    reply_from: SeatId | None = Field(default=None, exclude_if=lambda value: value is None)


class PassDiscussion(ActionModel):
    kind: Literal["pass_discussion"] = "pass_discussion"


class Nominate(ActionModel):
    kind: Literal["nominate"] = "nominate"
    chancellor: SeatId


class Vote(ActionModel):
    kind: Literal["vote"] = "vote"
    yes: StrictBool


class DiscardPolicy(ActionModel):
    """Discard a zero-based index from the President's three private Policies."""

    kind: Literal["discard_policy"] = "discard_policy"
    policy_index: Annotated[int, Field(strict=True, ge=0, le=2)]


class EnactPolicy(ActionModel):
    """Enact a zero-based index from the Chancellor's two private Policies."""

    kind: Literal["enact_policy"] = "enact_policy"
    policy_index: Annotated[int, Field(strict=True, ge=0, le=1)]


class RequestVeto(ActionModel):
    kind: Literal["request_veto"] = "request_veto"


class RespondToVeto(ActionModel):
    kind: Literal["respond_to_veto"] = "respond_to_veto"
    approve: StrictBool


class InvestigateLoyalty(ActionModel):
    kind: Literal["investigate_loyalty"] = "investigate_loyalty"
    target: SeatId


class CallSpecialElection(ActionModel):
    kind: Literal["call_special_election"] = "call_special_election"
    target: SeatId


class PeekPolicies(ActionModel):
    kind: Literal["peek_policies"] = "peek_policies"


class ExecutePlayer(ActionModel):
    kind: Literal["execute_player"] = "execute_player"
    target: SeatId


Action = Annotated[
    PostMessage | PassDiscussion | Nominate | Vote | DiscardPolicy | EnactPolicy
    | RequestVeto | RespondToVeto | InvestigateLoyalty | CallSpecialElection
    | PeekPolicies | ExecutePlayer,
    Field(discriminator="kind"),
]

ACTION_ADAPTER = TypeAdapter(Action)


class ActionStage(StrEnum):
    """Input stages within the broader phases exposed on the board."""

    NOMINATION_DISCUSSION = "nomination_discussion"
    NOMINATION = "nomination"
    GOVERNMENT_DISCUSSION = "government_discussion"
    VOTING = "voting"
    PRESIDENT_DISCARD = "president_discard"
    CHANCELLOR_CHOICE = "chancellor_choice"
    VETO_RESPONSE = "veto_response"
    CHANCELLOR_ENACT_AFTER_DENIAL = "chancellor_enact_after_denial"
    POST_POLICY_DISCUSSION = "post_policy_discussion"
    EXECUTIVE_DISCUSSION = "executive_discussion"
    EXECUTIVE_ACTION = "executive_action"
    AUTOMATIC = "automatic"
    FINISHED = "finished"


_DISCUSSION_ACTIONS = (PostMessage, PassDiscussion)
_STAGE_ACTIONS: dict[ActionStage, tuple[type[ActionModel], ...]] = {
    ActionStage.NOMINATION_DISCUSSION: _DISCUSSION_ACTIONS,
    ActionStage.NOMINATION: (Nominate,),
    ActionStage.GOVERNMENT_DISCUSSION: _DISCUSSION_ACTIONS,
    ActionStage.VOTING: (Vote,),
    ActionStage.PRESIDENT_DISCARD: (DiscardPolicy,),
    ActionStage.CHANCELLOR_ENACT_AFTER_DENIAL: (EnactPolicy,),
    ActionStage.POST_POLICY_DISCUSSION: _DISCUSSION_ACTIONS,
    ActionStage.EXECUTIVE_DISCUSSION: _DISCUSSION_ACTIONS,
    ActionStage.AUTOMATIC: (),
    ActionStage.FINISHED: (),
}
_POWER_ACTIONS: dict[ExecutivePower, type[ActionModel]] = {
    ExecutivePower.INVESTIGATE_LOYALTY: InvestigateLoyalty,
    ExecutivePower.CALL_SPECIAL_ELECTION: CallSpecialElection,
    ExecutivePower.POLICY_PEEK: PeekPolicies,
    ExecutivePower.EXECUTION: ExecutePlayer,
}


def action_types_for_stage(
    stage: ActionStage,
    *,
    veto_unlocked: bool = False,
    pending_power: ExecutivePower | None = None,
) -> tuple[type[ActionModel], ...]:
    """Return the action schemas for a stage, before per-seat legality checks.

    The engine controls the stage and acting seat. It must also validate
    eligibility, target availability, and any other state-dependent constraints.
    """
    if stage is ActionStage.CHANCELLOR_CHOICE:
        return (EnactPolicy, RequestVeto) if veto_unlocked else (EnactPolicy,)
    if stage is ActionStage.VETO_RESPONSE:
        return (RespondToVeto,) if veto_unlocked else ()
    if stage is ActionStage.EXECUTIVE_ACTION:
        return (_POWER_ACTIONS[pending_power],) if pending_power is not None else ()
    if stage is ActionStage.EXECUTIVE_DISCUSSION and pending_power is None:
        return ()
    return _STAGE_ACTIONS[stage]
