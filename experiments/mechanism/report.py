"""Aggregate completed observation clusters. Keep the work gate out of assessment."""

import argparse
import json
from collections import Counter
from pathlib import Path

from experiments.ordered_measure import check, estimate
from experiments.ordered_study.downside import display, downside
from experiments.ordered_study.files import read

from . import dashboard, signal
from .panel import GENERATORS
from .scoring import evaluate


def summary(rows):
    if not rows:
        return None

    def paired(name):
        return downside(
            (r["cluster"], r["scores"]["B"][name] - r["scores"]["A"][name])
            for r in rows
            if name in r["scores"]["A"]
        )

    def metric(fn):
        return estimate((r["cluster"], fn(r)) for r in rows)

    def gain(selected):
        return downside((r["cluster"], r["outcome"]["gain"]) for r in selected)

    base = sum(r["outcome"]["va"] for r in rows)
    eligible = [r for r in rows if r["outcome"]["ratio"] is not None]
    s = dict(
        unmatchable_count=len(rows) - len(eligible),
        comparable=gain(eligible),
        views=len(rows),
        clusters=len({r["cluster"] for r in rows}),
        forecast={
            k: paired(k)
            for k in (
                "log",
                "fine",
                "coarse",
                "zeros",
                "brier",
                "T",
                "H",
                "original_partner_T",
                "partner_mae",
            )
        },
        changes=metric(lambda r: r["outcome"]["flips"]),
        gain=gain(rows),
        sensitive=gain([r for r in rows if r["sensitivity"]["sensitive"]]),
        remainder=gain([r for r in rows if not r["sensitivity"]["sensitive"]]),
        transfer=metric(
            lambda r: [r["sensitivity"][k] for k in ("changed", "noise", "transfer")]
        ),
        ess=metric(lambda r: [r["scores"][a]["ess"] for a in "AB"]),
        work=sum(r["outcome"]["vb"] for r in rows) / base if base else None,
        work_paired=metric(
            lambda r: [
                r["outcome"][k]
                for k in ("va", "vb", "pricing", "sweeps", "repeat_A", "repeat_B")
            ]
        ),
        largest_loss=min(r["outcome"]["worst"] for r in rows),
    )
    for pct in (5, 10):
        subset = [
            r for r in eligible if abs(r["outcome"]["ratio"] - 1) <= pct / 100 + 1e-10
        ]
        s[f"matched_{pct}"] = dict(n=len(subset), gain=gain(subset))
    for a in "ABU":
        s[a] = estimate(
            (r["cluster"], [r["scores"][a][k] for k in ("log", "brier", "T", "H")])
            for r in rows
            if "log" in r["scores"][a]
        )
    return s


def check_panels(games, rows):
    trajectories = {(g["cluster"], g["world"], g["generator"]) for g in games}
    holdings = {(i, w) for i, w, _ in trajectories}
    check(
        len(trajectories) == len(games)
        and trajectories == {(i, w, a) for i, w in holdings for a in GENERATORS},
        "Incomplete or duplicate cohort",
    )
    observed = {}
    setup = {}
    fingerprints = {}
    for r in rows:
        key = (r["cluster"], r["world"])
        check(
            key in holdings and observed.setdefault(key, r["facts"]) == r["facts"],
            "Changed original hidden facts",
        )
        own = r["facts"][r["actor"]]
        check(setup.setdefault(r["cluster"], own) == own, "Changed starting hand")
        k = (r["cluster"], r["observation"], r["turn"])
        result = [
            (v["arm"], v["rep"], v["choice"], v["value"], v["visits"])
            for v in r["choices"]
        ]
        check(
            fingerprints.setdefault(k, sorted(result)) == sorted(result),
            "Hidden label changed a decision",
        )
    return len(fingerprints)


def rates(games):
    contracts = Counter(g["contract"] for g in games)
    out = {"n": len(games), "contracts": contracts}
    for stage in ("later", "alone", "first", "void"):
        out[stage] = sum(stage in g["stages"] for g in games) / len(games)
    return out


def summarize(games, rows):
    unique = check_panels(games, rows)
    coverage = {a: rates([g for g in games if g["generator"] == a]) for a in GENERATORS}
    a, b = coverage["strong"], coverage["public"]
    tv = (
        sum(
            abs(a["contracts"][k] / a["n"] - b["contracts"][k] / b["n"])
            for k in set(a["contracts"]) | set(b["contracts"])
        )
        / 2
    )
    contrast = tv > 0.2 or any(
        abs(a[k] - b[k]) >= 0.10 for k in ("later", "alone", "first", "void")
    )
    out = dict(
        coverage=coverage,
        contract_tv=tv,
        unique=unique,
        duplicate=len(rows) - unique,
        stages={},
    )
    for stage in ("later", "alone", "first", "void"):
        panel = {
            a: [r for r in rows if r["generator"] == a and stage in r["stages"]]
            for a in GENERATORS
        }
        section = {a: summary(v) for a, v in panel.items()}
        section["common"] = {
            a: signal.paired(panel["strong"], panel[a]) for a in ("shallow", "public")
        }
        if stage == "later":
            section["observed_signal"] = {
                a: signal.hand_signal(v) for a, v in panel.items()
            }
            section["conditional"] = {
                a: signal.conditional(v) for a, v in panel.items()
            }
            if contrast:
                section["mismatch"] = {a: signal.mismatch(v) for a, v in panel.items()}
        out["stages"][stage] = section
    out["partner"] = {
        a: {
            role: summary(
                [
                    r
                    for r in rows
                    if r["generator"] == a
                    and "first" in r["stages"]
                    and r["scores"].get("observer") == role
                ]
            )
            for role in ("asker", "volunteer")
        }
        for a in GENERATORS
    }
    return out


def render(out):
    def point(v):
        return "—" if v is None else f"{v:+.3f}"

    text = """# Do informative bids help the next player?

Scoring covers new synthetic observer hands only. All three generators see the same starting deals. Strong and shallow mean 192 and 12 private Rust A bid sweeps. Public samples legal bids without looking at the private hand. All three use Rust A for card play. Counts include redeals. Uniform bidding can produce very different contracts.

| Generator | Games | Later bids | Unjoined | First voluntary play | After void |
|---|---:|---:|---:|---:|---:|
"""
    for arm, r in out["coverage"].items():
        text += f"| {arm} | {r['n']} | {r['later']:.1%} | {r['alone']:.1%} | {r['first']:.1%} | {r['void']:.1%} |\n"
    text += f"""
Strong versus public contract total variation is {out["contract_tv"]:.1%}. The same play can qualify for both play rows. {out["unique"]} distinct observation keys and {out["duplicate"]} repeats were checked.

## Can bids predict the hidden cards?

A positive number in the next table is the reduction in squared prediction error from matching the exact prefix instead of just the initial observer. Each prediction uses other hidden draws. Relative values additionally require matching legal menu and physical constraints, and score independent streams. A missing value means there was insufficient support. A small subset of matching donors can hurt prediction through noise alone.

| Generator | Matched views | Turned-suit count | High-card points | Value views | Relative action value |
|---|---:|---:|---:|---:|---:|
"""
    later = out["stages"]["later"]
    for arm in GENERATORS:
        d = later["observed_signal"][arm]
        v = later["conditional"][arm]
        text += f"| {arm} | {d['n']} | {display(d['T'])} | {display(d['H'])} | {v['n']} | {display(v['squared_error_reduction'])} |\n"
    if "mismatch" in later:
        text += "\n**Matched control.** The contract mix or exposure changed materially. Positive values indicate more accurate count forecasts on aligned hands than on other compatible hands in the same stratum. A and v2 see the same menus.\n\n| Generator | Views | A turned suit | v2 turned suit | A high cards | v2 high cards |\n|---|---:|---:|---:|---:|---:|\n"
        for arm, r in later["mismatch"].items():
            text += f"| {arm} | {r['n']} | {display(r['AT'])} | {display(r['BT'])} | {display(r['AH'])} | {display(r['BH'])} |\n"
    text += """
## What changes with ordered evidence?

V2 minus reference on the same actor view. Higher owner log score and lower Brier and count ranked probability scores are better. Each row averages 128-proposal forecasts, uses only uncertain owners and reports original turned-suit count and high-card points for the three other seats. Interval resampling keeps each observer's hidden redraws together. Play actions and public constraints can convey information even under public-only bidding.

| Stage | Generator | Views / hands | Owner log | Brier | Turned suit | High cards | ESS A / v2 |
|---|---|---:|---:|---:|---:|---:|---:|
"""
    for stage, section in out["stages"].items():
        for arm in GENERATORS:
            r = section[arm]
            if not r:
                continue
            f = r["forecast"]
            a, b = r["ess"]["mean"]
            text += f"| {stage} | {arm} | {r['views']} / {r['clusters']} | {display(f['log'])} | {display(f['brier'])} | {display(f['T'])} | {display(f['H'])} | {a:.1f} / {b:.1f} |\n"
    text += """
## What happens to choices and points?

A uses 96 sweeps. V2 pays for pricing bids and gets an independently piloted number of sweeps. The work ratio pools actual visits. When either pilot cost is zero both arms use 96 sweeps. No ratio counts these and zero-work selections, retained in totals but excluded from matched subsets. Positive seat point gain favors v2. Each choice gets both independent 32-sweep continuations on the same actual holding. Cross-draw choice changes and repeat noise use separate hypothetical holdings and independent streams. Sensitive views need a cross-draw choice change and positive cross-priced transfer loss.

| Stage | Generator | Visits v2/A | No ratio | v2 sweeps | Changes | Gain [95%] | Lower 95% | Worst | Loss rate | Cross / repeat | Sensitive gain |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
"""
    for stage, section in out["stages"].items():
        for arm in GENERATORS:
            r = section[arm]
            if not r:
                continue
            cross, noise, _ = r["transfer"]["mean"]
            ratio = f"{r['work']:.3f}" if r["work"] is not None else "—"
            text += f"| {stage} | {arm} | {ratio} | {r['unmatchable_count']} | {r['work_paired']['mean'][3]:.1f} | {r['changes']['mean']:.1%} | {display(r['gain'])} | {point(r['gain']['lower95'])} | {point(r['largest_loss'])} | {r['gain']['negative']:.1%} | {cross:.1%} / {noise:.1%} | {display(r['sensitive'])} |\n"
    text += """
The study's downside margin is −0.10 personal points per evaluated decision. Compare with the one-sided fifth percentile. A small number of observers, an uninformative generator or few changes can yield an unreliable bound. The worst column is the worst individual seed change averaged over the two independent continuation streams. Loss rate uses the mean change across selection repeats. The continuation policy remains an approximation. This study cannot bound full-game performance or estimate elapsed speed.

[Search and export the decisions](decisions.html) · [Full estimates including matched subsets, influence and common eligibility](summary.json)
"""
    return text


def run(study, folders):
    check(
        folders
        and all(
            f.parent == study and f.name.startswith("assessment-") for f in folders
        ),
        "Use assessment batches only",
    )
    games = [g for root in folders for g in read(root / "games.jsonl")]
    check(all(g["cluster"] >= 256 for g in games), "Pilot contamination")
    dashboard.check_exposure(games)
    rows = [r for root in folders for r in evaluate(root)]
    result = summarize(games, rows)
    result["source"] = json.loads((study / "probe.json").read_text())
    result["inputs"] = [root.name for root in folders]
    for name, value in (
        ("summary.json", json.dumps(result, allow_nan=False, indent=2)),
        ("report.md", render(result)),
        ("decisions.html", dashboard.render(result, rows)),
    ):
        tmp = study / (name + ".tmp")
        tmp.write_text(value)
        tmp.replace(study / name)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("study", type=Path)
    p.add_argument("folders", nargs="+", type=Path)
    args = p.parse_args()
    run(args.study, args.folders)
