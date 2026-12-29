"""Durable review snapshots and immutable per-decision SQLite checkpoints."""

import json
import sqlite3
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path

ASSIST_FIELDS = (
    "tricks_won",
    "auction_log",
    "decision_log",
    "ended_early",
    "dealer_withdrew",
    "declarations",
    "opening_leader",
    "target",
    "utility_per_opponent",
    "scoring_version",
    "advice_perspective",
)


def snapshot(view, picks):
    if view["phase"] != "Done":
        raise ValueError("Finish the deal before saving it")
    fields = (
        "session_id",
        "setup",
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
        "at_play",
        "bot_decisions",
        "bot_build",
        *ASSIST_FIELDS,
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
        if not any(
            row[1] == "requested" for row in db.execute("PRAGMA table_info(jobs)")
        ):
            db.execute(
                "ALTER TABLE jobs ADD COLUMN requested INTEGER NOT NULL DEFAULT 0"
            )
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
        # References always point directly to the run that priced a view.
        db.execute("""CREATE TABLE IF NOT EXISTS review_links(
                    run INTEGER, seat INTEGER, turn INTEGER, fixed INTEGER, owner INTEGER,
                    PRIMARY KEY(run,seat,turn,fixed),
                    FOREIGN KEY(owner,seat,turn,fixed) REFERENCES review_estimates
                    ) WITHOUT ROWID""")
        db.execute("""CREATE VIEW IF NOT EXISTS review_values AS
                    SELECT * FROM review_estimates UNION ALL
                    SELECT l.run,l.seat,l.turn,l.fixed,e.result FROM review_links l
                    JOIN review_estimates e USING(seat,turn,fixed) WHERE e.run=l.owner""")
        yield db


def _values(db):
    # Read-only archives may predate the first shared review.
    return "review_values" if _has(db, "review_links") else "review_estimates"


def _counts(db, condition):
    # A correlated COUNT over the union view scans every archived estimate.
    # Count the two indexed key ranges independently, without result payloads.
    tables = ["review_estimates"]
    if _has(db, "review_links"):
        tables.append("review_links")
    return " + ".join(
        f"(SELECT count(*) FROM {table} e WHERE {condition})" for table in tables
    )


def compatible(old, settings, clock, seat):
    effective = "opponent_" + clock if seat and old["scope"] == "all" else clock
    return (
        old.get("model", "rust_a") == settings["model"]
        and old.get(effective) == settings[clock]
        and all(
            old.get(k) == settings[k] for k in ("build", "policy", "confirmation_gap")
        )
    )


def coverage(db, key):
    """Only estimate coordinates and provenance, never option bodies."""
    result = {}
    for run, data, scope, completed in db.execute(
        "SELECT run,settings,scope,completed_utc FROM review_runs WHERE id=?", (key,)
    ):
        result[run] = dict(
            json.loads(data), scope=scope, completed_utc=completed, views=[]
        )
    for run, seat, turn, fixed in db.execute(
        """SELECT run,seat,turn,fixed FROM review_estimates JOIN review_runs USING(run)
           WHERE id=? ORDER BY run DESC""",
        (key,),
    ):
        result[run]["views"].append((seat, turn, fixed))
    return result


def reuse(db, key, run, clock_for):
    """Resolve missing checkpoints again on claim in case a preceding job just finished."""
    saved = coverage(db, key)
    current = saved[run]
    scope = current["scope"]
    if scope == "all":
        return
    available = set(current["views"])
    refs = []
    for owner, old in saved.items():
        for seat, turn, fixed in old["views"]:
            if (seat, turn, fixed) in available or (scope == "personal" and seat):
                continue
            if scope == "position" and (seat, turn) != (
                current["seat"],
                current["turn"],
            ):
                continue
            if compatible(old, current, clock_for(seat, turn), seat):
                refs.append((run, seat, turn, fixed, owner))
                available.add((seat, turn, fixed))
    db.executemany("INSERT OR IGNORE INTO review_links VALUES(?,?,?,?,?)", refs)


def insert(db, key, game):
    return db.execute(
        "INSERT OR IGNORE INTO deals(id, game, results) VALUES(?, ?, '[]')",
        (key, game),
    ).rowcount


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
                   'opponents', game->'opponents', 'session_id', game->'session_id',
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
                scope=None,
            )
        if _has(db, "review_runs"):
            shown = {}
            for key, run, scope, current, completed in db.execute(
                """SELECT id,run,scope,current,completed_utc FROM review_runs
                   WHERE scope='all' OR current=1 ORDER BY current DESC"""
            ):
                if key not in games:
                    continue
                game = games[key]
                if game["source"] == "manual" and scope != "all":
                    continue
                if key in shown:
                    continue
                shown[key] = run
                game["scope"] = scope
                if completed:
                    game["status"] = "done"
                elif not current:
                    game["status"] = "paused: superseded"
            for key, run, seat, turn, fixed in db.execute(
                f"""SELECT id,run,seat,turn,fixed FROM review_runs
                   JOIN {_values(db)} USING(run) WHERE scope='all' OR current=1"""
            ):
                if shown.get(key) == run:
                    games[key]["views"].add((seat, turn, fixed))
            if _has(db, "position_jobs"):
                for key, state, done, total in db.execute("""WITH latest AS (
                     SELECT id,state,row_number() OVER (PARTITION BY id,settings->>'seat',settings->>'turn'
                       ORDER BY requested DESC,run DESC) AS priority
                     FROM position_jobs JOIN review_runs USING(run))
                     SELECT id,CASE WHEN sum(state='running') THEN 'running'
                          WHEN sum(state='queued') THEN 'queued'
                          ELSE min(CASE WHEN state!='done' THEN state END) END,
                          sum(state='done'),count(*) FROM latest WHERE priority=1 GROUP BY id"""):
                    if key in games and key not in shown:
                        games[key].update(
                            scope="position",
                            status=state or "done",
                            position_counts=(done, total),
                        )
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
        for game in games.values():
            if game["scope"] is None and (
                game["views"] or game["status"] or game["source"] == "manual"
            ):
                game["scope"] = "all"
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
        """INSERT INTO jobs(id,state,requested) VALUES(?, 'queued',1)
               ON CONFLICT(id) DO UPDATE SET state='queued', pid=NULL,requested=1""",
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
            **{"model": None, **json.loads(settings)},
            run=run,
            scope=scope,
            completed_utc=completed,
            state="done" if completed else status if current else "paused: superseded",
            current=bool(current),
            done=count,
        )
        for run, settings, scope, current, completed, count in db.execute(
            f"""SELECT run,settings,scope,current,completed_utc,
               {_counts(db, "e.run=r.run" if manual else "e.run=r.run AND (r.scope='everyone' OR e.seat=0)")}
               FROM review_runs r WHERE id=? AND scope!='position' ORDER BY completed_utc DESC,run DESC""",
            (key,),
        )
    ]


def _estimates(db, run, *, opponents_only=False):
    for seat, turn, fixed, value in db.execute(
        f"""SELECT seat, turn, fixed, result FROM {_values(db)}
            WHERE run=? AND seat>=? ORDER BY seat, turn, fixed""",
        (run, int(opponents_only)),
    ):
        yield seat, turn, fixed, json.loads(value)


def selected(path, key, run=None, *, include_positions=True, position_runs=None):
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
            (
                r["run"]
                for r in runs
                if r["completed_utc"] and r["scope"] in ("personal", "everyone")
            ),
            original,
        )
        if run is not None and type(run) is not int:
            raise ValueError("Invalid review ID")
        choice = published if run is None else run or original
        if choice != original and not any(
            r["run"] == choice and r["completed_utc"] for r in runs
        ):
            raise ValueError("No completed review for this deal and selection")
        owners = {}
        everyone = any(r["run"] == choice and r["scope"] == "everyone" for r in runs)
        if everyone:
            game.pop("others", None)
        elif original:
            for row in _estimates(db, original, opponents_only=choice != original):
                _add((game, human), *row)
                owners[row[:3]] = original
        if choice != original:
            human = []
            for row in _estimates(db, choice):
                _add((game, human), *row)
                owners[row[:3]] = choice
        active = next(
            (r["run"] for r in runs if not r["completed_utc"] and r["current"]),
            None,
        )
        positions = _positions(
            db,
            {key: (game, human)},
            key,
            include_positions=include_positions,
            position_runs=position_runs,
            owners=owners,
        )
        # Reused checkpoints retain their producing run, even if a later
        # request selected a different scope or unused clock.
        if owners and _has(db, "review_links"):
            for version, seat, turn, fixed, owner in db.execute(
                """SELECT run,seat,turn,fixed,owner FROM review_links
                   JOIN review_runs USING(run) WHERE id=?""",
                (key,),
            ):
                pair = seat, turn, fixed
                if owners.get(pair) == version:
                    owners[pair] = owner
        return dict(
            owners=owners,
            positions=positions,
            coverage=coverage(db, key) if _has(db, "review_runs") else {},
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
                f"""WITH visible AS (
                       SELECT id, run, scope, row_number() OVER (
                         PARTITION BY id ORDER BY scope!='all' DESC, completed_utc DESC, run DESC
                       ) AS priority
                       FROM review_runs WHERE scope='all' OR (scope IN ('personal','everyone') AND completed_utc IS NOT NULL)
                   )
                   SELECT id,seat,turn,fixed,result FROM visible JOIN {_values(db)} USING(run)
                   WHERE priority=1 OR (seat<>0 AND scope='all')
                   ORDER BY id,seat,turn,fixed,priority DESC"""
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
                      AND completed_utc IS NULL AND (SELECT game->>'source' FROM deals WHERE id=review_runs.id)='manual'""",
        (key,),
    ).fetchone():
        db.execute("UPDATE review_runs SET current=(scope='all') WHERE id=?", (key,))
        return "paused: The original automatic review still has missing estimates."
    return "done"


def checkpoint(path, key, updates, *, original_settings=None, clock_for=None):
    """Commit each view independently, never holding the lock during search."""
    with write(path) as db:
        prior = None
        game_id = key
        if isinstance(key, int):
            encoded, prior, data, game_id = db.execute(
                """SELECT settings, prior, game,id FROM position_jobs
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
            if clock_for and not prior and "model" in settings:
                reuse(db, game_id, run, lambda seat, i: clock_for(game, seat, i))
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
    # Keep both requested clocks for display, but only the clock for this
    # decision affects its identity. The enclosing write serializes clicks.
    for run, encoded in db.execute(
        """SELECT run,settings FROM review_runs WHERE id=? AND scope='position'
           AND json_extract(settings,'$.seat')=? AND json_extract(settings,'$.turn')=?""",
        (key, settings["seat"], settings["turn"]),
    ):
        old = json.loads(encoded)
        if all(
            old.get(k, "rust_a") == settings[k]
            for k in ("build", "policy", "confirmation_gap", "model", clock)
        ):
            break
    else:
        run = db.execute(
            "INSERT INTO review_runs(id,settings,scope,current) VALUES(?,?,'position',0) RETURNING run",
            (key, json.dumps(settings, sort_keys=True)),
        ).fetchone()[0]
    db.execute(
        """INSERT INTO position_jobs(run,state,requested) VALUES(?,'queued',?)
           ON CONFLICT(run) DO UPDATE SET requested=excluded.requested,
             state=CASE WHEN state IN ('running','done') THEN state ELSE 'queued' END""",
        (run, datetime.now(UTC).isoformat()),
    )
    return run


def finish_saved_position(db, run, required):
    state, prior = db.execute(
        "SELECT state,prior FROM position_jobs WHERE run=?", (run,)
    ).fetchone()
    if (
        state == "queued"
        and not prior
        and db.execute(
            "SELECT count(*) FROM review_values WHERE run=?", (run,)
        ).fetchone()[0]
        == required
    ):
        db.execute("UPDATE position_jobs SET state='done' WHERE run=?", (run,))
        publish(db, run)


def _positions(
    db, games, key=None, *, include_positions=True, position_runs=None, owners=None
):
    """Overlay only a complete pair. Keep the last pair visible during a retry."""
    positions = {}
    requested = dict(position_runs or {})
    if not _has(db, "position_jobs"):
        if requested:
            raise ValueError("No saved positions for this deal")
        return positions
    where, args = (" WHERE id=?", (key,)) if key is not None else ("", ())
    # Read status separately from the estimate bodies. Bulk history has the
    # same projection and query count regardless of archive size.
    condition = """e.run IN (r.run,p.prior) AND e.seat=json_extract(r.settings,'$.seat')
                       AND e.turn=json_extract(r.settings,'$.turn')"""
    query = f"""SELECT id,run,settings,state,completed_utc,{_counts(db, condition)}
               FROM review_runs r JOIN position_jobs p USING(run)"""
    published = {}
    for deal, run, encoded, state, completed, count in db.execute(
        query + where + " ORDER BY requested DESC,run DESC", args
    ):
        data = json.loads(encoded)
        data.setdefault("model", None)
        pair = data["seat"], data["turn"]
        summary = dict(
            **data, run=run, state=state, completed_utc=completed, done=count, total=2
        )
        if key is not None:
            current = positions.setdefault(
                pair, dict(**summary, published=None, saved=[])
            )
            if completed:
                current["saved"].append(summary)
        if not completed or (deal, pair) in published:
            continue
        if pair in requested:
            if type(requested[pair]) is not int or requested[pair] != run:
                continue
            del requested[pair]
        elif not include_positions:
            continue
        published[deal, pair] = run
        if key is not None:
            current["published"] = summary
    if requested:
        raise ValueError("No completed position for this deal, seat and turn")
    if published:
        if key is not None:
            where += " AND r.run IN (" + ",".join("?" for _ in published) + ")"
            args += tuple(published.values())
        query = f"""SELECT id,r.run,e.run,seat,turn,fixed,result FROM position_jobs p
                 JOIN review_runs r USING(run) JOIN {_values(db)} e
                 ON e.run IN (p.run,p.prior) AND e.seat=json_extract(settings,'$.seat')
                 AND e.turn=json_extract(settings,'$.turn') AND completed_utc IS NOT NULL"""
        for deal, run, source, seat, turn, fixed, value in db.execute(
            query + where + " ORDER BY r.run, fixed", args
        ):
            if published.get((deal, (seat, turn))) != run:
                continue
            game, rows = games[deal]
            if owners is not None:
                owners[seat, turn, fixed] = source
            if not fixed:
                # A replacement must never inherit an older nested fixed estimate.
                old = game.get("others", {}).get(seat, []) if seat else rows
                if turn < len(old):
                    old[turn] = {}
            _add((game, rows), seat, turn, fixed, json.loads(value))
    return positions
