def main() -> None:
    import sys

    if sys.argv[1:2] == ["replay"]:
        from .replay.web import serve_cli

        serve_cli(sys.argv[2:])
        return

    from argparse import ArgumentParser
    from dataclasses import asdict
    import json
    import math
    import os
    from pathlib import Path

    import httpx

    from .adapters.claude import ClaudeCompatible, DEFAULT_MAX_TOKENS, DEFAULT_MODEL, THINKING_MAX_TOKENS
    from .adapters.openai import OpenAICompatible
    from .agents import Attempt, ForcedDecision, LLMPlayer, PromptContext, Provider
    from .board import BoardEvent
    from .costs import MatchCosts, official_pricing
    from .replay.store import default_database, save_run
    from .scripted import MatchInterrupted, Replay, run_scripted, scripted_player

    parser = ArgumentParser(description="Play a seeded game with scripted and/or LLM players.",
                            epilog="Use 'secret-bench replay serve' to view archived matches.")
    parser.add_argument("--players", type=int, choices=range(5, 11), help="Default: 7 for a new match")
    parser.add_argument("--seed", type=int, help="Default: 42 for a new match")
    parser.add_argument("--cast-seed", type=int, help="Repeat a public cast independently of the game seed")
    parser.add_argument("--resume", type=Path, help="Resume a trusted private replay into a new output directory")
    parser.add_argument("--output-dir", type=Path, help="Defaults to runs/scripted or runs/llm")
    parser.add_argument("--replay-db", type=Path, default=default_database(),
                        help="Private archive (default: .replays.sqlite3)")
    lineup = parser.add_mutually_exclusive_group()
    lineup.add_argument("--llm-seat", type=int, action="append", default=[],
                        help="Replace this seat (1-based) with an LLM; repeat for multiple seats")
    lineup.add_argument("--all-llm", action="store_true", help="Use the LLM for every seat")
    parser.add_argument("--provider", choices=("claude", "openai"), default="claude",
                        help="Claude-compatible Messages (default) or OpenAI-compatible Chat Completions")
    parser.add_argument("--model", help="Provider model ID (Claude defaults to claude-haiku-5-5)")
    parser.add_argument("--seat-model", action="append", default=[], metavar="SEAT=MODEL",
                        help="Override a selected LLM seat's model on the same provider; repeatable")
    parser.add_argument("--base-url", help="API base URL without /chat/completions or /messages")
    parser.add_argument("--context-dir", type=Path, default=Path.cwd(), help="Directory with RULES.md and prompts/")
    parser.add_argument("--prompt-style", choices=("original", "grounded"), default="grounded",
                        help="Use original prompts or add an explicit decision-facts header")
    parser.add_argument("--discussion-schedule", choices=("current", "short-reply", "open"),
                        help="Full sweeps (default), short windows, or merged debates with immediate replies")
    parser.add_argument("--public-briefing", action="store_true", help="Give agents a verified public election ledger")
    parser.add_argument("--notebook", action="store_true", help="Interview each LLM before voting; retain its two latest notes")
    parser.add_argument("--voice-seed", type=int, help="Assign reproducible discussion styles independently of roles")
    parser.add_argument("--strict-discussion", action="store_true", help="Constrain Claude discussion arguments to the tool schema")
    history = parser.add_mutually_exclusive_group()
    history.add_argument("--discussion-rounds", type=int, default=2,
                         help="Include public posts from this many recent rounds, including the current one")
    history.add_argument("--full-history", action="store_true", help="Include all public posts in seat prompts")
    parser.add_argument("--prompt-cache", action="store_true",
                        help="Request Claude prefix caching or an OpenAI prefix routing key")
    parser.add_argument("--max-cost-usd", type=float,
                        help="Stop before the next provider call once reported estimated spend reaches this limit")
    parser.add_argument("--max-attempts", type=int, default=3, help="Maximum provider calls per decision")
    parser.add_argument("--max-actions", type=int, default=2000, help="Stop after this many accepted actions")
    parser.add_argument("--request-timeout", type=float, help="Provider timeout in seconds (60, or 300 for Opus 5.6)")
    parser.add_argument("--thinking", action="store_true", help="Enable adaptive thinking for Claude LLMs")
    parser.add_argument("--reasoning-effort", choices=("none", "minimal", "low", "medium", "high"),
                        help="Optional reasoning setting for models that support it")
    parser.add_argument("--retry-low-effort", action="store_true", help="Run Claude thinking retries at low effort")
    parser.add_argument("--force-discussion-on-final-retry", action="store_true",
                        help="If discussion retries still fail, require just the discuss tool on the last attempt")
    parser.add_argument("--max-completion-tokens", type=int,
                        help="Optional per-request cap on output and reasoning tokens")
    args = parser.parse_args()
    resume = None
    if args.resume is not None:
        if args.cast_seed is not None:
            parser.error("--resume keeps the saved lineup, omit --cast-seed")
        if args.output_dir is None or args.output_dir.resolve() == args.resume.resolve().parent:
            parser.error("--resume requires a different --output-dir from the source replay")
        try:
            resume = Replay.model_validate_json(args.resume.read_bytes())
        except (OSError, ValueError):
            parser.error("Cannot read --resume as a private replay")
        if args.players not in (None, resume.player_count) or args.seed not in (None, resume.seed):
            parser.error("--players and --seed must match the replay when resuming")
        if args.discussion_schedule not in (None, resume.discussion_schedule):
            parser.error("--discussion-schedule must match the replay when resuming")
        args.players, args.seed = resume.player_count, resume.seed
        args.discussion_schedule = resume.discussion_schedule
    else:
        args.players = args.players if args.players is not None else 7
        args.seed = args.seed if args.seed is not None else 42
    args.discussion_schedule = args.discussion_schedule or "current"
    seats = list(range(1, args.players + 1)) if args.all_llm else sorted(args.llm_seat)
    model_overrides: dict[int, str] = {}
    for entry in args.seat_model:
        seat_text, _, model = entry.partition("=")
        try:
            seat = int(seat_text)
        except ValueError:
            parser.error("--seat-model requires SEAT=MODEL")
        if not model.strip() or seat not in seats or seat in model_overrides:
            parser.error("--seat-model requires a model and a unique selected LLM seat")
        model_overrides[seat] = model.strip()
    output = args.output_dir or Path("runs/llm" if seats else "runs/scripted")
    if args.max_actions < 1:
        parser.error("--max-actions must be positive")
    if args.discussion_rounds < 1:
        parser.error("--discussion-rounds must be positive")
    if args.max_cost_usd is not None and (not seats or not math.isfinite(args.max_cost_usd) or args.max_cost_usd <= 0):
        parser.error("--max-cost-usd requires LLM seats and a positive, finite amount")
    if (args.notebook or args.voice_seed is not None) and not seats:
        parser.error("--notebook and --voice-seed require LLM seats")
    saved_notes = resume.notebook if resume is not None else None
    notebooks = None
    if args.notebook or saved_notes is not None:
        notebooks = {seat: [e for e in (saved_notes or ()) if e.seat == seat] for seat in range(1, args.players + 1)}
    if args.strict_discussion and (not seats or args.provider != "claude"):
        parser.error("--strict-discussion requires Claude LLM seats")
    if args.force_discussion_on_final_retry and not args.retry_low_effort:
        parser.error("--force-discussion-on-final-retry requires --retry-low-effort")
    if args.retry_low_effort and not args.thinking:
        parser.error("--retry-low-effort requires --thinking")
    if args.thinking and (not seats or args.provider != "claude"):
        parser.error("--thinking requires Claude LLM seats")
    if seats:
        if not 1 <= seats[0] <= seats[-1] <= args.players:
            parser.error("--llm-seat must be between 1 and --players")
        if len(seats) != len(set(seats)):
            parser.error("Each --llm-seat may be specified only once")
        if args.provider == "claude":
            args.model = args.model or os.getenv("ANTHROPIC_MODEL") or DEFAULT_MODEL
            args.base_url = args.base_url or os.getenv("ANTHROPIC_BASE_URL") or "https://api.anthropic.com/v1"
            key_var, default_host = "ANTHROPIC_API_KEY", "api.anthropic.com"
            if args.reasoning_effort in ("none", "minimal"):
                parser.error("Claude uses low, medium, or high effort")
            use_opus = "claude-opus-5-6" in {args.model, *model_overrides.values()}
            if use_opus and not args.thinking:
                parser.error("Claude Opus 5.6 requires --thinking (adaptive)")
            if args.max_completion_tokens is None:
                args.max_completion_tokens = 8192 if use_opus else THINKING_MAX_TOKENS if args.thinking else DEFAULT_MAX_TOKENS
            if use_opus and args.request_timeout is None:
                args.request_timeout = 300.0
        else:
            args.model = args.model or os.getenv("OPENAI_MODEL")
            args.base_url = args.base_url or os.getenv("OPENAI_BASE_URL") or "https://api.openai.com/v1"
            key_var, default_host = "OPENAI_API_KEY", "api.openai.com"
            if not args.model:
                parser.error("OpenAI LLM seats require --model or OPENAI_MODEL")
        if args.max_attempts < 1:
            parser.error("--max-attempts must be positive")
        if args.request_timeout is None:
            args.request_timeout = 60.0
        if not math.isfinite(args.request_timeout) or args.request_timeout <= 0:
            parser.error("--request-timeout must be a positive, finite number")
        if args.max_completion_tokens is not None and args.max_completion_tokens < 1:
            parser.error("--max-completion-tokens must be positive")
        try:
            url = httpx.URL(args.base_url)
        except httpx.InvalidURL:
            parser.error("--base-url must be a valid HTTP(S) API base URL")
        if not url.host or url.scheme not in {"http", "https"} or url.query or url.fragment:
            parser.error("--base-url must be an HTTP(S) API base URL without a query or fragment")
        key = os.getenv(key_var)
        if url.host == default_host and not key:
            parser.error(f"Set {key_var} to use {default_host}")
        headers: dict[str, str] = {}
        if key:
            headers = {"x-api-key": key} if args.provider == "claude" else {"Authorization": f"Bearer {key}"}
        pricing = official_pricing(url.host, args.provider, args.model)
        seat_models = {seat: model_overrides.get(seat, args.model) for seat in seats}
        model_efforts = {model: args.reasoning_effort or
                         (("medium" if args.thinking else "low")
                          if args.provider == "claude" and model in (DEFAULT_MODEL, "claude-opus-5-6") else None)
                         for model in set(seat_models.values()) | {args.model}}
        seat_pricing = {seat: official_pricing(url.host, args.provider, model)
                        for seat, model in model_overrides.items()}
        active_prices = [seat_pricing.get(seat, pricing) for seat in seats]
        if args.max_cost_usd is not None and any(price is None for price in active_prices):
            parser.error("--max-cost-usd requires a known official price for every selected model")
        costs = MatchCosts(pricing, args.max_cost_usd, seat_pricing=seat_pricing)
        try:
            context = PromptContext.load(args.context_dir, style=args.prompt_style,
                                         discussion_rounds=None if args.full_history else args.discussion_rounds,
                                         discussion_schedule=args.discussion_schedule, public_briefing=args.public_briefing,
                                         voice_seed=args.voice_seed)
        except OSError as exc:
            parser.error(f"Cannot load context from {args.context_dir}: {exc}")

    output.mkdir(parents=True, exist_ok=True)
    interrupted = None
    public_log = (output / "public-events.jsonl").open("w", encoding="utf-8")

    def log_public_event(event: BoardEvent) -> None:
        public_log.write(event.model_dump_json() + "\n")
        public_log.flush()

    try:
        if seats:
            cached = reported = 0
            with (output / "llm-attempts.jsonl").open("w", encoding="utf-8") as log, \
                    (output / "llm-forced.jsonl").open("w", encoding="utf-8") as forced_log, \
                    httpx.Client(base_url=url, headers=headers, timeout=args.request_timeout) as client:
                log.write(json.dumps({"provider": args.provider, "model": args.model,
                                      "llm_seats": seats, "seat_models": seat_models, "prompt_style": args.prompt_style,
                                      "discussion_format": "single-tool", "discussion_message_style": "body-only",
                                      "discussion_schedule": args.discussion_schedule, "public_briefing": args.public_briefing,
                                      "ledger": args.public_briefing, "notebook": notebooks is not None,
                                      "voice_seed": args.voice_seed,
                                      "retry_reasoning_effort": "low" if args.retry_low_effort else None,
                                      "strict_discussion": args.strict_discussion,
                                      "force_discussion_on_final_retry": args.force_discussion_on_final_retry,
                                      "player_references": "names",
                                      "discussion_rounds": context.discussion_rounds, "prompt_cache": args.prompt_cache,
                                      "max_cost_usd": args.max_cost_usd,
                                      "resumed_after_actions": len(resume.actions) if resume is not None else 0,
                                      "max_attempts": args.max_attempts, "max_actions": args.max_actions,
                                      "request_timeout": args.request_timeout,
                                      "reasoning_effort": model_efforts[args.model],
                                      "seat_reasoning_effort": {seat: model_efforts[model]
                                                                for seat, model in seat_models.items()},
                                      "thinking_disabled": not args.thinking if args.provider == "claude" else None,
                                      "max_completion_tokens": args.max_completion_tokens}) + "\n")
                log.flush()

                def log_attempt(attempt: Attempt) -> None:
                    nonlocal cached, reported
                    estimate = costs.add(attempt)
                    log.write(json.dumps({**asdict(attempt), "model": seat_models[attempt.seat],
                                          "estimated_cost_usd": estimate}) + "\n")
                    log.flush()
                    if attempt.usage.cached_prompt_tokens is not None:
                        cached += attempt.usage.cached_prompt_tokens
                        reported += 1

                def log_forced(decision: ForcedDecision) -> None:
                    costs.forced_by_stage[decision.stage] = costs.forced_by_stage.get(decision.stage, 0) + 1
                    forced_log.write(json.dumps(asdict(decision)) + "\n")
                    forced_log.flush()

                players = dict.fromkeys(range(1, args.players + 1), scripted_player)
                providers: dict[str, Provider] = {}
                for model in set(seat_models.values()):
                    if args.provider == "claude":
                        providers[model] = ClaudeCompatible(client, model, effort=model_efforts[model],
                                                            max_tokens=args.max_completion_tokens,
                                                            prompt_cache=args.prompt_cache, thinking=args.thinking,
                                                            retry_effort="low" if args.retry_low_effort else None,
                                                            strict_discussion=args.strict_discussion,
                                                            force_discussion_on_final_retry=args.force_discussion_on_final_retry,
                                                            reserve_request=costs.reserve_opus if model == "claude-opus-5-6" else None)
                    else:
                        providers[model] = OpenAICompatible(client, model, reasoning_effort=args.reasoning_effort,
                                                            max_completion_tokens=args.max_completion_tokens,
                                                            prompt_cache=args.prompt_cache)
                for seat in seats:
                    players[seat] = LLMPlayer(providers[seat_models[seat]], context, args.max_attempts, log_attempt,
                                              before_attempt=costs.before_attempt, log_forced=log_forced,
                                              notebook=notebooks[seat] if notebooks is not None else None)
                try:
                    board, replay = run_scripted(args.players, seed=args.seed, cast_seed=args.cast_seed, players=players,
                                                 max_actions=args.max_actions, on_public_event=log_public_event,
                                                 resume=resume, discussion_schedule=args.discussion_schedule)
                finally:
                    (output / "llm-cost.json").write_text(json.dumps(costs.report(), indent=2) + "\n", encoding="utf-8")
                    if any(price is not None for price in active_prices):
                        print(f"Estimated cost: ${costs.total.estimated_cost_usd:.6f} "
                              f"({costs.total.calls} calls; {costs.total.calls_without_usage} without usage)")
                    if reported:
                        print(f"Cached prompt tokens: {cached} ({reported} responses reported cache usage)")
                    else:
                        print("Cached prompt tokens: not reported by provider")
        else:
            board, replay = run_scripted(args.players, seed=args.seed, cast_seed=args.cast_seed, max_actions=args.max_actions,
                                         on_public_event=log_public_event, resume=resume,
                                         discussion_schedule=args.discussion_schedule)
    except MatchInterrupted as exc:
        interrupted = exc
        board, replay = exc.board, exc.replay
    finally:
        public_log.close()

    if notebooks is not None:
        replay = replay.model_copy(update={"notebook": tuple(e for notes in notebooks.values() for e in notes)})
    (output / "public.json").write_text(board.model_dump_json(indent=2) + "\n", encoding="utf-8")
    (output / "replay.private.json").write_text(replay.model_dump_json(indent=2) + "\n", encoding="utf-8")
    match_id = save_run(args.replay_db, output, replay, llm=bool(seats))
    print(f"Archived replay #{match_id} in {args.replay_db}")
    if interrupted is not None:
        raise SystemExit(f"Match interrupted: {interrupted}. Partial transcript and replay: {output}")
    result = board.result
    assert result is not None
    print(f"{result.winner.title()} win in round {board.round_number}: {result.reason.value}")
    print(f"Public transcript and private replay: {output}")
