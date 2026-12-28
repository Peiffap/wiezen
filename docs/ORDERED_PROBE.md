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
