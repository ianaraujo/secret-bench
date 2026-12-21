# Secret Bench

## Run a scripted match

```sh
uv run secret-bench --players 7 --seed 42 --output-dir runs/scripted
```

This runs a complete match without a model provider and writes two files:

- `public.json`: the final board and complete public timeline.
- `replay.private.json`: the seed and ordered actions, including private decisions. Keep this out of player context. `Replay.model_validate_json(...)` loads it and `replay.rebuild()` reproduces the final board with the same engine.

[`Game`](src/secret_bench/engine.py) owns the rules and exposes `observe(seat)` and `apply(seat, action)`. [`run_scripted()`](src/secret_bench/scripted.py) passes only the seat's observation to each player function. An observation contains the board, the seat's own role and entitled private information, its legal choices, and whether it may post a message. An LLM adapter can use this same interface without changing the rules engine.

## Board

[`Board`](src/secret_bench/board.py) is the same snapshot for every seat. It uses neutral seat numbers and exposes the rotation, living seats, round and phase, candidates, term limits, Election Tracker, enacted Policies, power schedule, veto availability, and any final result.

Its timeline contains only public events: discussion posts, nominations, simultaneous ballot reveals (with any public Chancellor Hitler check), enacted Policies and their source, veto requests and decisions, and the use and public targets of executive powers. Discussion posts are player claims, not verified facts. An investigation publishes the target, not their loyalty; Policy Peek publishes the action, not the Policies.

`Board.events` is the complete, append-only public memory. Send the current board, including this history, on every decision. Do not send old snapshots or rely on provider chat history. Keep all public events for the first benchmark runs. If context becomes a constraint, trim older discussion only in the agent-facing view, keep all structured events, apply the same cutoff to every seat, and log what was shown. Do not summarize or trim the canonical board.

Roles, faction-linked character names, hidden Policies, pending ballots, investigation results, the seed, and the full replay are not board fields. The engine owns transitions, controls when public events are emitted, and builds seat-specific observations separately. See [Rules](RULES.md) and [match-start context](prompts/README.md).

```python
from secret_bench.board import Board

board = Board.initial(7, first_presidential_candidate=4)
public_observation = board.model_dump(mode="json")
```

## Player actions

[`actions.py`](src/secret_bench/actions.py) defines the Pydantic payloads accepted from scripted players or provider adapters. JSON payloads are tagged by `kind`, for example `{"kind": "nominate", "chancellor": 4}`. The engine identifies the acting seat separately; a payload cannot choose who is acting.

| Stage | Who acts | Available actions |
|---|---|---|
| Nomination, government, post-Policy, or executive discussion | The designated living speaker | `PostMessage` or `PassDiscussion` for their current opportunity |
| Nomination | Presidential Candidate | `Nominate` another living, eligible seat |
| Voting | Each living seat, including both candidates | One `Vote`; the engine reveals all ballots together |
| President's legislative choice | President | `DiscardPolicy` by index from the three private options |
| Chancellor's legislative choice | Chancellor | `EnactPolicy` by index from the two private options, or `RequestVeto` if unlocked |
| Veto response | President | `RespondToVeto` to approve or decline |
| After veto denial | Chancellor | `EnactPolicy` only; no second veto request |
| Executive action | President | Exactly the pending power: `InvestigateLoyalty`, `CallSpecialElection`, `PeekPolicies`, or `ExecutePlayer` |
| Automatic steps or finished game | No player | None |

`action_types_for_stage()` selects the applicable schemas. The engine narrows those to legal choices for each seat and rejects actions outside that set. Hand indices are zero-based positions in the acting seat's private hand; an enacted Policy is public, not the index or the other options. Setup, ballot reveals, chaos, Hitler checks, and advancing the rotation are automatic, not player actions.

Discussion gives each living seat one post or pass in seat order. Post-Policy discussion instead starts with the President and Chancellor, continues through the other living seats in order, and ends with a reply opportunity for each officeholder. Discussion is never available during legislation.

Run tests with `uv run pytest`.
