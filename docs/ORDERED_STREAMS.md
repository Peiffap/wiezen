# Does sharing random draws across deals distort bid evidence?

This is a separate, test-only stream experiment. Keep the
[matched-hand assessment](ORDERED_MECHANISM.md), its executable and
the reference frozen. The engine session owns the Rust control and
benchmarking owns the independent comparison. Archive the experiment
in Git and remove the switch after deciding whether to adopt the change.

## Hypothesis

An ordered likelihood currently draws a small common set of simulated
opponents for a historical bidder. Every proposed hand uses the same
random event stream. A lucky price shift could then persist across
all proposals in a decision, even into fresh confirmation. Conversely,
common randomness may cancel noise between similar hands. Giving each
proposal an independent price stream can increase the variation of
relative weights and lose that benefit.

These are noisy prices passed through a nonlinear choice rule, multiplied
over events, tempered and self-normalized. Averaging over scorer streams
need not yield the policy evaluated with exact prices. See
[Rainforth et al., On Nesting Monte Carlo Estimators](https://proceedings.mlr.press/v80/rainforth18a.html).
This experiment changes only the coupling of likelihood draws. Check
both forecast drift and variation. Lower variation on its own cannot
establish calibration, accuracy or safety.

## Freeze before computing

Compare the existing bidder-relative ordered outer policy with the same
policy using one likelihood stream per accepted proposal. Use four worlds
and width two, scale two, 5% uniform mixture, square-root event count
tempering, and no private evidence updates. Use the existing Rust A arm
as a control. Preserve the observed ordered prefix, all legal options,
actor-relative seating, own-action omission, forced handling, conditioning
on public facts and known-deal bypass. No clipping or fitted parameters.

- A likelihood replicate seed belongs to one observer view and repeat.
  Share it across arms on that view. It must differ from the deal,
  proposal, search and review seeds. Give each independent likelihood
  repeat a new seed, holding the bank or search seed fixed to isolate
  scorer variation. Also repeat with independent bank and search seeds.
- Number accepted proposals from zero. The first uses the shared stream.
  Ordinal i counts complete proposals presented to the outer scorer.
  Drawing several tickets to obtain one legal deal consumes one ordinal.
  A repeated legal deal is still a new proposal. Never number by actor,
  shortlist, bid, card, private effort, price calls or distinct hands.
- In the fixed serial decision driver each complete sweep consumes one
  outer proposal. If k sweeps were screened, confirmation starts with k
  regardless of how many bids survived. An interrupted or incomplete
  diagnostic is invalid. No ambiguous stream resumption.
- For ordinal i, XOR the replicate seed with the wrapping product of
  i shifted left 32 bits and the existing odd event multiplier. Then
  apply the unchanged event seed rule using absolute event index j,
  including earlier own actions. Distinct indices below 2³² have distinct
  low 32 bits in the multiplied event term. For fixed j, distinct i
  below 2³² have distinct high halves. This prevents accidental reuse
  within a replicate. Different seeds do not prove independent samples.
- Keep one weight and one deal for all candidates in a sweep. Preserve
  the search, proposal, alias and continuation streams. Price streams
  never use a holding, contract, sampled truth, outcome or later action.
  Keep the original bank and ordinary caller defaults unchanged.

## Guard checks

Check ordinal zero and the shared control against the original output.
Verify rejection, duplicate deals, cyclic relabelling, screening and odd
and even confirmation boundaries. Compare proposal identities, actor
views and common search streams through every shared prefix. Pricing
must not affect the legal proposal generator. Raw action outcomes at
a fixed effort on common proposals must match up to any actual change
in the searched menu. Empty histories, only own evidence, fixed outer
deals, forced decisions and a separate unit-weight control give no
new signal. A single legal historical action has probability one.
Keep normalization unchanged even where its count affects tempering.
In an informative case require at least one changed price after the
first proposal. If any identity or control fails, stop the comparison.

## Analysis

Exclude dc00–dc1f and all held-out data. Freeze the panel, budget,
build, independent streams and inclusion rules before any scoring.
Keep ordinary benign positions and rare diagnostic fixtures separate.
Include both bid and play. Never screen on a change in choice or a
candidate-favorable result. The previously identified Misérie reversal
is a selected stress case and cannot estimate frequency.

1. For fixed legal banks, report mean log score and Brier score of
   uncertain true card owners, count distributions for original trumps
   and strength, raw zero support, smoothing sensitivity, effective
   sample size, largest normalized weight, and total variation between
   likelihood repeats. Use the [development scoring convention](ORDERED_DEVELOPMENT.md).
   Report the direction of changes even when variation falls.
2. For decisions, separate fresh confirmation ESS, between-repeat
   paired-gap spread, screening and confirmation errors for fixed pairs
   versus independent all-action reviews, repeat choices, point changes,
   worst losses and leave-one-deal-out sensitivity. Keep decisions with
   no confirmation separate. Report the overlap for each comparison.
   A gap between estimates based on different prefixes is unpaired.
3. Charge actual total and historical visits, samples, fit of the work
   match and any failed rows. Report equal sweeps and the predeclared
   work-matched analysis separately. Use whole-deal intervals with all
   repeats, controls and rotations together. Separate selection noise,
   systematic shift, scoring accuracy and the resulting seat value.
   A reduction in tree visits cannot support a speed claim.

A weaker score, greater instability, worsening adverse tail, material
loss of support or systematic work imbalance argues against switching.
This is a mechanism test. No policy change or strength inference follows
without independent evidence under the reference evaluation rules.

## Reproduction on synthetic inputs

Build the Rust release test executable with feature rl and one worker
in a coordinated slot. Set TEST to that executable. Keep the two outputs
separate. Use the same CLI input and the same executable for both.
Record the exact test name, Git revision, executable SHA-256, inputs
and output digests with every run. Arm B means the shared v2 model in
`ordered_bank` and the proposal stream control in `ordered_streams`.
An output without its command identity is ambiguous and must be excluded.

```sh
export RAYON_NUM_THREADS=1
dir="$(mktemp -d)"
export WIEZEN_ORDERED_INPUT="$dir/cases"
cat > "$WIEZEN_ORDERED_INPUT" <<'CASES'
0 53 outer 8 301 401 4 2 2 0.05 0.5
0 53 outer 8 301 402 4 2 2 0.05 0.5
0 53 paired 17 501 401 4 2 2 0.05 0.5 B select 4 0 0
0 53 paired 17 501 402 4 2 2 0.05 0.5 B select 4 0 0
0 53,54,52,52 paired 4 502 403 4 2 2 0.05 0.5 B review 4 0 0
CASES
for test in ordered_bank ordered_streams
do
  export WIEZEN_ORDERED_OUTPUT="$dir/$test.out"
  nice -n 10 "$TEST" --ignored --exact "table::ordered_probe::$test" --test-threads=1 || exit 1
done
```

These rows check wiring only. See the [ordered probe](ORDERED_PROBE.md)
for field definitions. The new driver accepts outer or fixed proposal
banks and sweep or paired decisions. Use zero inner settings. Keep the
reference, unit and constant-weight controls separate. Each invocation
creates a fresh output. Only use complete files from successful runs.
The actor-view digest on each event and world digest on each proposal
must match between arms. The historical visit counts can differ as the
price estimates use different sampled hands.
