# Can one search sweep explain an opening lead?

**Test-only study.** The [first cost pilot](OPENING_LEAD_EVIDENCE.md) exhausted
its budget with zero complete two-repeat deals. Try a cheaper model of
the leader's choice. Keep the teacher, the paired negative control and
the next player's information fixed. The question is whether one noisy
search helps predict card owners. Rust A remains the reference. This
protocol authorizes no build, data collection or change to play.

## Cost and coverage first

Propose **16 consecutive fresh deals** under one **4,000,000,000 visit**
ceiling. Run all auctions, then all paired leads, then in deal order two
independent repeats, each teacher branch followed by its uniform branch.
Keep every exit, including redeals, exchanges, refusals, compulsory leads,
matching cards, unsupported votes and observers with only one legal reply.

Require the entire ledger and every applicable bank to complete. For
useful pilot coverage require at least **six distinct publicly voluntary
deals** with both branches and repeats, including at least **four deals**
where the teacher and uniform physical cards differ. These thresholds
judge the pilot as a whole. Never select individual deals, change the
primary sample or refill a stratum to meet them. On failure retain the
records and stop. No pilot truth, forecast scores, tuning or retries.

| Per voluntary bank | First design | Proposed |
|---|---:|---:|
| Proposed deals | 128 | 64 |
| Calls per hypothetical leader with a choice | 4 | 1 |
| Fixed sweeps per call | 12 | 1 |
| Maximum hypothetical lead sweeps | 6,144 | 64 |

Linear planning from the **only completed pair** gives about 10.95 million
lead visits per voluntary bank (2,101,434,348 divided by 192) and 0.57
million bid visits per bank (2,283,516 divided by four). At the previous
mix of seven voluntary and five compulsory openings, allow 28 voluntary
banks and 48 total banks. Adding the previous 1,111,889,472 visits for
auctions and actual leads gives **about 1.45 billion visits**. This is
a planning estimate from one contract. Search setup, early settlement,
the number of legal groups and cutoffs can change work per sweep. There
is no speed or completion guarantee.

Debit every completed native call once, including checks and discarded
work. Record nested private draws separately. Carry the remaining balance
across stages. On overrun stop at the call boundary, report the overshoot
and incomplete stage, and emit no success charge. Preserve the partial
files. A missing charge, changed observation or ticket, incomplete sweep,
invalid mass or replay error also stops the study.

## Same deal, two physical cards

1. Play Rust A auctions at 192 fixed sweeps with initial private effort
   four, including unjoined decisions and exchanges. At zero cards down
   use the leader's own hand and then-public state. The teacher still
   uses **12** card sweeps and `Policy::execute`. Independently draw
   uniformly among physical legal cards on the same hand. Apply both via
   `Game::step`. Require the same contract, exchange, leader and next
   actor. Forced cards must coincide.
2. Observe exactly one card down at the next seat. On each branch and
   repeat draw 64 legal completions. Within that bank share proposals,
   tickets, event indices and ordered_outer_v2 weights (four worlds,
   width two) across all forecasts. Require the original v2 bank to match
   under the same seed. Pair seeds across branches. Different observed
   cards can change legal completions. Identical observations must
   produce identical records.
3. For each proposal replay the opening from the proposed original hands
   through the exchange. Restore the leader's pre-lead view, including
   the actual timing of public disclosures. Check that the observed card
   reproduces the observer's public state. The hypothetical leader sees
   only its own proposed hand and the public prefix. Use Rust A through
   `baseline::select` with **one** fixed sweep and private effort four.
   It compares every legal representative on one newly sampled deal.
   Keep the native tie break and check the number of evaluated groups.
   Do not interpret that one vote as a calibrated 12-sweep choice.
   Never supply the true hand, generator seed, future plays or another
   seat's private evidence.

Let L be the physical legal count and m the observed card's group size
from Rust's `CardChoices` in this proposal. Let h be one if the search
chooses that representative and zero otherwise. Use the actual uniform
execution probability within the selected group. Multiply each v2
weight once by the following factor, then normalize across the bank.

| Forecast | Factor |
|---|---|
| Bids alone | 1 |
| Primary lead estimate | `(h / m + 1 / L) / 2` |
| Raw support diagnostic | `h / m` |
| Uniform physical identity check | `1 / L` |

The uniform term is expected mass. A single legal group has h = 1 and
m = L without search. Forced, absent or own leads give exact identity
without a search. Positive constant factors must preserve v2 exactly.
Never exclude a legal deal after a miss. If the entire raw bank misses,
flag unsupported and copy v2 for its unconditional diagnostic. Keep
supported-only results separate. Actual private group counts cannot
select cases or enter forecasts. Verify physical probabilities sum to
one on synthetic aliases and require identical choices and charges
after changing hidden cards outside a fixed leader view.

## What a later assessment would measure

Freeze fresh size, work, inputs and hashes separately using pilot cost
and coverage only. Keep labels sealed until forecasts and all charges
are verified. The sole primary comparison is **smoothed minus bids-only
mean owner log loss on the teacher branch**. Lower favors lead evidence.
Use every publicly voluntary opening with scoreable cards, including
coincident leads and zero differences. Exclude the played card, known
cards and mechanically forced owners using Rust feasibility. Mix 0.001
uniform mass over feasible owners for reporting only. Repeat the loss
calculation at 0.0001 and 0.01 as sensitivity checks. Average over cards,
then repeats, then equally over deals. Count empty score sets. Report
10,000 paired whole-deal bootstrap resamples, 95% descriptive intervals,
leave-one-deal ranges, worst losses and unfloored true-owner zeros.

Repeat that contrast on the uniform physical branch. There the observed
ownership is informative but intent should add nothing. Show both full
branch populations and the intersection of eligible deals and scoreable
cards. Investigate apparent gains on uniform leads before attributing
any teacher gain to inference. Report hits, group sizes, v2 mass on
misses, all-zero frequency, fallback, effective sample size, largest
weight, between-bank variation, visits and visits per effective sample.
Separate compulsory and single-group controls. Even a forecast gain
would require a separate matched-work decision study.

## Streams and responsibilities

Provisionally reserve dd20–dd2f for cost and dd30–dd3f for assessment.
Exclude dd00–dd0f in full, including skipped and derived keys. Leave
dd10–dd1f unused. Bench checks all prior requests, reserved slots,
sampler streams, companion keys and intervening work before any freeze.
Use the [original derivations](https://github.com/Peiffap/wiezen/blob/539b1df/docs/OPENING_LEAD_EVIDENCE.md#streams-and-cost-gate)
with the new high words. Keep offsets 0–7 and a–f. For offsets 8 and 9
reserve one request per proposal at low word `64*i + j` for deal i
and proposal j from 0 through 63. Keep all 12 teacher draws and the
physical alias key. Reserve draw zero and its continuation for each
one-sweep call, even for skipped controls. Derive streams by position,
never by prior hits or choices.

Engine owns any reviewed test-only Rust comparison and its retirement.
Bench owns inventory, manifests, independent checks and scheduling.
Require separate review of the proposed probe and exact disjoint inputs
before requesting a pilot.

## Synthetic Rust preflight

Use the locked release test binary with feature `rl`, one test thread
and unrelated Wiezen options cleared. Use `--exact --ignored --show-output`
for each file driver. Each consumes a fresh input file and creates a new
output file. Retain the [record layout and hash conventions](https://github.com/Peiffap/wiezen/blob/539b1df/docs/OPENING_LEAD_EVIDENCE.md#native-probe-interface)
with the one-sweep settings above. The four-call mode is absent.

| Test | File variable prefix | Synthetic input |
|---|---|---|
| `table::ordered_fixtures::ordered_teacher` | `WIEZEN_TEACHER` | `0 810 192 0 256` |
| `table::opening_lead::lead_pair` | `WIEZEN_LEAD` | `15 79 700 701` |
| `table::opening_lead::lead_bank` | `WIEZEN_LEAD` | `15 79,30 800 900 1000` |
| `table::opening_lead::lead_truth` | `WIEZEN_LEAD` | `15 79,30` |

Append `_INPUT` and `_OUTPUT` to each prefix. The bank fixture is an
independent physical prefix. Only the synthetic fixture may exercise
the label exporter during preflight. Keep its file separate.

Each bank now has exactly 64 votes. Proposal j reserves call key
`first + j`. For a searched proposal, hits are 0 or 1 and calls and
draws are both 1. For a single group, hits are 1 with no calls. Forced
votes report `-`, unit factors and zero work. Check all 64 rows even
when the raw forecast falls back. Fold only executed calls into the
key digest. Verify both support flags and the per-proposal charges.

Compare uncapped output with the same requests under a sufficient
`WIEZEN_VISIT_CAP`. Require byte equality and one final
`charged total remaining` line in each successful capped log. Check a
limit of one on each positive-cost fixture for failure without a
success charge. Also run the nonignored `table::opening_lead::`
controls and `table::ordered_probe::opening_instrumentation_keeps_original_v2_bank`.
The cost pilot may use only the first three drivers after its separate
freeze and clearance. Retire the probe with the study decision.
