# How much work would a continuing-auction comparison require?

This pilot measures coverage, parity and visits only. The
[study design](VOLUNTEER_POOLS.md#continuing-auction-design) owns the
hypothesis and stream allocation. Use the paired Rust driver and
[preflight](VOLUNTEER_POOLS.md#preflight-before-freezing-the-study)
from #158. Keep the results out of assessment, tuning and promotion.

## Freeze without running the probe

Use a clean checkout and a fresh absolute ROOT outside Git. Set PROBE
to the preflighted test executable, SOURCE to its full commit, SHA to
its independently verified SHA-256 and LIBRARY to positions-001. In Bash,
set PRIOR to an array of synthetic inputs from earlier studies and smoke
checks. Include every archived benchmark input, each league games.jsonl
and local engine fixture file. Exclude private game histories.

```bash
uv run --no-sync python -m experiments.mechanism.continuation freeze \
    "$ROOT" "$PROBE" "$SOURCE" "$SHA" "$LIBRARY/cases.jsonl" "${PRIOR[@]}"
```

Check the file counts and hashes against the archive inventory. The
scan examines league and library deal seeds and large decimal or
hexadecimal keys from the other inputs. It rejects both direct and XOR
companion collisions in dcc0–dcdf. It cannot cover omitted files.
The printed PIN identifies the probe, Rust tree, harness, exclusions,
16 ordered teacher requests and cap. Independently verify the freeze
before granting a serial slot. No labels enter the freeze.

## Run once after clearance

```bash
nice -n 15 uv run --no-sync python -m experiments.mechanism.continuation run "$ROOT" "$PIN"
uv run --no-sync python -m experiments.mechanism.continuation audit "$ROOT" "$PIN"
```

All 16 ordinary auctions run through exchange or redeal. Retain all
offers on the first eight opening Vraag hands, including nonjoins. Keep
shortfalls and zero support. Check the original actor, observation,
menu, choice, draws and visits before three independent Rust A repeats.
Price each offer once with the historical 16×2 model and one matched
continuation stream. The meter records unpruned proxy work. Per offer
the ledger adds the A, unit and shadow searches. Extra partnership
play is already charged within the shadow search.

Each process receives the unspent part of four billion visits. Require
one Rust charge and match the actual stage records before proceeding.
The last native call can overshoot. Preserve failed logs and any excess
in incomplete.json. A pause file stops the next stage. Never restart
a partial run or grant a fresh balance to a failed panel.

Only use complete.json after the read-only audit verifies all stages,
file hashes, work totals and the remaining balance. Raw outputs include
simulation outcomes. Report only support and resource use. Review those
figures before freezing a separate assessment on dcd0–dcdf.
