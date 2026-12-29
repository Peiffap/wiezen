"""Durable review snapshots and immutable per-decision SQLite checkpoints."""

import json
import sqlite3
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path


def snapshot(view, picks):
    if view["phase"] != "Done":
        raise ValueError("Finish the deal before saving it")
    fields = (
        "players",
        "game_no",
        "dealer",
        "turned",
        "declaration",
        "contract",
        "side",
        "trump",
        "hand",
        "bids",
        "records",
        "open",
        "exchange",
        "refused",
        "scores",
        "remaining",
    )
    game = {k: view[k] for k in fields if k in view}
    game.update(
        source=view.get("source", "practice"),
        opponents=picks,
        date=datetime.now().astimezone().isoformat(timespec="seconds"),
    )
    return json.dumps(game)


@contextmanager
def write(path):
    # Serialize job claims and enqueue with the worker's final empty-queue check.
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS deals
                    (id TEXT PRIMARY KEY, game TEXT NOT NULL, results TEXT NOT NULL DEFAULT '[]')""")
        db.execute("""CREATE TABLE IF NOT EXISTS jobs
                    (id TEXT PRIMARY KEY REFERENCES deals(id), state TEXT NOT NULL, pid INTEGER)""")
        db.execute("""CREATE TABLE IF NOT EXISTS estimates (
                    id TEXT NOT NULL REFERENCES deals(id),
                    seat INTEGER NOT NULL,
                    turn INTEGER NOT NULL,
                    fixed INTEGER NOT NULL,
                    result TEXT NOT NULL,
                    PRIMARY KEY(id, seat, turn, fixed)
                    ) WITHOUT ROWID""")
        # No rewrite of deals, inline results or existing checkpoint keys.
        db.execute("""CREATE TABLE IF NOT EXISTS review_runs (
                    run INTEGER PRIMARY KEY, id TEXT NOT NULL REFERENCES deals(id),
                    settings TEXT NOT NULL, scope TEXT NOT NULL, current INTEGER NOT NULL,
                    completed_utc TEXT, UNIQUE(id, settings))""")
        db.execute("""CREATE TABLE IF NOT EXISTS review_estimates (
                    run INTEGER NOT NULL REFERENCES review_runs(run), seat INTEGER NOT NULL,
                    turn INTEGER NOT NULL, fixed INTEGER NOT NULL, result TEXT NOT NULL,
                    PRIMARY KEY(run, seat, turn, fixed)) WITHOUT ROWID""")
        # A position is a run, not the current review for the whole deal.
        # Its job can coexist with that deal's active human review.
        db.execute("""CREATE TABLE IF NOT EXISTS position_jobs (
                    run INTEGER PRIMARY KEY REFERENCES review_runs(run),
                    state TEXT NOT NULL, pid INTEGER, requested TEXT NOT NULL,
                    prior INTEGER REFERENCES review_runs(run))""")
        yield db


def insert(db, key, game):
    db.execute(
        "INSERT OR IGNORE INTO deals(id, game, results) VALUES(?, ?, '[]')",
        (key, game),
    )


def save(path, key, view, picks=()):
    game = snapshot(view, picks)
    with write(path) as db:
        insert(db, key, game)


def game_by_number(path, number):
    """Load only the saved game in Review's one-based archive order."""
    if number < 1 or not Path(path).exists():
        return None
    with closing(sqlite3.connect(path)) as db:
        row = db.execute(
            "SELECT game FROM deals ORDER BY rowid LIMIT 1 OFFSET ?", (number - 1,)
        ).fetchone()
    return json.loads(row[0]) if row else None


def summaries(path):
    """Project just the selector fields. The large estimate table stays closed."""
    if not Path(path).exists():
        return {}
    with closing(sqlite3.connect(path)) as db:
        return {
            key: (date, source or "practice", contract, score)
            for key, date, source, contract, score in db.execute(
                """SELECT id, json_extract(game, '$.date'), json_extract(game, '$.source'),
                   json_extract(game, '$.contract'), json_extract(game, '$.scores[0]')
                   FROM deals ORDER BY rowid DESC"""
            )
        }


def manual_identities(path, keys):
    """Only unmatched manual candidates need a comparison of the recorded cards."""
    if not keys:
        return {}
    with closing(sqlite3.connect(path)) as db:
        rows = db.execute(
            """SELECT id, json_object(
                   'dealer', game->'dealer', 'side', game->'side',
                   'records', game->'records', 'remaining', game->'remaining')
               FROM deals WHERE id IN (SELECT value FROM json_each(?))
               AND game->>'source' = 'manual' AND game->>'turned' IS NOT NULL""",
            (json.dumps(list(keys)),),
        )
        return {key: json.loads(data) for key, data in rows}


def card_data(path):
    """Read archive metadata and automatic checkpoint keys in one snapshot."""
    if not Path(path).exists():
        return {}
    with closing(sqlite3.connect(path)) as db:
        db.execute("BEGIN")
        if not _has(db, "deals"):
            return {}
        states = _status(db)
        games = {}
        # Skip unreadable snapshots without losing the rest of the library.
        # Only actor numbers are needed from the card history.
        for key, data, actors in db.execute(
            """SELECT id, json_object(
                   'date', game->'date', 'source', game->'source',
                   'players', game->'players', 'game_no', game->'game_no',
                   'opponents', game->'opponents',
                   'contract', game->'contract', 'trump', game->'trump',
                   'score', game->'$.scores[0]', 'bids', game->'bids',
                   'known', json_type(game,'$.remaining') IN ('object','array')),
                   (SELECT json_group_array(CASE WHEN type='array' THEN value->>0 END)
                    FROM json_each(game,'$.records'))
               FROM deals WHERE json_valid(game) ORDER BY rowid DESC"""
        ):
            games[key] = dict(
                json.loads(data),
                actors=json.loads(actors),
                status=states.get(key, ""),
                views=set(),
            )
        if _has(db, "review_runs"):
            for key, scope, current, completed in db.execute(
                "SELECT id,scope,current,completed_utc FROM review_runs WHERE scope='all' OR current=1 ORDER BY scope='all'"
            ):
                if key not in games:
                    continue
                if scope == "personal":
                    games[key]["status"] = ""
                elif completed:
                    games[key]["status"] = "done"
                elif not current:
                    games[key]["status"] = "paused: superseded"
            for key, seat, turn, fixed in db.execute(
                """SELECT id,seat,turn,fixed FROM review_runs
                   JOIN review_estimates USING(run) WHERE scope='all'"""
            ):
                if key in games:
                    games[key]["views"].add((seat, turn, fixed))
        if _has(db, "estimates"):
            for key, seat, turn, fixed in db.execute(
                "SELECT id,seat,turn,fixed FROM estimates"
            ):
                if key in games:
                    games[key]["views"].add((seat, turn, fixed))
        # Inline estimates predate checkpoint tables. Project only presence
        # flags, including explicit nulls and forced-move placeholders.
        for key, seat, turn, public, fixed in db.execute(
            """WITH inline(id,seat,entries) AS (
                   SELECT id,0,results FROM deals WHERE results!='[]' AND json_valid(results)
                   UNION ALL
                   SELECT d.id,CAST(o.key AS INTEGER),o.value
                   FROM deals d,json_each(d.game,'$.others') o
                   WHERE json_valid(d.game) AND o.type='array'
               )
               SELECT inline.id,seat,e.key,
                   (e.value!='{}' AND e.value->'forced' IS NOT 'true'
                    AND json_remove(e.value,'$.fixed')!='{}')
                     OR json_type(e.value,'$.options') IS NOT NULL
                     OR json_type(e.value,'$.rows') IS NOT NULL,
                   json_type(e.value,'$.fixed') IS NOT NULL
               FROM inline,json_each(entries) e WHERE e.type='object'"""
        ):
            if key in games:
                if public:
                    games[key]["views"].add((seat, turn, 0))
                if fixed:
                    games[key]["views"].add((seat, turn, 1))
        return games


def _read(db, key=None):
    """Overlay per-turn checkpoints on any older inline estimates, without migration."""
    games = {}
    where, args = (" WHERE id=?", (key,)) if key is not None else ("", ())
    for deal, game, results in db.execute(
        "SELECT id, game, results FROM deals" + where + " ORDER BY rowid DESC", args
    ):
        data = json.loads(game)
        data.setdefault("source", "practice")
        if "others" in data:
            data["others"] = {int(p): rows for p, rows in data["others"].items()}
        games[deal] = data, json.loads(results)
    if not _has(db, "estimates"):
        return games

    for deal, seat, turn, fixed, result in db.execute(
        "SELECT id, seat, turn, fixed, result FROM estimates"
        + where
        + " ORDER BY id, seat, turn, fixed",
        args,
    ):
        _add(games[deal], seat, turn, fixed, json.loads(result))
    return games


def _add(deal, seat, turn, fixed, result):
    game, rows = deal
    if seat:
        rows = game.setdefault("others", {}).setdefault(seat, [])
    while len(rows) <= turn:
        rows.append({})
    if fixed:
        rows[turn]["fixed"] = result
    else:
        # Old forced moves were saved as placeholders with no estimate.
        rows[turn].update(result)


def request(db, key, settings, scope):
    """Claim a settings identity under the same lock as its queue entry."""
    encoded = json.dumps(settings, sort_keys=True)
    found = db.execute(
        "SELECT run, completed_utc, current FROM review_runs WHERE id=? AND settings=?",
        (key, encoded),
    ).fetchone()
    state = db.execute("SELECT state FROM jobs WHERE id=?", (key,)).fetchone()
    if found and found[1]:
        return found[0]
    if state and state[0] in ("queued", "running"):
        if found and found[2]:
            return found[0]
        raise ValueError("A different review is already active for this deal")
    if (
        state
        and state[0].startswith("error:")
        and not db.execute(
            "SELECT 1 FROM review_runs WHERE id=? AND scope!='position'", (key,)
        ).fetchone()
    ):
        raise ValueError("Resume the original review before recalculating")
    db.execute("UPDATE review_runs SET current=0 WHERE id=?", (key,))
    run = db.execute(
        """INSERT INTO review_runs(id, settings, scope, current) VALUES(?,?,?,1)
           ON CONFLICT(id,settings) DO UPDATE SET current=1 RETURNING run""",
        (key, encoded, scope),
    ).fetchone()[0]
    # New requests join the back of their priority group. Retries keep their place.
    if not found:
        db.execute("DELETE FROM jobs WHERE id=?", (key,))
    db.execute(
        """INSERT INTO jobs(id,state) VALUES(?, 'queued')
               ON CONFLICT(id) DO UPDATE SET state='queued', pid=NULL""",
        (key,),
    )
    return run


def _has(db, table):
    return db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ).fetchone()


def _status(db, key=None):
    if not _has(db, "jobs"):
        return {}
    if key is not None:
        return dict(db.execute("SELECT id, state FROM jobs WHERE id=?", (key,)))
    return dict(db.execute("SELECT id, state FROM jobs"))


def status(path, key=None):
    if not Path(path).exists():
        return {}
    with closing(sqlite3.connect(path)) as db:
        return _status(db, key)


def _runs(db, key, status, *, manual):
    if not _has(db, "review_runs"):
        return []
    return [
        dict(
            **json.loads(settings),
            run=run,
            scope=scope,
            completed_utc=completed,
            state="done" if completed else status if current else "paused: superseded",
            current=bool(current),
            done=count,
        )
        for run, settings, scope, current, completed, count in db.execute(
            """SELECT run,settings,scope,current,completed_utc,
               (SELECT count(*) FROM review_estimates e WHERE e.run=r.run AND (? OR seat=0))
               FROM review_runs r WHERE id=? AND scope!='position' ORDER BY completed_utc DESC,run DESC""",
            (manual, key),
        )
    ]


def _estimates(db, run, *, opponents_only=False):
    for seat, turn, fixed, value in db.execute(
        """SELECT seat, turn, fixed, result FROM review_estimates
            WHERE run=? AND seat>=? ORDER BY seat, turn, fixed""",
        (run, int(opponents_only)),
    ):
        yield seat, turn, fixed, json.loads(value)


def selected(path, key, run=None):
    """Read the published player review and original opponents together."""
    if not Path(path).exists():
        raise KeyError(key)
    with closing(sqlite3.connect(path)) as db:
        db.execute("BEGIN")
        game, human = _read(db, key)[key]
        state = _status(db, key).get(key, "")
        runs = _runs(db, key, state, manual=game["source"] == "manual")
        original = next((r["run"] for r in runs if r["scope"] == "all"), 0)
        published = next(
            (r["run"] for r in runs if r["completed_utc"] and r["scope"] == "personal"),
            original,
        )
        choice = published if run is None else run or original
        if choice != original and not any(
            r["run"] == choice and r["completed_utc"] for r in runs
        ):
            raise ValueError("No completed review for this deal and selection")
        if original:
            for row in _estimates(db, original, opponents_only=choice != original):
                _add((game, human), *row)
        if choice != original:
            human = []
            for row in _estimates(db, choice):
                _add((game, human), *row)
        active = next(
            (r["run"] for r in runs if not r["completed_utc"] and r["current"]),
            None,
        )
        positions = _positions(db, {key: (game, human)}, key)
        return dict(
            positions=positions,
            game=game,
            results=human,
            runs=runs,
            selected=choice,
            active=active,
            status=state,
        )


def history(path):
    """Bulk export in one snapshot, independent of the number of saved deals."""
    if not Path(path).exists():
        return {}
    with closing(sqlite3.connect(path)) as db:
        db.execute("BEGIN")
        games = _read(db)
        if _has(db, "review_runs"):
            for key, seat, turn, fixed, result in db.execute(
                """WITH visible AS (
                       SELECT id, run, scope, row_number() OVER (
                         PARTITION BY id ORDER BY scope='personal' DESC, completed_utc DESC, run DESC
                       ) AS priority
                       FROM review_runs WHERE scope='all' OR (scope='personal' AND completed_utc IS NOT NULL)
                   )
                   SELECT id,seat,turn,fixed,result FROM visible JOIN review_estimates USING(run)
                   WHERE (seat=0 AND priority=1) OR (seat<>0 AND scope='all')
                   ORDER BY id,seat,turn,fixed"""
            ):
                if seat == 0 and turn == 0 and not fixed:
                    games[key][1].clear()
                _add(games[key], seat, turn, fixed, json.loads(result))
        _positions(db, games)
        return games


def publish(db, key):
    """Publish a complete run and retain any interrupted opponent work."""
    if isinstance(key, int):
        db.execute(
            "UPDATE review_runs SET completed_utc=? WHERE run=?",
            (datetime.now(UTC).isoformat(), key),
        )
        return "done"
    db.execute(
        """UPDATE review_runs SET completed_utc=?
               WHERE id=? AND current=1 AND completed_utc IS NULL""",
        (datetime.now(UTC).isoformat(), key),
    )
    if db.execute(
        """SELECT 1 FROM review_runs WHERE id=? AND scope='all'
                      AND completed_utc IS NULL""",
        (key,),
    ).fetchone():
        db.execute("UPDATE review_runs SET current=(scope='all') WHERE id=?", (key,))
        return "paused: The original automatic review still has missing estimates."
    return "done"


def checkpoint(path, key, updates, *, original_settings=None):
    """Commit each view independently, never holding the lock during search."""
    with write(path) as db:
        prior = None
        if isinstance(key, int):
            encoded, prior, data = db.execute(
                """SELECT settings, prior, game FROM position_jobs
                   JOIN review_runs r USING(run) JOIN deals USING(id) WHERE run=?""",
                (key,),
            ).fetchone()
            game, human = json.loads(data), []
            current = (key, encoded, "position")
        else:
            game, human = _read(db, key)[key]
            current = db.execute(
                "SELECT run,settings,scope FROM review_runs WHERE id=? AND current=1",
                (key,),
            ).fetchone()
        # A pre-versioning worker could have queued a deal without pricing
        # anything. Give that empty original a build identity on first claim.
        # Never attribute an existing, unversioned checkpoint to today's build.
        if (
            not current
            and original_settings
            and not human
            and not game.get("others")
            and db.execute(
                "SELECT 1 FROM jobs WHERE id=? AND state='running'", (key,)
            ).fetchone()
        ):
            current = db.execute(
                """INSERT INTO review_runs(id,settings,scope,current) VALUES(?,?,'all',1)
                   RETURNING run,settings,scope""",
                (key, json.dumps(original_settings(), sort_keys=True)),
            ).fetchone()
        settings = None
        if current:
            run, encoded, scope = current
            settings = dict(**json.loads(encoded), scope=scope)
            human = []
            game.pop("others", None)
            if prior:
                seat, turn = settings["seat"], settings["turn"]
                for fixed, value in db.execute(
                    "SELECT fixed,result FROM review_estimates WHERE run=? AND seat=? AND turn=?",
                    (prior, seat, turn),
                ):
                    _add((game, human), seat, turn, fixed, json.loads(value))
            for row in _estimates(db, run):
                _add((game, human), *row)
    with closing(sqlite3.connect(path)) as db:
        for seat, index, fixed, result in updates(game, human, db, settings):
            with db:
                if current:
                    inserted = db.execute(
                        """INSERT INTO review_estimates(run,seat,turn,fixed,result)
                           VALUES(?,?,?,?,?) ON CONFLICT DO NOTHING""",
                        (run, seat, index, fixed, json.dumps(result)),
                    )
                else:
                    inserted = db.execute(
                        """INSERT INTO estimates(id,seat,turn,fixed,result)
                           VALUES(?,?,?,?,?) ON CONFLICT DO NOTHING""",
                        (key, seat, index, fixed, json.dumps(result)),
                    )
                if not inserted.rowcount:
                    return True  # Reload before deciding whether to publish.
    return False


def pending(path):
    if not Path(path).exists():
        return False
    with closing(sqlite3.connect(path)) as db:
        return any(
            _has(db, table)
            and db.execute(
                f"SELECT 1 FROM {table} WHERE state IN ('queued','running') LIMIT 1"
            ).fetchone()
            for table in ("jobs", "position_jobs")
        )


def request_position(db, key, settings, clock):
    """Deduplicate without changing the deal's job, active run or publication."""
    prior = None
    original = db.execute(
        "SELECT run,settings FROM review_runs WHERE id=? AND scope='all'", (key,)
    ).fetchone()
    if original:
        old = json.loads(original[1])
        if old.get("opponent_" + clock) == settings[clock] and all(
            old.get(k) == settings[k] for k in ("build", "policy", "confirmation_gap")
        ):
            prior = original[0]
    # Keep both requested clocks for display, but only the clock for this
    # decision affects its identity. The enclosing write serializes clicks.
    for run, encoded in db.execute(
        """SELECT run,settings FROM review_runs WHERE id=? AND scope='position'
           AND json_extract(settings,'$.seat')=? AND json_extract(settings,'$.turn')=?""",
        (key, settings["seat"], settings["turn"]),
    ):
        old = json.loads(encoded)
        if all(
            old[k] == settings[k]
            for k in ("build", "policy", "confirmation_gap", clock)
        ):
            break
    else:
        run = db.execute(
            "INSERT INTO review_runs(id,settings,scope,current) VALUES(?,?,'position',0) RETURNING run",
            (key, json.dumps(settings, sort_keys=True)),
        ).fetchone()[0]
    db.execute(
        """INSERT INTO position_jobs(run,state,requested,prior) VALUES(?,'queued',?,?)
           ON CONFLICT(run) DO UPDATE SET requested=excluded.requested,
             state=CASE WHEN state IN ('running','done') THEN state ELSE 'queued' END""",
        (run, datetime.now(UTC).isoformat(), prior),
    )
    return run


def _positions(db, games, key=None):
    """Overlay only a complete pair. Keep the last pair visible during a retry."""
    positions = {}
    if not _has(db, "position_jobs"):
        return positions
    where, args = (" WHERE id=?", (key,)) if key is not None else ("", ())
    # Read status separately from the estimate bodies. Bulk history has the
    # same projection and query count regardless of archive size.
    query = """SELECT id,run,settings,state,completed_utc,
                      (SELECT COUNT(*) FROM review_estimates e
                       WHERE e.run IN (r.run,p.prior)
                       AND e.seat=json_extract(r.settings,'$.seat')
                       AND e.turn=json_extract(r.settings,'$.turn'))
               FROM review_runs r JOIN position_jobs p USING(run)"""
    published = {}
    for deal, run, encoded, state, completed, count in db.execute(
        query + where + " ORDER BY requested DESC,run DESC", args
    ):
        data = json.loads(encoded)
        pair = data["seat"], data["turn"]
        summary = dict(
            **data, run=run, state=state, completed_utc=completed, done=count, total=2
        )
        if key is not None:
            current = positions.setdefault(pair, dict(**summary, published=None))
        if completed and (deal, pair) not in published:
            published[deal, pair] = run
            if key is not None:
                current["published"] = summary
    if published:
        query = """SELECT id,r.run,seat,turn,fixed,result FROM position_jobs p
                 JOIN review_runs r USING(run) JOIN review_estimates e
                 ON e.run IN (p.run,p.prior) AND e.seat=json_extract(settings,'$.seat')
                 AND e.turn=json_extract(settings,'$.turn') AND completed_utc IS NOT NULL"""
        for deal, run, seat, turn, fixed, value in db.execute(
            query + where + " ORDER BY r.run, fixed", args
        ):
            if published.get((deal, (seat, turn))) != run:
                continue
            game, rows = games[deal]
            if not fixed:
                # A replacement must never inherit an older nested fixed estimate.
                old = game.get("others", {}).get(seat, [])
                if turn < len(old):
                    old[turn] = {}
            _add((game, rows), seat, turn, fixed, json.loads(value))
    return positions
