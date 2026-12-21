def main() -> None:
    from argparse import ArgumentParser
    from pathlib import Path

    from .scripted import run_scripted

    parser = ArgumentParser(description="Play a seeded game with scripted players.")
    parser.add_argument("--players", type=int, choices=range(5, 11), default=7)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--output-dir", type=Path, default=Path("runs/scripted"))
    args = parser.parse_args()

    board, replay = run_scripted(args.players, seed=args.seed)
    result = board.result
    assert result is not None
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "public.json").write_text(board.model_dump_json(indent=2) + "\n", encoding="utf-8")
    (args.output_dir / "replay.private.json").write_text(replay.model_dump_json(indent=2) + "\n", encoding="utf-8")
    print(f"{result.winner.title()} win in round {board.round_number}: {result.reason.value}")
    print(f"Public transcript and private replay: {args.output_dir}")
