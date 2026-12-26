"""Loopback-only viewer for finished and interrupted match archives."""

import json
from argparse import ArgumentParser
from contextlib import closing
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from ..notebook import Entry
from ..roles import PUBLIC_NAMES
from .store import connect, default_database

ASSETS = Path(__file__).with_name("static")


def create_app(database: Path) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])

    @app.middleware("http")
    async def private_headers(request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; img-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; "
            "frame-ancestors 'none'; base-uri 'none'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.get("/")
    def index():
        return FileResponse(ASSETS / "index.html", media_type="text/html")

    @app.get("/arthur.png")
    def arthur():
        return FileResponse(ASSETS / "portraits" / "arthur.png", media_type="image/png")

    @app.get("/cast/{name}.png")
    def cast_portrait(name: str):
        if name not in {"henry", "nora", "hugo", "rose"}:
            raise HTTPException(status_code=404, detail="Unknown portrait")
        return FileResponse(ASSETS / "portraits" / f"{name}.png", media_type="image/png")

    @app.get("/portraits.png")
    def portraits():
        return FileResponse(ASSETS / "portraits" / "portraits.png", media_type="image/png")

    app.mount("/js", StaticFiles(directory=ASSETS / "js"), name="js")

    @app.get("/replay.css")
    def css():
        return FileResponse(ASSETS / "css" / "replay.css", media_type="text/css")

    @app.get("/api/matches")
    def matches():
        with closing(connect(database, read_only=True)) as db:
            return [dict(row) for row in db.execute("SELECT * FROM matches ORDER BY id DESC")]

    def notebook(db, match_id: int) -> list[Entry]:
        artifact = db.execute(
            "SELECT content FROM artifacts WHERE match_id = ? AND path = 'replay.private.json'", (match_id,),
        ).fetchone()
        if artifact is None:
            return []
        return [Entry.model_validate(item) for item in (json.loads(artifact["content"]).get("notebook") or ())]

    @app.get("/api/matches/{match_id}/notebook/{seat}")
    def private_notes(match_id: int, seat: int, through_round: int):
        # Trusted local viewer only. Don't send other seats' notes, future entries,
        # or reports in the general match payload.
        with closing(connect(database, read_only=True)) as db:
            return [entry for entry in notebook(db, match_id)
                    if entry.seat == seat and entry.round_number <= through_round]

    @app.get("/api/matches/{match_id}")
    def match(match_id: int):
        with closing(connect(database, read_only=True)) as db:
            row = db.execute("SELECT * FROM matches WHERE id = ?", (match_id,)).fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Match not found")
            note_keys = {(entry.seat, entry.round_number) for entry in notebook(db, match_id)}
            frames = [json.loads(frame["payload"]) for frame in db.execute(
                "SELECT payload FROM frames WHERE match_id = ? ORDER BY step", (match_id,),
            )]
        for frame in frames[1:]:
            record = frame["decision"]["record"]
            if record["action"]["kind"] == "vote" and (record["seat"], record["round_number"]) in note_keys:
                frame["has_note"] = True
        roster = frames[0].pop("private_roster")
        # Early archives stored role-linked aliases. Replace the entire lineup
        # together because some old names overlap with the public cast.
        if any(entry["character"]["name"] not in PUBLIC_NAMES for entry in roster):
            for entry in roster:
                entry["character"]["name"] = PUBLIC_NAMES[entry["seat"] - 1]
        return {"match": dict(row), "frames": frames, "private_roster": roster}

    return app


def serve_cli(argv: list[str]) -> None:
    parser = ArgumentParser(prog="secret-bench replay", description="View private local match replays.")
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve", help="Serve the replay viewer on loopback")
    serve.add_argument("--db", type=Path, default=default_database())
    serve.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    with closing(connect(args.db)):
        pass
    uvicorn.run(create_app(args.db.resolve()), host="127.0.0.1", port=args.port, proxy_headers=False)
