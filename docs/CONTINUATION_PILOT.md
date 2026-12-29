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

## Independent assessment after the cost pilot

The [archived pilot harness](https://github.com/Peiffap/wiezen/tree/2180a73)
completed all seven stages at 3,083,923,964 visits. It covered 22 offers
on eight opening hands. No losses entered the size decision.

Freeze **144 consecutive deals** in dcd0, retaining every offer on the
first **64** initial Vraag hands or a shortfall. Three independent actor
labels and three paired forecasts per view supplement the original
response and its exact replay. The 176-offer projection from the ledger
is 28,005,128,724 visits. This uses nine times the teacher cost, eight
times the replay and repeat cost, and 24 times the two forecasting costs.
The single **36 billion** ceiling spans all 11 stages. Cost tails could
exceed it. No refill, partial comparison, selective restart or extension.

Set PILOT to the archived pilot directory and ROOT to a fresh directory
that does not yet exist. Use the same PRIOR inventory plus any intervening
inputs. The harness verifies the original freeze, ledger and executable.
It adds all seven pilot inputs automatically and rejects any missing
prior file digest, direct overlap with dcd0–dcdf or XOR companion overlap.
It reads no pilot labels for scoring.

```bash
uv run --no-sync python -m experiments.mechanism.continuation freeze-assessment \
    "$ROOT" "$PILOT" "$LIBRARY/cases.jsonl" "${PRIOR[@]}"
```

Obtain independent review of the printed PIN, 144 requests, exclusions,
probe and harness before the separate run permission. Then use the run
and audit commands above. Share ROOT/index.html, which updates after
whole stages. Keep the approved analysis checkout clean. The new
assessment uses the same Rust driver ca7c848 at all stages. Preserve
the pilot at its own pin.

The [primary contrast](VOLUNTEER_POOLS.md#cost-pilot-and-independent-assessment)
uses each stream's join Brier loss, averaged over streams within offer,
then offers within opening hand. Compare A continuing minus A immediate
against the original response. Repeat separately with the three new
choices, averaging losses across the nine forecast and label combinations.
Do not score averaged probabilities for this contrast. Use pointwise 95%
whole-hand intervals and leave-one-hand ranges. Preserve unchanged offers,
losses in both directions and the full legal menu. Unit weights and the
historical proxy are secondary comparisons. Report signed displacement
effects separately from action prediction errors. No result here establishes
better play or authorizes a policy switch.

## Score only the completed independent assessment

After an independent check of the complete ledger, set SEAL to the
approved SHA-256 of complete.json. HARNESS is the original pinned clean
generation checkout. Run this command from the clean reader checkout.
Use a fresh REPORT path outside both checkouts. The command invokes
the pinned audit, rechecks hashes and reads recorded outputs only.

```bash
uv run --no-sync python -m experiments.mechanism.continuation_report \
    "$HARNESS" "$ROOT" "$PIN" "$SEAL" "$REPORT"
```

The report preserves the three individual probability vectors and actor
repeats for every offer. The rates in the main table and the losses use
equal weight per opener. For descriptive ranking only, compare the mean
forecast probability between different hands at the same prefix and
ordered menu. Bootstrap opening hands together across streams and labels.
Treat log losses as natural logarithms. A positive change in Brier or log
loss is worse. Summary JSON retains the per-hand differences, all offers
sorted by downside, and all pointwise intervals. Simulated displacement
effects include unchanged draws at zero and use the exact recorded
weights within each stream.
