# Matched volunteer forecasts

This is the independent development check specified in the
[scale follow-up](VOLUNTEER_SCALE.md#next-test-on-fresh-hands).
The freeze precedes all searches. Rust owns bidding and forecasting.
Python sends native requests, verifies fixed exports and scores them.
No parameter fitting, new player or runtime switch.

## Fixed panel and streams

Use 144 consecutive deals starting at hexadecimal dcb0 shifted left
48 bits. Keep the first 64 actual opening Vraag deals in order or
report a shortfall. Retain all exits and all voluntary offers, identified
by the original Rust legal menu. Include responses that pass or overcall.
Do not filter on errors or enrich for positives.

For deal index i and zero-based turn t, the stream is the domain shifted
left 48 bits plus 256i plus t. Use dcb1 for Rust A teacher and exact
replay, dcb2–4 for three independent actor repeats, dcb5–7 for pricing
requests and dcb8–a for private worlds. The 144 teacher input lines have
SHA-256 d22573e12cff1fc601920d3c88dcf76106abba6e8fbb20aae144388d271621c7.
All decisions use the same Rust A bidding setup as the depth and scale
studies, 192 sweeps at initial effort four. Stop generation before play.
The shared exchange policy has no draws. No earlier labels, panels,
held-out scores or later actions enter pricing.

Use one clean test-only Rust executable with the agreed pools driver and
the isolated API 16 bridge from 46a6d38. Independently verify the full
Rust source revision and executable digest. Set ROOT to a fresh absolute
path outside Git. Save and communicate the printed freeze digest before
running. The manifest binds both binaries, harness, design and input.

```sh
PIN=$(uv run --no-sync python -m experiments.mechanism.pools freeze "$PROBE" "$ROOT" "$SOURCE" "$SHA")
echo "$PIN"
# Only after independent pin review and serial clearance
nice -n 15 uv run --no-sync python -m experiments.mechanism.pools run "$ROOT" "$PIN"
```

Check every original actor, fingerprint, action, visit, draw count,
prefix and menu. Three streams per view each price one ordered 16-world
bank, width and scale two. Charge continuous, four fresh blocks and
two control calls once each. The two probability conversions share
all block work. Require the exact native verification marker, offset
order and control agreement. Stop on mismatch or cancellation. Never
append, peek at labels to select cases, change effort or stop for effect.

## Analysis fixed before generation

The primary change is single-call join Brier loss for pooled probabilities
minus pooled prices against the original choice. Negative favors pooling
probabilities. Average three per-stream losses per view, then offers within
opener, then hands equally. Score three independent labels separately by
averaging all nine combinations within view. Pair 10,000 whole-hand
resamples and show leave-one-hand ranges. Keep secondary contrasts
continuous minus first four and pooled prices minus continuous separate.
These compare equal worlds only for the latter and unequal effort for
the former. Report binary and full-menu natural log losses, signed bias,
variation across streams and hands, largest paired losses, and matched
cross-hand rank at identical prefixes and legal menus using the average
probability across three streams. Give ties half credit.

For each price vector, distinguish join below, tied with and strictly
above its best rival. Count mistaken favorites and persistence over
streams separately for the original response and repeat labels.
Pooled probabilities share the pooled point vector for this diagnostic.
Report per-view costs, tails and zero denominators. A ratio with zero
denominator is undefined. Retain Rust A. No change to a live policy
without fresh downstream evidence on seat points and adverse cases.

## Score the sealed panel

After the native checks, repeat batches and seal have completed, keep
the approved PIN and write to a fresh OUT. This is a read-only replay
of the inputs, controls and output records. It makes no search calls.

```sh
uv run --no-sync python -m experiments.mechanism.pool_report "$ROOT" "$PIN" "$OUT"
```

The cost table charges the shared root sampler once to the continuous
bank. Each reset block reports only its own nested sampler calls.
Control four uses one more sampler call than the first block. The
root tickets in those two records must still match. Inspect within-view
standard deviations across three forecasts separately from the standard
deviation of hand means. Identify adverse cases by zero-based deal
index and pre-action turn.

## Preflight on the first and last volunteer

Before the panel freeze, use the two synthetic requests from the
[probe guide](ORDERED_PROBE.md) with the exact proposed binary.
Set the directory below to the folder containing its `pool.in` and
`pool.out`. Check the native observer fingerprints and legal menus
against the pinned API 16 bridge, including controls and nested counts.
A skip gives no clearance.

```sh
WIEZEN_POOL_SMOKE="$out" uv run --no-sync pytest -qs tests/test_pool_forecasts.py::test_native_pool_smoke
```
