# Does ordered bidding evidence help?

> **Archived experiment.** Run the historical Python commands below in a separate
> worktree at [dd74364](https://github.com/Peiffap/wiezen/tree/dd74364300041bbde4e4c45fc378e99e5093fc2b93cb64401e5088032adfb521).
> Keep the original engine and data revisions specified for each run.

This is a synthetic **development study** following the
[validation protocol](ORDERED_AUCTION_VALIDATION.md). The overnight
budget covers diagnostics. It cannot certify calibration, strength,
a recommendation for promotion or the high-clock gates.

## Freeze before inspecting results

Use the contracted Rust A at `486660e` and an instrumented build with
matched reference behavior. Record exact source, tree and executable
hashes, rules, flags and streams. A discounts recent and earlier bids
through private regret during bidding and uses hard constraints in play.
U uses legal proposals alone. B replaces the outer discount with ordered
action probabilities. Use every eligible observed action except the
observer's own. Each hypothetical actor gets the hand and public history
available at that event. Use four private worlds, nested width two, scale
two settlement points, 5% uniform mass and divide the sum of log factors
by the square root of the number of priced events. These settings are
provisional. Keep inner continuation behavior unchanged. No tuning.

All seeds below use the indicated high 16 bits and a disjoint low index.
Keep all cases out of future fit, selection and assessment. No saved user
games, legacy diagnostic seeds, validation or holdout data enter the study.

1. **Preflight** uses `d980`, four nonforced roots each from later and
   reopened bids, unjoined decisions, early play, voids and late play.
   Check legal replay, candidate-off agreement, common streams, own choices,
   bank support and complete work before scaling. Use two 32-world banks
   and eight fixed decision sweeps per stream. Keep separate.
2. **Natural** uses consecutive `d981` seeds starting at zero. Rust A
   acts privately at all four seats, 48 fixed sweeps per bid or unjoined
   choice and 12 per card. Exchanges use the shared fixed request policy.
   Independent teacher streams start at `d982` plus 256 times the deal
   index, then add the turn index. Retain every trajectory, including
   redeals, plus every action and legal menu. Begin with 32 deals and
   expand in batches to 128, then up to 512 as resources allow. Keep
   partial coverage explicit. This teacher approximates the reference
   at modest effort. Its behavior cannot stand in for people or deep
   play. Compare its recorded decisions with deeper private decisions.
3. **Structured stress** uses `d983`. Include empty history, passes,
   joined Vraag, previously passed actors, displaced Misérie, trump suit
   raises, unjoined choices, visible voids, exchanged and refused cards,
   open and simultaneous contracts and declarations. Use reproducible
   native fixtures or scripted legal prefixes, first eligible seeds in
   each block. These diagnose conditioning and cost only. A forced
   history gives no evidence about natural calibration or prevalence.

For natural deals select the first nonforced auction bid after at least
two public actions, the unjoined decision if any, and the first voluntary
play in each band of 0–15, 16–31 and 32+ previously played cards. Track
the first voluntary play after a public void separately. Retain complete
prior bids and exchanges. Deduplicate identical roots within a deal.
Report decision coverage and unavailable stages. Never filter on
settlement, error, posterior, selected action or disagreement.

## Measurements

- On two independent 128-world banks per observation use the same
  proposals for A, U and B within bank. Separate bank and likelihood
  streams. Predeclare a small repeat subset for fixed-bank likelihood
  sensitivity. Check zero information gives identical masses, own terms
  are skipped, menu and event order match replay and candidate log weights
  and ESS reconstruct. Compare aligned weights only on identical worlds.
- Generate predictions without truth. Join separate synthetic labels by
  fingerprint and actor after freezing the prefix. For remaining uncertain
  cards, report B minus A mean log probability of the true owner in nats
  (higher is better), and multiclass Brier loss as a sum over seats (lower
  is better). Report raw misses and common evaluation-only 0.1% mixing
  over feasible owners with 0.01% and 1% sensitivity. Never alter search
  weights. Exclude known, played and forced owners. Examine aces, partner
  trump counts, peak mass, ESS, low support and reliability. No inference
  from scripted accuracy. Distinguish partner ownership from trick count.
- Compare A and B at matched fixed sweeps with two selection seeds. Use
  two independent all-action reviews of the same view to price the frozen
  choices, including agreements. Start with a manageable 96 sweeps per
  selection and 512 per review on an ordered subset, reducing *coverage*
  before depth. Keep independent A and B reviewers separate where available.
  Report Q(B choice) minus Q(A choice) in acting-seat points across all
  outcomes, alongside flips, disagreement, visits and completed work.
  Neither reviewer observes actual hidden hands. A reviewer can favor
  its own model. Report disagreements and unstable signs. These are
  decision proxies. Conditional contract success, positive settlement,
  expected settlement and realized points differ.
- Aggregate cards within view, then repeats and views within deal and
  phase, then deals. Report eligible counts and 95% paired percentile
  intervals on whole deals (10,000 resamples, seed 20270103). Keep
  stages and cohorts separate. Sparse cells, dependent forecasts, one
  teacher and unconverged likelihoods limit interpretation. Keep runtime
  descriptive under load. Run serially at low priority after existing
  confirmations, stop for thermal warnings or app contention, and leave
  earlier speed and memory studies queued. Timing, full inner propagation,
  parameter fitting and independent confirmation require separate work.

### Teacher transfer check fixed before generation

Treat a play with one distinct evaluation representative as forced,
even if several cards are legal. Log both counts. Include the number of
forced steps, contractions, exchanges, completed games, redeals and
missing observations for each cohort. Measure a first void from cards
already played before the selected decision. Choose each stage on the
path as it occurs. Never substitute a later observation on the basis
of a forecast or score.

Subject to the overnight budget, generate **32 additional deals** using
the same Rust A with **192 bid and 48 card sweeps** on every voluntary
step. Use indices 0 through 31 with high bits `d984` and teacher streams
`d985`, using the same index and turn offsets as above. Report separately
as a sensitivity check of the source of the observations. These deals are
independent, so differences between cohorts combine sampling variation and
teacher effects. Neither teacher has been demonstrated to match a 60/10
second player.

### Additional joined partnership diagnostic

After inspecting the first 16 natural deals, freeze a separate joined-only
diagnostic on **subsequent** natural indices 16–511 and deeper indices
0–31. Keep all standing joined games, including losses. Select each
partner's own first voluntary turn, identified from the recorded Vraag
and Meegaan seats, whether or not either appears in the main stage sample.
Reuse a bank for identical observations. Keep existing stage definitions
and primary review selection unchanged. Record missing turns, total games,
opening lead and later trick position, role, number of earlier plays,
and availability of uncertain trumps. Report signed and absolute error
in expected remaining partner trumps by observer and lead status. Use
only public facts and that observer's private information for prediction.
Never select by estimated strength, realized trick count or result.

## Rechecking a saved snapshot

From the repository root run `uv run --no-sync python -m experiments.ordered_report "$STUDY"`
with the study directory containing `metrics.json`. This read-only check
uses the manifest of published batches, excluding incomplete jobs.
It checks native experiment identity, input and scored file digests,
matches each view, then recomputes the reported aggregates and intervals.
It does not rerun searches or verify independent provenance of the
manifest. Use the archived native logs to investigate an individual row.

The [bank protocol](ORDERED_PROBE.md) describes proposal rows.
The executable source for this experiment is `4c5d2fe`. Use the ignored
`ordered_teacher`, `ordered_bank` and `ordered_labels` tests in separate
single-worker processes. Archive the exact text inputs and new outputs.
Never feed labels to the predictor. Each batch keeps the selected panel,
complete teacher trajectories for natural samples, two forecasts per
view, separate sealed labels and a scored JSONL file. The report keeps
seeds as decimal strings, so neighboring deal IDs survive browser export.

## Reusable development runner

Run from the root with a dedicated environment, the native extension and
a separately built Rust test executable with feature `rl`. For the original
panel, build the executable from `4c5d2fe` and use the extension from
`486660e`. Record the exact source revision of the executable. Never
replace an active extension. The ignored test command in
[the probe guide](ORDERED_PROBE.md) builds the executable. To locate
it without starting the test, use `cargo test --locked --release --lib
--features rl --manifest-path rust/Cargo.toml --no-run` in its checkout.

Set `PROBE` to that executable and `SOURCE` to its full commit ID.
Reserve one worker and coordinate the sequential batches. Stop at
any completed command. The first three commands after initialization
can be used independently. A review needs a completed teacher cohort.

```sh
set -e
export RAYON_NUM_THREADS=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
study="$(mktemp -d)/study"
uv run --no-sync python -m experiments.ordered_study "$study" init "$PROBE" "$SOURCE"
uv run --no-sync python -m experiments.ordered_study "$study" panel preflight
uv run --no-sync python -m experiments.ordered_study "$study" panel natural --count 8
uv run --no-sync python -m experiments.ordered_study "$study" panel deeper --count 8
uv run --no-sync python -m experiments.ordered_study "$study" panel stress
uv run --no-sync python -m experiments.ordered_study "$study" review natural
uv run --no-sync python -m experiments.ordered_report "$study"
uv run --no-sync python -m experiments.ordered_leads "$study"
```

Open `index.html` in the output directory. The report includes only
completed batches. Extend a cohort with a disjoint `--start` and `--count`.
One review block takes the first four remaining later bids and the first
two remaining unjoined, early, middle and late choices each, subject to
availability. Increase `--blocks` to multiply those limits. No sampling
on disagreement or value. Every chosen root gets both selections at 96
sweeps and both reviewers at 512, twice each on separate streams. The
reviewer seeds match across models and differ from the selection seeds.

The runner pins executable and bridge hashes and the harness revision.
Keep a clean checkout and use a new directory when any identity changes.
It never appends native rows. A file named `pause` in the study directory
blocks subsequent native launches. Preserve failed folders separately
and restart in a fresh directory after investigating. Development only,
with no policy fitting or live play. All decisions and trajectories run
in Rust. Python supplies the frozen inputs and checks completed records.

## Depth at a comparable amount of work

Use a separate output directory for the bidder-relative probe at
`775b6f9`. Both arms use that one build. The natural and deeper review
directories from the first study provide fixed roots and independent
all-action reviewers. Keep their original identities and report each
reviewer separately. In particular, the second reviewer in the initial
study prices actions using the older, table-relative model.

```sh
depth="$(mktemp -d)/depth"
uv run --no-sync python -m experiments.ordered_study "$depth" init "$V2_PROBE" "$V2_SOURCE"
uv run --no-sync python -m experiments.ordered_study "$depth" controls "$study"
uv run --no-sync python -m experiments.ordered_study "$depth" depth "$study/price-natural-000"
```

The control step requires the reference preflight. It compares all 48
Rust A outputs and checks four zero-evidence openings. The depth command
takes a completed paired review directory, checks its native inputs and
outputs, and issues only fixed-work requests. Repeat for disjoint panels.
The runner writes `report.md` and `summary.json` in the depth directory.

For each selected view, use independent 96-sweep cost pilots with 4 or
16 worlds per earlier action and constant invitation width 2. Freeze the
16-world request at round(96 × visits at 4 / visits at 16), bounded to
2–192 sweeps. This schedules whole searches from recorded total work.
Rust owns every allocation within each search. Use two new streams per
arm, plus the 16-world baseline at 96 sweeps. Never retry because of
achieved cost. Compare visits including pricing and show matched subsets
within 5% and 10% of target. Report the two-repeat within-view variance
and resample whole deals. More visits need not translate to proportionally
more time. No equal-clock claims.

The owner checks use separate proposal banks at the allocated sweep
counts. Verify the common prefix of proposal fingerprints, then join
separate replay labels. They measure predictive accuracy on these
synthetic views. The winning action's final-stage ESS comes from the
actual selection. The two estimates can move in different directions.
Reviewer labels never enter the pilot, selection or forecast requests.
Never use these development diagnostics for fitting or promotion.

## Which alternatives consume historical pricing work?

Use the Rust test-only price counter at `0e5dc54` from the
[ordered probe guide](ORDERED_PROBE.md). Keep this diagnostic separate
from the depth study above. Only the frozen prefixes carry over. Supply
the first complete review block for each cohort, with at least four later
bids and two each for unjoined, early, middle and late. Use the stress
panel from this same study and the six fixed strong synthetic controls
plus the first four unrestricted ordinary controls for the actor probe.

Run serially with one worker in a fixed-work slot. Set `PRICE_PROBE` to
the test executable and `NATURAL`, `DEEPER` and `STRESS` to the respective
source directories containing panel.jsonl. The output path must be new.

```sh
export RAYON_NUM_THREADS=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
audit="$(mktemp -d)/prices"
uv run --no-sync python -m experiments.ordered_study "$audit" init "$PRICE_PROBE" "$(git rev-parse 0e5dc54)"
uv run --no-sync python -m experiments.ordered_study.costs "$audit" actor
uv run --no-sync python -m experiments.ordered_study.costs "$audit" stress --source "$STRESS"
uv run --no-sync python -m experiments.ordered_study.costs "$audit" natural --source "$NATURAL"
uv run --no-sync python -m experiments.ordered_study.costs "$audit" deeper --source "$DEEPER"
for proof in cut share both
do
  uv run --no-sync python -m experiments.ordered_study.cost_report "$audit" "$proof"
done
```

Per panel compare the uninstrumented result with the full meter, then
the missing-trump proof, all-loss sharing and both together. The reader
checks ordered tickets, prices and probability mass and reconciles each
decision's saved visits. It rejects a changed response, an unproved
saving or an increase in visits. Displaced Misérie and strong Solo
controls use two independent 32-proposal banks each. The actor probe
uses four independent streams at both depths on each holding. Both
control panels lack a whole search denominator. Only the natural and
deeper panels price the complete search, using 96 paired sweeps at each
depth with a constant nested width of two. The reports show pooled shares
with intervals from 10,000 paired whole-deal resamples. Visits measure
work. Elapsed savings require a separate quiet-host comparison.
