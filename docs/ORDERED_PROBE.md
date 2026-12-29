# Synthetic auction proposal banks

This first stage of [ordered evidence validation](ORDERED_AUCTION_VALIDATION.md)
runs only in Rust tests with the `rl` feature. It prices observed auction
actions on shared proposals. It does not choose a live policy, expose a
setting, fit parameters or run a match. Keep every output outside Git.
Use only synthetic development fixtures. Holdouts, live histories and
assessment panels are excluded.

## Running the probe

From the repository root with the pinned Rust and Python toolchains,
use a new directory. On Linux first set the library path as in
[build and verification](ARCHITECTURE.md#build-and-verification).

```sh
D=$(mktemp -d)
export WIEZEN_ORDERED_INPUT="$D/cases" WIEZEN_ORDERED_OUTPUT="$D/banks"
cat > "$D/cases" <<'CASES'
0 - outer 4 501 601 2 1 2 0.05 0.5
0 53 outer 4 501 601 2 1 2 0.05 0.5
0 53,54,52,52 outer 4 501 601 2 1 2 0.05 0.5
0 53,54,52,52 inner 4 501 601 2 1 2 0.05 0.5
0 53,54,52,52 fixed 1 501 601 2 1 2 0.05 0.5
CASES
RAYON_NUM_THREADS=1 CARGO_BUILD_JOBS=1 uv run --no-sync cargo test \
    --locked --manifest-path rust/Cargo.toml --release --features rl \
    --lib ordered_bank -- --ignored --test-threads=1
```

Record the source revision, Rust test executable SHA-256, toolchains,
features and input file digest. The output path must be new. A malformed
case fails the run. Discard partial files. Run the same command with the
filter `ordered_probe` and without `--ignored` for the boundary tests.

Each line has eleven whitespace-separated fields. There is no header.

| Field | Meaning |
|---|---|
| 1–2 | Deal seed and comma-separated native action IDs before the decision. Use `-` for no actions. Native replay validates every step. |
| 3 | `outer` draws proposals using the root sampler. `inner` uses private draws for the actor at this prefix. `fixed` tests known-deal bypass. |
| 4 | Number of proposals, 1–4096. Use 1 for fixed. |
| 5–6 | Proposal seed and independent likelihood seed. Both must differ from each other and the deal seed. |
| 7–8 | Private worlds per priced action, 1–1024, and nested Vraag width, 1–32. Supply width explicitly, including for a coupled schedule. |
| 9–11 | Softmax scale in seat points, uniform mass and exponent a in the divisor m^a. Supply all three. Ranges 1–4, 0–1 and 0–1 cover the predeclared grid. |

## Reading the output

Lines follow case order. Seats and indices are zero-based. IDs use the
native legal menu, including 80 for accepting unjoined Vraag and 81 for
declining. A redeal has no subsequent play. Fingerprints serve only to
check alignment within a pinned build.

- `case index phase observation_digest` begins a new replay.
- `event proposal index seat observed reason view_digest log_factor worlds visits [menu...]`
  gives the ordered candidate contributions. Included entries list
  `action_id:raw_seat_points:probability` for every legal action, including
  Pass where available. The view digest covers the hypothetical bidder's
  original hand, anonymous declaration, dealer, turned card and earlier
  choices, excluding this action and the future. Skipped `own` and `fixed`
  entries have zero digest, factor and work, and list legal IDs only.
- `world proposal digest log_A log_B worlds_A visits_A worlds_B visits_B`
  gives the combined log weights before normalization. U has log weight
  zero. Worlds count requested private samples including nested invitations.
  Visits count private tree work. A uses the reference four-world regret
  discount only on outer bids. Its regret cap and history average remain
  inside the existing evaluator. The digest is zero on a known outer deal.
- `support observer count unique` counts distinct deals before weighting.
- `mass arm shift sum_w sum_w2 max_share ESS finite zero` reports moments
  after subtracting the maximum log weight from every log weight. Thus
  the largest unnormalized weight is one. B has no additional clipping
  or fallback. Invalid event mass stops the run.
- `owner arm card p0 p1 p2 p3` gives aggregate remaining ownership by seat,
  omitting the actor's and explicitly public cards. No owner rows for a
  single proposal. Exclude forced owners separately before calibration.
  No realized or sampled hand is printed.

## Controls and limits

A, U and B share every proposal in a bank. The reference prices are
computed on those proposals in table seat order. This measures weights,
not exact replication of a rotated Rust A search stream. Keep proposal
seeds fixed across likelihood repeats, verify world digests and compute
total variation on aligned normalized weights. For power sensitivity use
the same untempered event log factors. Mixture 1 gives constant likelihood
across the bank, independent of hypothetical holdings. Neither this control
nor high ESS alone establishes calibration.

The private bidder stops at standing contracts and bounded invitation
decisions. It never calls evidence scoring recursively. The compiled
tree can reuse at most 32 private draws safely. For larger test-only
world counts the scorer clears its tree cache after each 32 evaluated
standing trials, while retaining the complete sample mean. Report this
reuse convention and distinguish it from a single deeper tree. The old
pairwise likelihood table is never used. The example settings exercise
the interface only. Scale, mixture, exponent, effort, nested width and
the use of common event seeds across proposals require separate testing.
The inner bank is an isolated private observation. Use the sweeps below for downstream
decisions. Scheduling any timing study remains a separate decision.

## Fixed-work decisions

The same ignored test accepts `sweep` rows. The allocation in this
validation probe stays pinned to the original fixed shortlist across
all arms, even on builds with adaptive Rust A bidding. Use a fresh output path.
These examples are small interface checks. Do not use them in a fit.

```text
0 53 sweep 3 501 601 2 1 2 0.05 0.5 A review 4 0 0
0 53 sweep 3 501 601 2 1 2 0.05 0.5 U review 4 0 0
0 53 sweep 3 501 601 2 1 2 0.05 0.5 B review 4 0 0
0 53 sweep 10 501 601 2 1 2 0.05 0.5 B select 4 0 0
0 53,52,52,52 sweep 3 501 601 2 1 2 0.05 0.5 B review 4 0 0
0 74,52 sweep 2 501 601 1 1 2 0.05 0.5 B review 2 1 1
0 74,52,52,52 sweep 1 501 601 1 1 2 0.05 0.5 B fixed 1 1 1
15 79,30 sweep 3 501 601 2 1 2 0.05 0.5 B review 4 0 0
```

Fields 1–11 retain the bank layout. Use `sweep` in field 3. Count now
means complete outer sweeps, field 5 is the ordinary search seed and
fields 6–11 configure the ordered outer likelihood. A and U validate
but ignore these six settings. Append five fields.

| Field | Meaning |
|---|---|
| 12 | `A` is the candidate-off contracted reference, `U` uses unit likelihood, `B` replaces regret with ordered evidence. Use B with mixture 1 for constant factors. |
| 13 | `review` prices every action. `fixed` does the same on the known synthetic deal. `select` uses ordinary narrowing and confirmation. |
| 14 | Initial private continuation effort, 1–32. Use 4 for parity with fixed-work native searches. Confirmation doubles effort up to 32. |
| 15–16 | Inner likelihood worlds and invitation width. Use `0 0` for outer-only B and both controls. For full B use the same bounds as fields 7–8. |

Ordinary sweeps reject forced roots, exchanges and finished deals. The root
bidder uses relative seat zero as in advice. Reported seat and fingerprint
refer to the replayed table. Fixed hands enter only the outer sampler.
Other actors use private draws with public information and omit their own
likelihood terms. The public prefix still includes those actions, simulated
bids and any unjoined acceptance leading to play. Private card draws
reconstruct original auction hands, including swaps and played cards.
Neither fitted pairwise ratios nor voluntary play weights enter B.

B uses the same event seeds across hypotheses. Inner pricing uses field 6
XOR `0x2fee8749d38d86b4` before the event mapping. Root B weights are
relative to the first proposal of each stage. The probe stops on invalid
mass or when a reciprocal weight raised to the fourth power overflows
(the paired moments use squared weights). No fallback or clipping.
A retains its original sweep-derived regret streams. Candidate B does
not advance the search RNG. The separate bank interface is for inspecting
likelihood factors on shared proposals. Its A weights need not match A's
native rotated search stream.

### Sweep output

- `decision arm mode seat choice EV positive draws confirmations full grouped eliminated`
  reports the evaluation representative. Draws exclude confirmations.
  Full counts actual root evaluations before expanding aliases and adding
  the deterministic decline option. A shortlist consists of the actions
  with stage 1 rows. Do not pool screening and confirmation estimates.
- `work visits bidder_worlds card_draws exchange_draws` includes likelihood
  work. Bidder worlds include nested invitations. Card and exchange draws
  count private samples, excluding outer proposals.
- `cost outer|inner calls priced_events bidder_worlds visits` partitions
  likelihood costs. Subtract the last two fields of both rows from the
  corresponding work totals to isolate remaining work. Fixed B records
  one bypass call per draw with zero priced events. Disabling reuse across
  different hypothetical auction histories can incur additional work.
- `vraag stage joined accepted_alone declined displaced` gives raw branch
  counts when evaluating the original Vraag. Stage 0 is initial or review
  work. Stage 1 is confirmation.
- `action id representative stage n W W2 nS WS W2S makeS pointsS positive points ESS`
  is in legal menu order. W is total weight, W2 the sum of squared weights.
  The five S fields count only outcomes where the original bid stands.
  They are unavailable on cards. Divide WS by W for standing probability,
  makeS and pointsS by WS for conditional success and seat value. Standing
  ESS is WS²/W2S. Zero denominators are unavailable. Ordinary Pass proposes
  no contract. The reference treats a declaring seat passing on its surviving
  compulsory declaration as standing. Positive and points are weighted sums
  over **all** outcomes. Divide by W. Use each representative only once.
- `gap_se id error` compares each action to the selected action in acting
  seat points for review and fixed. A dash indicates inadequate samples.
  Aliases of the chosen card have zero gap error.

### Development checks

With the examples above, the first three runs used 421,024 continuation
visits each after removing 15,940, 0 and 4,228 evidence visits respectively.
The selection example completed eight screening and two confirmation
sweeps. The fixed card example used 32,916 of 33,624 visits on inner
likelihoods even at one world. This is a cost warning from a single
constructed deal. The full model reprices each private draw and does
not recursively invoke itself. These counts establish neither elapsed
time nor playing strength.

For a separate candidate-off parity check, enumerate `opening join reopened
overcall alone ordinary_bid ordinary_play void multi troel troela open
swapped refused late` from zero. For scenario i take the first native
`position_case` with two or more choices from the 4,096 seeds starting
at `(0xd390 << 48) + (i << 16)`. Use the returned prefix, search seed
`(0xd391 << 48) + i`, evidence seed search seed + 100 and the first example's
settings. Compare A review with native `review` for three draws, and A
select with `rust_a` for ten bidding or three play draws. All 30 searches
agreed on choice, value, positive probability, counters and visits
(7,665,840 total). All 175 review rows agreed on samples, positive
probability and paired error, with reconstructed means within 1e-10
points. Reserve these fixtures for implementation checks only.

## Joined Vraag diagnostics

Use `joined` in field 3 instead of `sweep` for the additional forecast
lines. These summaries are available only in the synthetic test. They
observe completed trajectories without drawing again, changing a score
or filtering losses. For example, try each line with the bank command.

```text
0 53 joined 3 501 601 2 1 2 0.05 0.5 U review 4 0 0
0 53,54 joined 3 501 601 2 1 2 0.05 0.5 A review 4 0 0
0 53,54,52,52 joined 3 501 601 2 1 2 0.05 0.5 A review 4 0 0
```

`joined representative stage actor asker joiner standing n W W2 T0 T1 T2 T3`
groups outcomes by the action representative, stage and actual final
pairing. Seat numbers are absolute and zero-based, including at a rotated
auction root. The actor is always the player whose decision is being
priced. Before the lead there is only one decision-maker. A forecast for
another seat's tricks from that view cannot stand in for that seat's own
estimate. No separate non-acting private views are generated. To retain both partners'
first turns, `joined` with `review` or `fixed` also prices a compulsory card
in a joined contract. Keep these observations separate from decision
quality measures. For a partnership member's card, the action's positive
mass divided by W gives the chance the partnership makes the contract.

- For a proposed Vraag or Meegaan keep `standing=1` to condition on that
  specific bid surviving and the partnership playing together. A Pass
  followed by a joined contract has `standing=0`. During play this field
  is `-`. Other contracts are excluded from this row, including unjoined
  Vraag. No row means no joined samples for that group.
- Each T is the weighted sum of that seat's final tricks, **including**
  tricks already won before the decision. Divide by W for the mean.
  The four T fields sum to 13 × W. Use W²/W2 for ESS. Pool compatible
  groups by adding their sums and squared-weight sums before division.
  Retain the separate stages and use one copy per representative.
- The joined contract always plays to completion because its payout
  varies with the final trick count. The collector checks this invariant.
  The engine uses neither role totals nor any expected split in selection.

### Separate synthetic settlement

Keep completed games and realized labels outside forecasting. In a separate
directory set `WIEZEN_SETTLED_INPUT` to a file of lines containing the
decimal synthetic seed, one space and the complete comma-separated action
IDs. Set `WIEZEN_SETTLED_OUTPUT` to a new path. Run the same ignored test
command with filter `joined_settlement`. It replays legal actions with
the native table, performs no search and rejects unfinished trajectories.
Use only rules and deck-compatible inputs. Check archived payouts and
turns independently before interpreting any aggregate.

The result is `actual index joined asker joiner t0 t1 t2 t3` for a joined
settlement, otherwise `actual index other`. The index is zero-based in
input order. The four counts are unweighted final tricks in table order.
Never pass this result or later actions to the forecast command.

### Interpretation

Track the original invitation, overcalls, unjoined choice and voluntary
join separately. An unjoined asker can decline. A simulated reference
joiner in the ordinary auction replies uses legal private draws without
a learned model of the asker's hand. Either mechanism could affect which
hands reach a joined contract. Selection into that branch, the actor's
own view and the subsequent card play all affect observed role averages.
A conditional split alone cannot identify the cause. The descriptive
analysis and any independent comparison belong to benchmarking.

## Opt-in candidate and paired allocation

From the contracted, paired Rust A reference at `486660e`, the candidate
`ordered_outer_v2` changes the likelihood applied to an outer proposal.
Later bids replace the reference regret discount. Card decisions retain
hard facts and use the same ordered evidence. The model uses neither
the fitted pairwise table nor voluntary card weights. Real decisions
reconstruct each bidder's original hand from the proposed holdings,
plays by seat and any swap. Each event sees that bidder's hand, the
anonymous declaration and the auction strictly before the event.
A known outer deal bypasses pricing. The observer's own bids advance the
state without entering the likelihood. Simulated replies retain the
reference policy. Full inner updates remain a separate probe condition.

The five provisional controls in `ordered::Config::candidate` use the
[validation protocol](ORDERED_AUCTION_VALIDATION.md) prototype settings.
Four private worlds and width two follow the reference's opening effort
and square-root invitation width. The two-point softmax scale borrows the
reference regret scale, without assuming that either estimates a bidder's
decision noise. A 0.05 uniform mixture keeps unlikely actions possible.
Division by the square root of the number of included observations
tempers correlated choices. All five controls and common seeds across
hypotheses need deep independent validation. No fit or promotion is implied.

* Check `ORDERED_AUCTION == "ordered_outer_v2"` on the native module.
  Use `ordered_auction=True` with `strategy.auction_tree_advice` or
  `strategy.recommend`. The default remains Rust A. For isolated review,
  copy a `practice_review.Turn` with that keyword in its `inputs` and
  call `practice_review.search`. Keep candidate results out of the reference
  archive. Focus, cancellation, fixed hands and the Redeal shape are unchanged.
* In card advice with missing dealer or turn, use only hard evidence.
  Otherwise replay the longest contiguous legal prefix. A recorded join
  may omit its unique asker. Never fill gaps with passes or infer earlier
  choices from the winner. Record unjoined acceptance only after the
  completed auction establishes the asker and play has started.
* With the `rl` build use practice seat `("ordered", card_ms, bid_ms, None)`,
  duel mode 9 without weights on either side, or engine `ordered` for
  position and duel runners. No menu or default player changes.
  Native `position_search` accepts `ordered` and all-action
  `ordered_review`, matched to `rust_a` and `review`. Use
  `comparisons=True` for per-action estimates and common-prefix gaps,
  and `trace_bids=True` for auction allocation.

Use `paired` in field 3 instead of `sweep` to apply the current paired
allocation to all arms. The 16 fields otherwise match the sweep table.
For native parity use field 6 equal to the search seed XOR
`0x2fee8749d38d86b4`, fields 7–11 equal to `4 2 2 0.05 0.5` and fields
14–16 equal to `4 0 0`. Keep the same deal, prefix and search seed for
A and B. Use independent search and likelihood streams for review.
`select` includes the fresh confirmation stage when eligible. Each
`paired action stage samples gap se contender` row compares that legal
action to the eventual winner on shared draws from the indicated stage.
Missing values use `-`. Aliases reuse work. Eliminated includes early
auction and card cuts. A single legal ID, exchange or finished game is
unsupported in paired mode. Multiple IDs with one representative are valid.

## Synthetic teachers and scoring labels

Use the same test binary and one worker. These two ignored tests have
separate input and output files. Use fresh paths and synthetic deals only.
Never pass scoring labels or the deal seed to an actor's policy.

`ordered_teacher` reads `WIEZEN_TEACHER_INPUT` and creates
`WIEZEN_TEACHER_OUTPUT`. Each whitespace-separated input row contains
`deal_seed stream bid_sweeps card_sweeps max_actions`. For example,
`0 50001 48 12 64` runs the Rust A policy for all seats. Each row emits

```text
step case turn phase fingerprint actor legal_count seed action visits draws played contract legal_csv groups
end case phase
```

Indices start at zero. Append each executed action to the prior prefix,
including exchanges and the actual sampled card within a rank group.
Contract spaces become underscores. The search seed is stream plus turn.
A forced single ID uses `-` and zero work. Groups count distinct legal
representatives in play and equal the legal count otherwise. Exchanges
use the usual request policy with zero outer sweeps. Draws include
confirmation. Zero card sweeps stops before play. The final phase is
`Done` on settlement or redeal, otherwise the next decision at cutoff.

`ordered_labels` reads `WIEZEN_LABEL_INPUT` and creates
`WIEZEN_LABEL_OUTPUT`. Each row is a deal seed followed by a space and
a comma-separated prefix or `-`. A finished replay has no observer and
is rejected. Output rows are

```text
case index phase fingerprint
public actor dealer turned declaration caller declarer partner
voids m0 m1 m2 m3
legal id ...
bids seat:id ...
known card:seat ...
feasible card:mask ...
truth card:seat ...
```

Seats and card IDs are zero-based. Missing fields are `-`. The partner
appears only after disclosure. Bids exclude the separate unjoined
decision. Suit bits run H, C, D, S from low to high. Known includes the
observer and public remaining cards. For each other remaining card the
hard sampler checks each possible seat for a legal completion, including
capacity, voids, declarations and pre-exchange ace limits. Its seat mask
is independent of the teacher's hidden deal and of sampled support.
Exclude one-bit masks from uncertain ownership scores. Join truth only
in offline scoring after matching prefix and fingerprint.

## Mechanism check on scripted prefixes (frozen v1)

Use revision `4c5d2fe` for the numbers in this section. Its test binary,
extension and validation inputs use `ordered_outer_v1`. Replaying the same
input under v2 changes the mapping from event seeds to private samples.

This checks information flow and accounting. Scripts on just two deals
cannot estimate calibration, generalization, playing strength or speed.
Generate the following input and run `ordered_bank` as above.

```python
prefixes = [
    "-",
    "53",
    "53,54,52,52",
    "52,53,52,52,54",
    "72,64,52,52,52",
    "52,64,52,52,52",
    "53,52,52,52",
    "53,52,52,52,80",
    "79,30",
]
for prefix in prefixes:
    deal = 15 if prefix == "79,30" else 0
    for seed in [501, 502]:
        settings = f"{seed} {seed ^ 0x2FEE8749D38D86B4} 4 2 2 0.05 0.5"
        print(deal, prefix, "outer 16", settings)
        for arm in "AUB":
            print(deal, prefix, "paired 16", settings, arm, "select 4 0 0")
        if seed == 501:
            for mode in ["review", "fixed"]:
                print(deal, prefix, "paired 3", settings, "B", mode, "4 0 0")
```

Input SHA-256 `06bded41b8b1fa02ff143fc6ec06d3e5bc55fd4bd8c98991e47646e9d87445f3`.
Rust source tree `19cd1af477622eea609f2a54bc1733d8a69f8149ef34855c6f6aa03c4b147c9f`,
release test executable `896435fa20f28e396520ab3cf9ceda72c879e12cd8baa3db2bd38e9e17a29abe`,
single worker, Rust 1.101.0, feature `rl`. For each comparison, verify
identical ordered world digests and compute half the sum of absolute
differences of the two normalized B weight vectors.

| Play after | Total variation, streams 501 / 502 | ESS out of 16 for 501 | ESS out of 16 for 502 |
|---|---|---|---|
| Vraag then join vs prior Pass then join, same partnership with roles reversed | 0.162 / 0.169 | 12.68 vs 13.45 | 11.83 vs 13.14 |
| Misérie vs Pass before Abondance 11 | 0.134 / 0.134 | 14.92 vs 14.50 | 15.61 vs 14.46 |

All 18 A selections agreed with the separately built `486660e` Rust tree
(extension SHA-256 `cd3e394fa8a004dcae76047bfacd1547dd7e4d89f9cd1defe1b7119277e55dbd`)
on actor EV, positive probability, chosen ID, work counts and paired rows.
Use `position_search` with `rust_a`, 16 fixed draws and comparisons enabled.
The empty prefix gave identical A and B results on both streams. Two A/B
choices differed, both joined histories on stream 501 (18 → 46). Both
arms chose 42 there on stream 502. The 18 selections per arm consumed
24,841,952 visits under A, 24,336,804 under U and 26,449,440 under B.
Subtracting the recorded pricing visits left 24,336,804 in every arm.
Pricing alone accounted for 163,144 of the 164,224 B visits across the
two single-group decisions. Actual clock costs still need measurement.

The opt-in CPython 3.15.3 extension built from `4c5d2fe` (API 14, SHA-256
`db5661e5142475dbb18cc7d1243281d73ec543d0327298cc963a2f57997ff2b5`)
reproduced the 18 A selections, 18 B selections and nine B all-action
reviews on choice, value, positive probability, visits, allocation counts
and each paired row. The 18 A results also matched every non-time output
of the pinned extension with comparisons and bid tracing enabled.


## Bidder-relative coordinates (v2)

Each historical bidder prices actions in a coordinate system in which
that bidder is seat zero. Relabel the dealer, cursor, primary bidder,
standing participants and anonymous caller together. Keep the physical
hand, cards, legal menu, event order and seed fixed. Select the original
hypothetical hand and omit self evidence **before** relabeling. Output
still refers to the table observer. Only the ordered likelihood changes.
The outer sampler and continuation policies keep their own seat order,
so the invariance claim applies to pricing matched proposals.

The opt-in request `ordered` and weightless mode 9 now identify
`ordered_outer_v2` on this build. Require the exact capability and
binary digest in comparisons. Position result `policy`, run settings
and stored duel player IDs use the versioned identity. Unversioned
`ordered` in old logs denotes v1. Keep the frozen v1 studies separate.

### Rotation diagnostic

A disposable probe on `4c5d2fe` compared original pricing with the
bidder-relative change. Both ran in the same one-worker release test
binary (SHA-256 `30b2e49c74e9417d0a8e0f9d4a492eb105fc4452750242c8faa213f58d4075e3`).
Use these scripts in order, four independent synthetic deals per row.

```text
52,53
53,54,52,52
52,53,52,52,54
72,64,52,52,52
53,52,52,52
52,53,52,52,52,80
53,54,55
52,52,52,52
```

For zero-based case k, take the first dealer-3 game in the 4,096 seeds
starting at `(0xdb01 << 48) + 4096*k` with no compulsory declaration
except for the last script, which requires one. Replay the prefix.
Draw 16 legal proposals from one sequential StdRng seeded with
`(0xdb02 << 48) + k` on the observer's private and public facts.
Use the candidate settings with search seeds
`(0xdb03 << 48) + 2*k + repeat`, repeat 0 and 1. Rotate each physical
deal and proposal by the same offset and replay with the rotated dealer.
Compare each rotation with offset zero at the same seed. For seed noise,
compare repeats within each orientation. Average within case first.
Numbers are total variation between normalized proposal weights.

| Comparison | Original mean | Median | 90th percentile | Maximum | Bidder-relative mean |
|---|---:|---:|---:|---:|---:|
| +1 seat | 0.126 | 0.129 | 0.230 | 0.314 | 0 |
| +2 seats | 0.119 | 0.119 | 0.207 | 0.247 | 0 |
| +3 seats | 0.123 | 0.134 | 0.241 | 0.345 | 0 |
| New likelihood seed | 0.311 | 0.271 | 0.591 | 0.748 | 0.309 |

All 9,600 rotated v2 event comparisons matched on menu digest and
observed price and probability. All 3,072 proposal comparisons matched
on combined log weight and visit count. At offset zero the mean change
from v1 to v2 was 0.115, which warrants separate evaluation. The new
coordinates remove arbitrary label sensitivity. Independent seeds still
give large differences. These scripted checks cannot establish whether
the resulting distribution is accurate or a decision improves.

## Selecting between two legal proposals

[LeadGenius](https://www.sciencedirect.com/science/article/pii/S0020025525009302)
uses auction information to prioritize hands for bridge opening leads.
The question here was whether a small actor-local Wiezen search could save
enough full continuations to justify pricing two proposals first.

A disposable Rust test on `775b6f9` used the same target in both arms.
The direct arm draws one legal deal and computes its v2 weight. The
guided arm draws two independent deals from the same constrained sampler.
For each, run the v2 likelihood with one world and width one, using a
common pilot seed independent of the target scorer. With pilot weights
`a,b`, choose the first deal with probability `1/4 + a/(2(a+b))`.
This splits the draw equally between uniform choice and pilot guidance.
Uniform choice preserves support and limits the correction to two.
Use half for ties including two zeros. Propagate sampling and scorer
errors. Fixed outer reviews bypass guidance.

Use the actual fraction of 32-bit tickets allocated to the selected
index as its probability q. Multiply the selected target weight by
`1/(2q)` once. Conditional on the deals and pilot, averaging over
the ticket gives `(w₁ f₁ + w₂ f₂)/2` for any fixed outcomes f.
This holds separately for point totals and weight totals. Their ratio
and the resulting decision can still have finite-sample bias, including
from stopping at a work budget. Tests covered ticket boundaries,
unequal and tied masses, zeros, signed payouts, fixed bypass, repeat
seeds and the direct probe's visit counts.

### Result and limits

**Reject this pilot.** At similar total visits, guidance produced fewer
effective samples per million visits and noisier expected point estimates.
Across four repeats per case, average the sample variance of each distinct
action's estimate within case, then average the cases. For disagreement,
count differing recommendations over all six repeat pairs within case.
Regret is the reviewer's best value minus its value of the chosen action
in acting-seat points, averaged over both independent reviews and repeats.

| Requested work | Direct | Guided |
|---|---:|---:|
| Total visits including scorers | 164,600,740 | 164,085,720 |
| Pilot visits | 0 | 4,246,160 |
| Target scorer visits | 13,850,552 | 13,399,348 |
| Legal proposals drawn | 1,549 | 2,992 |
| Completed sweeps | 1,549 | 1,496 |
| Distinct root action evaluations across sweeps | 28,311 | 27,461 |
| ESS per million visits | 5.789 | 5.592 |
| Mean EV variance in points squared | 1.138 | 1.614 |
| Repeat disagreement | 21.9% | 27.1% |
| Estimated regret in points | 0.151 | 0.205 |

Resampling whole deals within script 10,000 times gave a guided/direct
ESS per visit ratio of 0.966 (95% interval 0.902–1.041). The bid ratio
was 0.904 and the card ratio 1.022. The combined ratio stayed below one
when dropping any one case (0.927–0.977). The EV variance ratio was
1.418 (1.132–1.814), with similar point estimates in both phases.

The excess regret of 0.054 (0.006–0.094) is fragile. It was +0.108 on
paired streams and −0.001 on independent streams. Both reviews and
both arms picked Pass on all eight bids. Only the four joined openings
contributed nonzero differences in reviewed points. The reviewers also
disagreed on their first choice on all four. This small, scripted panel
says little about close bids, actual settlements or playing strength.
Visit counts omit the cost of generating and selecting extra proposals.
There is no speed claim.

### Reproducing the disposable comparison

Use the `rl` release test build with one worker. Binary SHA-256 for
this experiment was
`ff86f17de15014a163bc7df3b7d3904d852699883bc44803c035502db2e1a944`.
The engine source at `775b6f9` includes the ordered probe. The temporary
selection and stopping hooks were specific to this experiment.

1. For case k from 0 to 15 use the first dealer-3 game without a
   declaration starting at `(0xdb10 << 48) + 4096*k`. Index these four
   scripts by k modulo 4 in order. Keep the turn if offered an exchange.

   ```text
   52,53
   53,54
   53,54,52,52
   72,64,52,52,52
   ```

2. Write `S(tag) = (tag << 48) + 4096*k`. Use the ordered probe with
   `Config::candidate(S(0xdb12), false)`, all actions at private effort
   4 and no inner likelihood. Keep this target across repeats and reviews.
   Run the search with seed `S(0xdb11) + r`. Use r = 400 for eight direct
   calibration sweeps, 0 to 3 for the test repeats, 500 and 501 for two
   96-sweep direct reviews. Add 100 only to the guided search seed on
   repeats 2 and 3. Calibration and reviews cost another 13,411,880 and
   326,298,072 visits respectively.
3. For each test repeat, stop after the first complete sweep reaching
   three times that case's calibration visits. Keep the crossing sweep
   and count it in full. Total budget before crossing was 160,942,560
   visits per arm. Sum per-run effective sample sizes once per search,
   then divide by summed actual visits.
4. In the guided arm, inside the existing width-one batch closure in
   auction and card search, keep its deal as the first proposal. Seed
   a separate StdRng for the second draw with the sweep stream XOR
   `0x4ab37899ed6742a7`. Use pilot Settings seed `S(0xdb13) + r`.
   Give the first proposal `2^30 + round(2^31 * (a/(a+b)))` tickets
   for unequal weights. Draw a u32 with another StdRng seeded by the
   sweep stream XOR `0xdbc0c45560517be1`. Select the first proposal
   below its ticket count. Reuse the original continuation stream,
   correct the selected weight before relative scaling and keep all
   action comparisons on that deal.

## Historical bidder costs and exact loss tests

Use one worker on synthetic data. This Rust test instrument is absent
from the extension. The example prices the actor at the auction turn,
a later observer's proposals and a complete selection at both depths.

```sh
out=$(mktemp -d)
export WIEZEN_ORDERED_INPUT="$out/cases"
for depth in 4 16; do
    echo "0 53 actor 1 800 125 $depth 2 2 .05 .5"
    echo "0 53 outer 8 800 125 $depth 2 2 .05 .5"
    echo "0 53,54,52,52 paired 16 728 823 $depth 2 2 .05 .5 B select 4 0 0"
done > "$out/cases"
for mode in 0 1 2 3; do
    WIEZEN_ORDERED_OUTPUT="$out/result-$mode" WIEZEN_PRICES_OUTPUT="$out/prices-$mode" \
        WIEZEN_PRICE_CUT="$mode" RAYON_NUM_THREADS=1 \
        cargo test --locked --manifest-path rust/Cargo.toml --release --features rl \
        --lib ordered_bank -- --ignored --test-threads=1
done
```

Mode 0 runs the complete scorer. Mode 1 proves a standing loss for
a full lone hand in a named trump contract if k consecutive missing
top trumps force at least ceil(k/3) lost tricks. At most three appear
in a trick, and any card beating one is also outside the bidder's hand.
Mode 2 tests harder targets after easier ones in the same strain.
Mode 3 uses both. No root action is eliminated. Every price, including
a proved loss, enters normalization in original order.

In mode 2 require a loss on every private trial for one legal target
before skipping a harder one. This statement concerns this particular
simulation, not guaranteed game outcomes. The actor leads, private hands
and trial order match, and each losing trajectory has identical normalized
utilities for all seats. The harder contract settles in failure on a
prefix of that trajectory. By induction the nodes reached again have
the same statistics, availability counts, expansion order and exploration
phase. Extra descendants below a settled prefix cannot be used. The
argument requires the same legal play, reset cadence and sign utilities.
Scope the result to this fresh bidder's menu. A single win prevents
the inference. Exclude no trump, partnerships and all other contracts.

The optional space-delimited price file uses zero-based case, call and
event indices. Calls count ordered likelihood evaluations per input.
Use the outer-only setting for straightforward per-sweep attribution.
Seats in bid search rotate the acting seat to zero. Bank and actor rows
use table seats. Actor scope uses only the acting hand and public prefix.
The dash in observed marks an unobserved action. Rows marked own or fixed
have no price. Count shared worlds once per event. Visits and trials are
inclusive per action. Nested worlds, exact cache hits and the invitation
and acceptance counts are separate. The iw/iv/it fields give exclusive
invitation worlds, visits and trials. The aw/av/at fields give acceptance
work including checks beneath invitations. Subtract these components from
the inclusive totals for direct work. Proved marks an entire skipped price.
Tickets is a running checksum of private world and reply seed allocations.
Check all prices, probabilities, weights, IDs, choices, paired statistics
and tickets against mode 0. Only charged work should change.

### Scope of the loss check

A loss on every simulated world only permits reuse on those exact
worlds. A fresh stream or additional samples can win and must run the
lower contract again. The release test `meter_path_induction` disables
the shortcut, then compares every higher-target path to the recorded
lower-target path at 1, 4, 16, 32, 33 and 65 worlds. On 0e5dc54 it
checked 119,258 path prefixes, 112,010 strictly shorter. It also saw
56 banks with one win and 79 with mixed results. No mixed bank qualifies
for loss reuse. The test seed range and holdings are in the test itself.
No work or playing strength conclusion follows from this control.

## Matched askers and volunteers

The [ordinary study](ORDERED_FINDINGS.md) had no stronger-teacher
first-play views from the asker. This separate development diagnostic
conditions on an independently searched opening Vraag, never on a join
or a successful contract. Do not mix it into the ordinary study.

1. Screen consecutive ordinary deals with
   `table::ordered_fixtures::ordered_teacher` using
   `base opening_seed 192 0 1`. Record every screen. Keep the first
   qualifying openings in order. Retain the distinct opening hand as the
   unit of replication across hidden redraws.
2. Run `table::ordered_fixtures::mechanism_teacher` with
   `base@5@world stream 192 4 A 12 256 play_seed opening_seed`.
   [Matched fixture rules](EVIDENCE_MECHANISM.md#reproduction-and-data-boundary)
   apply. Seat alias 5 means the actual opening bidder. An optional
   ninth field on an A row with that observer repeats only the opener's
   search seed. The opener is searched again. Check its fingerprint,
   action, draws and visits against the screen. Later bids use
   `stream + turn`, starting at turn 1. Reserve fresh disjoint deal,
   world, auction, play, forecast and evaluation streams across hands
   and worlds. Keep all exits, overcalls, nonjoins and losses.
3. At **every** opportunity to join, including declines and overcalls,
   query `table::ordered_probe::ordered_bank` with `volunteer`, one
   sample and the exact prefix **before** the response. This synthetic
   view uses the acting bidder's own hand and the public auction at that
   instant. It rejects alternate completions and menus without Meegaan.
   The full `price actor action points probability` rows and
   `volunteer actor probability margin` share one historical menu.
   Margin is Meegaan EV minus the highest other EV. These are the
   ordered likelihood proxy's prices. Score against independent teacher
   decisions at fixed effort, within the same menu and public prefix.
   Repeat with separate likelihood seeds. Keep these records out of
   every observer forecast.
4. For a standing partnership query the asker's first voluntary play with
   `tricks` in place of `paired`. This yields the same paired search plus
   [joined sums](#joined-vraag-diagnostics) and
   `tricks representative stage seat w0 ... w13` for each partner.
   Divide the 14 masses by that representative's W to forecast final
   trick counts, including prior tricks and losing continuations.
   Check the first moment against T/W and report W²/W2. Compare forecasts
   for the same recorded representative, independent of the respective
   preferred cards. Compare decisions at matched total work separately.
5. Freeze forecasts and decisions before reading outcomes. Pass the
   original composite token and complete action list to
   `table::ordered_probe::joined_settlement` in the
   [separate settlement file](#separate-synthetic-settlement).
   Alternate worlds are invalid here. No actual partner holdings or
   labels enter the asker's search.

These small examples check plumbing only. Use the build above and a
fresh directory. The scripted actions are independent of the screen.

```sh
D=$(mktemp -d)
export CARGO_BUILD_JOBS=1 RAYON_NUM_THREADS=1
export WIEZEN_TEACHER_INPUT="$D/open" WIEZEN_TEACHER_OUTPUT="$D/screen"
echo '0 901 4 0 1' > "$D/open"
export WIEZEN_MECHANISM_INPUT="$D/deals" WIEZEN_MECHANISM_OUTPUT="$D/steps"
printf '%s\n' '0@5@171 1000 4 4 A 1 128 2000 901' \
    '0@5@172 1300 4 4 A 1 128 2300 901' > "$D/deals"
export WIEZEN_ORDERED_INPUT="$D/views" WIEZEN_ORDERED_OUTPUT="$D/forecasts"
cat > "$D/views" <<'CASES'
0@5@171 53 volunteer 1 800 900 4 2 2 0.05 0.5
0@5@171 53,54,52,52 tricks 4 501 601 4 2 2 0.05 0.5 A select 4 0 0
0@5@171 53,54,52,52 tricks 4 501 601 4 2 2 0.05 0.5 B select 4 0 0
CASES
export WIEZEN_SETTLED_INPUT="$D/paths" WIEZEN_SETTLED_OUTPUT="$D/actual"
echo '0@5@171 53,52,52,52,81' > "$D/paths"
for test in ordered_fixtures::ordered_teacher ordered_fixtures::mechanism_teacher \
    ordered_probe::ordered_bank ordered_probe::joined_settlement
do
    uv run --no-sync cargo test --locked --manifest-path rust/Cargo.toml \
        --release --features rl --lib -- --exact "table::$test" --ignored --test-threads=1 || exit 1
done
```

## Price scale audit

The [independent depth study](VOLUNTEER_CALIBRATION.md) found that
the four-world proxy often ranked likely volunteers correctly but
overpredicted joining. The [frozen scale study](https://github.com/Peiffap/wiezen/blob/aa0a484/docs/VOLUNTEER_SCALE.md)
tests whether the two-point scale spreads too much probability onto
lower-priced actions. It uses fresh hands and the same Rust
`ordered::History::prices` and `Settings::normalize` in b94b789.
Only field 9 of the actor request changes, from two points to one.
There is no new runtime policy.

Run this read-only gate after the launch directory is sealed.

```sh
uv run --no-sync python -m experiments.mechanism.scale_audit "$ROOT"
```

For each of three paired streams, compare every pre-action fingerprint
and the entire ordered menu. Only field 5 of each `price` row and field
24 of the meter may vary. Check the two probability records against one
another, including positive support and normalization. Compare point
estimates, ticket digests, direct and nested charges as exact tokens.
The JSON visit count includes nested work once, per scale. The check
uses no independent response labels and launches no simulations.

A sharper distribution cannot reduce a highest-priced action's mass,
including a tied leader. Meegaan below the best rival can gain mass if
other options lose more. Separate those cases from ties and sole
Meegaan leads that disagree with the actual response. If excess forecasts
mainly come from mistaken leaders, sharpening can reinforce the error.
Worse full-menu log loss or no improvement on independent repeated
responses would weaken the case for changing scale even if the average
join rate moves closer. This diagnostic cannot establish a seat-point gain.

## Matched volunteer price blocks

Use the release test executable built from this revision, with the
[same-world protocol](VOLUNTEER_SCALE.md#next-test-on-fresh-hands).
Use a new empty directory. This standalone synthetic fixture exercises
the first and last eligible responder. No scored cases belong here.

```bash
printf '%s\n' '0 53 pools 1 800 900 16 2 2 0.05 0.5' \
              '0 53,52,52 pools 1 801 901 16 2 2 0.05 0.5' > "$out/pool.in"
WIEZEN_ORDERED_INPUT="$out/pool.in" WIEZEN_ORDERED_OUTPUT="$out/pool.out" \
  "$PROBE" table::ordered_probe::ordered_bank --exact --ignored --test-threads=1
```

Leave price cuts, alternate models and WIEZEN_PRICES_OUTPUT unset.
Use a bare synthetic deal, pre-action prefix, pools, one view, separate
request and pricing keys, 16 worlds, nested width two, scale two,
mixture .05 and exponent .5. The request key identifies the row.
Pricing uses only the pricing key and public event index. No action
label or partner holding enters the price call.

The ordinary case header precedes seven work rows. The first five use
`block` for the continuous bank then four fresh trees per menu option
at offsets 0, 4, 8 and 12. The two `control` rows replay ordinary calls
of four and 16 worlds. After each tag the fields are

```text
offset worlds visits nested_worlds tree_starts ticket_digest invite_visits accept_visits sample_calls cancellations
```

Tree starts count new contract trees, including nested work, even if an
empty vector was reusable. Invitation and acceptance visits are disjoint
subsets of total visits. Each nested sampler draws two worlds. The four
blocks reuse the continuous bank and make no new outer sampling call.
Include the cost of obtaining that bank once when considering standalone
reset pricing. The digest covers all tickets and per-seat seeds in
consumption order, including the block's original outer tickets.
Assertions also compare actual allocations, actor, action, absolute
world index and nested seeds in memory. Partial calls abort the run.

Read seven menus in order, one row per legal action as
`forecast name actor action points probability`. Names are continuous,
block0, block4, block8, block12, points, probabilities. Both final menus
report the same mean prices. Only the first normalizes those means.
The second averages probabilities already computed in each block.
A `verified` row carries the case index only after both ordinary controls
match in price bits, probabilities, private draws and work, allowing the
single outer sampler call avoided in block0. Require every input case.
