"""Interleave two trusted local extension builds on a frozen development set."""

import argparse
import importlib.util
import json
import multiprocessing
import os
import time
from collections import defaultdict
from contextlib import ExitStack, contextmanager
from pathlib import Path
from statistics import median

from experiments.position_data import budget_ms, read
from rl.measurement import digest, provenance

FIELDS = ("prefix", "actor", "legal", "phase", "contract", "played", "observation")


def worker(channel, path, policy):
    """Keep PyO3 builds in separate processes. Exclude IPC, imports and view checks."""
    with channel:
        try:
            spec = importlib.util.spec_from_file_location("_wiezen_core", path)
            core = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(core)
            channel.send(provenance(core))
            while request := channel.recv():
                case, draws, stream, trace = request
                details = dict(comparisons=True, trace_bids=True) if trace else {}
                seed, prefix = case["seed"], case["prefix"]
                if core.position_view(seed, prefix) != tuple(case[k] for k in FIELDS):
                    raise ValueError(f"Changed private view for case {case['id']}")
                start = time.perf_counter_ns()
                result = core.position_search(
                    seed,
                    prefix,
                    case["observation"],
                    policy,
                    budget_ms(case, "run"),
                    stream,
                    draws,
                    **details,
                )
                result["wall_ms"] = (time.perf_counter_ns() - start) / 1e6
                if (
                    result["choice"] not in case["legal"]
                    or not 0 < result["draws"] <= draws
                ):
                    raise ValueError("Invalid fixed-work choice or sample count")
                channel.send(result)
        except Exception as exc:
            channel.send(str(exc))


def receive(channel):
    result = channel.recv()
    if isinstance(result, str):
        raise ValueError(result)
    return result


@contextmanager
def build(path, policy="rust_a"):
    context = multiprocessing.get_context("spawn")
    parent, child = context.Pipe()
    process = context.Process(target=worker, args=(child, path, policy))
    process.start()
    child.close()
    try:
        yield parent
    finally:
        if process.is_alive():
            try:
                parent.send(None)
            except BrokenPipeError:
                pass
        parent.close()
        process.join()


def compare(channels, cases, draws, repeats, *, trace_first=False):
    for repeat in range(-1 if trace_first else 0, repeats):
        for index, case in enumerate(cases):
            stream = (50 << 56) + case["id"]
            order = "AB" if (index + repeat) % 2 == 0 else "BA"
            pair = {}
            for name in order:
                channels[name].send((case, draws, stream, repeat == -1))
                pair[name] = receive(channels[name])
            changed = sorted(
                k
                for k in pair["A"].keys() | pair["B"].keys()
                if k not in ("elapsed_ms", "wall_ms")
                and (
                    k not in pair["A"]
                    or k not in pair["B"]
                    or pair["A"][k] != pair["B"][k]
                )
            )
            yield dict(
                id=case["id"],
                phase=case["phase"],
                order=order,
                repeat=repeat,
                stream=stream,
                changed=changed,
                **pair,
            )


def summarize(pairs):
    """Aggregate matched times per repetition. Refuse speed claims without parity."""
    totals = defaultdict(lambda: defaultdict(list))
    for pair in pairs:
        if pair["changed"]:
            return {"parity": False, "case": pair["id"], "fields": pair["changed"]}
        totals[pair["phase"]][pair["repeat"]].append(pair)
    results = {}
    for phase, groups in totals.items():
        rounds = []
        for rows in groups.values():
            a, b = [sum(r[side]["elapsed_ms"] for r in rows) / 1000 for side in "AB"]
            visits = sum(r["A"]["visits"] for r in rows)
            rounds.append(
                dict(
                    seconds=[a, b],
                    speedup=a / b,
                    visits_per_second=[visits / a, visits / b],
                )
            )
        speeds = [r["speedup"] for r in rounds]
        results[phase] = dict(
            cases=len(groups[0]),
            rounds=rounds,
            median=median(speeds),
            minimum=min(speeds),
            maximum=max(speeds),
            per_round={
                k: sum(r["A"][k] for r in groups[0])
                for k in ("visits", "draws", "full", "eliminated", "grouped")
            },
        )
    return dict(parity=True, phases=results)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--library", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    for name in ("baseline", "candidate"):
        p.add_argument(
            "--" + name, required=True, nargs=2, metavar=("REVISION", "BINARY")
        )
    p.add_argument("--cases", type=int, nargs="+", required=True)
    p.add_argument("--draws", type=int, default=16)
    p.add_argument("--repeats", type=int, default=4)
    args = p.parse_args(argv)
    if args.repeats < 2 or args.repeats % 2 or not 1 <= args.draws <= 4096:
        p.error("Use an even repeat count ≥2 and 1–4096 draws")
    manifest = json.loads((args.library / "manifest.json").read_text())
    path = args.library / "cases.jsonl"
    if digest(path) != manifest["library"]:
        p.error("Changed library")
    data = read(path)
    if len(set(args.cases)) != len(args.cases) or any(
        i not in data or data[i]["split"] != "dev" or not budget_ms(data[i], "run")
        for i in args.cases
    ):
        p.error("Select distinct, nonforced development bids and cards")
    cases = [data[i] for i in args.cases]
    os.environ["RAYON_NUM_THREADS"] = "1"
    channels, builds = {}, {}
    with ExitStack() as stack:
        for name, (revision, source) in zip(
            "AB", (args.baseline, args.candidate), strict=True
        ):
            binary = Path(source).resolve(strict=True)
            hash_before = digest(binary)
            channels[name] = stack.enter_context(build(binary))
            meta = receive(channels[name])
            if (
                meta["native"] != hash_before
                or meta["auction"] != manifest["auction"]
                or meta["api"] not in (14, 15)
            ):
                raise ValueError("Changed binary, rules or API")
            builds[name] = dict(**meta, declared_revision=revision)
        args.output.mkdir(parents=True, exist_ok=False)
        settings = dict(
            library=manifest["library"],
            builds=builds,
            draws=args.draws,
            repeats=args.repeats,
            cases=args.cases,
            policy="rust_a",
        )
        (args.output / "settings.json").write_text(json.dumps(settings, indent=2))
        pairs = []
        with (args.output / "pairs.jsonl").open("x") as out:
            for pair in compare(channels, cases, args.draws, args.repeats):
                print(json.dumps(pair, allow_nan=False), file=out, flush=True)
                pairs.append(pair)
                if pair["changed"]:
                    break
    report = summarize(pairs)
    (args.output / "summary.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))
    if not report["parity"]:
        raise SystemExit(
            "Fixed work differs. Inspect pairs.jsonl before comparing speed."
        )


if __name__ == "__main__":
    main()
