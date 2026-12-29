"""Read the independently approved forecast and replay seals together."""

import argparse
from pathlib import Path

from experiments.ordered_measure import check
from experiments.ordered_study.files import lines, put, read
from rl.measurement import digest

from . import vraag_seal as seal
from . import vraag_summary as summary
from . import vraag_values as values
from .panel import GENERATORS
from .vraag_assessment import clean


def estimate(effect):
    lo, hi = effect["interval"]
    return f"{effect['mean']:+.7g} [{lo:+.7g}, {hi:+.7g}]"


def adverse(rows):
    for g in GENERATORS:
        for metric in ("variance", "loss", "brier", "T", "H"):
            harms = []
            for row in rows:
                delta = row["differences"]["CA"].get(metric)
                if row["generator"] == g and delta is not None and delta > 0:
                    harms.append((delta, row["id"]))
            if harms:
                delta, name = max(harms)
                yield f"| {g} | {metric} | {len(harms)} | {name} | {delta:+.7g} |"


def markdown(groups, rows, done, result):
    yield "# Vraag pricing on simulated later bids"
    yield ""
    yield (
        "Both variance margins and both work checks passed. Further review is required."
        if result["passed"]
        else "The registered criteria for further review were not met."
    )
    yield "Keep Rust A unchanged. This test estimates variability from repricing fixed proposals. It cannot establish human conventions or playing strength."
    yield ""
    yield f"The study used {done['visits']:,} visits. Each eligible hand has equal weight after averaging its applicable redraws. Intervals use paired resamples of whole hands within opening position."
    yield ""
    yield "## Strong bidding"
    yield ""
    yield "C balances orientations. A uses ordinary pricing and I selects orientations independently. Each margin is C variance minus 90% of the control variance. Both upper endpoints must be negative and both control variances positive."
    yield ""
    primary = groups["strong", "all"]["owner"]
    if primary:
        yield "| Control | Variance | Share on targeted views | Margin [95% interval] | Pass |"
        yield "|---|---:|---:|---:|---|"
        for a in "AI":
            share = primary["target_share"][a]
            text = "unavailable" if share is None else f"{share:.2%}"
            yield f"| {a} | {primary['means'][a]['variance']:.7g} | {text} | {estimate(primary['effects']['margin_' + a])} | {result['margins'][a]} |"
        yield ""
        yield f"Balanced variance was {primary['means']['C']['variance']:.7g}. Only views with a public target can contribute a reduction."
    else:
        yield "No strong views with uncertain cards were available."
    yield ""
    yield "| Pricing | Visits relative to A | Within 5% |"
    yield "|---|---:|---|"
    for a in "IC":
        ratio = done["groups"]["strong"]["ratios"]["all"][a]
        text = "unavailable" if ratio is None else f"{ratio:.6f}"
        yield f"| {a} | {text} | {result['work'][a]} |"
    yield ""
    yield "## Coverage and accuracy"
    yield ""
    yield "Positive loss differences mean worse forecasts. The log loss uses the 0.001 mixture. Public means uniform legal bidding. An empty exposed group gives no estimate of the effect in that group."
    yield ""
    yield "| Bidding | Hands with 0 / 1 / 2 views | Exposed / all | Common views | C − A variance [95%] | C − A log loss [95%] |"
    yield "|---|---:|---:|---:|---:|---:|"
    for g in GENERATORS:
        overall = groups[g, "all"]
        covered = overall["coverage"]
        redraws = " / ".join(map(str, covered["redraws"]))
        effects = overall["owner"]
        var, loss = [
            estimate(effects["effects"]["CA_" + k]) if effects else "unavailable"
            for k in ("variance", "loss")
        ]
        yield f"| {g} | {redraws} | {groups[g, 'exposed']['coverage']['views']} / {covered['views']} | {groups[g, 'common']['coverage']['views']} | {var} | {loss} |"
    yield ""
    yield "## Largest adverse views against ordinary A"
    yield ""
    yield "T and H measure losses for original turned length and high-card points. Each row counts strictly positive differences after averaging the repeats."
    yield ""
    yield "| Bidding | Measure | Worse views | Largest adverse view | Difference |"
    yield "|---|---|---:|---|---:|"
    yield from adverse(rows)
    yield ""
    yield "See [groups](groups.jsonl) for all comparisons, intervals, calibration counts and hand extremes. The [view records](views.jsonl) retain all six pair terms, signed differences and raw zero cases."


def report(root, complete, folder, pin, out):
    source = clean()
    check(
        root.is_absolute()
        and folder == root.parent / "truth"
        and out == root.parent / "report"
        and not out.resolve().is_relative_to(Path.cwd())
        and not out.exists(),
        "Expected fresh sibling report directory",
    )
    views, truth = seal.opened(root, complete, folder, pin, source)
    (done,) = read(root / "complete.json")
    rows = [values.view(*items) for items in seal.paired(root, views, truth)]
    check(
        len(rows) == len(views) == done["coverage"]["later"], "Incomplete view scoring"
    )
    groups = {(d["generator"], d["scope"]): d for d in summary.strata(rows)}
    for g in GENERATORS:
        recorded = done["groups"][g]
        check(
            groups[g, "all"]["coverage"]["redraws"]
            == [recorded[f"views_{j}"] for j in range(3)]
            and groups[g, "exposed"]["coverage"]["views"] == recorded["exposed_views"]
            and groups[g, "target"]["coverage"]["views"] == recorded["eligible_views"]
            and groups[g, "common"]["coverage"]["redraws"]
            == done["common_hands"]["all"],
            "Changed scoring population",
        )
    result = summary.decision(groups["strong", "all"], done["gates"])
    evidence = dict(source=source, freeze=seal.FREEZE, complete=complete, labels=pin)
    info = dict(
        **evidence,
        decision=result,
        collection=done,
        pairs=values.PAIRS,
        seed=summary.SEED,
        samples=summary.SAMPLES,
    )
    seal.verified(root, complete)
    check(
        clean() == source
        and digest(folder / "seal.json") == pin
        and read(folder / "seal.json")[0]["hashes"] == seal.hashes(folder),
        "Changed during analysis",
    )
    out.mkdir()
    lines(out / "views.jsonl", rows)
    lines(out / "groups.jsonl", groups.values())
    put(out / "summary.json", info)
    lines(out / "report.md", markdown(groups, rows, done, result))
    put(out / "seal.json", dict(**evidence, hashes=seal.hashes(out)))
    return digest(out / "seal.json")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("complete")
    p.add_argument("folder", type=Path)
    p.add_argument("pin")
    p.add_argument("out", type=Path)
    print(report(**vars(p.parse_args())))
