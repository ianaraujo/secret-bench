"""Private SQLite archive and engine-built replay frames (no provider calls)."""

import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Iterator, Mapping

from ..agents import public_election_facts
from ..briefing import voice
from ..player_names import named_references
from ..scripted import Replay

SCHEMA = """
CREATE TABLE IF NOT EXISTS matches (
    id INTEGER PRIMARY KEY,
    label TEXT NOT NULL,
    player_count INTEGER NOT NULL,
    action_count INTEGER NOT NULL,
    result TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS frames (
    match_id INTEGER NOT NULL REFERENCES matches(id),
    step INTEGER NOT NULL,
    payload TEXT NOT NULL,
    PRIMARY KEY (match_id, step)
);
CREATE TABLE IF NOT EXISTS artifacts (
    id INTEGER PRIMARY KEY,
    match_id INTEGER REFERENCES matches(id),
    path TEXT NOT NULL,
    content BLOB NOT NULL
);
"""
SCHEMA_VERSION = 1
RUN_FILES = ("replay.private.json", "public.json", "public-events.jsonl")
LLM_FILES = ("llm-attempts.jsonl", "llm-forced.jsonl", "llm-cost.json")


def default_database() -> Path:
    return Path(os.environ.get("SECRET_BENCH_REPLAY_DB", ".replays.sqlite3"))


def connect(path: Path, *, read_only: bool = False) -> sqlite3.Connection:
    if read_only:
        db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        os.close(os.open(path, os.O_CREAT | os.O_RDWR, 0o600))
        db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version == 0 and not read_only:
        db.executescript(f"BEGIN; {SCHEMA} PRAGMA user_version = {SCHEMA_VERSION}; COMMIT;")
    elif version != SCHEMA_VERSION:
        db.close()
        raise ValueError(f"Unsupported replay database version: {version}")
    return db


def _header(files: Mapping[str, bytes]) -> dict:
    lines = files.get("llm-attempts.jsonl", b"").splitlines()
    return json.loads(lines[0]) if lines else {}


def _evidence_note(header: dict, *, seat: int, step: int, round_number: int) -> dict:
    seats = header.get("llm_seats", [header.get("llm_seat")])
    if (step <= header.get("resumed_after_actions", 0) or seat not in seats
            or "discussion_rounds" not in header):
        return {"discussion_from_round": None, "history_known": False}
    rounds = header["discussion_rounds"]
    return {"discussion_from_round": max(1, round_number - rounds + 1) if rounds else None,
            "history_known": True}


def build_frames(replay: Replay, files: Mapping[str, bytes]) -> Iterator[dict]:
    """Save each board without its full history; emit every public event only once."""
    game = replay.new_game()
    header = _header(files)
    named = replay.version >= 2 or header.get("player_references") == "names"
    roster = [{"seat": item.seat, "character": {
        "name": game.player_names[item.seat - 1],
        "role": item.role,
    }} for item in game.private_roster]
    yield {"board": game.board.model_dump(mode="json", exclude={"events"}),
           "events": [], "decision": None, "private_roster": roster}
    for step, record in enumerate(replay.actions, start=1):
        if (game.board.round_number, game.stage) != (record.round_number, record.stage):
            raise ValueError(f"Replay action {step} does not match the round and stage")
        observation = game.observe(record.seat)
        view = observation.model_dump(mode="json", exclude={"board", "player_names"})
        named_evidence = replay.version >= 2 or (named and step > header.get("resumed_after_actions", 0))
        if header.get("public_briefing") and step > header.get("resumed_after_actions", 0):
            view["public_election_facts"] = public_election_facts(observation, ledger=header.get("ledger", False))
        if (header.get("voice_seed") is not None and observation.can_post_message
                and record.seat in header["llm_seats"] and step > header.get("resumed_after_actions", 0)):
            view["voice"] = voice(header["voice_seed"], record.seat)
        event_count = len(game.board.events)
        game.apply(record.seat, record.action)
        # Peek is a private outcome, separate from the pre-decision evidence.
        outcome = {}
        if record.action.kind == "peek_policies":
            seen = game.observe(record.seat).private_history[-1]
            outcome["private_peek"] = seen.model_dump(mode="json")["policies"]
        yield {
            **outcome,
            "board": game.board.model_dump(mode="json", exclude={"events"}),
            "events": [event.model_dump(mode="json") for event in game.board.events[event_count:]],
            "decision": {
                "record": record.model_dump(mode="json"),
                "evidence": named_references(view, game.player_names) if named_evidence else view,
                "named_evidence": named_evidence,
                **_evidence_note(header, seat=record.seat, step=step, round_number=record.round_number),
            },
        }
    if "public.json" in files and game.board.model_dump(mode="json") != json.loads(files["public.json"]):
        raise ValueError("Rebuilt board does not match the saved public board")


def archive_match(db: sqlite3.Connection, label: str, replay: Replay, files: Mapping[str, bytes]) -> int:
    """Insert a match inside the caller's transaction; roll back if validation fails."""
    match_id = db.execute(
        "INSERT INTO matches (label, player_count, action_count) VALUES (?, ?, ?)",
        (label, replay.player_count, len(replay.actions)),
    ).lastrowid
    for step, frame in enumerate(build_frames(replay, files)):
        db.execute("INSERT INTO frames VALUES (?, ?, ?)", (match_id, step, json.dumps(frame)))
    result = frame["board"]["result"]
    db.execute("UPDATE matches SET result = ? WHERE id = ?", (result and result["winner"], match_id))
    db.executemany("INSERT INTO artifacts (match_id, path, content) VALUES (?, ?, ?)",
                   ((match_id, path, content) for path, content in files.items()))
    return match_id


def save_run(database: Path, output: Path, replay: Replay, *, llm: bool) -> int:
    names = RUN_FILES + LLM_FILES if llm else RUN_FILES
    files = {name: (output / name).read_bytes() for name in names}
    with closing(connect(database)) as db, db:
        return archive_match(db, str(output), replay, files)
