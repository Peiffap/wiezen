"""Private position log invariants. No native dependency or writes."""

import json
import math

from rl.measurement import digest

# Keep player clocks and explanations in sync with the benchmark driver.
PLAYER_MS = (15_000, 1_000)
REVIEW_MS = (60_000, 10_000)


def read(path):
    """A final record may still be flushing, including a partial UTF-8 character."""
    data = {}
    if path.exists():
        with path.open("rb") as stream:
            for line in stream:
                if not line.endswith(b"\n"):
                    break
                row = json.loads(line)
                if row["id"] in data:
                    raise ValueError(f"Duplicate position {row['id']} in {path}")
                data[row["id"]] = row
    return data


def budget_ms(case, kind):
    if case["phase"] == "exchange" or len(case["legal"]) == 1:
        return 0
    return (PLAYER_MS if kind == "run" else REVIEW_MS)[int(case["phase"] == "play")]


def search_seed(kind, i):
    return ({"review": 41, "confirm": 42, "run": 43}[kind] << 56) + i


def validate_rows(spec, manifest, selected, rows, kind):
    """Check the persisted case mapping before resuming or comparing results."""
    cases = {c["id"]: c for c in selected}
    if (
        spec["library"] != manifest["library"]
        or spec["total"] != len(cases)
        or not rows.keys() <= cases.keys()
        or spec["workers"] < 1
        or spec.get("build", {}).get("native", spec["native"]) != spec["native"]
        or spec.get("build", {}).get("auction", manifest["auction"])
        != manifest["auction"]
        or spec.get("stream", search_seed(kind, 0)) != search_seed(kind, 0)
        or tuple(spec.get("clocks_ms", PLAYER_MS if kind == "run" else REVIEW_MS))
        != (PLAYER_MS if kind == "run" else REVIEW_MS)
        or (kind != "run" and (spec["engine"] != "review" or spec["fixed"]))
    ):
        raise ValueError(f"Incompatible {kind} library, selection or settings")
    for i, row in rows.items():
        case = cases[i]
        budget = budget_ms(case, kind)
        legal = case["legal"]
        if (
            row["choice"] not in legal
            or row["search_seed"] != search_seed(kind, i)
            or row["fixed"] != spec["fixed"]
            or row["ms"] != (0 if spec["fixed"] else budget)
            or any(
                not math.isfinite(row[k]) or row[k] < 0
                for k in ("elapsed_ms", "wall_ms", "visits", "draws", "full")
            )
            or (
                budget
                and (not math.isfinite(row["value"]) or not 0 <= row["positive"] <= 1)
            )
        ):
            raise ValueError(f"Invalid {kind} result for position {i}")
        if budget:
            validate_estimates(case, row, review=kind != "run")


def validate_estimates(case, row, *, review):
    """Check native work and matched estimates before append and on read."""
    legal = case["legal"]
    aliases = {}
    if case["phase"] == "play":
        grouped = row.get("grouped", 0)
        if "representatives" in row:
            aliases = card_aliases(legal, row["representatives"])
            if len(aliases) != grouped or row["choice"] in aliases:
                raise ValueError(f"Invalid card aliases for position {case['id']}")
        # A reviewer completes every comparison. Players may prune options.
        maximum = (len(legal) - grouped) * row["draws"]
        if (
            not 0 <= grouped < len(legal)
            or not row["draws"] <= row["full"] <= maximum
            or (review and row["full"] != maximum)
        ):
            raise ValueError(f"Invalid card work for position {case['id']}")
    if not review:
        return
    actions = row["actions"]
    best = legal.index(row["choice"])
    if (
        [a for a, _, _ in actions] != legal
        or any(
            n != row["draws"] or n <= 0 or not math.isfinite(v) for _, v, n in actions
        )
        or len(row["gap_se"]) != len(legal)
        or len(row["positive_actions"]) != len(legal)
        or any(not 0 <= p <= 1 for p in row["positive_actions"])
        or any(
            se is not None and (se < 0 or not math.isfinite(se)) for se in row["gap_se"]
        )
        or row["value"] != max(v for _, v, _ in actions)
        or row["value"] != actions[best][1]
        or row["positive"] != row["positive_actions"][best]
    ):
        raise ValueError(f"Invalid paired estimates for position {case['id']}")

    if aliases:
        estimates = {
            a: (v, p, se)
            for (a, v, _), p, se in zip(
                actions, row["positive_actions"], row["gap_se"], strict=True
            )
        }
        if any(estimates[a] != estimates[rep] for a, rep in aliases.items()):
            raise ValueError(f"Inconsistent alias scores for position {case['id']}")


def card_aliases(legal, representatives):
    """Read native classes in legal order. Never infer them from tied values."""
    aliases = {}
    current = None
    for card, rep in zip(legal, representatives, strict=True):
        if card == rep:
            current = card
        elif rep != current or rep >= card or rep // 13 != card // 13:
            raise ValueError("Invalid card representative")
        else:
            aliases[card] = rep
    return aliases


def needs_confirmation(row):
    # Recheck an unconditional sample and a bounded subset of consequential
    # close calls. Keep these out of the original labels.
    if not row.get("actions"):
        return False
    if row["id"] % 10 == 0:
        return True
    if row["id"] % 4:
        return False
    return any(
        0.1 < row["value"] - value <= 1.96 * se
        for (_, value, _), se in zip(row["actions"], row["gap_se"], strict=True)
        if se
    )


def load(directory):
    """Use one consistent snapshot for the overview and all derived tables."""
    path = directory / "cases.jsonl"
    cases = read(path)
    metadata = directory / "manifest.json"
    manifest = json.loads(metadata.read_text()) if metadata.exists() else None
    if manifest:
        if digest(path) != manifest["library"]:
            raise ValueError("Position library digest mismatch")
        if any(
            len({c[key] for c in cases.values()}) != len(cases)
            for key in ("seed", "observation")
        ):
            raise ValueError("Repeated deal or private observation")
    settings = sorted(
        directory.glob("runs/*/settings.json"), key=lambda p: p.parent.name
    )
    jobs = []
    for kind, file in [
        ("review", directory / "reviews.json"),
        ("confirm", directory / "confirmations.json"),
        *(("run", s) for s in settings),
    ]:
        spec = json.loads(file.read_text()) if file.exists() else {}
        log = (
            file.parent / "results.jsonl"
            if kind == "run"
            else file.with_suffix(".jsonl")
        )
        rows = read(log)
        selected = [
            c for c in cases.values() if spec.get("split", "all") in ("all", c["split"])
        ]
        if kind == "confirm" and manifest and spec:
            _, original, _, reviews, _ = jobs[0]
            if original["native"] != spec["native"]:
                raise ValueError("Confirmation and original reviewer builds differ")
            selected = [
                c
                for c in selected
                if c["id"] in reviews and needs_confirmation(reviews[c["id"]])
            ]
        selected = selected[: spec.get("limit")]
        if manifest and (spec or rows):
            if not spec:
                raise ValueError(f"Missing settings for {log.name}")
            validate_rows(spec, manifest, selected, rows, kind)
        jobs.append((kind, spec, log, rows, selected))
    return manifest, cases, jobs
