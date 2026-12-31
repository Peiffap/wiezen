"""Review completed deals in a separate process, checkpointing each estimate."""

import hashlib
import json
import os
import secrets
import subprocess
import sys
import threading
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from functools import cache
from itertools import count as row_numbers
from pathlib import Path

import data_paths
import review_store
import rules
import scoreboard
import strategy
from review_store import pending as pending
from review_store import save as save
from review_store import status as status

BID_SECONDS = 30
CARD_SECONDS = strategy.REVIEW_CARD_SECONDS
MIN_GAP = 0.5
HISTORY = data_paths.DATA_DIR / "practice_history.sqlite3"


def manual_view(record):
    """Adapt the confirmed Assist settlement to the shared replay snapshot."""
    records = record["played_records"]
    played = {c for _, c in records}
    declaration = record.get("declaration")
    exchange = record.get("exchange")
    side = record.get("miserie_players") or [record["declarer"]]
    if record.get("partner") is not None:
        side = [*side, record["partner"]]
    exposed = {
        int(p): sorted(set(cards) - played)
        for p, cards in (record.get("open_hands") or {}).items()
    }
    hand = sorted(set(record["hand"]) - played)
    return dict(
        phase="Done",
        source="manual",
        players=record.get("players", []),
        game_no=record.get("game_no"),
        dealer=record["dealer"],
        turned=record.get("turned_card"),
        declaration=declaration[:2] if declaration else None,
        hand=hand,
        bids=[
            (b["seat"], b["action"], b.get("trump")) for b in record.get("bids") or ()
        ],
        contract=record["contract"],
        side=side,
        trump=record["trump"],
        records=records,
        open=exposed,
        exchange=exchange[1:] if exchange else None,
        refused=record.get("refused") or [],
        scores=record["score_changes"],
        remaining=strategy.review_remaining(record),
        **{
            field: record[field]
            for field in review_store.ASSIST_FIELDS
            if field in record
        },
    )


def archive_manual(key, view, board):
    if view.get("source") != "manual":
        raise ValueError("Expected an Assist game")
    return _archive(key, view, board, ())


def archive_play(key, view, board, picks):
    if view.get("source", "practice") != "practice":
        raise ValueError("Expected a Play game")
    if view.get("bot_decisions"):
        try:
            view = dict(view, bot_build=engine_build())
        except (OSError, RuntimeError):
            # A build replacement must not lose a completed game.
            pass
    return _archive(key, view, board, picks)


def _archive(key, view, board, picks):
    """Commit the deal, session progress and automatic job under one lock."""
    with review_store.write(HISTORY) as db:
        board, inserted = scoreboard.record(db, key, view, board, picks)
        if not inserted or board.source == "practice":
            return board
        try:
            settings = _settings(BID_SECONDS, CARD_SECONDS)
        except (OSError, RuntimeError):
            # A changed engine must not lose a confirmed settlement.
            db.execute("INSERT INTO jobs(id,state) VALUES(?, 'queued')", (key,))
        else:
            review_store.request(db, key, settings, "all")
            _start(db, HISTORY)
    return board


def _next(db, *, urgent=False, manual_only=False):
    # Keep the original queue position across retries, interruptions and yields.
    job = db.execute(
        """SELECT jobs.id, CASE WHEN json_valid(deals.game)
               THEN json_extract(deals.game, '$.source') IS 'manual' ELSE 0 END AS manual
           FROM jobs LEFT JOIN deals USING(id) WHERE jobs.state='queued'
           ORDER BY manual DESC, jobs.rowid LIMIT 1"""
    ).fetchone()
    if job and job[1]:
        return job[0]
    if not manual_only:
        position = db.execute(
            "SELECT run FROM position_jobs WHERE state='queued' ORDER BY run LIMIT 1"
        ).fetchone()
        if position:
            return position[0]
        if job and not urgent:
            return job[0]
    return None


def _set_job(db, key, state, pid=None):
    # Deal keys are strings. An individual request is identified by its run ID.
    if isinstance(key, int):
        db.execute("DELETE FROM position_progress WHERE run=?", (key,))
        db.execute(
            "UPDATE position_jobs SET state=?,pid=? WHERE run=?", (state, pid, key)
        )
    else:
        db.execute("UPDATE jobs SET state=?,pid=? WHERE id=?", (state, pid, key))


def _claim(db, key, pid):
    _set_job(db, key, "running", pid)


def _running(db):
    return db.execute(
        """SELECT id, pid FROM jobs WHERE state='running'
           UNION ALL SELECT run, pid FROM position_jobs WHERE state='running'"""
    ).fetchone()


def _start(db, path):
    running = _running(db)
    if running:
        key, pid = running
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            _set_job(db, key, "queued")
            running = None
    # Retire automatic Play jobs even if a different worker owns the queue.
    # An explicit retry is durable and never depends on which tab starts us.
    db.execute("""UPDATE jobs SET state='paused: Previous automatic Play review'
               WHERE state='queued' AND requested=0 AND id IN (
                 SELECT d.id FROM deals d LEFT JOIN review_runs r
                 ON r.id=d.id AND r.current=1
                 WHERE CASE WHEN json_valid(d.game) THEN d.game->>'source' IS NOT 'manual' END
                   AND (r.run IS NULL OR r.scope='all'))""")
    if running:
        return
    key = _next(db)
    if key is not None:
        try:
            proc = subprocess.Popen(
                [sys.executable, "-m", "practice_review", str(Path(path).resolve())],
                cwd=Path(__file__).parent,
                env=dict(os.environ, RAYON_NUM_THREADS="1"),
            )
        except OSError as exc:
            # Preserve the just-archived deal even if Python cannot be started.
            _set_job(db, key, f"error: {exc}")
            return
        _claim(db, key, proc.pid)
        # Reap the child without tying the request or the worker to a UI session.
        threading.Thread(target=proc.wait, daemon=True).start()


# Bump for changes to review policy that do not change the native binary.
POLICY = "reference-focus-v1"
MODELS = ("rust_a", "ordered_outer_v2")


@cache
def _digest(filename):
    with open(filename, "rb") as binary:
        return hashlib.file_digest(binary, "sha256").hexdigest()


def engine_build():
    # Always check the mapped extension before using its cached digest.
    return _digest(strategy.require_native().__file__)


def _settings(bid_seconds, move_seconds, model="rust_a", *, deeper=False):
    if model not in MODELS:
        raise ValueError("Choose a supported review model")
    if (
        model != "rust_a"
        and getattr(strategy.require_native(), "ORDERED_AUCTION", None) != model
    ):
        raise RuntimeError("Rebuild for ordered auction evidence")
    if deeper and not getattr(strategy.require_native(), "EXTENDED_REVIEW", False):
        raise RuntimeError("Rebuild the engine to enable deeper analysis.")
    if (
        type(bid_seconds) is not int
        or not 1 <= bid_seconds <= (2**32 - 1 if deeper else 120)
        or type(move_seconds) is not int
        or not 1 <= move_seconds <= (2**32 - 1 if deeper else 30)
    ):
        raise ValueError("Choose 1–120 seconds per bid and 1–30 seconds per play")
    return dict(
        bid_seconds=bid_seconds,
        move_seconds=move_seconds,
        build=engine_build(),
        policy=POLICY,
        model=model,
        confirmation_gap=MIN_GAP,
        opponent_bid_seconds=BID_SECONDS,
        opponent_move_seconds=CARD_SECONDS,
    )


def _recorded_response(contract, joined, actions):
    """Only seat and action affect the standing indices, never dealer or suit."""
    try:
        core = strategy.require_native()
    except RuntimeError:
        # Older archives store the outcome separately from the ordered bids.
        # Match only a single named Vraag, never invent a bid from the side.
        named = [p for p, name in actions if name != "Pass"]
        if len(named) == 1 and not joined:
            explicit = contract in ("Vraag alleen", "Redeal")
            return named[0], contract if explicit else None
        return None, None

    try:
        if contract != "Redeal":
            contract = core.contract_info(contract, None, joined=joined)["contract"]
            if contract != "Vraag alleen":
                return None, None
        view = core.auction_view([(p, name, None, None) for p, name in actions])
    except ValueError:
        # An unsupported historical label must not break the rest of the catalog.
        return None, None
    if len(view["standing"]) == 1:
        seat, action = actions[view["standing"][0]]
        if action == "Vraag":
            return seat, contract
    return None, None


def _captures(game, human_cards=None):
    """Recorded offsets and actors for completed advice in both table formats."""

    def entries(field):
        data = game.get(field)
        if isinstance(data, list):
            yield from (
                e for e in data if isinstance(e, dict) and not e.get("cancelled")
            )

    for e in entries("auction_log"):
        yield e, 0, e.get("phase"), e.get("bid_index"), e.get("advice")
    if human_cards is not None:
        for e in entries("decision_log"):
            chosen = e.get("chosen_card")
            index = e.get(
                "play_index",
                human_cards.get(chosen) if isinstance(chosen, str) else None,
            )
            yield e, 0, "play", index, e.get("recommendations")
    for e in entries("at_play"):
        yield e, e.get("actor", 0), e.get("phase"), e.get("index"), None
    for e in entries("bot_decisions"):
        yield e, e.get("seat"), e.get("phase"), e.get("index"), e.get("rows")


def unjoined_asker(game, project=_recorded_response, human=()):
    actions = tuple((p, name) for p, name, _ in game.get("bids", ()))
    if sum(name == "Vraag" for _, name in actions) != 1:
        return None, None
    seat, outcome = project(game["contract"], rules.has_second_seat(game), actions)
    if seat is not None and outcome is None:
        # Offline, an unfamiliar label needs an explicitly saved response.
        # Sparse rows can be padded, so length alone is not evidence.
        for entry, actor, phase, i, _ in _captures(game):
            if (
                phase == "ask_alone"
                and type(actor) is int
                and actor == seat
                and type(i) is int
                and i == len(actions)
                and entry.get("chosen") == "Vraag alleen"
            ):
                return seat, entry["chosen"]
        rows = game.get("others", {}).get(seat, ()) if seat else human
        turn = sum(p == seat for p, _ in actions)
        options = rows[turn].get("options") if turn < len(rows) else None
        if not isinstance(options, list) or not any(
            isinstance(o, dict) and o.get("name") == "Vraag alleen" for o in options
        ):
            return None, None
        outcome = "Vraag alleen"
    return seat, outcome


def exchange_events(game):
    """Project the public record. The holder is revealed only on the reply."""
    if game.get("contract") != "Miserie":
        return
    dealer = game["dealer"]
    players = [p for p, action, _ in game.get("bids", ()) if action == "Miserie"]
    refused = game.get("refused") or []
    swap = game.get("exchange")
    if dealer not in players and not (refused or swap):
        return
    turned = rules.card_name(game["turned"])
    for i, (card, owner) in enumerate(refused):
        name = rules.card_name(card)
        yield dealer, f"Request {name}", i, None, False
        yield owner, f"Refuse {name}", i, card, False
    if swap:
        card, owner = swap
        name = rules.card_name(card)
        yield dealer, f"Request {name}", len(refused), None, False
        yield (
            owner,
            f"Swap {name} for {turned}",
            len(refused),
            card,
            owner not in players,
        )
    elif dealer in players:
        action = "Keep turned card" if dealer in game.get("side", []) else "Withdraw"
        yield dealer, action, len(refused), None, False


@dataclass(init=False)
class DecisionIndex:
    """Join recorded phase offsets to immutable per-seat review slots."""

    bids: list[tuple[int, int]]
    response: tuple[int, int] | None
    response_action: str | None
    cards: list[tuple[int, int]]
    exchanges: dict[int, tuple[int, int]]
    plays: set[tuple[int, int]]
    total: int
    personal: int

    def __init__(self, game, human=()):
        bids = [p for p, *_ in game.get("bids", ())]
        plays = [p for p, _ in game.get("records", ())]
        alone, self.response_action = unjoined_asker(game, human=human)
        try:
            cursor = strategy.require_native().PublicCursor
        except RuntimeError:
            # Read-only archives have only ordered rows per seat. Zip them to
            # the saved labels without resolving an auction or replaying cards.
            rows = [row_numbers() for _ in range(4)]
            self.bids = [(p, next(rows[p])) for p in bids]
            self.response = None if alone is None else (alone, next(rows[alone]))
            self.cards = [(p, next(rows[p])) for p in plays]
        else:
            self.bids, self.response, self.cards = cursor.coordinates(
                bids, alone, plays
            )
        # Extend per-seat storage after the legacy slots. Existing cards keep
        # their original numbers, even on a deal with multiple refusals.
        self.exchanges = {}
        if game.get("contract") == "Miserie":
            offset = [bids.count(p) + plays.count(p) for p in range(4)]
            for j, (p, _, _, _, forced) in enumerate(exchange_events(game)):
                if not forced:
                    self.exchanges[j] = (p, offset[p])
                    offset[p] += 1
        self.plays = set(self.cards)
        self.total = len(bids) + len(plays) + (alone is not None) + len(self.exchanges)
        self.personal = (
            bids.count(0)
            + plays.count(0)
            + (alone == 0)
            + sum(p == 0 for p, _ in self.exchanges.values())
        )

    def clock(self, seat, turn):
        return "move_seconds" if (seat, turn) in self.plays else "bid_seconds"

    def slots(self):
        """Recorded offsets shared by live capture and personal downloads."""
        for i, pair in enumerate(self.bids):
            yield "auction", i, pair
        if self.response is not None:
            yield "ask_alone", len(self.bids), self.response
        for i, pair in enumerate(self.cards):
            yield "play", i, pair
        for i, pair in self.exchanges.items():
            yield "exchange", i, pair


def matching_positions(snapshot, bid_seconds, move_seconds, *, model="rust_a"):
    settings = _settings(bid_seconds, move_seconds, model)
    game = snapshot["game"]
    needed = {0, 1} if fixed_available(game) else {0}
    matched = {}
    clock = snapshot["index"].clock
    for old in snapshot["coverage"].values():
        for seat, turn, fixed in old["views"]:
            if review_store.compatible(old, settings, clock(seat, turn), seat):
                matched.setdefault((seat, turn), set()).add(fixed)
    return {pair for pair, views in matched.items() if views >= needed}


def matching_run(
    snapshot, bid_seconds, move_seconds, *, scope="personal", model="rust_a"
):
    settings = _settings(bid_seconds, move_seconds, model)
    return next(
        (
            r["run"]
            for r in snapshot["runs"]
            if (scope == "personal" or r["scope"] == "everyone")
            and all(r.get(k) == v for k, v in settings.items())
        ),
        None,
    )


def request_review(
    path, key, bid_seconds, move_seconds, *, scope="personal", model="rust_a"
):
    """Queue only the missing views for the requested model and seats."""
    if scope not in ("personal", "everyone"):
        raise ValueError("Choose my moves or everyone")
    settings = _settings(bid_seconds, move_seconds, model)
    with review_store.write(path) as db:
        row = db.execute("SELECT game FROM deals WHERE id=?", (key,)).fetchone()
        if not row:
            raise KeyError(key)
        if scope == "everyone" and not fixed_available(json.loads(row[0])):
            raise ValueError("Reviewing all players requires all hands")
        if scope == "everyone":
            settings["everyone"] = True
        run = review_store.request(db, key, settings, scope)
        _start(db, path)
        return run


def request_position(
    path,
    key,
    seat,
    turn,
    *,
    bid_seconds=BID_SECONDS,
    move_seconds=CARD_SECONDS,
    model="rust_a",
    view=None,
):
    """Ordinary requests cover all available views. Deeper requests name one."""
    if view not in (None, "analysis", "fixed"):
        raise ValueError("Select player view or actual deal")
    if (
        type(seat) is not int
        or seat not in range(4)
        or type(turn) is not int
        or turn < 0
    ):
        raise ValueError("Select a seat and a recorded turn")
    settings = dict(
        _settings(bid_seconds, move_seconds, model, deeper=view is not None),
        seat=seat,
        turn=turn,
    )
    with review_store.write(path) as db:
        row = db.execute("SELECT game FROM deals WHERE id=?", (key,)).fetchone()
        if not row:
            raise KeyError(key)
        game = json.loads(row[0])
        if view is not None:
            settings["view"] = view
        if (game.get("source") == "manual" and view is None) or (
            (seat or view == "fixed") and not fixed_available(game)
        ):
            raise ValueError("Select a complete practice deal")
        decision = next(
            (t for i, t in enumerate(decisions(game, seat)) if i == turn), None
        )
        if decision is None or decision.chosen is None:
            raise ValueError("No such recorded turn")
        clock = "move_seconds" if decision.card else "bid_seconds"
        run = review_store.request_position(db, key, settings, clock)
        review_store.reuse(db, key, run, lambda *_: clock)
        review_store.finish_saved_position(
            db, run, 2 if view is None and fixed_available(game) else 1
        )
        _start(db, path)
        return run


def enqueue(path, key, view, picks=()):
    """Insert once. Repeated UI renders never rerun a completed or failed job."""
    game = review_store.snapshot(view, picks)
    with review_store.write(path) as db:
        review_store.insert(db, key, game)
        if not db.execute("SELECT 1 FROM jobs WHERE id=?", (key,)).fetchone():
            _queue_original(db, key)
        _start(db, path)


def _queue_original(db, key):
    # A previous release can have saved estimates but no jobs table.
    # Do not relabel or repeat them under the current engine identity.
    saved = db.execute(
        """SELECT results!='[]' OR EXISTS (SELECT 1 FROM estimates WHERE id=deals.id)
           OR CASE WHEN json_valid(game) THEN json_type(game,'$.others') IS NOT NULL END
           FROM deals WHERE id=?""",
        (key,),
    ).fetchone()
    if saved and saved[0]:
        db.execute("INSERT INTO jobs(id,state) VALUES(?, 'queued')", (key,))
    elif saved:
        review_store.request(db, key, _settings(BID_SECONDS, CARD_SECONDS), "all")


def resume(path, keys):
    """Retry explicit jobs and restart interrupted workers, including on startup."""
    if not Path(path).exists():
        return
    with review_store.write(path) as db:
        for key in keys:
            job = db.execute("SELECT state FROM jobs WHERE id=?", (key,)).fetchone()
            if not job:
                _queue_original(db, key)
            elif job[0].startswith(("error:", "paused:")):
                db.execute("UPDATE jobs SET state='queued',pid=NULL WHERE id=?", (key,))
            db.execute("UPDATE jobs SET requested=1 WHERE id=?", (key,))
        _start(db, path)


class BuildMismatch(RuntimeError):
    """The incomplete run must never mix estimates from different engines."""


def _worker(path):
    pid = os.getpid()
    # The parent commits the PID under a write lock after spawning us.
    with review_store.write(path) as db:
        job = _running(db)
    key = job[0] if job and job[1] == pid else None
    while key is not None:
        try:
            paused = review_deal(path, key)
            state = "queued" if paused else "done"
        except BuildMismatch as exc:
            state = f"paused: {exc}"
        except Exception as exc:
            state = f"error: {type(exc).__name__}: {exc}"
        with review_store.write(path) as db:
            if state == "done":
                state = review_store.publish(db, key)
            _set_job(db, key, state)
            key = _next(db)
            if key is not None:
                _claim(db, key, pid)


def bid_label(bid):
    name = bid["action"]
    if name.startswith("Abondance") or name == "Solo":
        return name + " " + (bid.get("trump") or "NT")
    return name


@dataclass
class Turn:
    label: str
    chosen: str | None
    context: str
    inputs: dict
    forced: bool = False
    actor: int = 0
    budget: int | None = None
    # Native card / representative IDs and visible holdings before this turn.
    groups: tuple[tuple[int, int], ...] = ()
    public: tuple[int, ...] = ()

    @property
    def card(self):
        return "trick" in self.inputs

    @property
    def seconds(self):
        if self.budget is not None:
            return self.budget
        return CARD_SECONDS if self.card else BID_SECONDS


def _rotate(game, seat):
    """Put the actor at seat zero without adding any private facts to the prefix."""
    if seat not in (1, 2, 3) or not fixed_available(game):
        raise ValueError("Opponent review requires a complete deal")

    def rotate(p):
        return (int(p) - seat) % 4

    remaining = {rotate(p): cards for p, cards in (game.get("remaining") or {}).items()}
    declaration, exchange = game["declaration"], game["exchange"]
    exposed = {rotate(p): cards for p, cards in game.get("open", {}).items()}
    # A practice table omits the human's own exposed hand from its public map.
    if game["contract"] == "Miserie op tafel" and 0 in game["side"]:
        exposed[rotate(0)] = game["hand"]
    return dict(
        hand=remaining.get(0, []),
        dealer=rotate(game["dealer"]),
        turned=game["turned"],
        declaration=(declaration[0], rotate(declaration[1])) if declaration else None,
        contract=game["contract"],
        target=game.get("target"),
        side=[rotate(p) for p in game.get("side", [])],
        trump=game.get("trump"),
        records=[(rotate(p), c) for p, c in game["records"]],
        bids=[(rotate(p), action, suit) for p, action, suit in game["bids"]],
        open=exposed,
        exchange=(exchange[0], rotate(exchange[1])) if exchange else None,
        refused=[(c, rotate(p)) for c, p in game["refused"]],
    )


def decisions(game, seat=0, *, display_only=False):
    """Recover one actor's hand and public prefix at each of their choices."""
    if seat:
        for turn in decisions(_rotate(game, seat), display_only=display_only):
            yield replace(turn, actor=seat)
        return
    phase = game.get("phase", "Done")
    dealer, turned = game["dealer"], game["turned"]
    records = [(p, c) for p, c in game["records"]]
    remaining = [*game["hand"], *(c for p, c in records if p == 0)]
    original = remaining
    exchange = (turned, *game["exchange"]) if game["exchange"] else None
    if exchange:
        _, requested, owner = exchange
        codec = strategy.require_native().cards
        original = codec.exchange(
            codec.mask(remaining),
            codec.card_id(requested),
            codec.card_id(turned),
            dealer,
            owner,
        )
    declaration, caller = game["declaration"] or (None, None)
    auction = dict(
        hand=sorted(original),
        dealer=dealer,
        turned_card=turned,
        troel_overcall=bool(declaration),
        base_contract=declaration,
        base_declarer=caller,
    )
    bids = []
    asker = None
    events = list(game["bids"])
    if phase == "Auction":
        events.append((0, None, None))
    for seat, name, suit in events:
        bid = dict(seat=seat, action=name, trump=suit)
        if name == "Vraag":
            asker = seat
        if name == "Meegaan":
            bid["joins"] = asker
        if seat == 0:
            legal = rules.legal_actions(bids, turned, declaration)
            context = (
                "Responding to Vraag"
                if "Meegaan" in legal
                else "Opening auction"
                if "Vraag" in legal
                else "Facing a higher bid"
            )
            yield Turn(
                f"Bid {len(bids) + 1}",
                bid_label(bid) if name else None,
                context,
                dict(auction, bids=bids.copy(), phase="auction"),
                len(legal) == 1,
            )
        if name is None:
            return
        bids.append(bid)

    contract = game["contract"]
    if phase == "Done" and contract != "Redeal":
        info = rules.contract_info(game)
        contract = info["contract"]
    partner = None
    if contract in ("Troel", "Troela"):
        partner = records[0][0] if records else game.get("leader")
    if not bids and phase == "Done" and contract != "Redeal":
        # Some manual logs only recorded play. Their side retains declarer order.
        side = game["side"]
        spec = dict(
            contract=contract,
            target=info["target"],
            declarer=side[0],
            partner=side[1] if info["partnership"] else None,
            miserie_players=side if info["independent"] and len(side) > 1 else None,
        )
    elif phase == "Done" and contract != "Redeal":
        # Settled auctions can omit closing passes. Check the standing bid
        # against the saved contract below, with or without those passes.
        spec = rules.standing_contract(
            bids, dealer, turned, declaration, caller, partner
        )
    else:
        spec = rules.resolve(bids, dealer, turned, declaration, caller, partner)
    if bids and spec and spec["contract"] == "Vraag alleen" and spec["declarer"] == 0:
        yield Turn(
            "Unjoined Vraag",
            None if phase == "Alone" else contract,
            "Playing alone",
            dict(auction, bids=bids, phase="ask_alone"),
        )
    if contract == "Redeal" or phase == "Alone":
        return
    if (
        spec
        and contract == "Miserie"
        and dealer not in game["side"]
        and dealer in (spec.get("miserie_players") or [spec["declarer"]])
    ):
        spec = rules.withdraw_dealer(spec, dealer)
    if not spec or spec["contract"] != contract:
        raise ValueError("Practice contract disagrees with the auction")
    trump = game["trump"]
    exposed = {int(p): list(cards) for p, cards in game.get("open", {}).items()}
    for p, c in records:
        if p in exposed:
            exposed[p].append(c)
    if phase == "Play":
        records.append((0, None))
    turns = strategy.replay_cards(
        records,
        remaining,
        display_only=display_only,
        trump=trump,
        open_hands=exposed,
        contract=contract,
        target=spec["target"],
        declarer=spec["declarer"],
        partner=spec["partner"],
        bids=bids,
        dealer=dealer,
        turned_card=turned,
        declaration=(declaration, caller, partner) if declaration else None,
        miserie_players=spec.get("miserie_players"),
        exchange=exchange,
        refused=game["refused"],
    )
    for i, card, frame, inputs in turns:
        task = {None: "Leading", True: "Following suit", False: "Void in lead suit"}[
            frame["follows"]
        ]
        role = "declaring" if 0 in game["side"] else "defending"
        groups = tuple(frame["groups"])
        yield Turn(
            f"Trick {i // 4 + 1}",
            card,
            f"{contract} · {task} · {role}",
            inputs,
            len(groups) == 1,
            groups=groups,
            public=tuple(frame["public"]),
        )

    if phase == "Done" and contract == "Miserie":
        players = [p for p, name, _ in events if name == "Miserie"]
        for p, action, before, request, forced in exchange_events(game):
            if p or forced:
                continue
            yield Turn(
                "Exchange",
                action,
                "Miserie · reply to the dealer"
                if request
                else "Miserie · dealer's choice",
                dict(
                    hand=sorted(original),
                    dealer=dealer,
                    turned=turned,
                    players=players,
                    refused=game["refused"][:before],
                    pending=request,
                ),
            )


def live_turn(view):
    """Build the pending human turn using the same public prefix as a replay."""
    if view["actor"] != 0 or view["phase"] not in ("Auction", "Alone", "Play"):
        raise ValueError("No human bidding or play decision is pending")
    return next(t for t in decisions(view) if t.chosen is None)


def _evaluate(turn, seed, seconds):
    if turn.label == "Exchange":
        return strategy.exchange_advice(**turn.inputs, seed=seed, seconds=seconds)
    if turn.card:
        return strategy.recommend(
            **turn.inputs,
            samples=1,
            focus=turn.chosen,
            time_budget_seconds=seconds,
            seed=seed,
        )
    return strategy.auction_tree_advice(
        **turn.inputs,
        time_budget=seconds,
        focus=turn.chosen,
        seed=seed,
    )


def search(turn, *, bid_seconds=None, card_seconds=None):
    seconds = card_seconds if turn.card else bid_seconds
    return _options(
        _evaluate(
            turn, secrets.randbits(63), turn.seconds if seconds is None else seconds
        )
    )


def _label(row):
    return row["card"] if "card" in row else bid_label(row)


def _options(rows):
    options = []
    for row in rows:
        positive = row.get("positive_probability", row.get("success_probability"))
        options.append(
            dict(
                name=_label(row),
                ev=row["expected_score"],
                positive=positive,
                positive_probability=positive,
                representative=row.get("representative"),
                **strategy.review_comparison(row, rows[0]),
                vraag_probability=row.get("vraag_probability"),
                meegaan_probability=row.get("meegaan_probability"),
                confirmation_samples=row.get("confirmation_samples"),
                evaluated_samples=row.get("evaluated_samples"),
                effective_samples=row.get("effective_samples"),
                initial_samples=row.get("initial_samples"),
                contract_samples=row.get("contract_samples"),
                attempts=row.get("attempts"),
                pruned_early=row.get("pruned_early"),
                standard_error=row.get("standard_error"),
                exact=row.get("exact"),
                elapsed_ms=row.get("elapsed_ms"),
                tree_visits=row.get("tree_visits"),
                samples=row.get("samples"),
                initial=row.get("initial_score"),
                confirmed=row.get("confirmed"),
                stands=row.get("stands_probability"),
                success=row.get("contract_probability"),
                standing_points=row.get("contract_expected_score"),
            )
        )
    return options


def _grade(turn, rows, previous=None):
    played = next(row for row in rows if _label(row) == turn.chosen)
    return strategy.require_native().grade_review(
        (_label(rows[0]), rows[0]),
        (turn.chosen, played),
        actor=turn.actor,
        forced=turn.forced,
        fixed="fixed_hands" in turn.inputs,
        threshold=MIN_GAP,
        previous=previous,
    )


def review(turn, *, progress=None):
    if progress:
        progress("Actual deal" if "fixed_hands" in turn.inputs else "Player view")
    seed = secrets.randbits(63)
    rows = _evaluate(turn, seed, turn.seconds)
    result, verdict = _grade(turn, rows)
    result.update(
        rows=rows,
        seed=seed,
        seconds=turn.seconds,
        generated_utc=datetime.now(UTC).isoformat(),
    )
    if turn.forced:
        result["forced"] = True
    if verdict == "recheck":
        if progress:
            progress("Independent recheck")
        repeat = _evaluate(turn, secrets.randbits(63), turn.seconds)
        result["repeat"], verdict = _grade(turn, repeat, result["best"])
    result.update(verdict=verdict, flag=verdict == "revisit")
    return result


def fixed_available(game):
    """A manual game that stopped early usually has no known opponent hands."""
    return game.get("remaining") is not None or len(game["records"]) == 52


def automatic_seats(game):
    """Practice grades only the human, even when resuming older all-seat jobs."""
    return range(4 if game.get("source") == "manual" and fixed_available(game) else 1)


def _fixed_turn(game, turn, positions=None):
    if not fixed_available(game):
        raise ValueError("A fixed review requires all four hands")
    if positions is None:
        positions = strategy.review_positions(game["records"], game.get("remaining"))
    exchange = game["exchange"]
    fixed = strategy.fixed_view(
        positions[len(turn.inputs.get("played_records", ()))],
        turn.actor,
        game["dealer"],
        (game["turned"], *exchange) if exchange and not turn.card else None,
    )
    return replace(turn, inputs=dict(turn.inputs, fixed_hands=fixed))


def missing_estimates(turn, saved, available):
    """Which views still need work? Old forced moves may be placeholders."""
    player = (
        not saved
        or saved.keys() == {"fixed"}
        or (turn.forced and "options" not in saved and "rows" not in saved)
    )
    return player, available and "fixed" not in saved


def _updates(game, seat, results, only=None):
    available = fixed_available(game)
    for i, turn in enumerate(decisions(game, seat)):
        if only is not None and i != only:
            continue
        prior = results[i] if i < len(results) else {}
        player, fixed = missing_estimates(turn, prior, available)
        if player:
            yield i, False, turn
        if fixed:
            yield i, True, turn
        if only is not None:
            return
    if only is not None:
        raise ValueError("No such recorded turn")


def _check_build(settings):
    try:
        current_build = engine_build()
    except (OSError, RuntimeError) as exc:
        raise BuildMismatch(str(exc)) from exc
    if (
        settings.get("model", "rust_a") not in MODELS
        or settings["policy"] != POLICY
        or settings["build"] != current_build
        or settings["confirmation_gap"] != MIN_GAP
    ):
        raise BuildMismatch("This review needs its original engine and review policy.")


def review_deal(path, key):
    """Yield between durable views to manual deals, then explicit positions."""
    paused = False

    def updates(game, human, db, settings):
        nonlocal paused
        positions = None
        position = settings and settings["scope"] == "position"
        if position:
            seats = (settings["seat"],)
        elif settings and settings["scope"] == "everyone":
            seats = range(4)
        elif settings and settings["scope"] == "personal":
            seats = (0,)
        else:
            seats = automatic_seats(game)
        for seat in seats:
            prior = game.get("others", {}).get(seat, []) if seat else human
            for index, fixed, turn in _updates(
                game, seat, prior, settings["turn"] if position else None
            ):
                if (
                    position
                    and "view" in settings
                    and fixed != (settings["view"] == "fixed")
                ):
                    continue
                # The previous estimate is committed before the iterator advances.
                if (
                    game.get("source") != "manual"
                    and _next(db, urgent=True, manual_only=position) is not None
                ):
                    paused = True
                    return
                if settings:
                    # An interrupted all-seat practice run can already be
                    # complete. Check the build only when new work is needed.
                    _check_build(settings)
                    clock = "move_seconds" if turn.card else "bid_seconds"
                    turn = replace(
                        turn,
                        budget=settings[
                            "opponent_" + clock
                            if seat and settings["scope"] == "all"
                            else clock
                        ],
                    )
                    if (
                        settings.get("model") == "ordered_outer_v2"
                        and turn.label != "Exchange"
                    ):
                        turn = replace(
                            turn, inputs=dict(turn.inputs, ordered_auction=True)
                        )
                if fixed:
                    if positions is None:
                        positions = strategy.review_positions(
                            game["records"], game.get("remaining")
                        )
                    turn = _fixed_turn(game, turn, positions)
                if position:
                    result = review(
                        turn,
                        progress=lambda stage: review_store.start_stage(db, key, stage),
                    )
                else:
                    result = review(turn)
                if not settings and "rows" in result:
                    # Only unversioned archives store the display projection.
                    result["options"] = _options(result.pop("rows"))
                yield seat, index, fixed, result

    conflict = review_store.checkpoint(
        path,
        key,
        updates,
        original_settings=lambda: _settings(BID_SECONDS, CARD_SECONDS),
        clock_for=lambda game: DecisionIndex(game).clock,
    )
    return paused or conflict


def _project(game, results):
    for other in game.get("others", {}).values():
        for entry in other:
            for view in (entry, entry.get("fixed")):
                if view and "rows" in view:
                    view["options"] = _options(view.pop("rows"))
    raw = []
    for result in results:
        if "rows" not in result:
            continue
        rows = result.pop("rows")
        entry = dict(rows=rows, seed=result["seed"])
        result["options"] = _options(rows)
        fixed = result.get("fixed")
        if fixed and "rows" in fixed:
            rows = fixed.pop("rows")
            entry.update(fixed=rows, fixed_seed=fixed["seed"])
            fixed["options"] = _options(rows)
        raw.append(entry)
    return raw


def cards(path):
    """Newest first. Count a decision once, after all required views land."""
    games = {}
    # Older snapshots lack targets. Resolve each distinct label and side once per poll.
    goals = {}
    response = cache(_recorded_response)
    for key, game in review_store.card_data(path).items():
        actors = game.pop("actors")
        log = game.pop("exchange_log", None)
        bids = game["bids"] if game["bids"] is not None else []
        if (
            not isinstance(game["contract"], str)
            or not isinstance(bids, list)
            or any(
                not isinstance(b, list)
                or len(b) != 3
                or type(b[0]) is not int
                or b[0] not in range(4)
                or not isinstance(b[1], str)
                for b in bids
            )
            or any(type(p) is not int or p not in range(4) for p in actors)
        ):
            continue
        game["bids"] = bids
        game["source"] = game.get("source") or "practice"
        players = game["players"]
        bots = game["opponents"]
        if not isinstance(players, list) or not all(
            isinstance(p, str) for p in players
        ):
            players = []
        if (
            not players
            and game["source"] != "manual"
            and isinstance(bots, list)
            and len(bots) == 3
            and all(isinstance(b, list) and b and isinstance(b[0], str) for b in bots)
        ):
            players = ["You", *(b[0] for b in bots)]
        game["players"] = players
        games[key] = game
        if game["target"] is None:
            lookup = (game["contract"], rules.has_second_seat(game))
            if lookup not in goals:
                goals[lookup] = rules.table_goal(game)["target"]
            game["target"] = goals[lookup]
        available = game["fixed_available"] = (
            bool(game.pop("known")) or len(actors) == 52
        )
        game["all_seats"] = available and (
            game["source"] == "manual" or game["scope"] == "everyone"
        )
        if game["scope"] != "position" and (
            game["scope"] or game["source"] == "manual"
        ):
            actors.extend(p for p, *_ in bids)
            if log and log.get("turned") and log.get("dealer") in range(4):
                actors.extend(
                    p
                    for p, _, _, _, forced in exchange_events({**game, **log})
                    if not forced
                )
            asker, _ = unjoined_asker(game, response)
            if asker is not None:
                actors.append(asker)
        del game["bids"], game["side"], game["partner"]
        views = game.pop("views")
        if game["scope"] == "position":
            game["done"], game["total"] = game.pop("position_counts")
            continue
        if not game["scope"] and game["source"] == "practice":
            game["done"] = game["total"] = 0
            continue
        game["done"] = game["total"] = 0
        for seat in range(4 if game["all_seats"] else 1):
            count = actors.count(seat)
            game["total"] += count
            game["done"] += sum(
                (seat, i, 0) in views and (not available or (seat, i, 1) in views)
                for i in range(count)
            )
    return games


def _provenance(snapshot):
    """Report the producer of a reused view, not the date it was reselected."""
    game = snapshot["game"]
    owners = snapshot.pop("owners")
    result = {}
    for seat, rows in {0: snapshot["results"], **game.get("others", {})}.items():
        for turn, row in enumerate(rows):
            for fixed, view in ((False, row), (True, row.get("fixed"))):
                if not view or not fixed and view.keys() == {"fixed"}:
                    continue
                key = seat, turn, fixed
                run = owners.get(key)
                source = snapshot["coverage"].get(run, {})
                result[key] = dict(
                    run=run,
                    seconds=view.get("seconds"),
                    generated_utc=view.get("generated_utc"),
                    completed_utc=source.get("completed_utc"),
                    **{k: source.get(k) for k in ("model", "policy", "build", "scope")},
                )
    return result


def _at_play(game, coordinates):
    """Join captured public advice to recorded decisions without replay or inference."""
    if not any(
        game.get(k) for k in ("auction_log", "decision_log", "at_play", "bot_decisions")
    ):
        return {}
    events = {}
    human_cards = {}
    for phase, i, pair in coordinates.slots():
        if phase == "exchange":
            continue
        if phase == "play":
            chosen = game["records"][i][1]
            if pair[0] == 0:
                human_cards[chosen] = i
        elif phase == "auction":
            _, name, trump = game["bids"][i]
            chosen = bid_label(dict(action=name, trump=trump))
        else:
            chosen = coordinates.response_action
        events[phase, i] = (*pair, chosen)

    result = {}

    def capture(entry, actor, phase, index, rows):
        if (
            type(actor) is not int
            or type(index) is not int
            or not isinstance(phase, str)
        ):
            return
        match = events.get((phase, index))
        if not match or match[0] != actor:
            return
        _, turn, chosen = match
        recorded = entry.get("chosen", entry.get("chosen_card", chosen))
        if recorded != chosen and not (
            phase == "ask_alone" and recorded == game["contract"]
        ):
            return
        # A partial historical advice table is not a new ranking. Do not
        # silently promote a later row or infer actor EV from old utility.
        options = entry.get("options")
        if rows:
            if not isinstance(rows, list) or any(
                not isinstance(row, dict)
                or not isinstance(row.get("card", row.get("action")), str)
                or not isinstance(row.get("expected_score"), (int, float))
                for row in rows
            ):
                return
            options = _options(rows)
        if not options and entry.get("expected_score") is None:
            return
        settings = (
            dict(entry["settings"]) if isinstance(entry.get("settings"), dict) else {}
        )
        generated = entry.get("generated_utc")
        model = entry.get("model")
        if actor:
            model = entry.get("policy") or entry.get("engine")
            settings.update(
                {
                    k: entry[k]
                    for k in (
                        "engine",
                        "policy",
                        "card_ms",
                        "bid_ms",
                        "elapsed_ms",
                        "tree_visits",
                    )
                    if k in entry
                }
            )
            settings["build"] = game.get("bot_build")
            checkpoints = game.get("setup", {}).get("checkpoints") or ()
            if len(checkpoints) >= actor:
                settings["checkpoint"] = checkpoints[actor - 1]
            ms = entry.get("card_ms" if phase == "play" else "bid_ms")
            if ms is not None:
                settings["seconds"] = ms / 1000
            if entry.get("generated_ms") is not None:
                generated = datetime.fromtimestamp(
                    entry["generated_ms"] / 1000, UTC
                ).isoformat()
        result[actor, turn] = dict(
            actor=actor,
            phase=phase,
            index=index,
            chosen=chosen,
            model=model,
            settings=settings,
            generated_utc=generated,
            options=options or [],
            expected_score=entry.get("expected_score"),
            positive_probability=entry.get("positive_probability"),
        )

    for args in _captures(game, human_cards):
        capture(*args)
    return result


def selected(path, key, run=None, *, include_positions=True, position_runs=None):
    """Project the same committed estimates for replay and lossless exports."""
    snapshot = review_store.selected(
        path, key, run, include_positions=include_positions, position_runs=position_runs
    )
    game, human = snapshot["game"], snapshot["results"]
    snapshot["raw"] = _project(game, human)
    index = snapshot["index"] = DecisionIndex(game, human)
    snapshot["at_play"] = _at_play(game, index)
    snapshot["provenance"] = _provenance(snapshot)
    if not snapshot["positions"] and not snapshot["runs"]:
        return snapshot
    available = fixed_available(game)
    if not available:
        for position in snapshot["positions"].values():
            position["total"] = 1
            for saved in position["saved"]:
                saved["total"] = 1
    for r in snapshot["runs"]:
        r["fixed_deal"] = available
        all_seats = r["all_seats"] = (
            r["scope"] == "everyone"
            or len(automatic_seats(game)) == 4
            and r["scope"] == "all"
        )
        count = index.total if all_seats else index.personal
        r["total"] = count * (2 if available else 1)
    return snapshot


if __name__ == "__main__":
    _worker(Path(sys.argv[1]))
