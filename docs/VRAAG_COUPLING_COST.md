# Cost and exposure proposal for four-world Vraag pricing

**Archived pilot.** Use a clean checkout of
[`82f3c51`](https://github.com/Peiffap/wiezen/tree/82f3c518070903bc85cc94236c0eb607e3311e6a0854b282f11b08379ec7764b)
for every command below. The [assessment registration](VRAAG_REGISTRATION.md)
uses a different driver and a fresh namespace. See the [pilot results
and seals](VRAAG_ASSESSMENT.md#what-the-pilot-established).

The [coupling design](VRAAG_COUPLING.md)
keeps the ordinary Rust A price and compares two ways of choosing between
a legal private deal and its rank-reversed counterpart. The pilot measures
how many hands the intervention can affect and how much work it costs.
It cannot establish a variance reduction. The playing policy is unchanged.

## Pilot decision

Proceed to assessment design only if **all** of these checks pass.

1. Complete every assigned trajectory and every required bank with intact
   identities and a reconciled total of at most **6,000,000,000 tree visits**.
2. On strong bidding, expose at least **four distinct observer hands**
   and **20% of first voluntary later-bid views**. Use integer counts
   `5 × exposed_views ≥ all_views`. An empty denominator fails.
3. On those same strong trajectories, each orientation arm must cost
   within **5%** of ordinary A pricing, including unchanged views.
   Check the two inequalities separately against the same positive
   denominator. For each arm X require `95 A ≤ 100 X ≤ 105 A`.

Stop on any missed gate. Do not replace hands, extend the sample or
change thresholds. No forecasts, hidden hands, labels, scores, decisions
between arms or timing results enter this readout. A future test would
need separate approval and fresh data. Its 10% target concerns variance
of normalized owner predictions across entire repriced banks. The
exposure fraction alone cannot establish that improvement.

## Sampling and exposure

Assign 16 consecutive independent base deals in four blocks. Within each
block assign one observer in each opening position in clockwise order.
Use the [archived teacher conventions](https://github.com/Peiffap/wiezen/blob/113d1b0bae62a20164a0f1b3a863d799e4968b1e3ee6a979765be55bb2a12c99/experiments/mechanism/length_panel.py)
with relative aliases 5, 6, 4, 7. Hold each observer hand fixed through
two independent compatible redraws. On each redraw run the same starting
frame through all three auction generators, in order.

| Generator | Bidding | Play |
|---|---|---|
| Strong | 192-sweep Rust A | 12-sweep Rust A |
| Shallow | 12-sweep Rust A | 12-sweep Rust A |
| Uniform | Uniform legal choice | 12-sweep Rust A |

Keep initial effort four for Rust A bidding, native exchange handling and the
256-step bound. Preserve all 96 trajectories through exit, including
redeals, declarations and missing stages. Use only the observer's first
voluntary auction bid with a nonempty prefix and more than one native
action group. Exclude the separate unjoined choice and card play from
the bank requests. Verify assigned position, observer hand, dealer,
turned card, declaration and frame identity across generators. At every
shared prefix compare the actor, observation fingerprint, legal menu
order and groups. Across redraws check the observer at shared auction
prefixes. Expect eight trajectories per position and generator.

- One view is one hand, redraw and generator reaching that stage.
  Public eligibility requires a prior non-observer bid whose pre-action
  prefix has standing Vraag and permits Meegaan. Target the first such
  action, including passes, joins and overcalls. Apply the exclusions in
  the design. The observer's own response never qualifies.
- An eligible view is exposed if **any** ordinary target draw has unequal
  asker high-card points across its two orientations. Take the union over
  four repeats, 128 proposals and four private slots. Count the view once,
  regardless of how many slots qualify or whether either arm actually
  flips a card. Count its observer hand once even if both redraws qualify.
- Count all later views in the denominator, even when no target exists.
  For example, an observer immediately responding to an opening Vraag
  sees no earlier response. Show all positions, including structural
  zeros. Separately report assigned hands, hands with 0/1/2 later views,
  publicly eligible and exposed views and hands, ties, non-tied slots
  and actual flips per arm. Report complementary word pairs within each
  block separately from actual flips. Report each generator and common redraw
  support without conditioning on a future action or contract.

## Charging work

Use a single serial balance across teacher and bank processes. Run
teachers first. Then for each view in trajectory order, take repeats
0–3 in order. All four use the same 128 ordered proposals. Each repeat
reprices the entire bank with fresh pricing and schedule streams.
There are at most 96 views, 384 bank calls and 49,152 proposal evaluations
per pricing arm.

At each ordinal charge **ordinary unbounded A**, **independent
orientation**, **balanced orientation**, then **one shared ordered v2**
in that order. Replay the full non-own bidding history in each A arm,
with four private worlds per included bidder, original menu order and
nested width two. Even a no-effect view gets all three actual calls.
Keep ordinary v2 at four worlds, width two, scale two, 5% uniform
mixture and exponent 0.5. U reuses the proposals without tree work.

For each generator, the denominator A is the sum of actual inclusive ordinary
A history visits on **every** required proposal and repeat, once each.
X is the corresponding sum for that variant. Include earlier and later
untouched events, nested invitations, acceptances, fallbacks and discarded
search work within each call. Nested counters are breakdowns. Never add
them twice. Report ratios by generator and by position, showing unavailable
ratios for zero denominators. Only the pooled strong ratios gate the pilot.
Keep teachers and v2 outside these ratios and inside the single total.
Report private draws, sampler attempts and schedule work separately.
Identify any unmetered costs such as allocation overhead explicitly.
Equal draw counts do not guarantee equal visits.

Pass the remaining balance to each process. Debit each native teacher
step including exchange and play, then each completed pricing call before
the next. Record the input and output hashes, invocation and source pins,
opening balance, component charges and closing balance. Require one
matching native success record per process. An exhausted balance with
pending work, an error, a mismatch or an overrun stops collection.
Keep partial files and the failing stage, case, repeat, proposal and arm
as applicable. Report actual work through the failing call and any
overshoot. Mark unknown partial work explicitly. No success seal, retry
or refill on failure.

## Planning estimate from published totals

The [earlier assessment](AUCTION_LENGTH.md#coverage-and-cost) used
17,714,394,364 teacher visits across 576 trajectories. Scaling to 96
gives **2.952 billion**. Its 154 + 163 + 120 later views imply 437/6
views at the same mix, or about 291 bank calls with four repeats.

The [extra-repeat subset](BID_PRICE_NOISE.md#results) had 38 + 41 + 25
later views. The two exponent calls each paid A and ordered pricing,
giving `2 × (2 × 437 + 3 × 104) = 2,372` later calls. Attribute all
2,658,169,880 A visits to those later calls as a conservative average proxy.
This includes work at other bidding stages. For v2 use the pooled
6,310,675,224 ordered visits across 2 × 3,138 calls.

| Scenario | Assumptions with teacher cost fixed | Billion visits |
|---|---|---:|
| Prior mix | 4 × 437/6 banks, three A costs and one shared v2 per bank | 4.225 |
| High cost | All 384 banks, two variants at 1.05 A each, all ordered work attributed to 2,372 later calls | 5.308 |
| Proposed hard cap | One balance including failed work | 6.000 |

The cap leaves about 42% over the first estimate. Neither scenario
bounds future costs. Changes in auction length, hand mix and nested
branches may exhaust the balance.

## Proposed inventory, pending an independent audit

Keep **dd60–dd6f provisional** and **dd70–dd7f unavailable to the pilot**.
These are high 16-bit namespaces. All indices start at zero. Let i be
the hand, f = 2i + redraw, g the generator in table order, v = 3f + g,
r the repeat and b the block of 16 proposals. Never renumber a missing
view. Reserve even skipped turns, forced choices and ineligible blocks.

| Domain | Low 48 bits | Sharing |
|---|---|---|
| dd60 | i | One base per hand |
| dd61 | f | One redraw per frame |
| dd62 | 256f + turn | All 256 auction slots, shared across generators |
| dd63 | 256f + cards played, 256f + 52 for exchange | Shared across generators |
| dd64 | v | One proposal bank across four repeats and all arms |
| dd65–dd68 | v in domain dd65 + r | One pricing root per view and repeat |
| dd69 | 8(4v + r) + b | One fresh permutation per block, shared by orientation arms |
| dd6a | 8(4v + r) + b | Separate with-replacement index stream for independent orientation |
| dd6b–dd6f | Unused | No pilot allocation |

Supply both block-zero schedule keys explicitly. Rust adds b from 0 to
7 to each, with no extra XOR. Each block permutes all 16 four-bit words.
Balanced uses successive entries. Independent draws 16 independent
uniform indices with replacement into that same permutation. Record
both schedules by ordinal before evaluating prices. Never reorder by
eligibility. There is no partial block at 128 proposals.

Check that each balanced block contains each word exactly once. Index
private slots from the low bit. Let N mark non-ties and H the slots in
N where the original deal gives the higher asker count. For each
orientation arm verify its flip mask equals `(word XOR H) AND N`. Require
H to be a subset of N. With no target both masks and all flips are zero.
Keep schedules for those ordinals too.

Use the [paired seed rules](VRAAG_COUPLING.md#paired-randomness).
With d(k) = k × `0x9e3779b97f4a7c15` modulo 2⁶⁴, reserve the following
top-level slots. These are counts from the design, pending enumeration.

| Component | Count | Derivation |
|---|---:|---|
| Teacher and deal | 11,600 | 16 + 32 × (1 + 256 + 53 + 52 physical aliases) |
| Proposals | 12,288 | 96 × 128, bank + d(k) wrapping |
| Pricing and events | 196,608 | 96 × 4 × (128 A roots + 128 A parents + 256 v2 events) |
| Schedules | 6,144 | 96 × 4 × 8 × 2 |
| Total | **226,640** | Count offset-zero roots and deliberate reuse only once |

Reserve each card seed XOR `0x72616e6b706c6179`. For proposal k use
price XOR d(k) and its parent XOR `0x3f122b82` in all three A arms.
A advances the parent RNG only on included non-own bids. Audit both
the absolute history index and compact A index. For v2 use price XOR
`0xc65348ef01259b71` XOR d(j) at absolute event j, including skipped
slots in the reservation. Reject out-of-range histories. Randomly
drawn bidder tickets, orientation indices and child seeds require
native traces. They are distinct from these deterministic reservations.

Before any freeze, reproduce the [prior inventory](AUCTION_LENGTH.md#archived-reproduction)
at `113d1b0` including the 740 prior request digests, library and
six sampler seals. Add the six #201 stage input digests in ledger
order, preserving multiplicities, plus later controls and any intervening
work. Verify the prior ledgers, all earlier excluded ranges through dd5f,
599,379 earlier lead reservations, 325,296 dd40 slots and 3,903,456 dd50
slots. Include the stopped dd00 range. Check all proposed keys and
derived offsets against each other, the earlier sets, physical aliases
and companion masks including `0x2fee8749d38d86b4`. Reject unexpected
collisions. Record exact exclusions, reservation counts and digests for
independent verification. Never substitute a seed after looking at a hand.

## Checks required before release

1. Pin the source, Rust tree, executable, harness, compiler, settings
   and checksums. On synthetic controls verify ordinary A parity, the
   legal involution, tied and changed orientations, skipped actions,
   cyclic seat rotation, rejection and exact fallback, all 16 words,
   partial-block prefixes and unchanged following RNG state.
2. Check ordered proposal identities across all four repeats. Match
   each event to the teacher actor, chosen ID and ordered legal IDs,
   including own skips. Check actual v2 event keys. Within a repeat
   require the three A variants to agree on base draws, actor and menu
   fingerprints, original deal tickets and four child seat seeds.
   Record nested work and path hashes separately. Changed hands can
   legitimately alter nested paths.
3. Reconcile native and independent sums at step, proposal, arm and
   process level. Test plain versus exact-budget byte equality and
   one-visit-short failures without a success marker. Keep synthetic
   preflight accounting separate from pilot work.
4. Require a reviewed cost-only output schema, complete frame and
   assignment checks, fresh isolated output paths and separate launch
   clearance. Seal counts, digests and the ledger only. No forecast
   comparison or truth export belongs to this pilot.

## Staged cost harness

The reader targets the [Rust cost interface](VRAAG_COUPLING.md#cost-only-rust-interface)
at `f6054acc1d9cc12f4d98b39f191be3b75901452b4c3032afa5d54ea7f216ac9f`.
Registration, collection and independent readback are separate steps.
These commands do not grant clearance. Keep the current registration
checkout clean and keep all output outside the checkout.

### Read-only checks

Use the original probe directory with `compiler.txt`, `files.sha256`
and `smoke/`. The five inputs in order are the teacher and bank repeats
0–3. The controls reader checks all 37 files. Each capped successful
output must equal the corresponding plain output byte for byte. Verify
the five one-short failures and all six native fixture checks.

Use a separate clean checkout of `113d1b0` for archived inventory code.
Use the #201 assessment parent containing `study/` and `truth/`.
Supply the same [prior paths](https://github.com/Peiffap/wiezen/blob/113d1b0/docs/AUCTION_LENGTH.md#assessment-commands-and-gates)
in the same order. Keep the original file multiplicities, including
the six earlier meter aliases. Include all six #201 stage requests,
the #202 replay request and the five new control requests. Only
request files, pinned metadata and archived reservation logic are
needed. The inventory reader never reads forecast or label outputs.

```sh
uv run --no-sync python -m experiments.mechanism.vraag_cost controls "$PROBE_DIR/smoke"
uv run --no-sync python -m experiments.vraag_history \
  "$ARCHIVE_201" "$ASSESSMENT_201" "$LEAD_ARCHIVE" "$PATHS" \
  "$LIBRARY" "$RESPONDER_FREEZE" "$PILOT_STUDY" "$OUTER" "$PRIVATE" "$PICKER" \
  "$PROBE_DIR/smoke/teacher.in" "$PROBE_DIR"/smoke/bank{0,1,2,3}.in > "$INVENTORY"
```

The proposed inventory contains 752 request digests, 42,576 distinct
large request and library keys, 883 sampler streams and 3,767 synthetic
control slots including derived values. These counts can overlap.
The 226,640 proposed pilot slots must all be distinct. Slots for skipped
work still count. Recheck intervening studies before registration.

| Artifact | SHA-256 |
|---|---|
| Rust executable | `03660d0c890b8602ba6ddde22ef1e306282a39e5cb7e7954803aaab32a9af132` |
| Synthetic manifest | `377dadf71fffd702af66a2c9e67ba1802701f374653660ec51c6fa7d41ad0665` |
| Archive and pilot inventory | `58e2d947884308528fba7aba9e3c220c948271d6366b608e401347c81fb640b5` |
| Proposed slots in reservation order | `2853cd7deed1ddadf6dc3ed93b9f60f3f7ce365deb7c77a2dbf21924c6d6c717` |

### Separate approval gates

After independent inventory and source approval only, use a fresh
absolute path for `ROOT`. Register the reviewed inventory by digest.
Verify the resulting registration and obtain separate launch clearance.

```sh
uv run --no-sync python -m experiments.mechanism.vraag_cost freeze \
  "$ROOT" "$PROBE_DIR/probe" "$INVENTORY" "$INVENTORY_SHA"
```

After launch clearance only, use the same clean harness and approved
registration hash. Share `index.html` at start. Keep one serial worker
and stop at the first discrepancy. Run the independent audit only on
a complete collection.

```sh
nice -n 15 uv run --no-sync python -m experiments.mechanism.vraag_cost run "$ROOT" "$FREEZE_SHA"
nice -n 15 uv run --no-sync python -m experiments.mechanism.vraag_cost audit "$ROOT" "$FREEZE_SHA"
```

The ledger charges the complete teacher file first and passes the
remaining balance to one bank process. The bank file uses four consecutive
rows per qualifying view, in teacher order. In the summaries `I` and
`C` are independent and balanced orientation, `B` is the shared v2.
Report the three strong gates even when one fails. A complete record
can still have `passed=false`. Missing denominators produce null ratios.
A failed process instead retains partial files and `incomplete.json`.
No stage can append to a previous attempt. Schedule counts are recorded
separately. This reader measures neither allocator overhead nor elapsed
speed and cannot authorize a performance claim.
