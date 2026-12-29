# Validating ordered auction evidence

**Design, 28 December 2026. No candidate is accepted or scheduled.** Can a
later bidder or card player predict unseen hands better from all earlier
public bids, and does that improve the acting seat's expected points at the
same clock? Report prediction, decisions and cost separately.

Use the new full-rollout reference with completed-trick rank grouping
throughout search. Pin its reviewed revision and native digest before
generation. Freeze rules, toolchain, flags, harness, menu order, tie breaks,
grouping, private effort and random streams. Require candidate-off parity on
identical fixed work. Every simulation runs in Rust. Keep diagnostics offline,
synthetic and anonymous. Store no personal histories. A pilot at 16 or 64
draws can debug the collector but cannot validate the policy.

## What needs independent evidence

Keep a ledger per estimated quantity with units, conditioning information,
data and code digests, independent deals and streams, attempted and effective
samples, uncertainty, convergence checks, downstream effect and decision.
Record rejected settings too. Changes to the teacher, compute allocation,
normalization or fallback reopen the affected checks.

| Component | Starting hypothesis to test |
|---|---|
| Reference A | At `d871221`, historical bidding discounts each other seat's regret with four private draws, log penalty −min(regret / 2, 4), averaged across events. Play uses hard constraints. Verify these details again on the pinned contracted A. |
| Candidate B | Prototype [7068a94](https://github.com/Peiffap/wiezen/commit/7068a940c0a0e1a66f5c7825229cd9d332034c1b9b5d607ce518cd970ca4a274) prices every legal bid from that bidder's then-hand and public prefix. For menu size K, p = 0.95 softmax(seat points / 2) + 0.05 / K per action. Acceptance competes with zero for declining. |
| Accumulation | Sum observed log probabilities over m eligible events and divide by √m before exponentiation. Empty history gives weight one. Test the scale, uniform mixture, dependence between repeated bids, long histories and changes in menu size. |
| Sample budgets | Prototype uses four worlds per event at the root and one inside replies. Vraag follow-up width is ceil(√worlds). The same event seed across hypotheses induces correlation. Measure bias, dispersion and cost of the whole estimator, including nonlinear transformation, normalization, pruning and adaptive effort. |
| Controls | U gives unit likelihood to legal proposals. Compare B against A and U, final standing group only, outer weighting only and full propagation. Replace A's discount in B. Hold voluntary card evidence identical across arms. No hand-coded bid bonuses. |

### Why the old table cannot set the new probabilities

The archived teacher script (SHA-256
`81507d2a8d6f025405d28530d19dd606347188656430dc254727612dd4e67356`)
and [collector committed with the table](https://github.com/Peiffap/wiezen/blob/13684a89139016478b651ffbb6b37451269f149157ec423520f963c80740d8e6/rust/src/rl/positions.rs#L390) describe
8,192 deals from seeds `(57 << 56) + i`, using the bounded private policy
with eight bidding worlds and grouping off. It logged nonforced decisions
outside exchange. The archived choices file has SHA-256
`1cd1ba094789f9a686edbaecc18d84207d89f6fb8f3c8fc9604df803151838fc`.
With the [archival command](EXPERIMENTS.md#opponent-inference-from-the-public-record) at `d871221`, running `python -m experiments.fit_beliefs choices.txt` on that input
reproduced [likelihoods.rs](../rust/src/likelihoods.rs) byte for byte
(SHA-256 `2f3823ece741e18eccc070444f8e6c4e2ffd3e08b8ba59ee284df5720eeeb5bc`).
This checks the fit, without asserting a binary identity for the collector.

Among 44,629 bidding or alone rows there were 5,545 Vraag, 526 Meegaan,
1,139 Piccolo, 63/10/0/0 Abondance 9–12, zero closed Misérie,
428 open Misérie and zero Solo or Solo slim selections. There were
164,583 play rows. These are counts of selected actions. The denominators
for calibration are opportunities on independent deals.

The [archived fitter](https://github.com/Peiffap/wiezen/blob/d871221ee2ff131652a3a03b2f8fc02acccf6fe3379dd83ef7eb34d76c4992ad/experiments/fit_beliefs.py) shrinks ratios with 16 added
counts, rounds logs to hundredths and borrows half a related profile for
unobserved groups. [Belief](../rust/src/belief.rs) tempers accumulated
rank evidence again. Exclude these fitted values and borrowed defaults from
the new reference. Natural play measures prevalence and average harm but
can entirely miss a costly rare alternative. Enrichment tests that risk
conditional on a competitive opportunity and changes its frequency.

### Repeatability before the reference change

The coordinator's release probe at `7068a94` evaluated 384 synthetic
hands per situation, 16 seeds per hand at each effort. The two summaries
below were independently recomputed from all 49,152 rows. Each hand
contributes one mean probability and one mean absolute difference over its
120 unordered pairs of seeds. Intervals for differences resample whole
hands 10,000 times within situation (NumPy default_rng seeded by action ID,
percentiles 2.5 and 97.5).

| Worlds | Nested width | Mean Vraag | Absolute gap, pp [95%] | Mean Meegaan | Absolute gap, pp [95%] |
|---:|---:|---:|---:|---:|---:|
| 1 | 1 | 37.21% | 33.70 [32.89, 34.46] | 16.28% | 24.71 [23.57, 25.82] |
| 4 | 2 | 39.81% | 19.97 [19.47, 20.46] | 9.82% | 11.21 [10.46, 11.97] |
| 16 | 4 | 45.22% | 9.72 [9.36, 10.09] | 7.82% | 5.07 [4.63, 5.53] |
| 32 | 6 | 48.36% | 6.06 [5.76, 6.37] | 8.04% | 3.51 [3.21, 3.83] |

No observed choices or payouts were used as targets here. The opening
mean shifted by 11.15 percentage points as effort increased. Both sampling
noise and the nested policy changed. This measures repeatability only.
Neither 32 worlds nor the scripted invitation supplies calibration truth.

To reproduce in a disposable copy of `7068a94`, append this test to
`rust/src/table/positions.rs` and run the command below. Keep its seeds
out of every subsequent panel. The historical test took 202.66 seconds
excluding compilation. Host load was uncontrolled.

```rust
#[test]
fn likelihood_repeatability() {
    for (j, target) in [(0u64, 53usize), (1, 54)] {
        let start = (0xef61 + 10 * j) << 48;
        let mut n = 0u64;
        for seed in start..start + 4096 {
            let mut g = Game::deal(seed);
            if g.declaration.is_some() { continue; }
            if j == 1 { g.step(53).unwrap(); }
            let p = g.actor().unwrap();
            for rep in 0..16 {
                let key = ((0xef62 + 10 * j) << 48) + n * 16 + rep;
                for draws in [1, 4, 16, 32] {
                    let mut b = Bidder::sample(
                        p, g.hands[p as usize], g.auction, g.declaration, key, draws
                    ).unwrap();
                    let menu = b.probabilities(g.auction).unwrap();
                    assert!((menu.iter().map(|x| x.1).sum::<f64>() - 1.).abs() < 1e-10);
                    let prob = menu.iter().find(|x| bid_id(x.0) == target).unwrap().1;
                    println!("repeat {target} {n} {rep} {draws} {prob}");
                }
            }
            n += 1;
            if n == 384 { break; }
        }
        assert_eq!(n, 384);
    }
}
```

```sh
RAYON_NUM_THREADS=1 cargo test --locked --manifest-path rust/Cargo.toml --features rl --release --lib likelihood_repeatability -- --nocapture --test-threads=1
```

### What moved on a fixed bank of legal hands?

A second diagnostic at the same revision scripted Vraag, Meegaan, Pass,
Pass with dealer 3. Seat 0 was about to lead. Each of 24 asker hands had
64 fixed legal worlds. For each of four independent repeats, share a
stream per event across worlds. Weight only the join and two passes.
Normalize the product of their probabilities raised to the indicated
power. The unweighted partner held 2.986 trumps on average.

| Private worlds | Power | Extra partner trumps | ESS of 64 | Total variation |
|---:|---:|---:|---:|---:|
| 1 | 1/√3 | +0.078 | 17.2 | 69.6% |
| 4 | 1/√3 | +0.315 | 34.7 | 41.2% |
| 32 | 1/√3 | +0.432 | 46.1 | 14.0% |
| 32 | 1/3 | +0.240 | 57.0 | 8.4% |
| 32 | 1 | +0.767 | 27.9 | 22.4% |

Total variation is half the sum of absolute differences between normalized
weights on the **same** worlds. Average all six seed pairs within hand,
then average hands. At four worlds and power 1/√3 the 95% interval was
39.5–43.1%, resampling 24 whole hands 10,000 times with NumPy seed 9987.
Changing only the power can more than triple the inferred shift. No
observed join validates these estimates. Exclude both pilots from tuning.

For replication take the first 24 deals without a declaration using
`Game::deal_at` from `0xefa1 << 48`. For zero-based hand n, draw 64
successive `Game::sample` worlds with StdRng seed `(0xefa2 << 48) + n`.
Use ordered.rs event indices 1–3 with seed `(0xefa3 << 48) + 4*n + repeat`
and the private bidder above at each pre-action prefix.

## Separation and convergence

Reserve disjoint deal sets before scoring. Check IDs, canonical deal hashes
and observation hashes against training, previous experiments, diagnostic
fixtures, reserved matches and sealed sets without opening their labels.
Give each base deal, rotation, intervention and suffix the same split.
Publish the generation code, stopping rules, seed namespaces, manifest
hashes and exclusions. Separate streams for deals, teacher actions, proposal
banks, evidence, selection, pricing, continuations and resampling. Share
only intentional common random numbers between arms. Log keys by event,
observer, hypothesis, action and replicate. Never let a likelihood call
advance the search RNG. Seal synthetic truth outside the predictor.

The following sizes are planning targets. Set final sizes using disjoint
development variance, eligible rates and compute measurements. A shortfall
leaves a question open.

| Stage | Independent natural deals | Use |
|---|---:|---|
| Fit | 4,096 | Estimate menu probabilities and uncertainty, set effort and tolerances |
| Selection | 2,048 | Compare frozen alternatives, choose one configuration and lock it |
| Assessment | 4,096 | Evaluate once on unseen deals and report failures |
| Confirmation | 4,096 | Repeat the identical analysis on fresh locked deals, report separately |

Before assessment publish one immutable configuration per arm, endpoints,
precision and noninferiority margins, analysis code and planned sample
sizes. Keep confirmation sealed until assessment is signed off. A changed
parameter or policy starts a fresh assessment and confirmation. No reuse
of either panel for development or promotion.

Preflight and fit may change the design. Selection can choose among
registered finalists and determine assessment size from precision and
coverage. It cannot change a finalist. Lock natural stage weights from
fit, specify allocation to rare targets, and set the least acceptable
gain, maximum harm and timeouts before selection. During assessment or
confirmation monitor counts and integrity only. A failed gate stops
advancement. Leave unopened confirmation deals sealed. Any inspected
panel is spent even if the run fails.

### Distinguish effort from policy

1. On a disjoint convergence panel, fix the actor model, nested width,
   downstream private effort, menu including Pass, pruning, tie handling
   and information boundaries. Across 256 hands, price the entire menu
   with 64, 256 and 1,024 private worlds, eight independent repeats at
   each effort. Use matched prefixes within a repeat and independent
   streams for the reference prices. Report signed within-hand mean drift,
   within-hand dispersion, seed-pair gaps, rank flips, rare-action tails
   and between-hand variation. Repeat on the production width schedule
   and vary width alone. A narrower interval with a changing mean is
   insufficient evidence of convergence.
2. Check against the **contracted full-rollout reference** separately.
   A private bidder prices a limited continuation. On 128 new roots per
   phase, compare every legal bid and each card representative at 128,
   512 and 2,048 matched outer sweeps, two independent repeats per level.
   Freeze inner effort first, then increase it on a stratified subset.
   Include reopened auctions, join, accept/decline and late plays. Compare
   probabilities, point gaps, effective support, shortlist omissions and
   the cost of each omission. Repeat near-ties on independent streams
   under a preset cap and keep the original estimates. Never certify the
   deepest row by assumption.
3. Before releasing labels set tolerances from the smallest consequential
   seat-point loss, acceptable probability error and compute budget.
   Require uncertainty bounds on drift across the final two levels and
   on independent repeat noise to fit those tolerances, overall and for
   consequential strata. Increase effort on development only or retain
   unresolved labels with uncertainty. A high-clock comparison below checks
   transfer to the actual bounded policy.
4. Fit to **observed teacher choices** from independently generated legal
   trajectories. Use out-of-fold predictions by deal within fit. Do not
   define the teacher with the softmax being fitted. Use contracted A
   throughout, with a predeclared converged private policy for bulk histories.
   Replay sampled actor views under the full reference and compare their
   choice distributions, including later bids and play. Report policy
   mismatch by stratum. A proxy failing transfer cannot establish calibration
   for A. Neither teacher describes human bidders.

### Natural, rare and constructed panels

Generate uninterrupted natural trajectories with the frozen teacher.
Retain all deals including redeals. Score all eligible earlier auction
events for choice calibration. For downstream prediction sample the first
nonforced bid after at least two public actions including another seat,
the first voluntary play, and the first voluntary play after 32 cards.
Report unjoined decisions, repeated bidders, later raises and first public
void separately. Preserve missing stages and denominators. Score the
teacher's recorded action even when both search arms choose differently.

For each split independently enrich for **competitive** Abondance at each
target, closed and open Misérie, Solo, Solo slim, Piccolo matches, joins
and overcalls of declarations. Target 128 independent eligible deals per
family or target. Predeclare hand filters, opportunity strata and a finite
scan cap from development rates. Use a separate blind all-action screen
to retain near-leaders by a frozen point margin, plus a random sample of
eligible rejects. Keep screening streams out of labels. Record scanned,
legal, screened, retained, chosen, standing and made counts. Report error
given opportunity, missed profitable bids, false promotions, regret tails
and worst-deal sensitivity. Never pool these with natural frequencies.
Sparse cells remain unresolved. Even zero failures on 128 independent
deals leaves a one-sided 95% upper risk of about 2.3%.

Use fresh paired legal fixtures for mechanism checks. The native Game
must accept each prefix. Match original deal, observer, available cards,
hard constraints and continuation streams. Keep an ordered history digest
separate. Record unavoidable role differences. With dealer 3, start at
seat 0 and advance clockwise.

- Compare Vraag, Meegaan, Pass, Pass with Pass, Vraag, Pass, Pass, Meegaan.
  The asking and joining seats exchange roles. Check the reopened bid and
  defender 2 after common cards by 0 and 1.
- Compare Vraag, Meegaan, Piccolo with Pass, Pass, Piccolo before seat 3
  acts. Separately compare closed Misérie versus Pass before the same
  Abondance 11. Continue both through passes and identical legal plays.
  Earlier voluntary bids still count after displacement.
- Test a void before and after failing to follow suit, exchange and refusal,
  simultaneous contracts, compulsory declarations and overcalls. Undo
  swaps and add back played cards to price earlier bids. Reveal open hands
  only at the first lead and keep compulsory partners anonymous until known.

Hold a historical actor's view fixed and vary hidden opponents and the
future suffix. Require identical menu probabilities on fixed streams.
Rotate seats, vary cache order, and compare cached and uncached results.
Keep the observer's own bids in public state but omit their likelihoods.
Perturb only that scorer and require unchanged weights. Repeat for each
simulated actor. Include each other voluntary event exactly once. Forced
facts constrain every sample. Empty or constant evidence must reproduce
U exactly, including value bits, draws and choices. A fixed outer deal
has unit weight. Inner actors still redraw privately. No recursive evidence
search, truth in advice, invalid prefixes or silent fallback.

## Fit, selection and independent checks

**1. Identify parameter interactions.** Cache per-action prices and menu
IDs for the same fit hands, with independent repeats at every effort.
Apply candidate transforms offline to the same prices. Start with scales
1, 2 and 4 seat points, mixtures 0, 0.01, 0.05 and 0.10, and divisors
m^a with a = 0, 0.5 or 1. Include unit weights. Cross these with root
worlds 1/4/16/32, inner worlds 1/4 and both fixed and coupled Vraag
widths on a balanced fit subset. Cross outer draw count with likelihood
effort at fixed work and at fixed cost. Test repeated seats, prefix
length, menu size and overcalls. Compare shared event seeds to independent
seed replicates. Inspect changes in decisions after shortlist confirmation,
including Pass. Never multiply a reused event twice.

Use held-out fit folds to narrow to a predeclared small set, then run
end-to-end selection on fresh deals. Reject broken controls, unstable
weights, unacceptable rare losses or missed deadlines first. Among
survivors minimize paired regret subject to predictive and cost limits,
preferring lower cost within the predefined indifference margin. Preserve
A when uncertainty cannot separate the choices. Report sensitivity to
nearby settings. No assessment-driven change to the grid or margin.

**2. Score predictions before joining truth.** For each observation draw
two independent banks of 128 legal worlds, shared across arms within
bank. Compare larger banks on development until precision is adequate.
Verify proposal digests, correct for proposal probability once, normalize
in log space and never inject truth. Retain event probabilities, included
or skipped reasons, log contributions and work by observer and stage.
For observed choices use full-menu log loss, multiclass Brier loss,
reliability by fixed probability bins and top-action changes. Report both
absolute calibration and paired differences by action family and effort.

Primary predictive endpoints are the paired gains in mean log probability
of the true owner of each uncertain remaining card, separately at later
bids and first voluntary play. Sum normalized weights by feasible owner.
Exclude known, played and forced cards. Report raw zeros and use the same
evaluation-only 0.1% mixture over hard-feasible owners for all arms, with
0.01% and 1% sensitivity. Never feed this floor back into search. Check
owner Brier scores, reliability, suit lengths, aces, late play and voids.
Marginal accuracy alone cannot verify the joint hand distribution.

Report effective sample size (ESS) = (Σw)² / Σw² and ESS/N before and
after regularization, median, fifth percentile, minimum, shares below
0.5 and 0.1, largest mass, unique support, clips, retries and fallbacks.
Split by event count, phase, teacher and rarity. Invalid mass, impossible
ownership or excluded truth blocks interpretation. Count every fallback
in primary results. On the prespecified sensitivity subset repeat the
likelihood seeds at least four times per fixed bank at every effort and
power. Compare pairwise total
variation, owner marginals, expected trumps, action flips and regret.
Hold event prices fixed when varying the power. Separately change the
bank to measure proposal noise via common summaries. Total variation
over unrelated world IDs cannot isolate changes in weighting.

**3. Measure propagation and regret.** On a prespecified stratified subset
of at least 128 roots per phase in each independent panel, freeze A and
B choices on two separate selection streams at equal work. Use common
action-keyed continuations across arms and separate evidence RNG. Keep
agreements, including zero gaps. Compare raw cards and groups separately.
Charge one evaluation per representative. A bot may sample any winning
group member uniformly. Check member frequencies separately on fixed
groups and never infer equivalence from numerical ties.

Reprice the two frozen choices on two independent all-action streams,
starting at 512 sweeps each and using the converged effort determined
before assessment. The improvement in regret is Q(B choice) − Q(A choice)
in acting-seat points. Price a benchmark favorite selected on one stream
on the other and reverse directions to estimate each arm's absolute
shortfall without reusing a selected maximum. Report paired errors, repeat
flips, shortlist exclusions, ties, losses ≥1 point and tails. A reviewer
sharing A's assumptions may favor A. Separately replay both actions on
sealed synthetic truth with identical continuation policies and matched
seeds. Aggregate actual settlement differences by deal. Keep hindsight
separate from information-set labels and never use it to grade a single
choice.

For a proposed bid record S if that bid stands through to play, including
joined or accepted Vraag. Displacement, decline and redeal fail S. A later
rebid cannot rescue the original action. Compute P(S), P(make | S) and
E(points | S) with standing mass and its own ESS. Empty denominators are
unavailable. Apply the specific declarer or partnership target, including
individual simultaneous contracts. Ordinary Pass proposes no contract.
Across **all** outcomes compute P(actor points > 0) and E(actor points),
including defense, overcalls, rebids and zero redeals. On recorded teacher
actions compare forecasts to observed frequencies, bias and absolute point
error with the same denominators. Show branch counts from invitation
through acceptance, join or overcall into play.

For naturally joined Vraag, also [report individual trick forecasts and
realizations](VRAAG_TRICKS.md) from both partners' private views. Keep
losses. The human description of about five tricks for the asker and
three for the volunteer has no role in the fit, teacher, priors, decision
criteria, promotion, scoring or rules.

**4. Check the actual clocks.** In a separately authorized quiet slot run
paired A/B at 60 seconds per bid and 10 seconds per card. Select 64 bid
and 64 play roots per assessment and confirmation panel before inspecting
differences. Include natural and rare strata separately. Alternate order,
reverse on a second independent seed and use one worker with identical
runtime flags. Check fixed-work conclusions against actual policy choices,
fresh pricing, regret and calibration. Report latency, deadline failures,
attempted and completed draws, ESS/s, private worlds, visits, cache hits,
eliminations, evidence costs and cost per effective draw by phase. Check
cancellation. A timeout is a result. The parity-only fixed_pair runner is
unsuitable for comparing different policies.

**5. Decide at the deal level.** Average cards within observation, repeats
and observations within deal and phase, then independent deals within
panel. Resample whole deals with all paired arms, histories, banks and
repeats together, stratified by design. Report counts and paired 95%
intervals from 10,000 bootstrap replicates, seed 20270103. Recompute
ratios in each replicate and disclose undefined replicates. Use exact
binomial limits for sparse independent deal events, including the zero
failure upper bound 1 − 0.05^(1/n). No population claims from enriched
cells. Size for power using paired deal variance and eligible counts
before locking. For example, a 95% mean half-width h requires roughly
(1.96 × paired SD / h)² independent eligible deals before multiplicity.

These thresholds define success for this specific confirmatory study.
For general engineering decisions use [reference selection](EVALUATION.md#choosing-the-reference).
Keep the original study criteria intact when reporting its results.

Freeze simultaneous bounds for the two predictive gains, two phase
regret improvements and all blocking risk limits, allocating familywise
error ≤5% across the declared endpoints. Require positive predictive
lower bounds, regret noninferiority in both phases, a positive overall
point gain under prespecified natural weights, and acceptable rare-risk,
precision and clock bounds on **both** independent panels. Otherwise
report unresolved or harmful effects and retain A in this study. Its original promotion protocol requires
[fresh balanced duplicate blocks](EXPERIMENTS.md#clockwise-reopening-league)
with the existing nomination and replication criteria.

## Compute estimate before scheduling

These are single-worker planning scenarios. The pre-change probe averaged
202.66 s / 651,264 private worlds ≈0.311 ms/world over a changing width.
For outer searches, the 150 historical development cases in
`strata-fixed.jsonl` (SHA-256
`a65b8804f6241f948da8e8146b01adddb31c9fa30512f4dfa57c6eb46995d93e`)
give a rough proxy of 21.72 s / (40 × 32) per bid sweep and
10.24 s / (72 × 32) per card sweep after equal weighting of ordinary
and constructed cases in each phase. These are old fixed-work rates,
with different pruning and depth. No held-out values enter the estimate.

| Illustrative work | Worker hours |
|---|---:|
| 256 × 8 × (64 + 256 + 1,024) private worlds, one width | 0.24 |
| 14,336 natural deals × 5.45 bid decisions × 128 private worlds | 0.86 |
| B only, three observations per deal × 256 proposals × three events × four worlds | 11.42 |
| Full reference convergence, 128 roots per phase × two repeats × (128 + 512 + 2,048) sweeps | 4.09 |
| Two panels × 128 roots per phase × (two arms × two seeds × 64 + two reviews × 512) sweeps | 1.95 |
| High clocks, two panels × 64 pairs of bid and play roots × two arms × two repeats × 70 s | 9.96 |

**About 28.5 worker hours for these components alone.** The 5.45 is
44,629 / 8,192 rounded. The other multiplicities are design assumptions.
Doubling the per-world and sweep costs brings this subtotal to about
47 hours with the same clocks. Four likelihood seeds on every natural
bank would add about 34.3 hours to the first estimate at four worlds
per event. Recompute powers on cached event prices. Neither estimate
includes the extra sensitivity runs, full trajectory
generation, rare scans, A's evidence, alternative widths and configurations,
nested propagation, deeper repricing or counterfactual replay. Nested work
may dominate. Do not book the full study from this subtotal.

At 60/10 seconds, one uninterrupted trajectory with six bid decisions
and 36 voluntary plays budgets 720 seconds. Generating all 14,336 deals
that way would take about 2,867 worker hours before any comparison.
For scale, even repricing all opportunities in the two independent panels
at those rates would cost 1,638 hours per arm and seed. Budget high clocks
for stratified transfer checks first. If transfer fails, revisit the
teacher or seek more compute before interpreting proxy estimates.

### First preflight after the booked measurements

1. Obtain a coordinated slot. Pin the new contracted reference, the
   feature-off build and a separate instrumented candidate. Use one worker,
   one Rayon thread, a fresh directory, no live inputs and fresh seeds.
   Use a gated Rust test or offline collector. Record each
   binary digest, CLI, settings, seed map and workload manifest.
2. Freeze 24 new development roots from independent synthetic deals.
   Take four each of later bids, reopened bids, unjoined decisions,
   opening plays, plays after voids and late plays. Include short and
   long histories. Start with two fixed streams of eight sweeps each,
   A/off/U/B, then two banks of 32 legal proposals per root. Bound
   candidate evidence to four root worlds and one inner world for this
   smoke check only. Verify parity, prefix and privacy checks, shared
   sample accounting and nonrecursive cancellation before scaling.
3. If checks pass, request cost measurements for the missing components.
   Sample fit-only natural and enriched prefixes at each intended width
   and depth. Measure total calls by stage, especially nested world
   counts, cache misses and valid completions. Estimate hours as
   Σ(calls × seconds per call) / 3,600 across disjoint stages. Resample
   deals for intervals and add a slow-host and poor-acceptance scenario.
   Report wall time, storage and uncertainty before reserving any stage.
   Reuse common prices and proposals within fit. Reduce the number of
   candidate settings before sacrificing depth or independent precision.
