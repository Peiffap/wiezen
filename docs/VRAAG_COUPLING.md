# Can four private draws give steadier owner forecasts?

The cost pilot passed. The [fresh assessment proposal](VRAAG_ASSESSMENT.md)
records its coverage and freezes the two variance comparisons for review.

**Design only. Stop for low exposure or excess cost first.** Keep Rust A
and opt-in v2 unchanged. Before considering an assessment, require a
separately approved [cost-only pilot](VRAAG_COUPLING_COST.md) of 16
fresh observer hands, four per opening position, two redraws each.
Use the paired banks and costs below without reading forecasts.
Under strong bidding require at least
four distinct hands with an eligible response and a non-tied slot, and
such exposure on at least 20% of all first voluntary later-bid views.
Require each orientation arm's total pricing visits within 5% of A on
the full strong panel. Report per-arm ratios by generator, including
unchanged histories and positions where exposure is impossible. A missed
threshold, broken identity or incomplete ledger ends the pilot. No replacement,
labels, scoring or sizing from outcomes.

The proposed payoff is **at least 10% less variance in normalized owner
probabilities** against each of two controls on fresh strong later bids.
These are screening thresholds chosen before measurement. The
[seed diagnostic](BID_PRICE_NOISE.md) found lower pricing variance for A
than v2 already, with uncertain excess loss against uniform weights U.
Its 24 hands are excluded. This idea cannot fix the adverse single
Misérie event in that panel.

## What can change safely?

[Outer stratification](EXPERIMENTS.md#stratifying-legal-deals-by-completion-count)
balanced 256 completion intervals. Grouped bids averaged −0.02 points
[−0.16, +0.12]. [Deeper volunteer prices](VOLUNTEER_POOLS.md) cost about
four times as much. Within a bidder, `auction::Trials` reuses trees across
the four ordered worlds. Changing their dependence can change prices,
Vraag invitations, opt-out and clipped best-alternative regret. Instead,
couple **different proposal ordinals** for one historical action.

- Use the first non-own Bid whose public pre-action prefix has standing
  Vraag and permits Meegaan, whatever the observed response. Keep passes,
  joins, overcalls and later displacements. All other events retain A.
  Leave fixed deals, forced actions, declarations including anonymous
  Troel or Troela, exchanges and play untouched. No eligibility from the
  actual hidden deal, future actions, final contract or available signal.
- In `auction::Bidder::sample`, first take the ordinary legal draw. Fix
  that hypothetical actor's entire hand, the dealer's turned card, all
  public cards and every ace. Within each suit reverse the sorted list
  of remaining ranks, mapping the cards of all other seats together.
  The movable set is invariant. Applying this map twice restores the
  deal. Counts by seat and suit, trump, fixed ownership and negative
  ace restrictions survive. In this auction stratum there are no other
  hard restrictions. Both orbit members have identical conditional mass
  under `PrivateDraws`, including its exact fallback after eight rejects.
- Compare the public asker's hypothetical high-card points in the two
  deals using the Rust definition in `mechanism::facts`. A bit chooses
  higher or lower. Ties keep the original draw. Even if the asker is
  the observer, never pin the observer's private cards. Evaluate only
  the chosen member. Keep the full menu, order, four unit-weight worlds,
  nested replies and ordinary unbounded A scoring.

## Paired randomness

Use the [matched probe](../rust/src/table/ordered_probe.rs) with the
bidding observer rotated to zero. Rotate seats, prefixes, public masks
and outputs together. Check all cyclic relabelings. For zero-based
proposal i, let d(i) be i × `0x9e3779b97f4a7c15` modulo 2⁶⁴.

- Outer seed is bank seed plus d(i), wrapping. A seeds its history RNG
  with pricing seed XOR d(i) XOR `0x3f122b82`. It takes one u64 per
  included non-own Bid in order. Each bidder takes one deal ticket then
  four child seat seeds per world. Separately, v2 uses pricing seed XOR
  `0xc65348ef01259b71` XOR d(j) at **absolute event index** j, shared
  across proposals. Preserve that reference and U.
- Compare ordinary A, independent orientation and balanced orientation.
  Use a fresh independent uniform permutation of the 16 four-bit words
  per consecutive block of 16 proposals. Balanced takes successive words.
  Independent takes independent uniform indices into the same permutation
  with replacement. Keep schedule randomness separate from all proposal,
  price and nested streams. Freeze ordinal assignments before scoring.
  Take a random prefix for a short block, recording omissions. Never
  refill, compact by eligibility or carry balance into confirmation.
- At each fixed ordinal a uniform word gives four independent fair bits
  over schedule randomness. Each bit mixes the two equal-mass orientations
  evenly. This preserves that row's ordered joint law including child
  seeds. Different rows are dependent. There is no unbiasedness claim
  for normalized forecasts, adaptive stopping or decisions.

Require identical public prefixes, proposed hands, base draws, rejection
and fallback tickets, child seeds, legal menus and subsequent direct RNG
state. Require bit identity on untouched events and ties with the same
prior tree state. Changed hands may change nested paths and visits.
Count publicly eligible actions, hands, positions, affected slots, ties,
actual flips, complementary word pairs and partial blocks. Complementary words
across different hands do not guarantee opposite price errors.

## How it could fail

On a fixed proposal bank, let μᵢ(b) be the mean of wᵢ(xᵢ − p) over
private randomness given word b, where w is A's weight, x a proposed
owner vector and p a fixed center. Subtract each row's mean over words
to get δᵢ(b). With independent base streams, the trace of cross-covariance
for different rows i,k in a balanced block is
**−meanᵦ[δᵢ(b) · δₖ(b)] / 15**, since equal words are excluded. With
replacement it is zero. Different actor hands and opposite owner
indicators can reverse the sign. A common multiplier of all weights
cancels on normalization. Weight variance or ESS alone cannot pass.

## Fresh comparison only after review

Bench would freeze distinct pilot and assessment inventories, hard
all-in visit caps, sizes and schedules first. Exclude earlier keys through dd5f,
companion and derived keys, six assessment inputs and all 3,903,456
reserved [auction length](AUCTION_LENGTH.md) keys including unused slots.
Keep strong (192 sweeps), shallow (12) and uniform legal bidding separate
on paired hands and redraws. Preserve every exit and empty cell. Report
ordinary, rare, reopened, displaced and no-effect cases separately.

Use identical 128 proposals within a view. Repeat the **whole bank**
four times with independent pricing and schedule streams paired across
arms. For each uncertain card average half the squared distance between
normalized four-seat owner vectors over the six repeat pairs. Average
cards within view, eligible redraws within hand, then hands equally.
For each control separately require the paired equal-hand margin
**V(balanced) − 0.90 V(control)** and its 95% interval below zero,
plus the same visit gate. Include unchanged views. Resample whole hands
within position 10,000 times. Never treat ordinals as independent.
Only at assessment report the control variance share on publicly
eligible views. This bounds the possible proportional reduction because
all unexposed rows are identical. A zero baseline cannot pass.

Separately check owner Brier and log losses, true zeros, the same
turned-length and high-card ranked losses, calibration and ESS against
A, U and v2. Investigate harm under uniform bidding, sparse cases and
each adverse tail before proceeding. Reconcile all visits including
teachers, repeated controls, nested work, fallbacks and aborted calls.
Report allocations and schedule overhead separately. Equal draws do
not imply equal work or speed.

Only a separate decision review could authorize matched total visits,
including screening, pruning and confirmation. Preserve all gains and
losses on independent same-deal continuations, especially shallow first
play and strong after a void. At identical play prefixes A bypasses
auction weighting, giving an exact no-effect control. Engine owns any
future Rust-only probe and its removal at decision. No runtime selector.

## Cost-only Rust interface

Only the ignored tests in the Rust `rl` test build consume these files.
Use a fresh directory, a clean environment without inherited `WIEZEN_*`
settings and one serial process per stage. Preserve every input, output,
log and hash. These instructions describe synthetic controls only.

- `table::ordered_fixtures::mechanism_teacher` takes the
  [matched teacher format](EVIDENCE_MECHANISM.md) through
  `WIEZEN_MECHANISM_INPUT` and `WIEZEN_MECHANISM_OUTPUT`. Relative
  seats 5, 6, 4 and 7 mean first through fourth. Debit every search
  including exchange and play. Single actions and uniform bids cost zero.
- `table::ordered_probe::vraag::cost` uses `WIEZEN_ORDERED_INPUT` and
  `WIEZEN_ORDERED_OUTPUT`. Each line is
  `fixture prefix count bank pricing perm0 iid0`. Use a matched observer
  token, comma-separated action IDs or `-`, 1–128 proposals and four
  decimal u64 keys. Add the zero-based block number to each schedule
  root. Generate the permutation and 16 with-replacement indices before
  pricing. Use the existing Rust shuffle and 32-bit ticket draw.
- Set `WIEZEN_VISIT_CAP` to the remaining ledger balance. A capped
  success prints exactly one `charged used remaining` line after flush.
  Stop at the first error. Debit completed calls including failures.
  An overrun reports the excess and has no success marker. A pricing
  failure identifies case, ordinal, arm and cumulative file debit.
  Preserve partial files. No trial is authorized by this interface.

The case number i and proposal ordinal q start at zero. Header and event
rows precede the proposals. The four arm records follow each proposal.

```text
case i Auction fingerprint observer included target_j target_k
event j k actor observed status v2_seed legal_id ...
row i q deal balanced_word iid_word non_ties high actor_views
arm i q arm flips visits worlds invite_visits accept_visits attempts fallbacks direct nested path menu
end i count total_visits
```

- Target indices are both `-` when absent. At absolute index j, `own`
  has `-` for compact index k and seed. For `include`, k counts preceding
  non-own events. The v2 seed comes from the actual price call. Preserve
  every ordered legal ID. Seats in event rows are absolute.
- Deal, actor_views and the last four arm fields are 16-digit lowercase
  hexadecimal digests. Actor views cover included pre-action prefixes
  and hypothetical bidder hands in order. Other numeric fields use
  decimal. The low bit refers to slot zero. High is the subset of non-ties
  where the base hand gives the asker more points. Independent I and
  balanced C flip exactly `(word XOR high) AND non_ties`. A and shared
  v2 B never flip. No target gives zero masks even with nonzero words.
- Debit A, I, C, B in order. B uses the v2 defaults, with the supplied
  pricing key directly. U incurs no search. Visits and private worlds
  include nested calls. Invitation and acceptance visits are disjoint
  subsets. Attempts count ace-limit trials, fallbacks count switches
  to exact sampling. Direct covers historical seeds, four tickets per
  actor, their 16 child seat seeds, sampler words and original hands.
  Rust compares these inputs exactly across the three A calls before
  emitting digests. Nested tracks subsequent stream words, path tracks
  tree actions and menu tracks priced IDs. A changed orientation can
  change nested work. No weights, forecasts or labels are emitted.

For an approved preflight run the named tests with
`--ignored --exact --test-threads=1 --show-output`, once without a cap,
once at the summed visits and once one visit short. Require identical
successful output bytes, exact accounting and rejection of the short
run. Run the non-ignored Vraag controls and
`sampling::tests::private_ace_fallback_keeps_the_exact_deal_and_rng_position`
on the same binary. Use these two teacher requests.

```text
0@6@171 1000 1 4 UniformLegal 1 128 2000
0@7@171 3000 2 4 A 1 1 4000
```

Use these three bank requests. For repeat identity checks change only
pricing, perm0 and iid0 by adding 1000, 2000 or 3000 to all three fields
in separate files. Charge each call in full.

```text
0@6@171 53 1 501 601 701 801
0@4@171 53,52 16 502 602 711 811
0@5@171 52,53,52,52 1 503 603 721 821
```
