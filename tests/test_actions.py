import pytest
from pydantic import ValidationError

from secret_bench.actions import ACTION_ADAPTER, ActionStage, PostMessage, Vote, action_types_for_stage


def test_provider_payload_round_trips_as_a_tagged_action():
    vote = Vote(yes=False)
    assert ACTION_ADAPTER.validate_json(vote.model_dump_json()) == vote


@pytest.mark.parametrize("payload", [
    {"kind": "vote", "yes": "yes"},
    {"kind": "vote", "yes": True, "seat": 3},
    {"kind": "nominate", "chancellor": 11},
    {"kind": "discard_policy", "policy_index": 3},
    {"kind": "enact_policy", "policy_index": 2},
    {"kind": "post_message", "text": "  "},
    {"kind": "request_veto", "text": "a message disguised as a veto"},
])
def test_malformed_actions_are_rejected(payload):
    with pytest.raises(ValidationError):
        ACTION_ADAPTER.validate_python(payload)


def test_legislation_offers_no_discussion_even_with_veto_unlocked():
    for stage in (
        ActionStage.PRESIDENT_DISCARD, ActionStage.CHANCELLOR_CHOICE,
        ActionStage.VETO_RESPONSE, ActionStage.CHANCELLOR_ENACT_AFTER_DENIAL,
    ):
        assert PostMessage not in action_types_for_stage(stage, veto_unlocked=True)
