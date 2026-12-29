# Matched hidden worlds

> Run the archived `experiments.mechanism` commands from [c8109b6](https://github.com/Peiffap/wiezen/tree/c8109b655a5da4181d1bd7c56c48cbac41c7e41f6cc8a9c8d92650ce2edbf5d2/experiments).

The [decision protocol](ORDERED_MECHANISM.md) and engine-side
[experiment](EVIDENCE_MECHANISM.md) set the interpretation. Only the
native ignored tests sample hands, choose actions, price bids and play
continuations. Python freezes requests, records complete output, selects
public views by predeclared eligibility and audits the results.
This is isolated synthetic development work. Never pass a replay or a
user deal to these commands.

## Exposure and order

Use the first four dc00 observer indices with four dc01 redraws each for
the work and exposure gate only. No use of pilot settlements, choices or
proper scores to size or select the next panel. Freeze a disjoint series
starting at observer index 256 for ordinary measurement. Draws per
observer occupy the low byte. Three trajectories per deal use 192 or
12 private A sweeps at effort four or uniformly legal public bidding.
Exchange and cards use common A, 12 sweeps for voluntary play.
Teacher streams dc02 and dc03 reserve 256 steps per redraw.
Keep the first voluntary later bid, voluntary unjoined choice, first
voluntary play and first voluntary play after any public void. The
last two observations may coincide and share one measurement.

The forecast uses 128 common proposals on dc0b and dc0c. Use dc08 for
the cost pilot and dc09 and dc0a for the selections. A gets 96 sweeps.
V2 gets the nearest integer to 96 times A visits divided by v2 visits
in the pilot, minimum two. Count all evidence visits. Reuse identical
streams within observer and turn across hidden holdings and teachers.
Seal all decisions before using fixed outer holdings. No elapsed speed
claim. The native test executable, rather than a local app extension,
determines both policies.

Draw two further legal completions dc0d and dc0e of each view.
Use two common dc04 and dc05 continuation streams of 16 sweeps each.
Evaluate each draw's preferred action on its other stream against
the other draw's action chosen on the first stream. Repeat both ways.
Report switches across draws, within-draw switches and transferred
point loss, including negative values. Flag a sensitivity subset when
a cross-draw choice differs and the average cross-stream transfer loss
is positive. It is an imperfect indicator, independent of either
candidate's action and the actual-deal evaluation.

Use dc06 and dc07 for actual-deal evaluation with 32 full-menu sweeps
each. Hold the original hands fixed, redraw private information inside
the native continuations and compare both committed actions on both
streams. Preserve both agreements and losses. This is diagnostic
counterfactual settlement under a bounded continuation policy.

## Launch

Use the engine study's release test build with feature rl, plus an
isolated project environment and a matching API 16 extension. Record
the exact source and sha256 externally. Use a single agreed slot.

```sh
export RAYON_NUM_THREADS=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
study="$(mktemp -d)/ordinary"
uv run --no-sync python -m experiments.mechanism "$study" init "$PROBE" "$REVISION" "$SHA"
nice -n 15 uv run --no-sync python -m experiments.mechanism "$study" run pilot --start 0 --count 4 --worlds 4
```

Add `--teacher-only` for a staged exit. Repeating the same command
without the flag uses only verified prior stages. A `pause` file in the
study directory blocks the next native stage. An incomplete native
stage cannot be used. Keep the executable immutable. Do not mix builds
or use the pilot as assessment data.

## Check information before assuming the stronger generator provides it

Use the later-bid views for each generator separately. Hold out each
hidden redraw. Within the observer, forecast each other seat's original
turned-suit count and high-card points as an average over the other
redraws. Compare with the same estimate from redraws sharing the exact
prefix. Report squared-error reduction averaged across the three other
seats. Require both a matching donor and a different prefix. Report
eligible counts. Sampling a small matched subset can make errors worse
even with a useful signal. This empirical diagnostic is independent of
the candidate's likelihood model. Also report paired differences between
generators in owner log score and Brier gain and in count ranked
probability scores over common eligible draws.

For the conditional value check, use a stricter context matching the
legal menu, actor, observed physical constraints, public roles and game
stage. Hold out one redraw, predict the differences from the final legal
action using other redraws on one continuation stream and score them on
the omitted redraw's second stream. Swap streams and average. Compare
using all context matches with also requiring the same ordered prefix.
Positive squared-error reduction means the prefix helped predict relative
action values. This statistic is distinct from realized point gain.
A lack of repeated compatible contexts leaves the test unresolved.

## If public-only bidding changes opportunity

Keep uniformly legal bidding and common eligible comparisons as planned.
Report the contract distribution. Flag a material change in coverage if
the fraction reaching a stage differs by at least 10 percentage points
between the stronger and uniform policies or if contract total variation
exceeds 0.20. As a separate diagnostic in that case, keep auction-time
forecasts and every observed hand intact. Within the same generator,
observer, menu and physical constraints, pair each view's count forecasts
with each *other* redraw's native count outcomes. Average those mismatched
losses then compare with aligned losses. This preserves the empirical
ordered-bid distribution within the stratum. Do not mix held-out labels
into generation, do not treat mismatched labels as observations of play
and do not silently exclude sparse strata. Report the number of views
with distinct prefixes and alternate donors, along with missing support.

### Zero-work amendment before outcome evaluation

In the disjoint pilot cost pass, two of 101 views had zero reference
tree visits and nonzero v2 pricing visits. Retain all such positions,
use 96 sweeps for both where either pilot cost is zero, count them
separately and omit them from ratio-matched subsets. Also omit realized
zero-denominator positions from the matched subsets. Preserve every
visit in aggregate work accounting. This amendment preceded any pilot
choice comparison or settlement evaluation.

Use the assessment reporter only after completing all prespecified
batches. It rejects the pilot and verifies complete file digests.

```sh
nice -n 15 uv run --no-sync python -m experiments.mechanism.report "$study" "$study"/assessment-*
```

A fixed search can visit zero tree nodes when payout is already determined
by the immediate move. A zero visit count does not mean zero computation.
A timed shortcut can also bypass the weighting stage entirely. Avoid
inferring a real-time penalty from those fixed-sweep rows.

Refresh the local progress page with an explicit observed state and note.
It reads only stage markers, input counts and the build identity.

```sh
uv run --no-sync python -m experiments.mechanism.progress "$study" "In progress" "Pilot in progress"
```

## Frozen ordinary assessment

Before scoring, reserve observer indices 256–271 and exactly eight
redraws each for 384 trajectories, assuming the pilot projects less than
three hours of serial work. Separate into batches to share the host.
If interrupted, report incomplete coverage. Keep the third bidder as
observer throughout. This holds initial auction position constant and
limits transfer to other seats. Do not mix the pilot or any structured
controls into these four batches.

```sh
for i in 0 1 2 3
do
  nice -n 15 uv run --no-sync python -m experiments.mechanism "$study" run "assessment-0$i" \
      --start "$((256+4*i))" --count 4 --worlds 8 || break
done
```

Use the feasibility reader after the pilot to validate complete raw
files without printing outcome effects. It reports elapsed time for
scheduling only. The projection scales total observed native stage
durations by eight, excluding build time, pauses and Python reporting.

```sh
uv run --no-sync python -m experiments.mechanism.gate "$study"
```

The same report command writes a standalone `decisions.html`. It
requires all 384 prespecified trajectories in order and verifies
the sealed file hashes. Open the saved file locally. Select bidding
or play, the stage and the generator. Case filters only affect the
table and its JSON export. The chart and estimates retain the full
stage. Select a case for the two actor choices and both independent
continuation estimates for every legal option. Rows omit hidden
holdings and generator seeds. The case ID joins back to the original
synthetic records. Prices are offline diagnostics only.

For the interface regression, run `node --test tests/mechanism_dashboard.mjs`.

To check the exported cases against the complete saved page, run

```sh
WIEZEN_DECISIONS_HTML="$study/decisions.html" node --test tests/mechanism_dashboard.mjs
```

This replays every stage and generator filter, checks both repetitions
of each selection and review, reconciles overlapping views by case ID
and compares each exported row with the embedded source record.
