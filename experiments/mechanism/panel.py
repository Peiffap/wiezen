"""Predeclared observer clusters and a reader for native, complete trajectories."""

from experiments.ordered_measure import PHASES, check

GENERATORS = {
    "strong": (192, "A"),
    "shallow": (12, "A"),
    "public": (12, "UniformLegal"),
}


def domain(word, key):
    check(0 <= word < 32 and 0 <= key < 1 << 48, "Stream domain overflow")
    return ((0xDC00 + word) << 48) + key


def designs(start, count, worlds):
    check(0 <= start and 0 < count and 0 < worlds <= 256, "Invalid exposure")
    for cluster in range(start, start + count):
        for world in range(worlds):
            key = cluster * 256 + world
            token = f"{domain(0, cluster)}@4@{domain(1, key)}"
            for name, (n, policy) in GENERATORS.items():
                bid = domain(2, key * 256)
                play = domain(3, key * 256)
                yield dict(
                    cluster=cluster,
                    world=world,
                    token=token,
                    generator=name,
                    bid=bid,
                    play=play,
                    text=f"{token} {bid} {n} 4 {policy} 12 256 {play}",
                )


def parse(text, requests):
    """No action is chosen in Python. Record first eligible decisions by stage."""
    rows = iter(s.split() for s in text.splitlines())
    games = []
    cases = []
    clusters = {}
    for i, request in enumerate(requests):
        tag, index, observer, dealer, turned, decl, caller = next(rows, [])
        check(
            tag == "observer" and int(index) == i and 0 <= int(observer) < 4,
            "Missing observer",
        )
        cluster = request["cluster"]
        identity = (observer, dealer, turned, decl, caller)
        check(
            clusters.setdefault(cluster, identity) == identity, "Changed public setup"
        )
        prefix = []
        seen = set()
        steps = []
        for tag, index, *fields in rows:
            check(int(index) == i, "Unexpected trajectory")
            if tag == "end":
                phase, contract = fields
                check(steps and phase == "Done", "Incomplete teacher trajectory")
                games.append(
                    dict(
                        **request,
                        observer=int(observer),
                        dealer=int(dealer),
                        turned=int(turned),
                        declaration=decl,
                        caller=caller,
                        contract=contract,
                        steps=steps,
                        visits=sum(s["visits"] for s in steps),
                        stages=sorted(seen),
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
                *masks,
            ) = fields
            legal = list(map(int, ids.split(",")))
            groups = int(groups)
            voids = list(map(int, masks))
            check(
                len(prefix) == int(turn) < 256
                and int(width) == len(set(legal)) == len(legal)
                and 0 <= int(actor) < 4
                and 1 <= groups <= len(legal)
                and int(action) in legal
                and len(voids) == 4
                and all(0 <= v <= 15 for v in voids)
                and int(visits) >= 0
                and int(draws) >= 0,
                "Invalid teacher step",
            )
            phase = PHASES[phase]
            expected = request["bid"] + int(turn)
            if not int(turn) and "opening" in request:
                expected = request["opening"]
            if phase == "exchange":
                expected = request["play"] + 52
            if phase == "play":
                expected = request["play"] + int(played)
            check(
                rng == ("-" if len(legal) == 1 else str(expected)),
                "Teacher stream mismatch",
            )
            n = GENERATORS[request["generator"]][0]
            if phase in ("bid", "alone") and request["generator"] == "public":
                n = 0
            if phase == "play":
                n = 12
            if len(legal) == 1 or phase == "exchange":
                n = 0
            check(int(draws) == n, "Teacher effort mismatch")
            step = dict(
                actor=int(actor),
                turn=int(turn),
                phase=phase,
                played=int(played),
                legal=legal,
                observation=obs,
                choice=int(action),
                visits=int(visits),
                draws=int(draws),
                groups=groups,
                contract=contract.replace("_", " "),
                voids=voids,
                rng=rng,
            )
            steps.append(step)
            if actor == observer and groups > 1 and phase != "exchange":
                eligible = []
                if phase == "bid" and prefix:
                    eligible.append("later")
                if phase == "alone":
                    eligible.append("alone")
                if phase == "play":
                    eligible.append("first")
                    if any(voids):
                        eligible.append("void")
                stages = [x for x in eligible if x not in seen]
                if stages:
                    seen.update(stages)
                    cases.append(
                        dict(
                            **step,
                            cluster=cluster,
                            world=request["world"],
                            generator=request["generator"],
                            token=request["token"],
                            prefix=list(prefix),
                            stages=stages,
                            id=f"{cluster}-{request['world']}-{request['generator']}-{turn}",
                        )
                    )
            prefix.append(int(action))
        else:
            raise ValueError("Missing teacher end")
    check(next(rows, None) is None, "Extra trajectories")
    return games, cases


def key(c):
    # The same public view on a hidden redraw must reuse the same stream.
    return (c["cluster"] << 16) + c["turn"] * 16


def position(c, alternate=None):
    token = c["token"]
    if alternate is not None:
        token += f"@{domain(13 + alternate, key(c))}"
    return token + " " + (",".join(map(str, c["prefix"])) or "-")


def bank_input(c):
    return f"{position(c)} outer 128 {domain(11, key(c))} {domain(12, key(c))} 4 2 2 0.05 0.5"


def search_seed(c, word):
    if "opening" in c:
        return (
            ((0xDC80 + word) << 48)
            + (c["cluster"] << 24)
            + (c["world"] << 12)
            + c["turn"]
        )
    return domain(word, key(c))


def search(c, arm, mode, n, word, alternate=None):
    seed = search_seed(c, word)
    return f"{position(c, alternate)} paired {n} {seed} {seed ^ 0x2FEE8749D38D86B4} 4 2 2 0.05 0.5 {arm} {mode} 4 0 0"
