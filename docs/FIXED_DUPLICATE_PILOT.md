# Costing 24 paired duplicate deals

**Proposal and synthetic checks only.** No deals have been assigned.
The [offline reader](../experiments/duplicate_pilot.py) accepts supplied
records. It cannot run games, collect timings or authorize a study.
The question is whether adding lower-work games could improve precision
at a fixed cost for [the higher-work comparison](FIXED_DUPLICATE.md).

## Pairing and exclusions

Use 24 independent development deals in consecutive absolute board order.
Play four rotations of each deal at both L (16 bid and 4 card sweeps) and
H (32 and 8). Keep all 192 games, including redeals. Use one fresh
[single-request file](FIXED_DUPLICATE_WIRE.md) per tier per board to
attribute elapsed cost. The two files for each board stay adjacent.
For the six absolute order classes 0 through 5, L goes first in blocks
01, 23, 02, 13, 03 and 12 respectively, numbering six-board blocks from
zero. Thus each class has two pairs in each direction and every block
has three L starts and three H starts.

Before any future allocation, independently reconstruct the
[759-file inventory](VRAAG_REGISTRATION.md#archived-launch-and-readback)
at `52e704a` (SHA-256 prefix `aa28ece8`), its 1,359,840 reserved slots
(`0df25d16`), and intervening requests including #216 and #223. Reconcile
past tournaments, fixed panels, controls including the seed-zero file
check, failed work, skipped slots, aliases and derived streams. Include
independent selection and resampling keys. Keep dd80–dd8f provisional
for development and dd90–dd9f unavailable to the pilot. Any unresolved
source or collision blocks registration. Preserve the union and the
manifest of source pins, hashes, counts and exclusions independently.
The reader needs this prior set and its reviewed manifest digest. It
cannot establish that the supplied set covers every former study.

Check the #241 native exporter against the existing #237 synthetic paid
sequence before using it. Feed the complete ordered schedule to
`duplicate_keys` once. Require a clean single-test exit, one root per
distinct board in first occurrence order and exactly 128 triples per
root through EOF. Python never reconstructs Rust random draws.

- Reserve the deal seed and tournament root. Each paid ordinal reserves
  K, its physical alias, 31 further deals, 32 rollouts, 32 A parents,
  the ordered pricing root and 128 absolute event keys. Deal zero must
  equal K and counts once. Keep all unused suffixes and skipped events.
  Random descendants belong to the parent stream. Their individual
  values are not certified unique.
- Require **694,320** distinct slots outside prior reservations.
  Hash the unsigned 64-bit words in that order, big-endian. Bind the
  digest, inventory digest, ordered requests, paid keys and both limits
  with `Plan.pin()`. Independently verify and approve this pin before
  execution. Retain the raw export, requests, source, executable, reader,
  environment and command hashes alongside it.
- Restart the same stream for every rotation and tier on the board.
  Match each emitted call to its paid ordinal, including exchanges and
  zero-visit decisions. Forced actions take none. Reject ordinal 128 or
  later. Compare menus and actor fingerprints on every shared prefix
  across both files. Preserve different continuations after divergence.

## Proposed independent stops

| Planning evidence | Linear extrapolation to the pilot |
|---|---:|
| [144 Rust A auctions](LEAD_ONE_SWEEP.md) at 192 sweeps, including three exchanges | 10,077,543,692 × 96 × 48 / (144 × 192) ≈ 1.680B visits |
| One synthetic deal at 2/1 and 1/1 across four rotations each | 4,128,296 play visits × 24 × 12 / 2 ≈ 0.594B |

The sum is 2.274B, or 6.822B at triple cost. Scaling the same synthetic
deal's 3,747,600 auction visits instead gives 2.034B combined. Neither
estimate models changed auctions, contract mix, ordered v2 evidence,
exchange incidence, deeper confirmations or pruning. The small fixture
had no exchange or fresh confirmation. L and H normally split a bid
into 8+8 and 16+16. The 192-sweep reference used a different player mix.

The synthetic check used #237 `5dd1bb23` (binary `ec673d5f`) and #239
`7a8eeb54`. Its 26-file manifest SHA-256 is
`3dea6270eef4d3a8115810e22d006755e0a27c7949b0ea791f12d374dab1844f`.
Both success outputs matched at 7,875,896 visits. A limit one lower
stopped after the final paid call with excess one. It supplied no timing.

1. Propose **8 billion visits total**. Pass only the remaining balance
   to each process. Reconcile every step with seat, game, board and
   successful charge records. Include failed calls and excess once.
   Preserve a truncated file as incomplete with any unknown final cost.
2. Propose **40 minutes total**. The [historical clock comparison](EVALUATION.md#four-clock-rust-a-comparison-seed-150427)
   recorded 0.22M visits per searched card at nominal 50 ms. At that
   rough ratio 8B would take 30.3 minutes before overhead. It is a
   planning reference with different work and host conditions. A future
   launcher must enforce a separate monotonic deadline from before setup
   through final verification, even if visits remain.

Request a dedicated quiet window only after separate review. Use one
isolated nice-15 serial worker. Require a healthy app, thermal and power
checks, no competing job, cooldown and fresh preflight. Exclude only the
isolated worker group and monitor from the load guard. Require the
[existing strict CPU limits](../experiments/quiet_pair.py) below 25%
peak and 60% aggregate at zero, about every two seconds with gaps at
most three seconds, and at final verification. Preserve aggregate readings
and health status. Stop on any veto, missing sample, deadline, failed
charge, missing file or discrepancy. Keep all work, including partial
costs. No retries, replacements, refills, early inference or estimates
from a subset. A lost quiet window invalidates the entire comparison.

## Blinded readback

Share the parent `index.html` at start. Poll the active file's
[Progress](../experiments/duplicate_progress.py), then call `progress`
with prior checked file count and spend, current child, elapsed time
and any stop. The page shows pairs, games, tier counts and remaining
visits. Counts are provisional. Preserve signed records separately.

Require an independently approved plan pin and all 48 ordered receipts.
Record monotonic boundaries for request preparation, process launch,
exit and completed validation in nanoseconds relative to host start.
Report preparation, worker (including native startup and logging),
verification and residual idle or shared overhead separately. Project
1,008 L plus 252 H using tier means, 25% stress and tier maxima, adding
the shared overhead once. Report visits separately by tier, rotation,
policy and phase. The affordable direct-H count rounds down to complete
six-board cycles and must satisfy both resource constraints.

Keep the decision blind to who leads. Use the existing
[paired variance rule](FIXED_DUPLICATE.md#does-pairing-buy-precision)
on preparation-through-verification hours per tier. Compare projected
95% half-widths per hour. Require strictly better paired precision per
cost overall and after deleting each board, keeping equal class weights.
Otherwise prefer direct H if feasible. Hold when precision or cost is
unresolved. Freeze the choice before examining signed results. The
screen needs fresh independent deals and separate approval.

Run the synthetic checks with `uv run pytest -q tests/test_duplicate_pilot.py
tests/test_duplicate_wire.py tests/test_duplicate_precision.py`.
The benchmark owner retires this pilot module and dedicated tests at
the feasibility decision, retaining the pinned reproduction record.

## Separately gated serial driver

[The driver](../experiments/duplicate_serial.py) has only been checked
with artificial receipts and a fake clock. These are interface notes,
not an allocation or a launch decision. Use an isolated, clean pinned
checkout and an absolute external output directory. Set math threads to
one and use one nice-15 process. Never run two steps in parallel.

| Step | Required evidence | Output |
|---|---|---|
| Prepare | Separate clearance for the key export, 48 preassigned rows, approved historical union and both pinned binaries | New directory with original inputs, export, logs, plan and registration digest |
| Review | Independently trusted registration and historical union digests | Cross-check of all 694,320 reservations and plan digest, no native call |
| Run | Separate clearance for a dedicated quiet slot and exact registration digest | One fresh `pilot/` directory, cumulative ledger and completion digest on success |
| Audit | Externally confirmed registration and completion digests | Independent whole-file verification and blinded cost summary, no native call |

The reviewed prior file is a sequence of distinct big-endian unsigned
64-bit words. Its SHA-256 binds the actual set. Keep the provenance
manifest and review its coverage separately. Prepare validates the
supplied schedule before calling only #241's exporter. The game binary
remains #237's. Both staging and later checks enforce their original
SHA-256 digests. Never substitute a rebuilt binary without a new review.

```sh
nice -n 15 uv run --no-sync python -m experiments.duplicate_serial prepare \
  "$ROOT" "$GAME" "$EMITTER" "$REQUESTS" "$PRIOR" "$PRIOR_SHA"
nice -n 15 uv run --no-sync python -m experiments.duplicate_serial review \
  "$ROOT" "$REGISTRATION_SHA" "$PRIOR" "$PRIOR_SHA"
nice -n 15 uv run --no-sync python -m experiments.duplicate_serial run \
  "$ROOT" "$REGISTRATION_SHA"
nice -n 15 uv run --no-sync python -m experiments.duplicate_serial audit \
  "$ROOT" "$REGISTRATION_SHA" "$COMPLETE_SHA"
```

The driver announces the parent index during the 15-second cooldown.
The initial preflight and cooldown count against the time limit. Every
native call uses an isolated process group and one test thread. Monitor
load, app health and thermal status during the run, before each file
and after worker exit. A veto stops the active group and leaves the
transcript for diagnosis. A truncated in-flight search can have unknown
cost. The parent records verified visits separately from any failed
call. Keep input, records, exit and log hashes for each file.

The benchmark owner retires the serial driver and its tests with the
pilot. Recheck the synthetic gate with
`uv run pytest -q tests/test_duplicate_serial.py tests/test_duplicate_pilot.py`.
