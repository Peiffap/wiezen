"""Reconcile synthetic teacher actions with native replay and select public stages."""

from collections import Counter

from experiments.ordered_measure import PHASES, check

FIELDS = ("prefix", "actor", "legal", "phase", "contract", "played", "observation")
TEACHERS = {"natural": (0xD981, 48, 12), "deeper": (0xD984, 192, 48)}


def specification(cohort, index):
    block, bid, card = TEACHERS[cohort]
    check(0 <= index < (512 if cohort == "natural" else 32), "Out of cohort")
    return (block << 48) + index, ((block + 1) << 48) + 256 * index, bid, card, 200


def select(steps, *, partnership=False):
    """Select first qualifying views in chronological order without outcome filters."""
    found = set()
    partners = {}
    void = False
    lead = None
    for step in steps:
        phase = step["phase"]
        tags = []
        if partnership and phase == "bid" and step["choice"] in (53, 54):
            partners[step["actor"]] = "asker" if step["choice"] == 53 else "volunteer"
        if step["groups"] > 1:
            if phase == "bid" and len(step["prefix"]) >= 2:
                tags = ["later"]
            elif phase == "alone":
                tags = ["alone"]
            elif phase == "play":
                n = step["played"]
                tags = ["early" if n < 16 else "middle" if n < 32 else "late"]
                if void:
                    tags.append("void")
                if (
                    partnership
                    and step["contract"] == "Vraag + meegaan"
                    and step["actor"] in partners
                ):
                    tags.append("partner-" + partners[step["actor"]])
        tags = [k for k in tags if k not in found]
        if tags:
            found.update(tags)
            yield {**step, "stages": tags}
        if phase == "play":
            # A public off-suit play first becomes evidence at the next turn.
            if step["played"] % 4 == 0:
                lead = step["choice"] // 13
            elif step["choice"] // 13 != lead:
                void = True


def replay(lines, cohort, start, count, view):
    """All four seats are Rust A. The caller supplies the pinned position_view."""
    index = 0
    prefix = []
    steps = []
    games = []
    cases = []
    for line in lines:
        kind, i, *values = line.split()
        check(int(i) == index and index < count, "Invalid teacher sequence")
        seed, stream, bid, card, _ = specification(cohort, start + index)
        if kind == "end":
            check(values == ["Done"] and steps, "Truncated trajectory")
            counts = Counter(row["phase"] for row in steps)
            partnership = cohort == "deeper" or start + index >= 16
            joined = steps[-1]["contract"] == "Vraag + meegaan"
            if joined:
                check(counts["play"] == 52, "Truncated joined deal")
            games.append(
                dict(
                    seed=seed,
                    cohort=cohort,
                    turns=len(steps),
                    partnership=partnership,
                    joined=joined,
                    **counts,
                    forced=sum(len(row["legal"]) == 1 for row in steps),
                    contracted=sum(
                        row["groups"] == 1 and len(row["legal"]) > 1 for row in steps
                    ),
                    redeal=not counts["play"],
                )
            )
            cases.extend(select(steps, partnership=partnership))
            index += 1
            steps = []
            prefix = []
            continue
        check(kind == "step", "Unknown teacher row")
        (
            turn,
            phase,
            obs,
            actor,
            width,
            rng,
            action,
            visits,
            draws,
            played,
            contract,
            ids,
            groups,
        ) = values
        native = dict(zip(FIELDS, view(seed, prefix), strict=True))
        legal = list(map(int, ids.split(",")))
        phase = PHASES[phase]
        check(
            native
            == dict(
                prefix=prefix,
                actor=int(actor),
                legal=legal,
                phase=phase,
                contract=contract.replace("_", " "),
                played=int(played),
                observation=obs,
            ),
            "Native replay mismatch",
        )
        check(
            int(turn) == len(prefix)
            and int(width) == len(legal)
            and int(action) in legal
            and 1 <= int(groups) <= len(legal),
            "Bad teacher menu",
        )
        check(
            rng == ("-" if len(legal) == 1 else str(stream + int(turn))),
            "Teacher stream mismatch",
        )
        budget = (
            0
            if len(legal) == 1 or phase == "exchange"
            else card
            if phase == "play"
            else bid
        )
        check(int(draws) == budget and int(visits) >= 0, "Teacher work mismatch")
        steps.append(
            dict(
                native,
                cohort=cohort,
                seed=seed,
                turn=int(turn),
                groups=int(groups),
                choice=int(action),
                draws=int(draws),
            )
        )
        prefix = prefix + [int(action)]
    check(not steps and len(games) == count, "Missing or incomplete deals")
    return games, cases
