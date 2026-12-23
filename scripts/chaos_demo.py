"""Archive a deterministic, offline demonstration of the election tracker."""

from contextlib import closing

from secret_bench.actions import ActionStage, Vote
from secret_bench.replay.store import archive_match, connect, default_database
from secret_bench.scripted import run_scripted, scripted_player


def demo_player(view):
    # A normal first government, then 1, 2 and 3 yes votes out of seven.
    if view.stage == ActionStage.VOTING and 2 <= view.board.round_number <= 4:
        return Vote(yes=view.seat < view.board.round_number)
    return scripted_player(view)


if __name__ == "__main__":
    board, replay = run_scripted(7, seed=2, players=dict.fromkeys(range(1, 8), demo_player))
    artifacts = {
        "public.json": board.model_dump_json().encode(),
        "replay.private.json": replay.model_dump_json().encode(),
        "public-events.jsonl": b"".join(event.model_dump_json().encode() + bytes([10]) for event in board.events),
    }
    with closing(connect(default_database())) as db, db:
        match_id = archive_match(db, "runs/scripted-chaos", replay, artifacts)
    print(f"Archived chaos demo #{match_id}")
