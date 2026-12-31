"""Read the longer-clock reference check. All play and policy choices run in Rust."""

import sys
from pathlib import Path

import numpy as np


def summarize(path):
    clocks = (1000, 10000, 30000)
    deals = 96
    totals = np.zeros((3, deals, 2))
    offers = [[] for _ in clocks]
    visits = 0
    count = 0
    skipped = set()
    end = False
    for line in path.read_text().splitlines():
        fields = line.split(" ... ")[-1].split()
        if not fields or fields[0] not in ("priced", "skip", "complete"):
            continue
        assert not end
        if fields[0] == "complete":
            assert fields == ["complete", str(deals)] and count == deals * 3
            end = True
            continue
        i, ms, passes = map(int, fields[1:4])
        j = (i + count % 3) % 3
        assert i == count // 3 and ms == clocks[j] and passes == i % 4
        count += 1
        if fields[0] == "skip":
            assert len(fields) == 5 and int(fields[4]) >= 0
            skipped.add(i)
            visits += int(fields[4])
            continue
        assert len(fields) == 19
        (
            seat,
            old,
            new,
            alt,
            pick,
            tricks,
            gap,
            draws,
            us,
            work,
            stood,
            yes,
            no,
            gain,
            nxt,
        ) = map(float, fields[4:])
        assert np.isfinite(list(map(float, fields[1:]))).all()
        assert 0 <= old <= 1 and 0 <= new <= 1 and seat in range(4)
        assert alt != 53 and pick in (53, alt) and 0 <= tricks <= 13
        assert stood in (0, 1) and min(us, work, draws) > 0
        assert np.isclose(gain, (new - old) * (yes - no))
        visits += int(work)
        totals[j, i] = gain, nxt
        offers[j].append((i, old, new, draws, us, gap, stood, yes))
    assert end and "1 passed; 0 failed" in path.read_text()
    assert all(
        [x[0] for x in group] == sorted(set(range(deals)) - skipped) for group in offers
    )
    rng = np.random.default_rng(202612312)
    indices = rng.integers(deals // 4, size=(20000, deals // 4, 4)) * 4 + np.arange(4)
    print("Debited visits", visits)
    for clock, outcomes, group in zip(clocks, totals, offers, strict=True):
        x = outcomes[:, 0]
        lo, hi = np.quantile(x[indices].mean(axis=(1, 2)), [0.025, 0.975])
        leave = (x.sum() - x) / (deals - 1)
        print(
            f"{clock} ms, {len(group)}/{deals} offers, points {x.mean():+.5f} [{lo:+.5f}, {hi:+.5f}]"
        )
        print(
            f"Next seat {outcomes[:, 1].mean():+.5f}, drop one {leave.min():+.5f} to {leave.max():+.5f}"
        )
        print("Worst board and gap", x.argmin(), x.min())
        if group:
            ids, before, after, draws, micros, _, standing, yes = np.array(group).T
            print("Mean ask probabilities", before.mean(), after.mean())
            print(
                "Median sweeps, median and maximum ms",
                np.median(draws),
                np.median(micros) / 1000,
                max(micros) / 1000,
            )
            for p in (before, after):
                print(
                    "Expected standing makes, losses",
                    (p * standing * (yes > 0)).sum(),
                    (p * standing * (yes < 0)).sum(),
                )
            for k in range(4):
                print("Passes, reached, points", k, sum(ids % 4 == k), x[k::4].mean())


if __name__ == "__main__":
    summarize(Path(sys.argv[1]))
