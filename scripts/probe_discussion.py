"""Probe Haiku discussion on fixed, seat-scoped replay observations."""

import argparse
from collections import Counter, defaultdict
from dataclasses import asdict
import json
import os
from pathlib import Path
from random import Random

import httpx

from secret_bench.adapters.claude import ClaudeCompatible
from secret_bench.agents import Attempt, LLMPlayer, PromptContext
from secret_bench.costs import official_pricing
from secret_bench.scripted import PlayerError, Replay


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("replay", type=Path, help="Trusted private replay")
    parser.add_argument("output", type=Path, help="Private output JSONL; must not exist")
    args = parser.parse_args()
    if not (key := os.getenv("ANTHROPIC_API_KEY")):
        parser.error("Set ANTHROPIC_API_KEY")
    replay = Replay.model_validate_json(args.replay.read_bytes())
    game = replay.new_game()
    by_stage = defaultdict(list)
    for index, step in enumerate(replay.actions):
        view = game.observe(step.seat)
        if view.can_post_message:
            by_stage[view.stage].append((index, view))
        game.apply(step.seat, step.action)

    rng = Random(271)
    context = PromptContext.load(Path.cwd(), discussion_rounds=2)
    pricing = official_pricing("api.anthropic.com", "claude", "claude-haiku-5-5")
    assert pricing is not None
    results = Counter()
    with args.output.open("x", encoding="utf-8") as log, \
            httpx.Client(base_url="https://api.anthropic.com/v1", headers={"x-api-key": key}, timeout=30) as client:
        provider = ClaudeCompatible(client, prompt_cache=True)
        for options in by_stage.values():
            for index, view in rng.sample(options, k=min(4, len(options))):
                attempts: list[Attempt] = []
                player = LLMPlayer(provider, context, max_attempts=1, log_attempt=attempts.append)
                try:
                    action = player(view).model_dump(mode="json")
                except PlayerError:
                    action = {"kind": "failed"}
                results[action["kind"]] += 1
                log.write(json.dumps({"before_action_index": index, "action": action,
                                      "attempts": [asdict(a) for a in attempts],
                                      "estimated_cost_usd": sum(pricing.estimate(a.usage) or 0 for a in attempts)})
                          + "\n")
                log.flush()
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
