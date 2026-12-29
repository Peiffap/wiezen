# Does observing the opening lead improve hidden-hand forecasts?

**Design only.** Keep Rust A as the reference and ordered_outer_v2 opt-in.
Test the information in one observed physical card. The [opening
decision study](ORDERED_LEADS.md) examines bidding evidence for the leader.
Here the card has already been played and the next seat is deciding.

## Freeze the observations

Use consecutive, fresh synthetic deals. Keep every exit and the original
dealer and seats. Play one ordinary Rust A auction at 192 fixed sweeps
(initial private effort four), through any unjoined decision, exchange
or refusal. Before any card is down, save the public state and privately
retain the leader's own hand for generation. Use two branches of the
**same deal and completed auction**.

1. The teacher selects with Rust A at 12 fixed card sweeps and plays
   the actual physical card via `Policy::execute`.
2. The negative control samples uniformly over physical legal cards,
   regardless of hand strength. Use the same forced opening if required.
   Draw independently of the teacher. Keep coincident choices.

Apply each lead through `Game::step`. The primary observer is the seat
to act immediately afterwards, with exactly one card down. Include an
observer who has only one reply. Retain redeals, public compulsory
openings, disclosures and missing opportunities in the coverage counts.
No replacement by a later free play. No later actions enter the study.

Use public compulsion to identify forced controls. The number of groups
in the real leader's private hand cannot select cases or change any
forecast. After sealing, report voluntary leads with at least two actual
groups separately from single-group deals. Preserve every observation
in the public eligibility stratum. Do not select by which model benefits,
by the lead's estimated likelihood or by whether the two branches agree.

## One additional factor

On each branch draw two independent banks of 128 legal completions
conditional on the observer's private hand and all current hard public
facts. Reuse the [native bank and owner controls](EVIDENCE_MECHANISM.md).
Within each bank share the ordered proposal tickets, deals, bid event
indices, pricing seeds and v2 weights between all arms. Keep every
ordinary v2 setting, including the four-world, width-two bid likelihood
and its history normalization. Include displaced bids, exchanges and
unjoined acceptance exactly as before.

For each completion reconstruct the leader's view **before** the lead.
Return the observed card to the recorded leader and use the hands
after any exchange. Retain the public turned card evidence, prior
refusals, revealed partners, forced opening and every hand already
exposed under open Misérie. Rebuild the recorded public prefix with Rust
replay and transitions on the proposed original hands.
Require the same disclosure, contract, leader, exchange outcome and
next-observer fingerprint after the lead. Do not expose a card as public
merely because it was led later.

The original auction scorer still restores pre-exchange hands. Only
the hypothetical leader's own cards and then-public information may
reach the lead search. Never supply the observer's private cards,
other proposed hands, the generator's seed or later information.

Use `baseline::card_choices` and the same `CardChoices` membership used
by physical execution. For each proposal let L be the physical legal
count and m the size of the observed card's group in **that proposal**.
Make K = 4 independent 12-sweep Rust A calls through `baseline::select`,
with fresh work, no fixed outer deal and no lead feedback. Let h count
how many selected representatives match the observed representative.
A selected group plays each member with probability 1/m. Integrate
over this physical draw instead of simulating a second alias lottery.

| Arm | Factor multiplying that proposal's v2 weight |
|---|---|
| Bids alone | 1 |
| Smoothed lead | `(h / m + 1 / L) / (K + 1)` |
| Raw diagnostic | `h / (K * m)` |

The uniform term is expected probability mass, with no random extra
vote. Multiply once outside the auction likelihood, then normalize once
over the bank. This is a fixed support safeguard. Do not fit K or the
mixture. No card features, conventions or frequency priors.

- Absent, publicly forced and own leads are identity controls. Skip
  private lead pricing and return the exact v2 bank. Never infer intent
  from a compulsory card or count the observer's own choice.
- If a proposed leader has only one legal group, every selection would
  match. Use h = K, m = L and exact 1/L for both lead factors without
  searching. This supplies no preference over a uniform physical lead.
  For a constant positive factor preserve the original weights exactly.
- Never exclude a legal deal because h = 0. Keep it in the smoothed
  arm. In the raw diagnostic retain zero contributions explicitly.
  If all raw contributions vanish, record unsupported and copy the
  original v2 bank for the unconditional raw comparison. Also show
  supported-only raw results with denominators. No raw path in play.
- Invalid replay, illegal observed card, inconsistent ownership,
  nonfinite values, invalid baseline mass, incomplete search or a
  mismatch in shared traces invalidates the run. Preserve the error,
  work and original input. Never refill, resample or silently omit.

## Primary comparison and checks

**Primary** is smoothed lead minus bids alone in mean owner negative
log loss on the Rust A branch. Lower favors lead evidence. Use the
publicly voluntary, one-card-down views. Exclude the played card,
private or publicly known cards and owners mechanically determined
by hard constraints. Determine feasibility independently of sampled
support. Average card losses within bank, then bank losses within
deal, then equally across eligible deals. Preserve zero differences.
Count views with no scoreable cards separately. Keep the primary
denominator independent of true group count, raw support and label.

Use the existing owner scoring convention with a reporting-only
0.001 mixture over mechanically feasible owners. Negate the mean
natural log probability assigned to the true owner.
Show the 0.0001 and 0.01 checks, unfloored true-owner zeros,
Brier loss, original turned-suit length
and high-card ranked losses by seat, and the leader separately.
Show 10,000 paired whole-deal bootstrap resamples, 95% descriptive
intervals, leave-one-deal ranges and the worst gains and losses.

Run the same inference on the uniform physical branch. Its lead
carries hard ownership information, already in the v2 bank, and
has constant selection probability across compatible deals. Check an
exact 1/L control against v2. An apparent gain from modeled intent
on uniform leads calls for investigation. Report both branch-specific
populations, common eligible deals and common scoreable cards, including
changes in the physical lead and scoreable support. Verify that the
contract, exchange and next seat agree across branches.
Pair by deal even if conditional proposals differ across branches.
Identical realized observations must give identical results on
identical streams. Report joined Vraag roles, displaced bids, seat,
open disclosure and forced controls without combining them into a
second primary endpoint.

For each bank report raw hit counts, group sizes, fraction of zero
hits, v2 mass on those zeros, all-zero frequency, fallback counts,
effective sample size, largest normalized weight, between-bank
variation and coverage. Record proposed and accepted deals,
likelihood calls, draws, tree visits and costs of all controls,
failed work and replays. Separate shared cost from incremental
lead work. Do not count included visits twice. Report visits per
effective sample. No time, strength or settlement claim follows.

## Streams and cost gate

Reserve the high 16 seed bits dd00–dd0f for cost and dd10–dd1f for assessment,
subject to a fresh inventory check including the private responder
assessment and all intervening work. Require disjoint direct and
derived streams, including ordered pricing and physical alias XOR
companions. Freeze manifests, exact Rust executable, harness, prior
hashes, ordered inputs and all derivations before use.

| Offset | Key in low 48 bits |
|---|---|
| 0, deal | zero-based consecutive deal i |
| 1, auction and exchange | 256i + zero-based turn, counting forced turns |
| 2, teacher lead | i |
| 3, uniform physical lead | i |
| 4–5, legal banks | i, one domain per repeat |
| 6–7, ordered bid likelihood before native XOR | i, one domain per repeat |
| 8–9, hypothetical lead calls | 512i + 4j + k for proposal j in 0…127 and call k in 0…3, one domain per repeat |
| a, descriptive resampling | 0 |
| b–f | reserved |

Use the same indexed forecast keys across the two realized branches.
Reserve skipped slots. Never advance streams based on a winner, alias,
support or control. Lock proposal order before scoring. Hash root
tickets and pricing streams separately. Compare the native v2 baseline
to an unmodified bank, verify physical mass sums to one and test
singleton, multiple-alias, forced, own, swapped, refused, exposed,
unsupported and identical-prefix cases. Change hidden cards outside
a fixed leader view and require identical choices and costs.

Propose 16 consecutive deals and a single four-billion-visit ceiling
for the cost-only pilot. Carry the remaining balance across all stages,
including the teacher and controls. Stop at a completed call boundary,
report overshoot and mark incomplete on overrun. Require exact replay,
control and balance checks. No hidden labels or outcome scores for
sizing. Freeze a disjoint assessment size, cap and seeds from coverage
and cost only, subject to separate review. Seal all forecasts and
verify the complete ledger before separately authorizing truth export
and scoring. Keep pilot and assessment records separate.

Only a credible predictive improvement with adequate support and
understood negative controls would motivate a separate seat-value
comparison. Before any use in play, match total visits including
lead pricing on disjoint cost streams, report achieved ratios and
5% and 10% subsets, fix both actions before evaluation, and use
independent common continuations with the same deal, leader, play
keys and seat utility. Retain ties and losses. Apply the
[existing harm checks](EVIDENCE_MECHANISM.md) separately. Engine owns
any future test-only Rust comparison and its retirement. Bench owns
manifests, independent scoring and scheduling. No build, pilot or
policy change is authorized by this design.
