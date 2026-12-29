"""Current Assist standings. Points live only in the settled deal."""

import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path

import review_store


@dataclass
class Board:
    revision: int = 0
    game_no: int = 1
    dealer: int = 0
    players: list[str] = field(
        default_factory=lambda: ["You", "Left", "Across", "Right"]
    )
    totals: dict[str, int] = field(default_factory=dict)

    def scores(self, players):
        return [self.totals.get(name.strip().casefold(), 0) for name in players]


def load(path):
    if not Path(path).exists():
        return Board()
    with closing(sqlite3.connect(path)) as db:
        if not review_store._has(db, "assist_board"):
            return Board()
        return _read(db)


def _read(db):
    board = Board()
    for revision, reset, players, dealer, number, scores in db.execute(
        """SELECT b.revision,b.reset,d.game->'players',d.game->>'dealer',
                  d.game->>'game_no',d.game->'scores'
           FROM assist_board b LEFT JOIN deals d ON b.deal=d.id
           WHERE b.revision >= COALESCE(
               (SELECT MAX(revision) FROM assist_board WHERE deal IS NULL),0)
           ORDER BY b.revision"""
    ):
        board.revision = revision
        if reset:
            board.players, board.dealer = json.loads(reset)
            continue
        board.players = json.loads(players)
        board.dealer = (dealer + 1) % 4
        board.game_no = number + 1
        for name, points in zip(board.players, json.loads(scores), strict=True):
            key = name.strip().casefold()
            board.totals[key] = board.totals.get(key, 0) + points
    return board


def _append(db, expected, *, deal=None, reset=None):
    # The caller holds BEGIN IMMEDIATE. No other session can reset or score
    # between this revision check and the commit of the corresponding deal.
    db.execute("""CREATE TABLE IF NOT EXISTS assist_board(
        revision INTEGER PRIMARY KEY,
        deal TEXT UNIQUE REFERENCES deals(id), reset TEXT,
        CHECK ((deal IS NULL) != (reset IS NULL)))""")
    current = db.execute(
        "SELECT COALESCE(MAX(revision),0) FROM assist_board"
    ).fetchone()[0]
    if current != expected:
        raise ValueError(
            "The scoreboard changed in another session. Reload before saving."
        )
    db.execute("INSERT INTO assist_board(deal,reset) VALUES(?,?)", (deal, reset))
    return _read(db)


def reset(path, expected, players, dealer):
    with review_store.write(path) as db:
        return _append(db, expected, reset=json.dumps([players, dealer]))


def scored(db, expected, key):
    return _append(db, expected, deal=key)
