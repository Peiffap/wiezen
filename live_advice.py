"""Rust-backed advice panels for the current decision at the table."""

import hashlib
import secrets
from concurrent.futures import CancelledError, Future, ThreadPoolExecutor
from copy import deepcopy
from dataclasses import dataclass
from datetime import UTC, datetime
from time import monotonic

import streamlit as st

import practice_review
import strategy
from rl.player_names import LABELS
from rules import card_name as card_name

SUIT_NAMES = {"H": "Hearts", "C": "Clubs", "D": "Diamonds", "S": "Spades"}


def bid_name(row):
    action = row["action"]
    suit = row.get("trump")
    if suit or action == "Solo":
        return f"{action} ({SUIT_NAMES.get(suit, 'No trump')})"
    return action


def search_controls(*, practice=False):
    st.subheader("Analysis")
    st.caption(f"{LABELS['rust_a']} · Monte Carlo estimates")
    prefix = "practice_" if practice else ""
    st.slider("Seconds per bid", 1, 120, key=prefix + "bid_seconds")
    st.slider("Seconds per play", 1, 30, key=prefix + "play_seconds")
    if not practice:
        st.toggle("Analyse bids automatically", key="auto_bids")
        st.toggle("Analyse cards automatically", key="auto_cards")


def _percent(value):
    return "—" if value is None else f"{value:.1%}"


def _points(value):
    return "—" if value is None else f"{value:+.2f}"


# Only the advice panel reruns. Removing the timer when the job settles
# leaves no periodic reruns while the player considers the result.
_tick = st.components.v2.component(
    "wiezen_advice_tick",
    js="""export default function ({setTriggerValue}) {
        const timer = setTimeout(() => setTriggerValue("tick", true), 300);
        return () => clearTimeout(timer);
    }""",
)


@dataclass
class _Job:
    position: tuple
    automatic: bool
    token: object
    future: Future
    displayed: bool = False

    def cancel(self):
        if not self.future.done():
            self.token.cancel()

    def result(self):
        if not self.future.done() or self.token.cancelled():
            return None
        try:
            return self.future.result()
        except CancelledError:
            return None


def provenance(seconds, *, automatic=False, displayed=True):
    """Time the completed answer, independently of any later panel refresh."""
    generated = datetime.now(UTC).isoformat(timespec="seconds")
    settings = dict(seconds=seconds, automatic=automatic, displayed=displayed)
    try:
        settings["build"] = practice_review.engine_build()
    except (OSError, RuntimeError):
        # A missing on-disk binary should not discard a completed answer.
        pass
    return dict(model="rust_a", settings=settings, generated_utc=generated)


# Streamlit releases the session resource on browser disconnect, even if
# the tab reloads without sending another table event.
@st.cache_resource(
    scope="session", max_entries=1, on_release=_Job.cancel, show_spinner=False
)
def _start(request_id, _position, _automatic, _search, _args, _kwargs, _refresh):
    strategy.require_native()
    token = strategy.search_cancel_token()
    args, kwargs = deepcopy((_args, _kwargs))

    def run():
        rows = _search(*args, **kwargs, cancel=token)
        return rows, provenance(
            _position[-1], automatic=_automatic and not _refresh, displayed=False
        )

    pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="assist")
    try:
        future = pool.submit(run)
    finally:
        pool.shutdown(wait=False)
    return _Job(_position, _automatic, token, future)


def _position(state):
    seconds = state.play_seconds if state.phase == "play" else state.bid_seconds
    return (
        state.manual_key,
        state.phase,
        state.play_revision,
        len(state.bids),
        len(state.played),
        seconds,
    )


def discard(state):
    job = state.pop("advice_job", None)
    if job:
        job.cancel()


def reconcile(state, *, active):
    job = state.get("advice_job")
    if not job:
        return
    if not active:
        if not job.future.done():
            discard(state)
        return
    auto = state.auto_cards if state.phase == "play" else state.auto_bids
    if (
        job.position != _position(state)
        or job.token.cancelled()
        or (job.automatic and not auto and not job.future.done())
    ):
        discard(state)


def finish(state):
    """Take a completed answer even if the move beat the next panel tick."""
    job = state.pop("advice_job", None)
    if not job:
        return None
    if job.position != _position(state) or not job.future.done():
        job.cancel()
        return None
    try:
        answer = job.result()
        if not answer or not answer[0]:
            return None
        rows, metadata = answer
        metadata["settings"]["displayed"] = job.displayed
        return rows, metadata
    except Exception:
        # The panel reports analysis failures. Never block a legal move.
        return None


@st.fragment
def panel(job):
    state = st.session_state
    if job is None or state.get("advice_job") is not job or job.token.cancelled():
        return
    if not job.future.done():
        st.caption("Analysing… You can move now to stop the search.")
        _tick(data=monotonic(), key="advice_tick", on_tick_change=lambda: None)
        return
    try:
        answer = job.result()
    except Exception as exc:
        st.error(f"Could not analyse this decision. {exc}")
        return
    if answer and answer[0]:
        rows = answer[0]
        if state.phase == "play":
            show_cards(rows)
        else:
            _show_bids(rows)
        job.displayed = True


def _advise(state, label, automatic, search, *args, **kwargs):
    job = state.get("advice_job")
    position = _position(state)
    key = f"analyse_{position}"
    if job or automatic or state.get(key):
        label = "Refresh analysis"
    refresh = st.button(label, key=key)
    if refresh or (automatic and not job):
        discard(state)
        try:
            job = _start(
                secrets.token_hex(12),
                position,
                automatic,
                search,
                args,
                kwargs,
                refresh,
            )
        except (ValueError, RuntimeError) as exc:
            st.error(f"Could not analyse this decision. {exc}")
            return
        state.advice_job = job


def _auction_seed(state):
    """Use the random deal ID and public turn so refreshing never rerolls the policy."""
    turn = f"{state.manual_key}:{state.phase}:{len(state.bids)}"
    return int.from_bytes(hashlib.sha256(turn.encode()).digest()[:8], "big")


def auction_adviser(state):
    label = (
        "Analyse Vraag alone vs redeal"
        if state.phase == "ask_alone"
        else "Analyse auction"
    )
    _advise(
        state,
        f"{label} ({state.bid_seconds}s)",
        state.auto_bids,
        strategy.auction_tree_advice,
        state.your_hand,
        dealer=state.dealer,
        turned_card=state.turned_card,
        bids=state.bids,
        phase=state.phase,
        bid_order=state.bid_order,
        time_budget=state.bid_seconds,
        seed=_auction_seed(state),
        troel_overcall=bool(state.base_contract),
        base_contract=state.base_contract,
        base_declarer=state.troel_leader,
    )


def bid_stage(row):
    """A played bid can receive extra draws without joining the shortlist."""
    initial = row.get("initial_samples")
    extra = row.get("confirmation_samples")
    if extra:
        count = f"{initial} initial · " if initial else ""
        purpose = " for comparison" if row.get("confirmed") is False else ""
        return f"{count}{extra} recheck{purpose}"
    if row.get("exact"):
        return "Exact"
    if extra == 0 and initial:
        return f"{initial} initial"
    return {True: "Rechecked", False: "Initial"}.get(row.get("confirmed"), "Single")


def precision(row, top):
    """Keep uncertainty on one option separate from a comparison on shared deals."""
    error = row.get("standard_error")
    fields = {"SE (pts)": f"{error:.2f}" if error is not None else "—"}
    if "paired_gap" in row:
        comparison = row if "paired" in row else strategy.review_comparison(row, top)
        compare = row is not top and comparison["paired"]
        gap = "Top" if row is top else "Unpaired"
        if compare:
            gap = _points(comparison["paired_gap"])
            if comparison["unresolved"]:
                gap += " · unresolved"
        fields.update(
            {
                "Paired gap": gap,
                "Shared deals": comparison["paired_samples"] if compare else None,
                "Paired SE": comparison["paired_se"] if compare else None,
            }
        )
    return fields


def estimate_help(area=st, *, bids=False):
    with area.popover(
        "Reading estimates",
        icon=":material/info:",
        type="tertiary",
        help="Expected points, gain chances, samples and uncertainty",
    ):
        st.write(
            "Rust ranks options by expected points for your seat, including when defending. "
            "Gain is the chance of scoring above zero. Simulated players use their own hands and public information."
        )
        if bids:
            st.write(
                "Search draws show work at each stage. The sample count belongs to the displayed estimate. "
                "Effective deals account for unequal weights from earlier bids. "
                "Overall estimates include overcalls and passes. ‘If played’ only counts deals where the original bid stood. "
                "A Vraag can stand alone or with a partner."
            )
        st.write(
            "SE estimates sampling error in points and excludes model bias. "
            "Paired gaps compare only deals evaluated for both options. A dash means unavailable."
        )


def suggested_bid(rows):
    """The native recommendation may differ from the highest raw estimate."""
    choice = next(
        (
            row
            for row in rows
            if row.get("vraag_probability") is not None
            or row.get("meegaan_probability") is not None
        ),
        None,
    )
    if choice is None:
        return rows[0]
    joining = choice.get("meegaan_probability") is not None
    bid, probability = (
        ("Meegaan", choice["meegaan_probability"])
        if joining
        else ("Vraag", choice["vraag_probability"])
    )
    st.caption(
        f"The trained bidder chooses {bid} {probability:.0%} of the time at these estimates. "
        "It weighs your hand strength and the points gap to the best alternative."
        + (
            " The suggestion differs from the top search result."
            if choice is not rows[0]
            else ""
        )
    )
    return choice


def _show_bids(rows):
    top = suggested_bid(rows)
    st.success(
        f"Suggested bid · **{bid_name(top)}** · {_points(top['expected_score'])} expected points for you"
    )
    if top["contract_probability"] is not None:
        st.write(
            f"If this bid stands, you make the contract in **{_percent(top['contract_probability'])}** "
            f"of simulations and average **{_points(top['contract_expected_score'])} points**."
        )
    if top["contract_samples"] < 30 and top["contract_probability"] is not None:
        st.caption(
            f"Only {top['contract_samples']} simulations reached this bid. "
            "The conditional estimates may change substantially with more samples."
        )
    st.dataframe(
        [
            {
                "Bid": bid_name(r),
                "Search draws": bid_stage(r),
                "Effective deals": round(r["effective_samples"], 1)
                if r.get("effective_samples") is not None
                else None,
                "Your points": _points(r["expected_score"]),
                "Gain points": _percent(r["success_probability"]),
                "Bid stands": _percent(r["stands_probability"]),
                "Make if played": _percent(r["contract_probability"]),
                "Points if played": _points(r["contract_expected_score"]),
                "Deals played as bid": r["contract_samples"],
                "Deals sampled": r["samples"],
                **precision(r, rows[0]),
            }
            for r in rows
        ],
        hide_index=True,
    )
    estimate_help(bids=True)


def log_bid(state):
    if answer := finish(state):
        rows, metadata = answer
        state.auction_log.append(
            {
                "bid_index": len(state.bids),
                "phase": state.phase,
                "advice": rows,
                **metadata,
            }
        )


def play_adviser(state, remaining, open_hands):
    legal = strategy.legal_cards(remaining, state.trick, state.trump)
    if len(legal) == 1:
        st.success(f"Only legal card · **{card_name(legal[0])}**")
        return
    _advise(
        state,
        f"Analyse cards ({state.play_seconds}s)",
        state.auto_cards and not state.redo_cards,
        strategy.recommend,
        remaining,
        state.played,
        state.played_records,
        state.trick,
        state.tricks_won,
        0,
        state.lead,
        state.trump,
        state.voids,
        contract=state.contract,
        target=state.target,
        declarer=state.declarer,
        partner=state.partner,
        samples=1,
        bids=state.bids,
        time_budget_seconds=state.play_seconds,
        dealer=state.dealer,
        turned_card=state.turned_card,
        declaration=state.declaration,
        open_hands=open_hands or None,
        exchange=state.exchange,
        refused=state.refused,
        miserie_players=state.miserie_players,
    )


def _card_groups(rows, field):
    """Keep engine rank order. Only explicit representatives link cards."""
    groups = {}
    for row in rows:
        card = row[field]
        representative = row.get("representative")
        key = (bool(representative), representative or card)
        groups.setdefault(key, {})[card] = row
    for (_, representative), members in groups.items():
        cards = sorted(members, key=strategy.DECK.index)
        yield cards, members.get(representative, members[cards[0]])


def show_cards(rows, *, practice=False):
    """Display one estimate per group without changing the saved legal options."""
    field, score, gain = (
        ("name", "ev", "positive")
        if practice
        else ("card", "expected_score", "positive_probability")
    )
    groups = list(_card_groups(rows, field))
    best, top = groups[0]
    names = [card_name(c) for c in best]
    suggestion = (
        names[0] if len(names) == 1 else ", ".join(names[:-1]) + " or " + names[-1]
    )
    if len(groups) == 1 and len(best) > 1 and top["samples"] == 1:
        st.success(
            f"Play **{suggestion}** · All {len(best)} legal cards are interchangeable"
        )
        st.caption(
            "No other player can hold a rank between these cards. "
            "With no strategic choice to make, the search stopped after 1 sampled deal."
        )
        return
    st.success(
        f"Suggested play · **{suggestion}** · "
        f"{_points(top[score])} expected points for you · "
        f"{_percent(top[gain])} chance of gaining points"
    )
    if len(groups) < len(rows):
        st.caption(
            "Each group in the comparison shares one estimate. You can play any card in the group."
        )
    options = []
    for cards, row in groups:
        deals = row.get("evaluated_samples")
        option = {
            "Card": " · ".join(map(card_name, cards)),
            "Your points": _points(row[score]),
            "Gain points": _percent(row[gain]),
            "Deals": row["samples"] if deals is None else deals,
            **precision(row, top),
        }
        if "paired_gap" not in row:
            option["Gap to best"] = f"{max(0, top[score] - row[score]):.2f}"
        if not practice:
            option["Stopped early"] = row["pruned_early"]
        options.append(option)
    area = st.expander("Compare legal options") if practice else st
    area.dataframe(options, hide_index=True)
    estimate_help(area)
