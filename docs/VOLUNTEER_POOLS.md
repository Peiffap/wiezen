# Matched volunteer forecasts

**Keep Rust A and the existing opt-in scale-two model.** Averaging
probabilities across small searches gave no clear Brier improvement and
worsened binary log loss. Starting fresh trees every four worlds made
little consistent difference to forecast error. More worlds helped, but
cost about four times as much to price. No live policy changed.

## What was held constant

The [design](https://github.com/Peiffap/wiezen/blob/230d31f/docs/VOLUNTEER_SCALE.md#next-test-on-fresh-hands)
used the same 16 sampled worlds in the same order, with two private
draws per nested reply. Rust verified the hypothetical deals, actors,
actions, child tickets and root indices in memory. All 528 checks passed,
including ordinary four- and 16-world replays. The forecasts used only
the responder's hand and the public auction before that decision.

Of 144 new synthetic deals, 91 opened Vraag. The first 64 such hands
produced 176 offers, including every pass and overcall. All 176 original
Rust A choices reproduced at 192 sweeps. There were 14 original joins
and 36 in 528 independent repeats. Giving each hand equal weight,
the rates were 10.94% and 8.94%. Keep the original label separate from
the three independent actor repeats. The exact replay is a control.

| Method | Predicted join | Brier, original | Brier, repeats | Pricing visits | Tree starts |
|---|---:|---:|---:|---:|---:|
| First four worlds | 13.41% | 0.0776 | 0.0686 | 1,851,172 | 22,909 |
| All 16 continuously | 9.88% | 0.0574 | 0.0476 | 7,399,652 | 49,440 |
| Normalize the mean of four price vectors | 10.46% | 0.0543 | 0.0477 | 7,390,688 | 91,431 |
| Average four probability vectors | 13.31% | 0.0579 | 0.0527 | Same calls | Same trees |

The last two forecasts used exactly the same four blocks of four worlds.
The first four also appear inside those blocks. Charge the outer bank
once, and the two independent control runs separately. Total work,
including generation, original replays, controls and fresh labels, was
23,366,605,580 visits. None of these counts measures speed.

## Effects and limits

Changes below are first method minus second. Lower loss is better.
Average losses across streams within offer and offers within hand.
For repeats use all nine forecast and label combinations per offer.
Intervals resample 64 whole hands 10,000 times.

| Brier contrast | Original [95%] | Repeats [95%] |
|---|---:|---:|
| Average probabilities minus normalize mean prices | +0.0036 [−0.0021, +0.0084] | +0.0050 [−0.0001, +0.0092] |
| Continuous 16 minus first four | −0.0203 [−0.0352, −0.0032] | −0.0210 [−0.0341, −0.0054] |
| Normalize mean prices minus continuous 16 | −0.0030 [−0.0094, +0.0033] | +0.0001 [−0.0051, +0.0056] |

For the primary comparison in the first row, omitting one hand at a
time gave +0.0027 to +0.0053 originally and +0.0041 to +0.0068 on
repeats. Binary log loss increased by 0.0208 [0.0044, 0.0344] and
0.0247 [0.0098, 0.0365]. Full-menu log loss was inconclusive at
−0.0027 [−0.0811, +0.0646] and +0.0215 [−0.0385, +0.0709].
Both pooled forecasts ranked joiners well on matched menus, scoring
0.988 originally and 0.985 on repeats. Few hands supplied joins.

For example, on zero-based deal 4, turn 3, all four actor searches joined.
Averaging probabilities gave 33%, 45% and 40% across three streams,
against 58%, 49% and 65% after averaging prices. That was the largest
increase in join Brier loss, +0.1816. Keep it as an inspected example.

The first four worlds favored joining outright in 43 calls and tied in
five. The original actor chose another action in 27 and three of these
respectively. Continuous pricing favored joining in 21 calls with three
mistakes and no ties. No original nonjoin was a mistaken strict favorite
on all three first-block or continuous streams. This points to sampling
noise, with little support here for a persistent reversal of bid order.
The test did not measure downstream settlement, human choices or the
effect of taking time away from the rest of the search.

## Reproduce the archived comparison

Use separate clean checkouts of the revisions below. Keep all generated
files outside Git. The retired Rust selector, runners and checks are
available together at [6c12ee9](https://github.com/Peiffap/wiezen/tree/6c12ee9).
For exact reproduction use the following source pins by stage.

1. Build the [Rust release test probe](https://github.com/Peiffap/wiezen/blob/99617c4/docs/ORDERED_PROBE.md#matched-volunteer-price-blocks)
   at `99617c4025821205183a237117a87e7b2ea3a23835876fafb69eb353af81ba4e`.
   The recorded executable SHA-256 was
   `d0cd0fde2cce4fb96144759295479583ab65052cfc0a3d38b9f364bda5b801bb`.
   The isolated API 16 bridge from 46a6d38 had SHA-256
   `6cdc24c145a1207691f077f4cd7ed1f53d7910eb23fde6ae1b4b1aad38956cb4`.
2. Run the [two responder checks](https://github.com/Peiffap/wiezen/blob/08662ad/docs/VOLUNTEER_POOLS.md#preflight-on-the-first-and-last-volunteer)
   with 08662ad. Follow the [freeze and launch instructions](https://github.com/Peiffap/wiezen/blob/16b36a2/docs/VOLUNTEER_POOLS.md#fixed-panel-and-streams)
   on `16b36a25c41a0e10debaa682e71167197918068507f9abf1f8d69950c5713712`.
   Reserve dcb0–dcba for this archived study only. The original freeze
   SHA-256 was `74d7626c3884b14fb79ad4199da11043d2fd3095233cfcaeca256e33681c1d42`.
3. Use the [sealed reader](https://github.com/Peiffap/wiezen/blob/08662ad/docs/VOLUNTEER_POOLS.md#score-the-sealed-panel)
   at `08662ada9b5ba5559a565ed467a59bf3659f915f0634a141eb52a2c9a40b948d`
   for the original report. A different executable needs its own recorded
   identity and fresh output. Preserve the original eight stages.

## Continuing auction design

**Frozen protocol. No runs authorized by this design.** A volunteer's
cheap historical price treats Meegaan as a standing partnership. The
actual bidder can be displaced or bid again. Does including these
possibilities improve the forecast of a real response? Displacement
can help or hurt the volunteer. Count both signs.

### Paired intervention

For each eligible pre-action view, keep the same actor, hand, complete
public prefix, declaration, dealer, turned card and ordered legal menu.
Use only the actor's information to generate hypothetical deals. Keep
each deal fixed across bids and through play. Private responders redraw
from their own views. Never condition on the actual partner, next bid,
subsequent play or settlement.

1. In Rust run the ordinary full-menu auction review with 16 shared
   outer draws, private effort four and no pruning. Continue every bid,
   including passes, raises, reopening, the asker's opt-out and redeals.
   Preserve the original root identity even if the actor bids again.
2. On each identical deal also resolve the partnership immediately
   after Meegaan. Change only this option's continuation. Use the same
   contract resolution, public ownership, leader rules, seeded play
   and actor payout as the ordinary search. Reuse an existing result
   only for an identical resolved contract and play context. Otherwise
   replay the same play stream from its start. Never advance the ordinary
   stream or prime a later candidate with the extra search.
3. For each menu, aggregate once with Rust A's existing auction evidence
   and once with unit weights on the **same** outcomes. Check against
   ordinary A and U all-action controls on the same streams. Require
   identical proposal order, legal order and unchanged rival returns,
   including Pass. On unchanged resolutions require identical join
   outcomes too. With no displacement in the bank, both complete price
   and probability vectors must match bit for bit within each weighting
   scheme. If the join price changes, the shared denominator can change
   every probability. Record displaced joins, final contract changes,
   reuse and additional play separately.
4. Normalize each complete vector once in Rust with scale two and the
   5% uniform component. Also price the ordinary historical 16×2 model
   at the same actor view. That comparison includes differences in
   sampling and private play. Only the paired intervention isolates
   continuing the auction after Meegaan.

### Cost pilot and independent assessment

Before any run, verify disjointness from every earlier panel, fit and
holdout. Include local engine pilots outside the benchmark archive.
Record source, binary and harness identities and ordered input digests
before generation. Stop on any collision outside the intentional pairs.

Use hexadecimal high 16 bits starting at dcc0 for the cost pilot and
dcd0 for assessment. Deal index i starts at zero. Use i as the low
48 bits of each deal seed. For decisions use 256i + t with zero-based
pre-action turn t including forced turns. Require t below 256.

| Offset from start, hex | Use |
|---|---|
| 0 | Deal |
| 1 | Original actor and its exact parity replay |
| 2–4 | Independent actor labels |
| 5–7 | Historical price requests |
| 8–a | Historical likelihood streams |
| b–d | Full auction continuations including paired controls |
| e–f | Unused |

Use the first key in each forecast range for the pilot. At assessment
pair replicate k across the three forecast ranges. Keep Rust's ordinary
sweep ordinal and stream derivation in `Budget::batch`. Use the same
search seed for A and U. Preserve the actor seeds from `Replies::new`
and the original play seed for every candidate on that deal. Restart
that play seed for any additional partnership play. Do not select
streams by branch, bid ID, observed action or hidden hand. Check the
derived parity and control keys as well as root domains.

The initial reservation check covered 23,797 distinct large decimal
keys across 292 archived input paths and 3,048 positions-001 deal
seeds, 26,845 keys in total. A separate check covered 361 distinct
large keys from 36 local engine pilot and fixture files. Neither
check found a key in dcc0–dcdf
directly or after XOR with `0x2fee8749d38d86b4`. This checks the
recorded root domains and their companion keys. Recheck the actual
manifests at freeze, including any intervening runs.

Pilot 16 consecutive ordinary deals through bidding and exchange. Keep
all exits and all voluntary offers from the first eight opening Vraag
hands, or report a shortfall. Generate Rust A labels at 192 sweeps with
initial effort four. Require exact replay of each original search. Add
three independent actor repeats and one forecast stream per offer.
The ceiling is four billion visits including generation, replay,
repeats, proposal pricing, both controls and any extra play. Check
the cumulative charge after each decision or standalone forecast.
Start no further call once the ceiling is reached. Report any overshoot
from the final call. An overrun or an unfinished panel fails the pilot.
Inspect only support, work and parity, never the incomplete outcomes.
Freeze the assessment size, forecast repeats and independent actor label
count from the cost review before seeing losses. Exclude all pilot
records from the assessment.

**Primary assessment contrast** is join Brier loss with continuing
bidding minus loss with immediate partnership, using Rust A weights
against the original response. Negative favors continuation. Average
forecast losses within offer and offers within opening hand. Use
10,000 paired hand resamples and leave-one-hand ranges. Score fresh
actor repeats separately. Keep every nonjoin, tie, unchanged decision
and adverse case. Report full-menu and binary log loss, signed bias,
same-menu rank and the largest paired losses. Report unit-weight
sensitivity, effective sample size, frequency and signed seat-point
effect of displacement, total visits and visit tails. No forecast
advantage is persuasive if it reverses on independent labels or harms
the full menu. A change to advice or play needs separate downstream
seat-point checks at matched total work.

## Test-only paired driver

The [ordinary test build](ORDERED_PROBE.md#running-the-probe) includes
the paired driver under the same exact test name
`table::ordered_probe::ordered_bank`. A synthetic wire example follows.
Use a fresh output and the same input and output variables as that guide.

```text
0 53 continuation 16 501 3453846715391379265 16 2 2 0.05 0.5
```

Use a bare deal token, legal prefix before an offer, search seed in
field 5 and its XOR companion in field 6. The latter is a guard only.
The historical proxy uses a separate ordinary `actor` request with the
two independent keys listed above. Leave all pricing shortcuts disabled.

Each case header is followed by the following space-separated records.

- `continuation actor draws a_visits u_visits shadow_visits extra_play_visits displaced contract_changes reused extra`.
  Run complete A and unit-weight reviews followed by an A replay that
  also prices the immediate partnership after every complete sweep.
  Add the first three visit fields. The fourth is a subset of the third.
- `join index weight stands same_spec reused points_cont points_stand extra_visits`.
  Index starts at zero. Weight is the original positive Rust A weight.
  U uses one. Flags are zero or one. Standing tracks the original root
  even if the actor bids again. Contract equality compares the entire
  resolved spec. Reuse means a matching play already existed among
  **all** roots of this deal with the same seed and information.
- `forecast arm branch ess id points probability` in original legal
  order for each of A and U, each with `continue` then `stand`.
  Both use the same Rust conversion as historical prices.

For a capped stage set `WIEZEN_VISIT_CAP` to the remaining decimal
balance before each process. Use `--show-output` and one test thread.
This applies to `table::ordered_fixtures::ordered_teacher`, the actor
rows, paired selections and this comparison. Require success and one
`charged total remaining` line after the output is complete, with both
numbers reconciling to the previous balance. Each control consumes
its own visits. Reject failed or partial stages. Unset the variable
for existing uncapped workflows. No input carries future actions or
other players' cards into a decision.

### Preflight before freezing the study

Use Bash and set `PROBE` to an isolated release test executable built
with `rl`. This small check uses synthetic fixtures outside both panels.
Keep the inputs, output bytes, charges and executable digest together.

```bash
set -eu
dir=$(mktemp -d)
export RAYON_NUM_THREADS=1
unset WIEZEN_VISIT_CAP WIEZEN_PRICE_CUT WIEZEN_PRICES_OUTPUT
shasum -a 256 "$PROBE" > "$dir/probe.sha256"
echo '0 500 192 0 256' > "$dir/teacher.in"
echo '0 53 actor 1 800 900 16 2 2 0.05 0.5' > "$dir/actor.in"
echo '0 53 paired 192 501 3453846715391379265 4 2 2 0.05 0.5 A select 4 0 0' > "$dir/replay.in"
for prefix in 53 53,52 53,52,52; do
    echo "0 $prefix continuation 16 501 3453846715391379265 16 2 2 0.05 0.5"
done > "$dir/pair.in"

check_probe() {
    local driver=table::ordered_probe::ordered_bank
    if [[ $1 == teacher ]]; then driver=table::ordered_fixtures::ordered_teacher; fi
    shasum -a 256 -c "$dir/probe.sha256" || return 1
    WIEZEN_TEACHER_INPUT="$dir/$1.in" WIEZEN_TEACHER_OUTPUT="$dir/$1.$2" \
    WIEZEN_ORDERED_INPUT="$dir/$1.in" WIEZEN_ORDERED_OUTPUT="$dir/$1.$2" \
    "$PROBE" --exact "$driver" --ignored --test-threads=1 --show-output \
        > "$dir/$1.$2.log" 2>&1
}
for step in teacher actor replay pair; do
    check_probe "$step" plain
    WIEZEN_VISIT_CAP=1000000000 check_probe "$step" capped
    cmp "$dir/$step.plain" "$dir/$step.capped"
    awk '$1=="charged"{n++; print; ok=$2>0 && $2+$3==1000000000}
         END{exit !(n==1 && ok)}' "$dir/$step.capped.log"
    if grep -q '^charged ' "$dir/$step.plain.log"; then exit 1; fi
done
if WIEZEN_VISIT_CAP=1 check_probe actor short; then exit 1; fi
grep 'visit cap exceeded by' "$dir/actor.short.log"
if grep -q '^charged ' "$dir/actor.short.log"; then exit 1; fi
awk '$1=="join" && $4==1 && $5==1 && $6==1 && $7==$8 && $9==0{same++}
     $1=="join" && $4==0 && $5==0 && $6==0 && $9>0{extra++}
     END{print same,extra; exit !(same && extra)}' "$dir/pair.capped"
shasum -a 256 -c "$dir/probe.sha256"
```
