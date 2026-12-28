"""Measure root search time in Rust, without changing the elimination policy."""

import argparse
import json
import time
from pathlib import Path

import practice_review
import strategy
from experiments.position_data import card_aliases
from experiments.position_report import action_name
from experiments.positions import digest, verify

DEFAULT_CLOCK = (60_000, 10_000)


def position(case, clocks, stream):
    verify(case)
    core = strategy.require_native()
    profile = core.SearchProfile()
    phase = case["phase"]
    if phase == "exchange":
        raise ValueError("Exchange requests use a separate search")
    ms = clocks[int(phase == "play")]
    result = core.position_search(
        case["seed"],
        case["prefix"],
        case["observation"],
        "rust_a",
        ms,
        stream,
        profile=profile,
    )
    labels, frames = profile.read()
    choice = result["choice"]
    selected = (
        "Redeal"
        if choice == 81
        else labels[case["legal"].index(choice)]
        if labels
        else action_name(choice, phase)
    )
    return dict(
        title=f"#{case['id']} · {case['scenario']}",
        phase=phase,
        ms=ms,
        contract=case["contract"],
        actor=case["actor"],
        prefix=case["prefix"],
        id=case["id"],
        observation=case["observation"],
        seed=stream,
        selected=selected,
        labels=labels,
        frames=frames,
        **result,
    )


def saved_turn(turn, clocks, stream):
    """Run the regular policy on an archived player's own observation."""
    core = strategy.require_native()
    profile = core.SearchProfile()
    inputs = turn.inputs.copy()
    ms = clocks[int(turn.card)]
    phase = (
        "play" if turn.card else "alone" if inputs["phase"] == "ask_alone" else "bid"
    )
    selected, visits = turn.chosen, 0
    start = time.perf_counter()
    if not turn.forced:
        if turn.card:
            inputs["exhaust_candidates"] = False
            advice = strategy.recommend(
                **inputs, seed=stream, profile=profile, time_budget_seconds=ms / 1000
            )
            selected = advice[0]["card"]
        else:
            top = strategy.auction_tree_advice(
                **inputs, seed=stream, profile=profile, time_budget=ms / 1000
            )[0]
            selected = practice_review.bid_label(top)
        visits = core.last_tree_visits()
    elapsed = (time.perf_counter() - start) * 1000
    labels, frames = profile.read()
    result = dict(
        title=turn.label + " · " + turn.context,
        phase=phase,
        ms=ms,
        actor=turn.actor,
        hand=sorted(inputs["hand"], key=strategy.DECK.index),
        turned=inputs["turned_card"],
        played_action=turn.chosen,
        seed=stream,
        selected=selected,
        visits=visits,
        elapsed_ms=elapsed,
        labels=labels,
        frames=frames,
    )
    # Practice review rotates the actor to seat zero for search. Restore
    # table seats for display, retaining only publicly announced facts.
    if "bids" in inputs:
        result["public_bids"] = [
            ((bid["seat"] + turn.actor) % 4, practice_review.bid_label(bid))
            for bid in inputs["bids"]
        ]
        declaration = inputs.get("declaration")
        if inputs.get("base_contract"):
            declaration = inputs["base_contract"], inputs["base_declarer"]
        result["declaration"] = (
            (declaration[0], (declaration[1] + turn.actor) % 4) if declaration else None
        )
    if turn.card and not turn.forced and labels:
        # Advice is ranked by EV. Profile frames follow the legal menu.
        reps = {r["card"]: strategy.DECK.index(r["representative"]) for r in advice}
        result["representatives"] = [reps[c] for c in labels]
    return result


def summarize(row):
    """Flag only time after a prior observation, never from final rank alone."""
    labels = row["labels"]
    if not labels:
        return []
    aliases = {}
    if "representatives" in row:
        legal = [strategy.DECK.index(name) for name in labels]
        aliases = {
            legal.index(card): legal.index(rep)
            for card, rep in card_aliases(legal, row["representatives"]).items()
        }
    frames = row["frames"]
    initial = next(f[2] for f in reversed(frames) if not f[1])
    final = frames[-1][2]
    flagged = {}
    for elapsed, _, values in frames:
        for i, rep in aliases.items():
            if values[i][:4] != values[rep][:4] or any(values[i][4:]):
                raise ValueError("Alias has divergent estimates or charged work")
        # The confirmation round starts over on fresh deals. Use only
        # estimates from the same stage for a separation test.
        bounds = {
            i: (ev - 3.25 * se, ev + 3.25 * se)
            for i, (_, effective, ev, se, _, _) in enumerate(values)
            if effective >= 30 and se is not None and i not in aliases
        }
        if not bounds:
            continue
        lower = max(pair[0] for pair in bounds.values())
        if row["phase"] == "alone":
            lower = max(0, lower)
        for i, (_, upper) in bounds.items():
            if upper < lower:
                flagged.setdefault(i, (elapsed, values[i][4]))
    rows = []
    for i, name in enumerate(labels):
        first, last = initial[i], final[i]
        at, cost = flagged.get(i, (None, last[4]))
        checked = frames[-1][1] and last[0] > 0
        rows.append(
            dict(
                name=name,
                alias=labels[aliases[i]] if i in aliases else None,
                ms=last[4],
                first_ms=first[4],
                visits=last[5],
                draws=0 if i in aliases else first[0] + (last[0] if checked else 0),
                ev=last[2] if checked else first[2],
                initial=first[2],
                recheck=checked,
                flag_ms=at,
                later_ms=last[4] - cost,
            )
        )
    return rows


def public_bids(row):
    """Only clockwise bids before this decision. Stop before exchanges or play."""
    if "prefix" not in row:
        return row.get("public_bids")
    bids = []
    for action in row["prefix"]:
        if not 52 <= action <= 79:
            break
        seat = (row["dealer"] + 1 + len(bids)) % 4
        bids.append((seat, action_name(action, "bid")))
    return bids


def render(results):
    if len({r.get("build") for r in results}) > 1:
        raise ValueError("Mixed native builds in search profile")
    template = Path(__file__).with_suffix(".html").read_text()
    report = [
        dict(r, public_bids=public_bids(r), options=summarize(r)) for r in results
    ]
    return template.replace(
        "__DATA__", json.dumps(report, allow_nan=False).replace("<", "\\u003c")
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--library", type=Path, help="Directory containing cases.jsonl")
    source.add_argument("--deal", type=int, help="Saved deal number shown in Review")
    source.add_argument(
        "--report", type=Path, help="Regenerate an HTML report from a timing JSONL"
    )
    parser.add_argument("--cases", nargs="+", type=int)
    parser.add_argument(
        "--turn", type=int, help="One-based bid/card decision for the selected seat"
    )
    parser.add_argument("--seat", type=int, choices=range(4), default=0)
    parser.add_argument("--bid-ms", type=int, default=DEFAULT_CLOCK[0])
    parser.add_argument("--card-ms", type=int, default=DEFAULT_CLOCK[1])
    parser.add_argument("--seed", type=int, default=44 << 56)
    parser.add_argument(
        "--output", type=Path, help="New .jsonl path with a sibling .html dashboard"
    )
    args = parser.parse_args()
    if args.report:
        if args.report.suffix != ".jsonl":
            parser.error("Expected a .jsonl timing report")
        rows = [json.loads(line) for line in args.report.read_text().splitlines()]
        args.report.with_suffix(".html").write_text(render(rows))
        return
    if (
        not args.output
        or args.output.suffix != ".jsonl"
        or args.output.with_suffix(".html").exists()
    ):
        parser.error("Choose a fresh --output path ending in .jsonl")
    clocks = args.bid_ms, args.card_ms
    if not 1 <= args.bid_ms <= 120000 or not 1 <= args.card_ms <= 30000:
        parser.error("Choose at most 120000 ms per bid and 30000 ms per card")
    native = strategy.require_native()
    if not hasattr(native, "SearchProfile"):
        parser.error(
            "Rebuild the extension with uv sync --locked --reinstall-package wiezen-assistant"
        )
    build = digest(native.__file__)
    if args.library:
        if not args.cases:
            parser.error("Choose position IDs with --cases")
        cases = {
            c["id"]: c
            for c in map(
                json.loads, (args.library / "cases.jsonl").read_text().splitlines()
            )
        }
        if any(i not in cases or cases[i]["phase"] == "exchange" for i in args.cases):
            parser.error(
                "Select existing bids or plays. Exchanges use a separate search."
            )
        decisions = (position(cases[i], clocks, args.seed + i) for i in args.cases)
    else:
        games = list(
            reversed(practice_review.history(practice_review.HISTORY).values())
        )
        if not 1 <= args.deal <= len(games):
            parser.error("Select a saved deal number")
        game = games[args.deal - 1][0]
        turns = list(practice_review.decisions(game, args.seat))
        if not turns or (args.turn is not None and not 1 <= args.turn <= len(turns)):
            parser.error(f"This player has {len(turns)} decisions")
        decisions = (
            saved_turn(turn, clocks, args.seed + i)
            for i, turn in enumerate(turns, 1)
            if args.turn is None or args.turn == i
        )
    args.output.parent.mkdir(exist_ok=True, parents=True)
    results = []
    with args.output.open("x") as out:
        for record in decisions:
            record["build"] = build
            print(json.dumps(record, allow_nan=False), file=out, flush=True)
            results.append(record)
            args.output.with_suffix(".html").write_text(render(results))
            print(
                record["title"],
                record["selected"],
                round(record["elapsed_ms"]),
                "ms",
                flush=True,
            )


if __name__ == "__main__":
    main()
