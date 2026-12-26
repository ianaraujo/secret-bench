"""Fork one discussion from a trusted replay. Never play the following binding move."""

import argparse
from dataclasses import asdict
import json
import os
from pathlib import Path

import httpx

from secret_bench.actions import ActionStage
from secret_bench.adapters.claude import ClaudeCompatible, THINKING_MAX_TOKENS
from secret_bench.agents import LLMPlayer, PromptContext
from secret_bench.engine import DiscussionSchedule, Game
from secret_bench.scripted import Replay


def fork_window(replay: Replay, number: int, stage: ActionStage, schedule: DiscussionSchedule) -> Game:
    if not stage.value.endswith("_discussion"):
        raise ValueError("Expected a discussion stage")
    index = next((i for i, record in enumerate(replay.actions)
                  if record.round_number == number and record.stage == stage), None)
    if not index:
        raise ValueError("Need a recorded window preceded by a binding action")
    trigger = replay.actions[index - 1]
    game = replay.model_copy(update={"actions": replay.actions[:index - 1]}).restore()
    if game.observe(trigger.seat).can_post_message:
        raise ValueError("Choose a window opened by a binding action, not by another discussion")
    # Only this disposable branch switches schedules. Preserve all prior evidence;
    # let the engine build the new queue when the recorded trigger is applied.
    game._discussion_schedule = schedule
    game.apply(trigger.seat, trigger.action)
    if game.stage != stage or game.board.round_number != number:
        raise ValueError("Requested window does not exist on this schedule")
    return game


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("replay", type=Path)
    parser.add_argument("output", type=Path, help="New private JSONL file")
    parser.add_argument("round", type=int)
    parser.add_argument("stage", choices=[s.value for s in ActionStage if s.value.endswith("_discussion")])
    parser.add_argument("--schedule", choices=("current", "open", "short-reply"), default="open")
    args = parser.parse_args()
    replay = Replay.model_validate_json(args.replay.read_bytes())
    stage = ActionStage(args.stage)
    game = fork_window(replay, args.round, stage, args.schedule)
    context = PromptContext.load(Path.cwd(), discussion_rounds=2, discussion_schedule=args.schedule)
    key = os.environ["ANTHROPIC_API_KEY"]
    with args.output.open("x", encoding="utf-8") as log, httpx.Client(
        base_url="https://api.anthropic.com/v1", headers={"x-api-key": key}, timeout=120,
    ) as client:
        provider = ClaudeCompatible(client, thinking=True, effort="low", max_tokens=THINKING_MAX_TOKENS,
                                    strict_discussion=True, force_discussion_on_final_retry=True)
        while game.stage == stage and game.board.round_number == args.round:
            seat, = game.acting_seats
            view = game.observe(seat)
            if not view.can_post_message:
                raise ValueError("Probe reached a non-discussion decision")
            attempts = []
            player = LLMPlayer(provider, context, max_attempts=3, log_attempt=attempts.append)
            record = {"round": args.round, "stage": stage, "schedule": args.schedule,
                      "speaker": game.player_names[seat - 1], "invited_by": view.reply_requested_by}
            try:
                action = player(view)
                game.apply(seat, action)
                record["action"] = action.model_dump(mode="json")
            finally:
                record["attempts"] = [asdict(a) for a in attempts]
                print(json.dumps(record), file=log, flush=True)
    print(f"Stopped before {game.stage.value}")


if __name__ == "__main__":
    main()
