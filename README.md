# Secret Bench

## View a replay

```sh
uv run secret-bench replay serve
```

Open <http://127.0.0.1:8765/>. Completed and interrupted CLI matches are saved automatically to `.replays.sqlite3` in the working directory, alongside the usual file outputs. Use `SECRET_BENCH_REPLAY_DB` to change the database for both commands, or `--replay-db` when playing and `replay serve --db` when viewing.

The viewer is read-only and shows the public board after each action and the acting player's reconstructed evidence before it. New matches use public names independent of hidden roles. They begin with a nomination, then discuss the proposed government before voting; later rounds still have pre-nomination discussion. Older replays retain their original opening. It is not a live match dashboard and does not capture internal reasoning. Treat the database as private: it contains hidden actions, roles, and historical run artifacts.

If the server is on a VPS, leave it bound to loopback. From Windows PowerShell, forward the port over SSH using your normal VPS login:

```powershell
ssh -N -L 8765:127.0.0.1:8765 user@your-vps
```

Keep that window open and visit <http://127.0.0.1:8765/> on Windows. If local port 8765 is busy, change the first `8765` in the SSH command to `8766` and open port 8766 in the browser URL instead. No VPS firewall changes are needed.

For offline examples of the election tracker, chaos, and both veto outcomes, run these commands and select the archived matches in the viewer.

```sh
uv run python scripts/chaos_demo.py
uv run python scripts/veto_demo.py
```

## Public characters

Each new match samples 5–10 distinct public names from the full cast of ten. Each name has a fixed portrait. The lineup is saved in the private replay, so resuming or viewing it keeps the original seats. Older replays keep their original positional names.

Use `--cast-seed 123` with `--seed 42` to repeat both the public lineup and game setup. With no cast seed, the lineup changes independently of the game seed. Omit `--cast-seed` when resuming.

## Run a scripted match

```sh
uv run secret-bench --players 7 --seed 42 --output-dir runs/scripted
```

This runs a complete match without a model provider and writes:

- `public-events.jsonl`: one event per line, flushed as the public board changes. It contains only `Board.events`; ballots appear only once the engine reveals them.
- `public.json`: the final board and complete public timeline.
- `replay.private.json`: the seed and ordered actions, including private decisions. Keep this out of player context. `Replay.model_validate_json(...)` loads it and `replay.rebuild()` reproduces the final board with the same engine. `replay.restore()` also accepts a partial replay and reconstructs its decision point.

[`Game`](src/secret_bench/engine.py) owns the rules and exposes `observe(seat)` and `apply(seat, action)`. [`run_scripted()`](src/secret_bench/scripted.py) passes only the seat's observation to each player function. An observation contains the board, the seat's own role and entitled private information, its legal choices, and whether it may post a message. An LLM adapter can use this same interface without changing the rules engine.

## Run mixed or all-LLM matches

Add `ANTHROPIC_API_KEY` to your ignored `.env`, then run:

```sh
uv run --env-file .env secret-bench --players 7 --seed 42 --all-llm \
  --prompt-cache --max-attempts 2 --output-dir runs/llm
```

The default is Claude Haiku 5.5 through the native Messages API: `low` effort, thinking disabled, and a 768-token output cap per call. For adaptive thinking on supported Claude models, pass `--thinking`; Haiku 5.5 then defaults to `medium` effort and a 4,096-token cap, overridable with `--reasoning-effort` and `--max-completion-tokens`. Thinking is discretionary on each call. The logs store token counts when the API reports them, not reasoning text. The estimated cost already includes any thinking tokens in billable output. Replace `--all-llm` with one or more `--llm-seat N` flags to leave the other seats scripted. All decisions run in one Python process with fresh seat-scoped calls. Use `--context-dir` if `RULES.md` and `prompts/` are not in the working directory. To follow public discussion, run `tail -F runs/llm/public-events.jsonl | jq -r --unbuffered 'select(.kind == "message") | "R\(.round_number) seat \(.author): \(.text)"'`.

### Paired discussion experiment

Use `--discussion-schedule open` for one debate per decision (replay v4). There is a single post-policy debate about the outgoing pair and either the next nomination or the pending power. With no power, the engine previews the incoming President and eligible Chancellors and goes directly to nomination afterward. After a power, failed election, approved veto or chaos, survivors discuss nominations with the updated board. The first nomination is immediate. Every nomination opens a fresh debate before sealed voting. No discussion occurs during legislation.

Open debates rotate the first speaker and give every living player one opportunity, without reserved officer turns. `reply_from` brings a waiting speaker forward or grants an immediate extra opportunity to someone who already spoke or passed (two extras per debate, at most one per player). Priority replies cannot invite another reply. An arrow in the transcript marks an invitation, not a guarantee of an answer. The model sees the live exchange separately from older messages; the same history cutoff applies. Use the default two rounds or more to keep the previous round's post-policy discussion available at nomination.

To experiment without playing a match, run `uv run --env-file .env python scripts/probe_window.py REPLAY.private.json NEW.private.jsonl 2 post_policy_discussion` (or e.g. `9 government_discussion`). This makes billable Haiku calls for just one window. It restores a trusted prefix, switches schedules just before the triggering action and stops before the next binding move. Only windows triggered by a non-discussion action are supported. When switching from a legacy replay the first open window starts after the current President, not at a hypothetical opener from a different history. Keep the output private. Use `--schedule current` for a full-sweep comparison.

Try `--discussion-schedule current` (full sweeps) versus `--discussion-schedule short-reply` with the same game and cast seeds and fresh output directories. Short windows give four initial turns, rotating who gets a turn while retaining the relevant candidate or both officeholders. A post may invite an eligible player by name to reply. At most two replies are added, no player can be invited twice, and a pending executive power is discussed in the post-policy window. Core gameplay and hidden-information rules are unchanged. Replays preserve their schedule on resume.

```sh
for seed in 42 73; do
  for schedule in current short-reply; do
    uv run --env-file .env secret-bench --players 7 --seed "$seed" --cast-seed 17 --all-llm \
      --thinking --reasoning-effort medium --retry-low-effort --strict-discussion \
      --public-briefing --discussion-schedule "$schedule" --prompt-cache \
      --max-completion-tokens 8192 --request-timeout 120 --max-cost-usd 1 \
      --output-dir "runs/discussion-$seed-$schedule"
  done
done
```

Both arms get the same verified public election briefing and use Claude's strict discussion arguments. With `--retry-low-effort`, a new decision begins at the configured effort; retries use `low` with adaptive thinking still enabled. The attempt log records the API stop reason and the effort for returned responses. If a discussion call keeps returning text without a tool, `--force-discussion-on-final-retry` optionally requires the discussion tool on the last low-effort retry. The agent still chooses what to post or whether to pass, but Claude may skip thinking on this recovery call. It is marked in the attempt log and never forces a binding move. Exhaustion still stops the match rather than silently voting or choosing for a player.

Each decision sends the same rules and seat briefing before a fresh observation, with tools restricted to currently legal actions and argument values. The default `--prompt-style grounded` adds an engine-derived header with the acting seat, stage, candidates, and policy counts, plus instructions to distinguish public events from claims and use discussion to influence the next decision for the seat's team. The prompt gives separate goals for nomination, government, post-policy, and executive discussion. Passing remains a strategic option, not the default. Use `--prompt-style original` to omit the grounding and stage-specific discussion guidance; the discussion tool stays the same. One tool call proposes one action; the engine still validates it. The seat's `private_history` is engine-recorded observations and choices (such as policy hands, investigation results, ballots, and discards), not a model diary or chat session.

Stable prompts let compatible providers reuse cached prefixes automatically. Cache hits depend on the endpoint and model; changes to the tool definitions can also limit reuse. The CLI reports cached prompt tokens when available. `llm-attempts.jsonl` records each call's latency, usage, and retry outcome without saving raw requests or responses. The run retries up to `--max-attempts` times per decision (default 3 total calls). For a slow local model, raise `--request-timeout` above the 60-second default. On exhaustion it writes the partial transcript and private replay and exits nonzero without substituting a scripted move.

To continue a saved partial match, pass `--resume runs/llm/replay.private.json` along with the same lineup and model/prompt settings and a new `--output-dir`. The seed and player count come from the replay. `--max-actions` counts both earlier and new actions. The new public stream and replay include the full match prefix; the new LLM attempt log covers only the continuation.

### Verified records, private check-ins and speaking styles

These harness options are independent. To reproduce the setup of the seven-seat notebook evaluation (new directory required):

```bash
uv run --env-file .env secret-bench --players 7 --all-llm --seed 42 --cast-seed 28 \
  --model claude-haiku-5-5 --thinking --reasoning-effort low --discussion-schedule open \
  --strict-discussion --retry-low-effort --force-discussion-on-final-retry \
  --max-attempts 4 --request-timeout 120 --max-cost-usd 1.50 \
  --public-briefing --notebook --voice-seed 37 --output-dir runs/notebook-example
```

- `--public-briefing` builds a record from public events up to the current decision. It shows who nominated whom, ballots only after simultaneous reveal, vetoes, policy sources, public Hitler checks and power targets. It never verifies a chat claim, discloses a hand or publishes an investigation result. The current status is restated after the live chat.
- `--notebook` adds one **billable** private check-in for each living LLM seat just before its ballot. This separate request can only call `record_note`, not cast a vote or post. It records a nonbinding lean, confidence, any self-reported shift attributed to a speaker in the current slate debate, a table read, a claim or commitment worth carrying forward, and a plan. That seat sees its two latest entries, including the new one when actually voting. Earlier information persists only if carried forward or present elsewhere in its observation. The interview is an intervention that may anchor a vote, not a transcript of internal reasoning or proof of persuasion.
- `--voice-seed N` assigns distinct, repeatable phrasing cues to seats, independent of game and cast seeds. It also asks speakers to challenge specific inconsistencies and skip agreement speeches. Only discussion turns get these instructions. No sampling parameters change. Rotate voice seeds across replicated matches to avoid confounding voice with faction or position.

The private replay contains every completed interview. **Do not distribute it as a public transcript.** The public board and events contain no notebook entries. In the trusted local viewer, select a player in Inspector after a vote and expand **Private notebook** in Omniscient or that player's POV. The viewer requests those reports separately, through the selected vote. This is not an access-control boundary. `--resume` restores notes automatically and reuses any completed check-in if its ballot had not yet been saved. Repeat the other CLI settings on resume. Interview retries and costs appear as `interview` in the same logs and use the same limits as game actions.

For an unaugmented comparison keep the game, cast and provider settings fixed and omit the three optional flags. Vary one option at a time in follow-up runs. Equal seeds do not make model responses deterministic or keep later decisions identical.

### Discussion tool

During each speaking opportunity, the harness offers only `discuss`: a nonempty `text` posts publicly, and `text: ""` passes. Outside discussion, the tool is unavailable. The engine still records the same post and pass actions, so existing replays remain readable. To probe Haiku on saved speaking turns, use `uv run --env-file .env python scripts/probe_discussion.py REPLAY.private.json PROBE.private.jsonl` and keep the output private.

The OpenAI-compatible adapter remains available explicitly with `--provider openai` and `OPENAI_*` settings. Both adapters use the same discussion tool.

### Control match cost

- By default, seats get structured public events, their own private record, and discussion posts from the current and previous round. Adjust with `--discussion-rounds N` or restore the entire transcript with `--full-history`. The canonical board and replay always keep every event. Each attempt logs the discussion cutoff and how many posts were omitted.
- If discussion is closed and only one concrete action is legal (for example, Policy Peek), the harness applies it without a provider call. `llm-forced.jsonl` records these decisions separately from `llm-attempts.jsonl`.
- `--prompt-cache` marks five-minute Claude cache breakpoints (writes are billed). Discussion, interview and voting calls share the common system instructions and the public board across seats, then append live posts as separate blocks. The role briefing, seat-specific observation, legal name lists and notebook follow the last shared breakpoint. Claude hashes tools before system text, so changing reply and influence name lists are provided as exact `allowed_arguments` with validation in Python rather than changing the provider's schema on every turn. Other decisions use system caching only. OpenAI gets a stable cache routing key and may cache automatically without this flag. Neither adapter maintains a provider conversation.
- `llm-cost.json` reports tokens, cache reads/writes, and estimated USD by stage and for retries. USD estimates cover the official APIs for `claude-opus-5-6`, `claude-haiku-5-5`, `claude-sonnet-4-6`, and `gpt-5.4-nano`; other endpoints/models still report tokens. `--max-cost-usd N` stops **before the next provider call**, including retries, after reported estimated cost reaches the limit. For most models one call can take the estimate over the limit, and missing usage is counted but not priced. Opus 5.6 additionally reserves the full output cap and a conservative input allowance at the cache-write rate before each request. For missing usage the reserve is retained for the rest of that run. This is a local cost estimate, not a provider billing guarantee. On resume, specify only the remaining budget; the limit applies to the new segment.

Opus 5.6 requires `--thinking` and defaults to medium effort, 8,192 output tokens (including adaptive thinking) and a 300-second HTTP timeout. Example for a single seven-seat run:

```bash
uv run --env-file .env secret-bench --players 7 --all-llm --seed 42 --cast-seed 28 \
  --model claude-opus-5-6 --thinking --reasoning-effort medium --discussion-schedule open \
  --strict-discussion --public-briefing --notebook --voice-seed 37 --prompt-cache \
  --max-attempts 4 --max-cost-usd 20 --output-dir runs/opus-medium-example
```

## Board

[`Board`](src/secret_bench/board.py) is the same snapshot for every seat. It uses neutral seat numbers and exposes the rotation, living seats, round and phase, candidates, term limits, Election Tracker, enacted Policies, power schedule, veto availability, and any final result.

Its timeline contains only public events: discussion posts, nominations, simultaneous ballot reveals (with any public Chancellor Hitler check), enacted Policies and their source, veto requests and decisions, and the use and public targets of executive powers. Discussion posts are player claims, not verified facts. An investigation publishes the target, not their loyalty; Policy Peek publishes the action, not the Policies.

`Board.events` is the complete, append-only public memory. The harness sends a fresh, seat-scoped board on every decision, not old snapshots or provider chat history. The optional discussion cutoff only removes older posts from the agent-facing copy, applies the same rule to every seat, and is logged. Structured events and the canonical board are never trimmed.

Roles, hidden Policies, pending ballots, investigation results, the seed, and the full replay are not board fields. The engine owns transitions, controls when public events are emitted, and builds seat-specific observations separately. See [Rules](RULES.md) and [match-start context](prompts/README.md).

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

The default `current` schedule gives each living seat one post or pass in seat order. Post-Policy discussion instead starts with the President and Chancellor, continues through the other living seats in order, and ends with a reply opportunity for each officeholder. Discussion is never available during legislation.

Run tests with `uv run pytest`.
