"""Generate and benchmark independent private Wiezen decisions using native Rust."""

import argparse
import json
import os
import random
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from experiments.position_data import (
    PLAYER_MS,
    REVIEW_MS,
    budget_ms,
    read,
    search_seed,
    validate_estimates,
    validate_rows,
)
from experiments.position_data import (
    needs_confirmation as needs_confirmation,
)
from experiments.position_report import render
from rl.measurement import digest, provenance
from rl.player_names import LABELS as TABLE_LABELS
from wiezen_core import _wiezen_core as native

# These samplers are experimental position players only.
LABELS = {
    **TABLE_LABELS,
    "stratified": "Rust · stratified deals",
    "stratified_ranks": "Rust · stratified deals with rank grouping",
}

# One decision per deal. Preserve the unconditioned sample as a separate group.
BIDS = dict(
    ordinary_bid=400,
    opening=120,
    join=100,
    reopened=100,
    overcall=60,
    suit_raise=40,
    simultaneous=40,
    declaration=40,
    alone=100,
)
CARDS = dict(
    ordinary_play=1000,
    early=140,
    middle=130,
    late=120,
    defend=60,
    void=60,
    piccolo=80,
    closed=60,
    open=60,
    multi=60,
    swapped=30,
    refused=30,
    troel=50,
    troela=20,
    abondance=60,
    solo=40,
)
DIAGNOSTICS = dict(forced=16, forced_open=16, exchange=16)
ENGINES = (
    "rust_a",
    "fixed_shortlist",
    "contract_ranks",
    "uniform",
    "inference",
    "follow_count",
    "ordered",
    "stratified",
    "stratified_ranks",
)
FIELDS = ("prefix", "actor", "legal", "phase", "contract", "played", "observation")


def write(path, text):
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def history(path):
    """Only the writer may recover an interrupted final line on resume."""
    if not path.exists():
        return {}
    data = {}
    with path.open("rb+") as f:
        while line := f.readline():
            if not line.endswith(b"\n"):
                f.truncate(f.tell() - len(line))
                break
            row = json.loads(line)
            if row["id"] in data:
                raise ValueError(f"Duplicate result in {path}")
            data[row["id"]] = row
    return data


def schedule():
    # Allocate exactly one third across strata without rounding every small
    # stratum in the same direction. Put a sweep of each scenario up front.
    rng = random.Random(92043)
    pools = {"dev": [], "holdout": [], "diagnostic": []}
    count = 0
    for key, n in (BIDS | CARDS | DIAGNOSTICS).items():
        for j in range(n):
            split = (
                "diagnostic"
                if key in DIAGNOSTICS
                else ("holdout" if count % 3 == 2 else "dev")
            )
            pools[split].append(key)
            count += 1
    for split, keys in pools.items():
        rng.shuffle(keys)
        order = list(dict.fromkeys(keys))
        for key in order:
            keys.remove(key)
        for key in order + keys:
            yield split, key


def with_validation():
    """Append a fresh, smaller stratified block without reclassifying any deal."""
    yield from schedule()
    strata = [k for k, n in (BIDS | CARDS).items() for _ in range(n // 5)]
    random.Random(92044).shuffle(strata)
    for scenario in strata:
        yield "validation", scenario


def generate(directory, start, validation=False):
    directory.mkdir(parents=True, exist_ok=False)
    seen = set()
    seed = start
    cases = []
    for i, (split, scenario) in enumerate(
        with_validation() if validation else schedule()
    ):
        for _ in range(5000):
            seed += 1
            view = native.position_case(seed, scenario)
            if view is not None and view[-1] not in seen:
                break
        else:
            raise RuntimeError(f"No valid position for {scenario}")
        seen.add(view[-1])
        source = (
            "ordinary"
            if scenario.startswith("ordinary_")
            else ("diagnostic" if split == "diagnostic" else "constructed")
        )
        case = dict(
            id=i,
            seed=seed,
            source=source,
            split=split,
            scenario=scenario,
            **dict(zip(FIELDS, view, strict=True)),
        )
        verify(case)
        cases.append(case)
        if len(cases) % 100 == 0:
            print(f"Generated and replayed {len(cases)} cases", flush=True)
    file = directory / "cases.jsonl"
    write(file, "".join(json.dumps(c) + "\n" for c in cases))
    manifest = dict(
        auction=native.AUCTION_RULES,
        generator=digest(native.__file__),
        build=provenance(native),
        library=digest(file),
        seed=start,
        last_seed=seed,
    )
    write(directory / "manifest.json", json.dumps(manifest, indent=2))
    write(directory / "index.html", render(directory))


def verify(case):
    view = native.position_view(case["seed"], case["prefix"])
    if tuple(case[key] for key in FIELDS) != view:
        raise ValueError(f"Changed private view for position {case['id']}")


def search(case, engine, kind, fixed):
    verify(case)
    stream = search_seed(kind, case["id"])
    ms = budget_ms(case, kind) or 1
    started = time.perf_counter()
    result = native.position_search(
        case["seed"], case["prefix"], case["observation"], engine, ms, stream, fixed
    )
    wall = (time.perf_counter() - started) * 1000
    measured = case["phase"] != "exchange" and len(case["legal"]) > 1
    if result["choice"] not in case["legal"]:
        raise ValueError("Invalid native decision")
    if measured:
        validate_estimates(case, result, review=engine == "review")
    return dict(
        id=case["id"],
        search_seed=stream,
        ms=ms if measured and not fixed else 0,
        fixed=fixed,
        wall_ms=wall,
        **result,
    )


def benchmark(args):
    d = args.directory
    data = d / "cases.jsonl"
    manifest = json.loads((d / "manifest.json").read_text())
    if (
        native.AUCTION_RULES != manifest["auction"]
        or digest(data) != manifest["library"]
    ):
        raise ValueError("Changed rules or position library")
    kind = args.task
    cases = [json.loads(line) for line in data.read_text().splitlines()]
    engine = args.engine if kind == "run" else "review"
    identity = engine
    if engine == "ordered":
        identity = getattr(native, "ORDERED_AUCTION", None)
        if identity != "ordered_outer_v2":
            raise SystemExit(
                "Rebuild the Wiezen extension for ordered auction evidence"
            )
    name = LABELS[identity] if kind == "run" else "Deep review"
    if kind == "run":
        folder = d / "runs" / args.name
        folder.mkdir(parents=True, exist_ok=True)
        target, settings = folder / "results.jsonl", folder / "settings.json"
        if args.fixed:
            name += f" · {args.fixed} draws"
    else:
        target = d / ("reviews.jsonl" if kind == "review" else "confirmations.jsonl")
        settings = target.with_suffix(".json")
    if args.split != "all":
        cases = [c for c in cases if c["split"] == args.split]
    if args.split == "validation" and not cases:
        raise ValueError("This library has no validation split")
    if kind == "confirm":
        reviews = read(d / "reviews.jsonl")
        original = json.loads((d / "reviews.json").read_text())
        reviewed = [
            c for c in read(data).values() if original["split"] in ("all", c["split"])
        ]
        validate_rows(
            original, manifest, reviewed[: original["limit"]], reviews, "review"
        )
        if original["native"] != digest(native.__file__) or not all(
            c["id"] in reviews for c in cases
        ):
            raise ValueError(
                "Finish the selected reviews on the same build before confirmation"
            )
        available = {i for i, r in reviews.items() if needs_confirmation(r)}
        cases = [c for c in cases if c["id"] in available]
    cases = cases[: args.limit]
    config = dict(
        library=manifest["library"],
        engine=identity,
        name=name,
        build=provenance(native),
        clocks_ms=list(PLAYER_MS if kind == "run" else REVIEW_MS),
        stream=search_seed(kind, 0),
        native=digest(native.__file__),
        fixed=args.fixed,
        workers=args.workers,
        split=args.split,
        limit=args.limit,
        total=len(cases),
    )
    if not settings.exists() and (target.exists() or args.extend):
        raise ValueError("Missing run settings")
    # Only one writer may resume a particular log. An interrupted writer
    # releases its advisory lock, leaving complete rows available on disk.
    import fcntl

    with target.open("a", encoding="utf-8") as out:
        fcntl.flock(out, fcntl.LOCK_EX | fcntl.LOCK_NB)
        previous = None
        if settings.exists():
            previous = json.loads(settings.read_text())
            if previous != config:
                # A larger prefix of the same split preserves every search seed.
                if not (
                    args.extend
                    and previous["total"] < len(cases)
                    and previous | {"limit": args.limit, "total": len(cases)} == config
                ):
                    raise ValueError(
                        f"Incompatible run at {settings}, use a fresh name"
                    )
        done = history(target)
        validate_rows(config, manifest, cases, done, kind)
        if previous != config:
            write(settings, json.dumps(config, indent=2))
        run_cases(args, cases, engine, out, done)


def run_cases(args, cases, engine, out, done):
    d = args.directory
    kind = args.task
    pending = [c for c in cases if c["id"] not in done]
    print(f"{engine} · {len(done)} complete · {len(pending)} pending", flush=True)
    last = 0.0
    with ThreadPoolExecutor(args.workers) as pool:
        futures = {pool.submit(search, c, engine, kind, args.fixed): c for c in pending}
        try:
            for future in as_completed(futures):
                c = futures[future]
                row = future.result()
                print(json.dumps(row, allow_nan=False), file=out, flush=True)
                done[row["id"]] = row
                print(
                    f"{len(done)}/{len(cases)} #{c['id']} {c['scenario']} → {row['choice']} · {row['visits']:,} visits · {row['elapsed_ms']:.1f} ms · {row['value']} pts",
                    flush=True,
                )
                if time.monotonic() - last > 10:
                    write(d / "index.html", render(d))
                    last = time.monotonic()
        finally:
            for future in futures:
                future.cancel()
            write(d / "index.html", render(d))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("task", choices=["generate", "review", "confirm", "run", "report"])
    p.add_argument("directory", type=Path)
    p.add_argument(
        "--validation",
        action="store_true",
        help="Append 600 independent validation decisions when generating",
    )
    p.add_argument("--seed", type=int, default=1 << 60)
    p.add_argument("--workers", type=int, default=2)
    p.add_argument(
        "--split", choices=["all", "dev", "validation", "holdout", "diagnostic"]
    )
    p.add_argument("--name")
    p.add_argument("--engine", choices=ENGINES, default="rust_a")
    p.add_argument(
        "--fixed",
        type=int,
        default=0,
        help="Matched draws per decision for implementation checks",
    )
    p.add_argument("--limit", type=int)
    p.add_argument(
        "--extend",
        action="store_true",
        help="Increase an existing run's limit, or finish the same split if omitted",
    )
    args = p.parse_args(argv)
    if args.validation and args.task != "generate":
        p.error("--validation applies only to generation")
    if args.extend and args.task != "run":
        p.error("--extend requires an existing player run")
    if args.task == "report":
        write(args.directory / "index.html", render(args.directory))
        return
    if not hasattr(native, "position_search"):
        p.error("Rebuild the native extension with the rl feature")
    if args.workers < 1 or (args.limit is not None and args.limit < 1):
        p.error("Expected positive workers and limit")
    if args.task == "generate":
        generate(args.directory, args.seed, args.validation)
        return
    if args.task == "run" and (
        not args.name or Path(args.name).name != args.name or args.name == ".."
    ):
        p.error("Provide a distinct --name for each candidate")
    if args.fixed and (args.task != "run" or not 1 <= args.fixed <= 4096):
        p.error("Fixed work requires a player run and 1 to 4096 draws")
    args.split = args.split or ("dev" if args.task == "run" else "all")
    if os.environ.get("RAYON_NUM_THREADS", "1") != "1":
        p.error("Use a single Rayon thread for each independent position")
    os.environ["RAYON_NUM_THREADS"] = "1"
    benchmark(args)


if __name__ == "__main__":
    main()
