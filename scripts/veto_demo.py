"""Archive a scripted game with an approved veto followed by a denied veto."""

from contextlib import closing

from secret_bench.actions import ActionStage, RequestVeto, RespondToVeto
from secret_bench.replay.store import archive_match, connect, default_database
from secret_bench.scripted import run_scripted, scripted_player


def demo_player(view):
    if RequestVeto() in view.legal_actions:
        return RequestVeto()
    if view.stage == ActionStage.VETO_RESPONSE:
        first = not any(event.kind == "veto_resolved" for event in view.board.events)
        return RespondToVeto(approve=first)
    return scripted_player(view)


if __name__ == "__main__":
    board, replay = run_scripted(7, seed=10, players=dict.fromkeys(range(1, 8), demo_player))
    outcomes = [event.approved for event in board.events if event.kind == "veto_resolved"]
    if outcomes != [True, False]:
        raise RuntimeError("Expected one approved veto and one denial")
    artifacts = {
        "public.json": board.model_dump_json().encode(),
        "replay.private.json": replay.model_dump_json().encode(),
        "public-events.jsonl": b"".join(event.model_dump_json().encode() + bytes([10]) for event in board.events),
    }
    with closing(connect(default_database())) as db, db:
        match_id = archive_match(db, "runs/scripted-veto", replay, artifacts)
    print(f"Archived veto demo #{match_id}")
