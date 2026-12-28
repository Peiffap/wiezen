"""Practice library, turn-by-turn coaching and recurring decisions."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

import streamlit as st

import practice_review as review
import rules
import strategy
from live_advice import SUIT_NAMES, card_name

SEATS = ("You", "Left", "Across", "Right")


def display(action):
    if action in rules.DECK:
        return card_name(action)
    name, _, suit = action.rpartition(" ")
    if suit in SUIT_NAMES or suit == "NT":
        return f"{name} · {SUIT_NAMES.get(suit, 'No trump')}"
    return action


def hand(cards):
    return "　".join(
        " ".join(card_name(s + r) for r in rules.RANKS if s + r in cards)
        for s in rules.SUITS
        if any(c.startswith(s) for c in cards)
    )


def describe(turn, result):
    chosen, best = turn.chosen, result["best"]
    if chosen == best:
        return "Your choice had the highest estimated return."
    if not result["flag"]:
        return "The alternatives are close or the searches disagree. Treat this as an open question."
    if not turn.card:
        if turn.label == "Unjoined Vraag":
            return "A redeal earns exactly zero. Compare that with the expected score for playing alone after three passes."
        if "Pass" in (chosen, best):
            bid = next(
                o
                for o in result["options"]
                if o["name"] in (chosen, best) and o["name"] != "Pass"
            )
            text = (
                "Passing can still earn or cost points through later bids and defense."
            )
            if bid.get("success") is not None and bid.get("stands") is not None:
                text += (
                    f" {display(bid['name'])} stood in {bid['stands']:.0%} of simulations. "
                    f"When it stood, you gained points {bid['success']:.0%} of the time "
                    f"and averaged {bid['standing_points']:+.2f} points."
                )
            return text
        if chosen.rsplit(" ", 1)[0] == best.rsplit(" ", 1)[0] and chosen.startswith(
            ("Abondance", "Solo ")
        ):
            return "Compare your trump length and high cards in each suit. The same trick target can carry different risk with another trump."
        return "Compare each bid’s chance of standing and its expected return. An overcall can change your eventual role and payout."
    t = turn.inputs
    trick = t["trick"]
    if trick:

        def winner(c):
            return strategy.trick_winner([*trick, (0, c)], t["trump"])

        if winner(chosen) != winner(best):
            take, leave = (chosen, best) if winner(chosen) == 0 else (best, chosen)
            return (
                f"{display(take)} puts you ahead in this trick. {display(leave)} leaves {SEATS[winner(leave)]} ahead. "
                "Consider who you want on lead next and how many tricks your contract needs."
            )
        if chosen[0] == best[0]:
            high, low = sorted((chosen, best), key=strategy.CARD_RANK.get, reverse=True)
            return (
                f"Both cards leave the same player ahead for now. {display(low)} keeps {display(high)} available for a later trick. "
                "Consider whether that high card will help you or force you to take an unwanted trick."
            )
    if chosen[0] != best[0] and t["trump"] in (chosen[0], best[0]):
        return "Compare spending a trump now with keeping it to take control later. Look at the suits already played and your remaining entries."
    if chosen[0] != best[0]:
        return "Compare the suits you would have left after each choice. Shortening a suit can create a future discard or trump opportunity."
    return "Compare the ranks left in this suit. Think about which card you want available the next time it is led."


def details(turn, result):
    t = turn.inputs
    st.caption(turn.context)
    st.markdown("**Your hand**　" + hand(t["hand"]))
    auction = " → ".join(
        f"{SEATS[b['seat']]} · {display(review.bid_label(b))}" for b in t["bids"]
    )
    st.write(auction or "You opened the bidding.")
    if turn.card:
        st.write(
            f"Trump · {SUIT_NAMES.get(t['trump'], 'None')}　 ·　 Tricks won · "
            + "　".join(f"{p} {n}" for p, n in zip(SEATS, t["tricks_won"]))
        )
        st.write(
            " → ".join(f"{SEATS[p]} {card_name(c)}" for p, c in t["trick"])
            or "You lead this trick."
        )
        for p, cards in t["open_hands"].items():
            st.write(f"{SEATS[p]} · open hand　" + hand(cards))
        if t["played_records"]:
            with st.expander("Cards played before your turn"):
                records = t["played_records"]
                for i in range(0, len(records), 4):
                    st.write(
                        f"Trick {i // 4 + 1}　"
                        + " → ".join(
                            f"{SEATS[p]} {card_name(c)}" for p, c in records[i : i + 4]
                        )
                    )
    if turn.forced:
        st.caption("Only one legal play. Excluded from coaching.")
        return
    chosen = display(turn.chosen)
    best = display(result["best"])
    cols = st.columns(3)
    cols[0].metric(f"You · {chosen}", f"{result['actual']:+.2f} EV")
    cols[1].metric(f"Rust · {best}", f"{result['preferred']:+.2f} EV")
    cols[2].metric("Estimated difference", f"{result['gap']:+.2f} pts")
    if result["initial"]:
        st.caption(
            "Your bid missed the shortlist. The comparison above uses both bids’ initial estimates on the same deals."
        )
    st.write(describe(turn, result))
    if not result["initial"] and result["flag"]:
        actual = next(o for o in result["options"] if o["name"] == turn.chosen)
        change = result["options"][0]["positive"] - actual["positive"]
        if abs(change) >= 0.01:
            st.write(
                f"The chance of gaining points moves from {actual['positive']:.1%} to {result['options'][0]['positive']:.1%}."
                + (
                    " The higher EV comes with a lower chance of a gain. The size of the possible payouts matters here."
                    if change < 0
                    else ""
                )
            )
    if repeat := result.get("repeat"):
        st.caption(
            f"Independent recheck · {display(repeat['best'])} · {repeat['gap']:+.2f} points relative to your choice"
        )
    rows = []
    for o in result["options"]:
        row = {
            "Option": display(o["name"]),
            "Picked by": "Both"
            if o["name"] == turn.chosen == result["best"]
            else "You"
            if o["name"] == turn.chosen
            else "Rust"
            if o["name"] == result["best"]
            else "",
            "EV": f"{o['ev']:+.2f}",
            "P(gain)": f"{o['positive']:.1%}",
            "Samples": o["samples"],
        }
        if not turn.card:
            row["Stands"] = f"{o['stands']:.1%}" if o["stands"] is not None else "—"
            row["Initial EV"] = (
                f"{o['initial']:+.2f}" if o["initial"] is not None else "—"
            )
            row["Stage"] = {True: "Rechecked", False: "Initial", None: "Direct"}[
                o["confirmed"]
            ]
        rows.append(row)
    st.dataframe(rows, hide_index=True, width="stretch")
    st.caption(
        "EV estimates your final points from this position. P(gain) estimates your chance of scoring above zero. Stands measures how often your bid survives. Small gaps can be search noise."
    )


def open_deal(key, label=None):
    state = st.session_state
    state.practice_page = "Deal review"
    state.review_key = key
    state.pop("review_turn", None)
    if label:
        state.review_turn = label


def launch(keys):
    strategy.require_native()
    err = tempfile.TemporaryFile()
    proc = subprocess.Popen(
        [sys.executable, "-m", "practice_review", str(review.HISTORY), *keys],
        cwd=Path(__file__).parent,
        env=dict(os.environ, RAYON_NUM_THREADS="1"),
        stderr=err,
        stdout=subprocess.DEVNULL,
    )
    st.session_state.review_process = (proc, err, keys)
    st.rerun()


def patterns(games):
    st.subheader("Patterns across deals")
    st.caption(
        "A pattern needs the same recommendation on two independent searches, each at least 0.50 points better, in three distinct deals. Each deal counts once per pattern."
    )
    found = review.patterns(games)
    if not found:
        st.info(
            "No recurring differences yet. Review more deals to compare similar bidding and play decisions."
        )
    for pattern in found:
        with st.container(border=True):
            st.caption(pattern["context"])
            st.markdown(f"**{pattern['lesson']}**")
            st.write(
                f"{pattern['count']} of {pattern['total']} deals with this type of decision · {pattern['gap']:.2f} points on average for the largest flagged difference per affected deal."
            )
            for key, (_, label) in list(pattern["examples"].items())[:3]:
                game = games[key][0]
                if st.button(
                    f"{game['date'][:16].replace('T', ' ')} · {game['contract']} · {label} →",
                    key=f"example-{key}-{label}",
                ):
                    st.session_state.review_example = (key, label)
                    st.rerun()


def render(page):
    state = st.session_state

    @st.fragment(run_every=4 if "review_process" in state else None)
    def library():
        games = review.history(review.HISTORY)
        if not games:
            st.info(
                "Finish a practice deal to save it here. Redeals count too. Earlier discarded deals aren’t available."
            )
            return
        turns = {k: list(review.decisions(g)) for k, (g, _) in games.items()}
        pending = [k for k, (_, r) in games.items() if len(r) < len(turns[k])]
        if job := state.get("review_process"):
            proc, err, keys = job
            if proc.poll() is not None:
                if proc.returncode:
                    err.seek(0)
                    state.review_error = err.read().decode(
                        errors="replace"
                    ).strip().splitlines()[-1:] or ["Review interrupted"]
                err.close()
                del state.review_process
                st.rerun()
            total = sum(len(turns[k]) for k in keys)
            count = sum(len(games[k][1]) for k in keys)
            st.progress(
                count / total,
                text=f"Rust is reviewing · {count} of {total} decisions saved · You can keep playing",
            )
        if error := state.pop("review_error", None):
            st.error(f"Review paused. {error[0]} · Resume to retry unfinished choices.")
        st.caption(
            f"{len(games)} deals saved locally · {len(games) - len(pending)} reviewed · Rust full rollouts · {review.BID_SECONDS} s per bid · {review.CARD_SECONDS} s per card"
        )
        if page == "Patterns":
            patterns(games)
            if (
                pending
                and not job
                and st.button(
                    f"Review recent unfinished deals ({min(10, len(pending))})"
                )
            ):
                launch(pending[:10])
            return
        st.subheader("Deal review")

        def title(k):
            g, r = games[k]
            return f"{g['date'][:19].replace('T', ' ')} · {g['contract']} · {g['scores'][0]:+} pts · {len(r)}/{len(turns[k])} reviewed"

        key = st.selectbox(
            "Saved practice deals", list(games), format_func=title, key="review_key"
        )
        g, results = games[key]
        steps = turns[key]
        if g["opponents"]:
            with st.expander("Opponents and final scores"):
                st.write(f"You · {g['scores'][0]:+} points")
                for seat, (name, card, bid) in enumerate(g["opponents"], 1):
                    st.write(
                        f"{SEATS[seat]} · {name} · {bid / 1000:g} s per bid · {card / 1000:g} s per card · {g['scores'][seat]:+} points"
                    )
        st.write(
            f"Dealer · {SEATS[g['dealer']]}　 Turned · {card_name(g['turned'])}"
            + (
                f"　 {g['declaration'][0]} · {SEATS[g['declaration'][1]]}"
                if g["declaration"]
                else ""
            )
        )
        if g["exchange"] or g["refused"]:
            st.caption(
                "Card exchanges affect the reconstructed hands. Exchange decisions themselves aren’t rated."
            )
        if key in pending and not job:
            seconds = sum(
                review.CARD_SECONDS if t.card else review.BID_SECONDS
                for t in steps[len(results) :]
                if not t.forced
            )
            st.caption(
                f"Allow about {seconds // 60}m {seconds % 60}s for the first pass. Differences of 0.50 points or more get a second search."
            )
            if st.button(
                "Resume review" if results else "Analyze this deal", type="primary"
            ):
                launch([key])
        if not steps:
            st.info("The auction ended before you had a choice.")
            return
        rows = []
        for i, t in enumerate(steps):
            r = results[i] if i < len(results) else None
            compared = r and not t.forced
            rows.append(
                {
                    "Turn": t.label,
                    "You": display(t.chosen),
                    "Rust": display(r["best"]) if compared else "—",
                    "Your EV": f"{r['actual']:+.2f}" if compared else "—",
                    "Rust EV": f"{r['preferred']:+.2f}" if compared else "—",
                    "Gap": f"{r['gap']:+.2f}" if compared else "—",
                    "Review": "Forced"
                    if t.forced
                    else "Pending"
                    if not r
                    else "Revisit"
                    if r["flag"]
                    else "Match"
                    if r["best"] == t.chosen
                    else "Unclear",
                }
            )
        st.dataframe(rows, hide_index=True, width="stretch")
        st.caption(
            "Revisit marks differences that survived a second search. Gaps share continuations, so adding them would overstate what you could have earned."
        )
        if results:
            scored = list(zip(steps, results))
            scored.sort(
                key=lambda pair: (pair[1].get("flag", False), pair[1].get("gap", -1)),
                reverse=True,
            )
            options = {t.label: (t, r) for t, r in scored}
            label = st.selectbox("Explore a decision", list(options), key="review_turn")
            with st.container(border=True):
                details(*options[label])

    library()
