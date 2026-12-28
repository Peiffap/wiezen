"""Read-only progress and integrity checks for a league and/or a position library."""

import argparse
import json
import time
from collections import Counter
from datetime import datetime, timezone
from html import escape
from pathlib import Path

from experiments import duel_report, position_data, position_report, positions
from rl.measurement import provenance

UTC = timezone.utc


def stamp(seconds):
    return datetime.fromtimestamp(seconds, UTC).strftime("%d %b %H:%M UTC")


def progress(path, done, target, seconds, remaining=None, stale=1200):
    """Estimate capacity from measured work, independent of file birth time or pauses."""
    modified = path.stat().st_mtime if path.exists() else None
    age = time.time() - modified if modified else None
    if done == target:
        status = "Completed"
    elif age is None:
        status = "Waiting"
    elif age > stale:
        status = "Possibly stalled"
    else:
        status = "Running · recent writes"
    rate = done * 3600 / seconds if seconds and done else None
    eta = None
    if done < target and age is not None and age <= stale:
        if remaining is None and rate:
            remaining = (target - done) * 3600 / rate
        if remaining:
            eta = stamp(time.time() + remaining)
    return dict(
        status=status,
        done=done,
        target=target,
        rate=rate,
        eta=eta,
        latest=stamp(modified) if modified else None,
    )


def library(snapshot, native):
    manifest, cases, logs = snapshot
    if not manifest:
        raise ValueError("Missing position manifest")
    if native:
        if native.AUCTION_RULES != manifest["auction"]:
            raise ValueError("Different replay rules")
        for case in cases.values():
            positions.verify(case)
    jobs = []
    for kind, spec, path, rows, selected in logs:
        if not spec:
            continue
        name = path.parent.name if kind == "run" else path.stem
        workers = spec["workers"]
        spent = sum(r["wall_ms"] for r in rows.values()) / 1000 / workers
        remaining = None
        if not spec["fixed"]:
            remaining = (
                sum(
                    positions.budget_ms(c, kind)
                    for c in selected
                    if c["id"] not in rows
                )
                / 1000
                / workers
            )
        jobs.append(
            dict(
                name=name,
                file="positions.html",
                unit="positions",
                build=spec["native"],
                **progress(path, len(rows), len(selected), spent, remaining, 240),
            )
        )
    coverage = Counter(
        (
            c["split"],
            c["source"],
            c["phase"],
            c["contract"] if c["phase"] == "play" else "—",
        )
        for c in cases.values()
    )
    return jobs, [(*k, n) for k, n in sorted(coverage.items())], manifest


def match(path, target, native, output, cache):
    directory = path.parent
    signature = tuple(
        (p.stat().st_size, p.stat().st_mtime_ns) if p.exists() else None
        for p in (path, directory / "build.json", directory / "revision")
    )
    if cache.get(path, (None,))[0] != signature:
        result = duel_report.audit(directory, target, native)
        if result:
            positions.write(
                output / f"match-{directory.name}.html", duel_report.render(result)
            )
        cache[path] = signature, result
    r = cache[path][1]
    if not r:
        return dict(
            name=directory.name, unit="boards", **progress(path, 0, target, None)
        )
    build = r["build"]
    digest = build.get("sha256") or build.get("harness", {}).get("native")
    log = directory / "run.log"
    if r["n"] < target and log.exists():
        with log.open("rb") as stream:
            stream.seek(max(0, log.stat().st_size - 8192))
            if b"Traceback (most recent call last)" in stream.read():
                raise ValueError("Evaluator traceback in run.log")
    return dict(
        name=directory.name,
        unit="boards",
        file=f"match-{directory.name}.html",
        build=digest,
        wdl=r["wdl"],
        points=r["points"],
        elo=r["elo"],
        seed=r["seed"],
        rules=r["rules"],
        clocks=r["clocks"],
        workers=r["workers"],
        **progress(
            path, r["n"], target, r["seconds"] / r["workers"] if r["workers"] else None
        ),
    )


def overview(report):
    rows = []
    for job in report["jobs"]:
        name = escape(job["name"])
        if "file" in job:
            name = f'<a href="{escape(job["file"])}">{name}</a>'
        rate = f"{job['rate']:.1f}" if job.get("rate") else "—"
        build = (job.get("build") or "unknown")[:12]
        if "error" in job:
            rows.append(
                f'<tr><td>{name}</td><td colspan="7">Failed audit · {escape(job["error"])}</td></tr>'
            )
            continue
        rows.append(f"""<tr><td>{name}<small>{escape(build)}</small></td>
<td>{job["status"]}<small>{job["latest"] or "—"}</small></td>
<td>{job["done"]:,} / {job["target"]:,} {job["unit"]}<progress max="{max(job["target"], 1)}" value="{job["done"]}"></progress></td>
<td>{rate}</td><td>{job["eta"] or "—"}</td></tr>""")
    scores = [
        (
            j["name"],
            "/".join(map(str, j["wdl"])),
            sum(j["wdl"][::2]),
            j["points"],
            j["elo"],
        )
        for j in report["jobs"]
        if "wdl" in j
    ]
    tables = ""
    if scores:
        tables += "<h2>Direct comparisons</h2><p>Candidate minus opponent, with paired 95% board intervals. Results stay separate by match. Click a job above to inspect decisions.</p>"
        tables += position_report._table(
            ["Match", "W / D / L", "Decisive", "Points per seat", "Δ Elo"], scores
        )
    if report.get("coverage"):
        tables += "<h2>Position coverage</h2>" + position_report._table(
            ["Split", "Source", "Phase", "Contract", "Cases"], report["coverage"]
        )
    refresh = '<meta http-equiv="refresh" content="30">' if report["watch"] else ""
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">{refresh}
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Wiezen · Measurement</title>
<style>body{{margin:32px auto;padding:0 4%;max-width:1180px;font:15px/1.5 system-ui;background:#f6f7f3;color:#193e37;font-variant-numeric:tabular-nums}}
h1{{margin:4px 0}}h2{{margin:28px 0 6px}}small,p{{color:#506a61}}small,progress{{display:block}}progress{{width:100%;accent-color:#147465}}a{{color:#075e48;font-weight:650}}
.scroll{{overflow:auto}}table{{border-collapse:collapse;white-space:nowrap;width:100%;background:white}}td,th{{text-align:left;padding:10px;border-bottom:1px solid #d5dfd9}}th{{background:#e2eee6}}</style>
<small>WIEZEN / {report["time"]} · {"WATCHING" if report["watch"] else "SNAPSHOT"}</small>
<h1>Benchmark overview</h1><p>Only complete boards enter scores. Each includes four rotations. Open a match or the position report for details.</p>
<div class="scroll"><table><tr><th>Job and native build</th><th>Status and last write</th><th>Progress</th><th>Est. / hour</th><th>Est. finish</th></tr>{"".join(rows)}</table></div>
<p>Status uses file activity. A quiet log may mean an unfinished batch. Estimates use summed search or call time divided by workers, assume continuous work and exclude queuing. Position ETAs use remaining clock budgets where available. A failed audit means the log needs inspection.</p>{tables}</html>"""


def snapshot(args, cache, identity):
    report = dict(
        time=stamp(time.time()),
        watch=args.watch,
        replay=args.verify,
        jobs=[],
        reader=identity,
    )
    native = positions.native if args.verify else None
    if args.verify and not native:
        raise ValueError("Native replay requires the project wheel")

    def failure(path, exc):
        report["jobs"].append(dict(name=path.name, error=str(exc)))

    if args.library:
        try:
            data = position_data.load(args.library)
            jobs, coverage, manifest = library(data, native)
            page = position_report.render(args.library, data)
            positions.write(args.output / "positions.html", page)
            report.update(coverage=coverage, manifest=manifest)
            report["jobs"].extend(jobs)
            report["settings"] = {
                j["name"]: spec
                for j, spec in zip(jobs, (x[1] for x in data[2] if x[1]), strict=True)
            }
        except (ValueError, KeyError, TypeError, OSError, IndexError) as exc:
            failure(args.library, exc)
    if args.league:
        paths = sorted(args.league.glob("*/games.jsonl"))
        if not paths:
            failure(args.league, "No games.jsonl logs found")
        for path in paths:
            try:
                report["jobs"].append(
                    match(path, args.boards, native, args.output, cache)
                )
            except (ValueError, KeyError, TypeError, OSError, IndexError) as exc:
                failure(path.parent, exc)
    positions.write(
        args.output / "audit.json", json.dumps(report, indent=2, allow_nan=False)
    )
    positions.write(args.output / "index.html", overview(report))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--league", type=Path)
    parser.add_argument("--library", type=Path)
    parser.add_argument("--boards", type=int, default=102)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--watch", action="store_true")
    parser.add_argument(
        "--until-complete",
        action="store_true",
        help="Stop watching after two successive complete snapshots",
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Validate every prefix using the local Rust build once",
    )
    args = parser.parse_args()
    if args.until_complete and not args.watch:
        parser.error("--until-complete requires --watch")
    if (
        not (args.league or args.library)
        or args.boards < 1
        or (args.watch and args.verify)
    ):
        parser.error(
            "Provide a league or library and positive target. Use --verify separately from --watch."
        )
    for path in (args.league, args.library):
        if path and args.output.resolve().is_relative_to(path.resolve()):
            parser.error("Write reports outside the input directories")
    args.output.mkdir(parents=True, exist_ok=False)
    print((args.output / "index.html").resolve(), flush=True)
    identity = provenance(positions.native)
    cache = {}
    previously_done = False
    while True:
        report = snapshot(args, cache, identity)
        if not args.watch:
            if any("error" in j for j in report["jobs"]):
                raise SystemExit("Failed validation, see audit.json")
            break
        done = bool(report["jobs"]) and all(
            j.get("status") == "Completed" for j in report["jobs"]
        )
        if args.until_complete and done and previously_done:
            args.watch = False
            snapshot(args, cache, identity)
            break
        previously_done = done
        time.sleep(30)


if __name__ == "__main__":
    main()
