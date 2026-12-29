# Can four private draws give steadier owner forecasts?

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
