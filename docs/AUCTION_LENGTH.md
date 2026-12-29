# Do long auctions put too much weight on too few hands?

**Assessment registration only.** Rust A remains the reference and `ordered_outer_v2`
remains opt-in. This proposal authorizes no runs, tuning or new policy.

The [matched study](ORDERED_FINDINGS.md) found better strength forecasts
but roughly half the effective sample size on first play after deeper
bidding. Some losses persisted at [equal sweeps](ORDERED_DRAW_COST.md).
[More worlds](VOLUNTEER_POOLS.md) improved join forecasts at about four
times the pricing work. First test whether changing how existing evidence
accumulates retains useful signal at the same pricing cost.

## One change in Rust

Use `History::log_weight` through the [existing bank](ORDERED_PROBE.md).
Let m count the events Rust marks `include`. Preserve the exact order,
including passes, joins, displaced bids and any unjoined decision. Own
actions remain in the public prefix and supply no likelihood factor.

| Arm | Weight calculation |
|---|---|
| A | Rust A bank control, with reference bidding evidence and unit weights during play |
| U | Unit weights throughout |
| v2 | Sum event log probabilities and divide by the square root of max(1, m) |
| Exponent 1 | Divide the same sum by max(1, m) |

Vary only field 11 from 0.5 to 1. Keep four worlds, width two, scale
two, 0.05 uniform mixture, bidder-relative pricing and no inner weighting.
Use matched fixture tokens for the native strength distributions.
Individual bid probabilities cannot improve under this intervention.
For m greater than one it reduces concentration without changing the order
of weighted hands. More effective samples alone cannot show better inference.

## Preserve the populations

Follow the [matched observer protocol](EVIDENCE_MECHANISM.md) on fresh
hands. In each block of four distinct base deals assign one observer
per deal in opening order, first through fourth. Freeze at least four
blocks before any eligibility checks. Report each position and the
combined panel. The third position supplies the original population
once. On identical legal redraws of the other hands, use Rust A at 192
and 12 bidding sweeps and the uniform legal auction control. Keep the
reference exchange and 12-sweep card policies.

Keep the first voluntary later bid, first voluntary play and first
voluntary play after a public void. Count equivalent cards by native
group. Tag overlapping stages and repeated observations by observer.
Keep every exit, nonjoin, low-support bank and adverse case. Count
compulsory actions, redeals, missing stages and empty score sets.
Report generators separately and on common eligible redraws. Scripted
fixtures and all previously inspected panels are development only.

Pair both exponents on each of two independent 128-proposal banks per
view. Within each relative position, take every fourth assigned
observer starting at index zero. For these observers use four pricing
seeds on the first bank to separate scorer noise from proposal
variation. Exclude the three extra repetitions from the main
average. Keep true hands out of every forecast. Seal all predictions
and charges before separately releasing labels.

## Stop on failed controls

- Require identical fingerprints, ordered proposal digests and bytewise
  identical event rows across exponents. Compare actor and absolute
  event indices, inclusion reasons, bidder views, menus, raw prices,
  probabilities, individual log factors, private world counts and visits.
  Count `include` rows per proposal for m. Each uses at least four
  worlds including nested draws. Require zero work for `own` and `fixed`.
  Reconcile event totals to B and account for A separately on every
  proposal. A and U records must match across calls.
- With m = 0 require exact unit weights, including fixed and own-only
  controls. With m = 1 require exact equality between exponents even
  when weights vary. Constant likelihood must preserve U predictions.
  Check repeated responders, reopening, overcall, exchanges and refusals.
- Stop on missing rows, nonfinite weights, impossible owners, altered
  controls or cost discrepancies. Require effective sample size (ESS)
  to stay level or rise and largest weight to stay level or fall within
  rounding tolerance. Preserve true-owner sampling zeros.

## Forecast decision

The **sole primary contrast** is exponent 1 minus v2 mean owner log
loss on the first voluntary play under the 192-sweep teacher, including
all history lengths. Lower favors exponent 1. All other comparisons
are descriptive. Show differences from A and v2 for every stage.

Use Rust feasible masks to omit played, known and mechanically forced
cards. Mix 0.001 uniform mass over feasible seats only for reporting.
Repeat at 0.0001 and 0.01. Report raw zeros, multiclass Brier loss and
owner reliability in ten equal probability bins with observed frequency,
mean prediction and count for feasible seat-card outcomes.

Report all cases, m ≥ 2 and rows for m = 0, 1, 2–3, 4–6 and 7 or more.
For each generator, stage and row show independent hands, views, and
ranked probability loss for original turned-suit length and high-card
points over the other three seats. Give signed mean errors by role.
Show median, fifth percentile and minimum ESS/128, fractions below 0.5
and 0.1, largest weight, distinct proposals, visits and visits per
effective sample. Leave sparse rows visible.

Average cards or seats within bank, then repeats, views within redraw
and redraws within observer hand. Give each eligible hand one equal vote.
Report assigned and eligible counts by relative position and show a
sensitivity averaging the four position means equally. Mark that estimate
unavailable if any position is empty. In 10,000 paired resamples, draw
whole hands within each position, preserving stratum sizes and linked
observations. Give central 95% intervals, leave-one-hand ranges and
worst losses.

Distinguish a useful forecast from a retreat to A. Show mean total
variation of owner probabilities from A and U on the same cards.
Before proposing a decision trial, require lower owner loss than both
v2 and A on strong first play and lower ranked loss than A on both
strength measures. Treat intervals spanning zero on those gains as
inconclusive. Quantify how much of v2's strength gain survives. Examine
apparent gains on uniform auctions and adverse shifts after voids or
in later bidding before attributing benefit to informed bids.

## Work and release gates

Registration requires verification of three [test-only controls](ORDERED_PROBE.md#paired-auction-length-checks)
before any pilot.

1. Use relative tokens 5, 6, 4 and 7 in opening order. Verify all four
   against absolute seats on synthetic fixtures.
2. The bank reports private world counts directly. Without the optional
   key rows, stream identity is inferred from fixed inputs. Check actual event keys
   against the pinned Rust derivation, preserving absolute indices across
   skipped slots. Compare native ticket and call traces on synthetic
   controls. Use the one-proposal `fixed` bypass only for synthetic
   identities. Expect no strength forecast rows there. Never supply
   study holdings as fixed controls.
3. Enforce one inclusive visit cap across processes. Debit every teacher
   step including exchange and card play, and each complete A/B proposal
   in both exponent calls. Include repeated A pricing, all extra scorer
   repeats, controls and failed or discarded work. Reconcile per-call
   charges, disclose any boundary overshoot and stop incomplete on
   failure or overrun. No success marker, retries or refills on failure.

Provisionally reserve dd40–dd4f for a cost-only pilot and dd50–dd5f
for assessment. Check direct and companion keys, redraws, proposal
offsets, physical aliases and event keys against earlier inventories
through dd3f, including skipped and failed requests. Record intentional
pairings. Bench and engine must review the source, executable, inputs,
sizes, charges and visit ceiling. No pilot scores or labels. Use cost
and coverage alone to freeze the separate assessment size, cap and seeds.

Any later decision comparison requires separate review. Use native
Rust A selections. The diagnostic A bank need not reproduce rotated
bidding search streams. Separate fixed sweeps from matched total visits.
Equal pricing work per proposal permits different pruning and confirmation
costs. Set horizons from disjoint cost-only inputs. Show realized visit
ratios and subsets within 5% and 10% alongside the full sample.

After sealing choices, use independent common continuations. Compare
personal settlement to A and v2. Count reversions to A separately from
gains and losses on decisions still differing from A. Keep ties, all
shallow first-play and strong after-void losses, and the independently
defined sensitivity cases. Apply the [scenario downside rule](ORDERED_MECHANISM.md#decision-rule)
per stage. Keep the [timing and reference gates](EVALUATION.md#choosing-the-reference)
separate. No forecast result establishes strength or permits promotion.

## Archived cost pilot

Use clean `e1868f6` for the pilot commands below. This pilot covers cost
and support only. Approval of the source
or the synthetic checks does not authorize collection. The collector
has no label or decision driver. Preserve every failure and never refill
or resume an attempt.

Assign 16 observers in four blocks, one legal redraw each. Relative
tokens 5, 6, 4 and 7 select first through fourth in opening order. For
each hand use all three generators in the order strong, shallow, public.
The teacher file contains 48 rows. Preserve every full trajectory,
including an immediate redeal, and report missing opportunities in
each position. The unjoined choice is its own stage. Give a first play
that also follows a void both tags and charge it once.

The provisional ceiling is **4,000,000,000 tree visits**. For scale,
128 redraws in the earlier third-position study cost 11,764,041,604
teacher visits across all three generators. One 128-proposal bank
at 823 eligible views cost 374,480,380 A visits plus 917,790,912 B
visits. Multiplying that bank work by 5.5 for both exponents, two
regular streams and three extra pricing streams on one quarter of
hands projects about **2.36 billion** visits for 16 redraws including
the teachers. Position mix, eligibility and tail costs can all change.
An overrun ends the pilot incomplete at the native call boundary.

### Request schedule

Use the high 16 bits for the domain. The zero-based observer hand
index is i. Generators share the underlying redraw, auction keys
and card keys within a hand. All offsets are absolute, including
forced and skipped slots.

| Domain | Low bits |
|---|---|
| dd40, dd41 | Base deal and redraw i |
| dd42 | Auction 256i + turn |
| dd43 | Card 256i + number played, or 256i + 52 for exchange |
| dd44, dd45 | Proposal banks zero and one, indexed by view |
| dd46, dd47 | Pricing for these two banks, indexed by view |
| dd48 through dd4a | Three additional pricing streams on bank zero for hands 0 through 3 |
| dd4b through dd4f | Unused |

Index views by 12i + 4g + s for generator g and stage s in order
later bid, unjoined choice, first play, first play after a void. Use
the first slot on an overlap. Enumerate skipped slots too. Reserve
the physical alias keys, each proposal offset, both forms of the A
pricing seed and all 256 absolute event offsets per pricing stream.
The schedule contains 325,296 distinct keys. Keep dd50 through dd5f
provisional for separate review.

### Reproduction and verification

Follow the [native preflight](ORDERED_PROBE.md#paired-auction-length-checks)
on a separately approved test executable. Save plain and exact-budget
outputs and meter rows. Require byte equality and one-visit-short
failures. Only synthetic requests can exercise the fixed bypass. Keep the 28-file
`smoke/` directory and its sibling `files.sha256` next to the executable
for the freeze. Include its teacher, half and one request files in
the paths list. These controls are outside the pilot budget.

Use the same clean, pinned checkout for the following commands. All
output paths must be fresh and outside the checkout. The paths list
contains the prior 440 request paths with multiplicity and any newer
synthetic controls. Reconstruct those 440 from the previous 372-path
list, the eight responder inputs and one truth request, five stopped
pilot inputs including the failed bank, and 54 single-sweep pilot
inputs. The lead archive adds another 290 stage inputs and its truth
request. The inventory reads requests and seals only. It also checks
the position library, six sampler seals and all 599,379 earlier lead
reservations. Require a separate digest review before freezing.

```sh
uv run --no-sync python -m experiments.mechanism.length_history \
  "$LEAD_ARCHIVE" "$PATHS" "$LIBRARY" "$RESPONDER_FREEZE" \
  "$OUTER" "$PRIVATE" "$PICKER" > "$INVENTORY"
uv run --no-sync python -m experiments.mechanism.length_cost freeze \
  "$ROOT" "$PROBE" "$SOURCE" "$SHA" "$INVENTORY" "$INVENTORY_SHA"
```

Only after separate approval of the exact source, executable, exclusions
and freeze, run the single serial collector. Share the local index at
startup. Audit reads the saved stages without invoking Rust.

```sh
nice -n 15 uv run --no-sync python -m experiments.mechanism.length_cost run "$ROOT" "$FREEZE_SHA"
uv run --no-sync python -m experiments.mechanism.length_cost audit "$ROOT" "$FREEZE_SHA"
```

The ledger carries one balance from the teacher file through at most
five bank files. Each view has adjacent 0.5 and 1 requests. Audit
each actor and ordered menu against the teacher and actual pricing keys against
the requested seed. Check each arm's work, both charges, proposal order,
weight moments, short-history identities, constant predictions, and the
first bank's unit controls on extra pricing repeats. The terminal record
covers costs and coverage. Forecast accuracy needs new disjoint data
and a separately reviewed reader.

## Proposed assessment

The pilot used 2,300,166,408 visits on 48 trajectories and 243 paired
comparisons. It produced 87 distinct eligible views. Only five of the
16 strong games reached a voluntary first play, split 0, 0, 2 and 3
in opening order. Eleven ended in redeals. No pilot truth or forecast
scores informed the assessment.

Assign **96 independent observer hands, 24 per opening position**.
For each hand use two independent legal redraws of the remaining
cards, three generators per redraw and all 576 trajectories. Retain
compulsory declarations, redeals, missing stages, weak support and
all overlaps. No replacements. The single inclusive cap is **36 billion
visits**. Scaling the pilot by twelve projects 27,601,996,896 visits.
The allowance of 30.4% above that projection cannot guarantee completion.
Keep the same failure and overshoot rules. Do not release labels for
an incomplete collection.

### Why two redraws

Hold total redraws at 192. The table shows expected counts of independent
hands with at least one eligible strong first play using the pilot rate
5/16. One scenario assumes independent eligibility. Another uses
beta-binomial eligibility with parameters 5/16 and 11/16, giving
within-hand correlation 0.5. The last assumes a hand always or never
qualifies. One pilot redraw per hand cannot identify this correlation.

| Hands × redraws | Independent | Beta-binomial | Perfect correlation |
|---|---:|---:|---:|
| 192 × 1 | 60.00 | 60.00 | 60 |
| **96 × 2** | **50.63** | **40.31** | **30** |
| 64 × 3 | 43.20 | 30.74 | 20 |
| 48 × 4 | 37.28 | 25.01 | 15 |

Two redraws preserve the most hands among these designs that allow
within-hand checks. With independent eligibility they project 9.38
hands with two qualifying redraws, or 19.69 under the beta-binomial
scenario. Using the four pilot position rates separately under
independence projects 40.5 hands with at least one eligible redraw.
Position coverage remains uncertain.

### Assignment and observation checks

For observer hand i from 0 to 95, retain the pilot's clockwise assignment
and use frame f = 2i + w for redraw w in {0, 1}. Use dd50 for the base
deal indexed by i and dd51 for the redraw indexed by f. Use the same
base deal and observer for both redraws. Apply the pilot schedule with
domains dd52 through dd5a, replacing i by f in the 256-turn offsets
and in the view slot 12f + 4g + s. Keep dd5b through dd5f unused.
The extra pricing repeats apply to both redraws of the same six
preassigned hands per position, at within-position indices
0, 4, 8, 12, 16 and 20.

Keep the exact native executable from `4ad6fec` with SHA-256
`d6da40139892fbb864313a8855836923b181dfee48b7db2e084b4d1e7c3d6a69`.
Its `Fixture::start` compares the original observer hand after every
redraw with the base deal before emitting any step. The reader verifies
request order, the shared observer, dealer, turned card and declaration.
For every shared action prefix within a frame it compares the acting
seat, observation fingerprint, legal menu, groups and public state.
It also compares the observer's identical bidding prefixes across
redraws. After exchanges and disclosures the public information can
differ between redraws. Preserve these differences.

For every stage and opening position report hands qualifying on zero,
one and two redraws, by generator and at the intersection of all three
on the same redraw. Report the within-hand spread of paired forecast
loss changes where both redraws qualify. Keep single-qualifying hands
in the primary analysis. Preserve the strong first-play primary, both
regular banks, all sensitivity analyses and the hand-level uncertainty
calculation above. Extra pricing repeats remain diagnostic.

### Assessment commands and gates

Keep the pilot inputs and `e1868f6` immutable. Rebuild the previous
inventory plus all six pilot request files. Verify its 325,296 reserved
keys, including unused positions. Require uniqueness and direct and
companion exclusion checks for the 3,903,456 new keys before using
the proposed domain. Review the registration and inventory first.
Use the archived synthetic controls and probe for the separate freeze.

```sh
uv run --no-sync python -m experiments.mechanism.length_history \
  "$LEAD_ARCHIVE" "$PATHS" "$LIBRARY" "$RESPONDER_FREEZE" \
  "$PILOT_STUDY" "$OUTER" "$PRIVATE" "$PICKER" > "$INVENTORY"
```

Only after an independent inventory review, use the same freeze, run
and audit command forms as above from the new clean registration
checkout, with fresh paths and separate clearance for collection.
The collector emits forecasts and work records. Require a verified
completion seal before requesting an independent native label export
and a verified label seal before scoring. This registration does not
authorize any of those steps.

## Separate replay and scoring gates

Work from a new clean reader checkout. Keep generation at `113d1b0`
and verify the 36-billion-visit balance by running the registration's
full audit there first. Wait for independent verification of its terminal
checksum and explicit approval of the replay step. Supply the approved
checksum, not a value discovered by the reader. Both output directories
must be fresh, external siblings of the study directory.

```sh
uv run --no-sync python -m experiments.mechanism.length_seal \
  "$ROOT" "$APPROVED_COMPLETE" "$TRUTH"
```

This step reconciles the registration, all file hashes, commands,
balances, requests and trajectory support. It then invokes only the
pinned native `ordered_labels` replay on the selected prefixes in
teacher order. This path computes legal support and original hand facts
without calling a tree search. It has no visit receipt. Keep the final
forecast balance unchanged. Verify public facts, actor, cards, menus,
voids, action order and original strength counts. Seal the replay outputs
without evaluating any prediction.

After a separate independent label check and scoring approval, pass
the approved label digest on the same clean reader revision.

```sh
uv run --no-sync python -m experiments.mechanism.length_report \
  "$ROOT" "$APPROVED_COMPLETE" "$TRUTH" "$APPROVED_LABELS" "$REPORT"
```

- `banks.jsonl` records each pair once, including all pricing repeats,
  losses with both alternative floors, raw zeros, uncertainty support,
  total variation from A and U, strength errors and visits. A and U
  agree between calls. A work is recorded once per pair in this file
  and billed twice in the collection ledger. U has no extra pricing.
- `groups.jsonl` reports every generator, stage, scope and history band.
  Common coverage requires all three generators to reach the stage on
  the same redraw before applying each generator's event band. Exclude
  empty owner sets from owner estimates only. Each contributing hand
  has one vote. Report raw reliability frequencies and ESS tails across
  regular banks. Report signed errors by clockwise offset and public
  roles as reconstructed by Rust.
- Bootstrap whole eligible hands within each opening position. Use
  10,000 paired resamples with analysis seed 20261229. Preserve empty
  positions and omit the equal-position sensitivity when any is empty.
  The within-hand owner check reports both regular-bank averages and
  the absolute difference between redraw effects where both qualify.
- `adverse.jsonl` includes every net increase in primary-floor owner
  loss per view versus A or v2 after averaging the regular banks.
  Individual reversals remain in the bank records. `noise.jsonl`
  compares changes across four pricing seeds on bank zero with changes
  across the two regular banks. Only repeat indices 0 and 1 contribute
  to main effects.
- `summary.json` includes both input seals and observed support.
  `report.md` is the human-readable review. `seal.json` binds the
  completed output files to the two approved input digests.

No readout in this protocol changes the live reference.
