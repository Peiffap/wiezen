"""One durable current session per table. Scores live only in saved deals."""

import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import review_store


@dataclass
class Board:
    source: str = "manual"
    session_id: int | None = None
    revision: int = 0
    setup: dict = field(default_factory=dict)
    started_utc: str = ""
    game_no: int = 1
    games: int = 0
    totals: dict[str | int, int] = field(default_factory=dict)

    @property
    def players(self):
        return self.setup.get("players", ["You", "Left", "Across", "Right"])

    @property
    def dealer(self):
        return self.setup.get("dealer", 0 if self.source == "manual" else 3)

    def _keys(self, players):
        if self.source == "practice":
            return range(4)
        return [name.strip().casefold() for name in players]

    def scores(self, players):
        return [self.totals.get(key, 0) for key in self._keys(players)]


def _read(db, source=None):
    query = "SELECT source,id,revision,setup,started FROM sessions"
    if source:
        query += " WHERE source=? ORDER BY id DESC LIMIT 1"
    else:
        query += " ORDER BY id DESC"
    boards = {
        sid: Board(mode, sid, rev, json.loads(setup), started)
        for mode, sid, rev, setup, started in db.execute(
            query, (source,) if source else ()
        )
    }
    if boards:
        query = """SELECT game->>'session_id', game->'players', game->'scores',
                          game->>'game_no', game->>'contract'
                   FROM deals WHERE json_valid(game) AND game->>'session_id' IS NOT NULL"""
        if source:
            query += " AND game->>'session_id'=?"
        for sid, players, scores, number, contract in db.execute(
            query + " ORDER BY rowid", tuple(boards) if source else ()
        ):
            board = boards[sid]
            board.games += 1
            if board.source == "manual" and contract == "Redeal":
                continue
            board.game_no = number + 1
            for key, points in zip(
                board._keys(json.loads(players)), json.loads(scores), strict=True
            ):
                board.totals[key] = board.totals.get(key, 0) + points
    return list(boards.values())


def sessions(path, source=None):
    """Newest first. Visiting a table never starts a session."""
    if not Path(path).exists():
        return []
    with closing(sqlite3.connect(path)) as db:
        db.execute("BEGIN")
        return _read(db, source) if review_store._has(db, "sessions") else []


def load(path, source="manual"):
    return next(iter(sessions(path, source)), Board(source))


def _update(db, board, setup, *, new=False):
    # All checks and the associated deal / queue write share BEGIN IMMEDIATE.
    db.execute("""CREATE TABLE IF NOT EXISTS sessions(
        id INTEGER PRIMARY KEY, source TEXT NOT NULL CHECK(source IN ('manual','practice')),
        revision INTEGER NOT NULL, setup TEXT NOT NULL, started TEXT NOT NULL)""")
    db.execute("""CREATE INDEX IF NOT EXISTS deals_session ON deals(game->>'session_id')
                  WHERE json_valid(game) AND game->>'session_id' IS NOT NULL""")
    current = db.execute(
        "SELECT id, revision FROM sessions WHERE source=? ORDER BY id DESC LIMIT 1",
        (board.source,),
    ).fetchone()
    if (current or (None, 0)) != (board.session_id, board.revision):
        raise ValueError("The table changed in another session. Reload before saving.")
    data = json.dumps(setup)
    if new or not current:
        return db.execute(
            "INSERT INTO sessions(source,revision,setup,started) VALUES(?,1,?,?)",
            (board.source, data, datetime.now(UTC).isoformat(timespec="seconds")),
        ).lastrowid
    db.execute(
        "UPDATE sessions SET revision=revision+1,setup=? WHERE id=?",
        (data, board.session_id),
    )
    return board.session_id


def start(path, board, setup):
    with review_store.write(path) as db:
        _update(db, board, setup, new=True)
        return _read(db, board.source)[0]


def configure(path, board, setup):
    with review_store.write(path) as db:
        _update(db, board, setup)
        return _read(db, board.source)[0]


def record(db, key, view, board, picks):
    """Link the immutable setup actually used to this game, including redeals."""
    if view.get("source", "practice") != board.source:
        raise ValueError("This deal belongs to a different table.")
    setup = dict(
        board.setup, players=view.get("players", board.players), dealer=view["dealer"]
    )
    if board.source == "practice":
        setup["picks"] = picks
    saved = db.execute("SELECT game FROM deals WHERE id=?", (key,)).fetchone()
    snapshot = dict(view, players=setup["players"], setup=setup)
    if saved:
        # A rerun can have either the original Board (lost response) or its
        # successor. Only acknowledge the exact same deal in the current session.
        old = json.loads(saved[0])
        current = _read(db, board.source) if old.get("session_id") else []
        if current and current[0].session_id == old["session_id"]:
            snapshot.setdefault("game_no", old["game_no"])
            snapshot["session_id"] = old["session_id"]
            repeated = json.loads(review_store.snapshot(snapshot, picks))
            repeated["date"] = old["date"]
            if repeated == old and current[0].revision in (
                board.revision,
                board.revision + 1,
            ):
                return current[0], False
        raise ValueError("This deal has already been saved. Reload before continuing.")
    next_setup = dict(setup, dealer=(setup["dealer"] + 1) % 4)
    snapshot["session_id"] = _update(db, board, next_setup)
    if snapshot.setdefault("game_no", board.game_no) != board.game_no:
        raise ValueError("This game number has changed. Reload before saving.")
    review_store.insert(db, key, review_store.snapshot(snapshot, picks))
    return _read(db, board.source)[0], True
