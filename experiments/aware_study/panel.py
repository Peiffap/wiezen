"""Freeze disjoint cohorts and verify recorded public steps from the Rust teacher."""

from experiments.ordered_measure import check

PURE = ("A", "V2", "G0", "G1", "G2")
LAYOUTS = {arm: (arm,) * 4 for arm in PURE}
for current, prior in (("G1", "G0"), ("G2", "G1")):
    for x, y in ((current, prior), (prior, current)):
        LAYOUTS[x + "-" + y] = (x, x, y, y)
FITS = ("G0", "G1")
N = 8
DRAWS = 8
EFFORT = 2
LABEL = 1 << 40


def teacher(stage, layout, rep):
    check(stage in (0, 1, 2) and (stage == 2 or layout == FITS[stage]), "Bad cohort")
    check(rep in ((0, 1) if stage == 2 else (0,)), "Bad repeat")
    deal = (0xDA10, 0xDA11, 0xDA16)[stage] << 48
    stream = ((0xDA12, 0xDA13, 0xDA17)[stage] << 48) + (rep << 32)
    for i in range(N):
        yield (deal + i, stream + 256 * i, *LAYOUTS[layout])


def trajectory(text, requests, cap):
    """Only the native teacher produces a trajectory. Keep the recorded order."""
    rows = iter(s.split() for s in text.splitlines())
    games = []
    for i, (deal, seed, *arms) in enumerate(requests):
        steps = []
        prefix = []
        for tag, index, *fields in rows:
            check(int(index) == i, "Unexpected game index")
            if tag == "end":
                status, contract, visits = fields
                play = [r for r in steps if r["phase"] == "Play"]
                check(
                    status in ("lead", "redeal")
                    and steps
                    and len(play) == int(status == "lead")
                    and (not play or steps[-1] == play[0]),
                    "Incomplete game",
                )
                check(sum(r["visits"] for r in steps) == int(visits), "Missing visits")
                cap -= int(visits)
                games.append(
                    dict(
                        deal=deal,
                        steps=steps,
                        status=status,
                        contract=contract,
                        visits=int(visits),
                    )
                )
                break
            check(tag == "step", "Unexpected teacher row")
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
                arm,
                ess,
            ) = fields
            menu = ids.split(",")
            check(
                int(turn) == len(steps) < 256
                and phase in ("Auction", "Alone", "Play", "Exchange")
                and int(played) == 0
                and len(menu) == len(set(menu)) == int(width)
                and 1 <= int(groups) <= len(menu)
                and action in menu
                and 0 <= int(actor) < 4
                and int(visits) >= 0,
                "Bad teacher step",
            )
            forced = len(menu) == 1
            bid = phase in ("Auction", "Alone")
            expected = arms[int(actor)] if bid else "A"
            check(
                arm == ("-" if forced else expected)
                and rng == ("-" if forced else str(seed + int(turn))),
                "Unexpected arm or stream",
            )
            check(
                int(draws) == (0 if forced or phase == "Exchange" else DRAWS),
                "Unexpected work",
            )
            if bid and not forced:
                check(0 < float(ess) <= DRAWS + 1e-8, "Invalid effective samples")
            steps.append(
                dict(
                    turn=int(turn),
                    phase=phase,
                    view=obs,
                    actor=actor,
                    action=action,
                    menu=menu,
                    groups=int(groups),
                    arm=arm,
                    prefix=",".join(prefix) or "-",
                    visits=int(visits),
                    ess=None if ess == "-" else float(ess),
                )
            )
            prefix.append(action)
        else:
            raise ValueError("Missing game end")
    check(
        cap >= 0
        and next(rows, []) == ["done", str(len(games)), str(cap)]
        and next(rows, None) is None,
        "Missing teacher completion",
    )
    return games


def panel(games, matched):
    """Fixed fit and test coverage. Never select on value or disagreement."""
    seen = {}
    for g in games:
        later = False
        for s in g["steps"]:
            if s["phase"] not in ("Auction", "Alone") or s["groups"] == 1:
                continue
            if matched and s["phase"] == "Auction":
                if not s["turn"] or later:
                    continue
                later = True
            key = (g["deal"], s["prefix"])
            value = (s["view"], s["actor"], s["menu"])
            check(seen.setdefault(key, value) == value, "Changed observation")
    check(seen, "No eligible views")
    return seen


def requests(views, stage, review=False):
    check(not review or stage == 2, "Fit leaked into review")
    for i, (deal, prefix) in enumerate(views):
        for k in range(2 if stage == 2 else 1):
            idx = i * 2 + k
            check(idx < LABEL, "Label stream overflow")
            if review:
                search = (0xDA19 << 48) + idx
                proxy = search + LABEL
            else:
                search = ((0xDA12, 0xDA13, 0xDA17)[stage] << 48) + LABEL + idx
                proxy = ((0xDA14, 0xDA15, 0xDA18)[stage] << 48) + idx
            yield f"{deal} {prefix} {search} {proxy} " + (
                "128 4" if review else f"{DRAWS} {EFFORT}"
            )
