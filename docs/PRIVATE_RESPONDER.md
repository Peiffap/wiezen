# Does hearing Vraag improve the next simulated reply?

**Test-only protocol.** The [overcall comparison](CONTINUATION_PILOT.md)
left this question open. Rust A simulates a reply on legal private
deals without using earlier bids to weight them. Test one change to
that responder. Keep Rust A, ordered_outer_v2 and all clocks unchanged.

## Fresh hands and labels

Follow the [earlier replay convention](https://github.com/Peiffap/wiezen/blob/2180a73/docs/CONTINUATION_PILOT.md).
Rust A plays ordinary synthetic auctions through exchange at 192 sweeps
with private effort four, eight in confirmation. Retain all exits and
every voluntary Meegaan offer on the first opening Vraag hands, including
nonjoins, overcalls and redeals. Report shortfalls.

Require exact replay of each original response by actor, observation,
ordered legal menu, choice, draws and visits. Add three independent
teacher choices per view. Retain agreements. Keep labels, later actions
and hidden holdings out of forecasts. Seal forecasts before scoring.

## Paired Rust comparison

Replay only the responder hand and strict public prefix. Preserve own
actions but omit their likelihood. Keep seat coordinates fixed and use
`Bidder::rank` with its ordinary full menu, personal points, Pass tie
rule and unchanged deeper reply policy.

**Coupled depth and width sensitivity.** Raising `Bidder::sample` from
four to eight worlds also widens the nested invitation search from two
to three. Across efforts require each bank's first four root deals,
draw tickets and per-seat starting seeds to match in order. The extra
nested samples can change subsequent choices and play paths.

| Arm | Weight applied to original world i |
|---|---|
| Baseline | Original unweighted reply |
| Unit | Constant through the conditioning path |
| Conditioned | Likelihood on original world i |
| Independent | Likelihood on world i of a second independent legal bank |

The ordinary outer-only model gives unit weights inside replies.
For the last two rows enable its four-world, width-two settings on
this bidder alone at both efforts. Pair conditioned and independent
weights using the same actor scoring seed and original ordered event
indices, including positions skipped for self-actions. Reuse `Bidder::condition`
and its normalization once per bank. The second bank fixes the same
responder hand and constraints. Transfer only its weights, in order.
Always price and forecast on the original worlds. Start fresh trees
and prices per arm.

Within each effort require identical menu order and exact digests across
arms for the original deals, continuation RNG and nested play paths.
Audit scorer streams separately from the reply paths.
Require bitwise equality of unit and baseline prices, choices and
strength forecasts. Check empty and self-only
histories, constant weights, and replacement of every hidden hand outside
the observation. Keep effect-zero cases. Save native prices, join margin
against the best alternative, ties, weights, ESS, costs and aggregate
asker distributions from `mechanism::facts` and `forecasts`. Do not
export private cards.

## Cost-only pilot

Reserve high 16 seed bits dce0–dcef for costing and dcf0–dcff for
assessment, pending a complete exclusion check. Low bits are deal index
i for deals and 256i + t for calls, both zero-based. Count every turn,
including forced turns, with t below 256.

| Hex offset | Stream |
|---|---|
| 0 | Deal |
| 1 | Original actor and identical replay |
| 2–4 | Independent teacher repeats |
| 5–7 | Original responder banks |
| 8–a | Independent responder banks |
| b–d | Ordered scoring seeds before native derivation |
| e–f | Unused |

Pair (5, 8, b), (6, 9, c) and (7, a, d) across arms and both efforts.
The pilot uses only (5, 8, b). Preserve native event
indices, seat seeds and the ordered seed XOR `0x2fee8749d38d86b4`.
Before each freeze check root and companion keys against all earlier
inventories, local fixtures, fits, holdouts and intervening work.
Exclude the entire pilot from assessment. Fail on unintended collisions.
Pin source, executable, harness, ordered inputs and exclusions.

Cost 16 consecutive deals, first eight initial Vraag hands, all offers,
original replay, three repeats and one paired forecast at both efforts.
One ceiling of **4 billion visits** covers all processes. Charge every
call, including parity, controls, redraws and nested work, once. Record
bank draws and likelihood calls separately even when visits are zero.
Check after each decision or forecast arm and carry the balance forward.
Emit `charged <total> <remaining>` only on complete success. Stop on
exhaustion, error, cancellation or mismatch. Disclose final-call overshoot.
No refill, partial scoring or replacement. Review only support, parity
and costs.

Freeze assessment size and cap from the ledger alone. Target 144 fresh
deals, first 64 opening hands, three paired forecast streams and three
independent labels per offer. Project generation per deal plus replay,
repeats and three times the paired forecast cost per offer. Show cost
tails and offer-count sensitivity. Review each freeze and schedule
separately.

## Decision rule

**Primary contrast** is the change in join disagreement at four worlds,
conditioned minus baseline. For each arm score 1 if its choice differs
from the original teacher on whether to join, 0 otherwise. Negative
favors conditioning.
Average losses across streams per offer, then offers per opener,
then equally across openers. Use 10,000 paired whole-hand bootstrap draws
for descriptive 95% intervals and show leave-one-hand ranges.

Report all nine pairings with independent labels separately from the
original, teacher pairwise disagreement, false joins, misses, full-action
disagreement and adverse cases. Compare join margins for joiners and
nonjoiners within matched prefixes and menus.
Compare the asker's original turned-suit length and high-card points by
[ranked probability loss](EVIDENCE_MECHANISM.md). Repeat both contrasts
against independent weights. Separate all four seats, response order, effort,
weight concentration and work. A deterministic choice is not a calibrated
probability.

Require improvement beyond independent weighting and check repeat
labels and full-menu harm. If only strength improves, examine valuation
and private depth. If strength fails, examine the evidence model first.
Before any policy change, match all-in visits on disjoint cost streams,
report achieved ratios and 5% and 10% subsets, and rotate all seats in
paired continuations with common deals and play streams. Keep unchanged
outcomes and redeals. Apply the [seat-point harm checks](ORDERED_MECHANISM.md)
by deal. This diagnostic cannot establish a playing gain.

## Rust probe and records

Use the release test executable from
`cargo test --locked --release --no-run --manifest-path rust/Cargo.toml --features rl --lib`.
Run one ignored test per process. Keep the same executable for the entire
panel. Give each process the ledger's remaining `WIEZEN_VISIT_CAP`.
Require a clean exit and one reconciled charge after flushing the file.
The teacher and paired A rows retain the [cost pilot format](https://github.com/Peiffap/wiezen/blob/2180a73/docs/CONTINUATION_PILOT.md).

`table::responder::private_replies` reads `WIEZEN_ORDERED_INPUT` and creates
`WIEZEN_ORDERED_OUTPUT`. Each line contains five whitespace-separated fields
`deal prefix original independent scorer`. Use decimal seeds and comma-separated
native IDs for the strict prefix, ending immediately before the responder.
The scorer field precedes the native XOR. The responder receives only its
own cards and public information. Output starts each case with

```text
case index fingerprint actor asker original independent scorer
legal id ...
```

Indices and absolute seats start at zero. For each effort in order (4, 8)
emit four blocks in order (`base unit conditioned independent`). A block
contains ten lines, including six forecast lines, T then H for each
nonacting seat in ascending order.

```text
reply n arm choice margin ess visits score_visits likelihood_calls events score_worlds bank_worlds reply_worlds
weights w ...
prices id:ev ...
stream root4 root alien4 alien nested tickets deals steps scorer_digest
forecast arm seat T 0:p ... 13:p
forecast arm seat H 0:p ... 37:p
```

- EVs, margins, mean-one weights, ESS and bin probabilities use round-trip
  Rust f64 decimal display. Prices preserve native legal order. Margin
  is Meegaan minus the highest other price. Keep exact ties and the
  actual selected ID. Weights follow the original draw order.
- Sum only `visits` across rows. It includes `score_visits`. Likelihood
  calls count scored proposals, events count scored actions.
  The three world counts separate historical scoring (including its
  nested work), root sampling (2n for independent, n otherwise) and
  responder invitation and acceptance draws.
- Stream tokens use 16 lowercase hex digits and zero for absent streams.
  Root and alien hash the original and independent banks respectively,
  in draw order with each draw ticket, four hands and four seat seeds.
  The suffix 4 covers only the first four. Nested uses the same convention
  for private samples during reply pricing. Tickets, deals and steps hash
  that reply's sampler words, resulting hands and tree plays. The final
  digest covers each scored event index, actor and derived price seed.
  It excludes outcomes, which may differ between the banks.

There is no case suffix. Require one final `verified N` line for N inputs.
Only after assessment seal and approval, use the same inputs with
`table::responder::private_truth` and a separate output. It writes one
`facts index fingerprint actor asker T H` per case for the actual asker
and the same terminal count. Never run this export for the cost pilot.

## Synthetic preflight

After scheduling, run in Bash with `PROBE` set to an isolated executable.
The generous and deliberately short limits below are separate synthetic
checks outside the panel. Keep all logs, inputs and digests for verification.

```bash
set -eu
dir=$(mktemp -d)
export RAYON_NUM_THREADS=1
unset WIEZEN_VISIT_CAP WIEZEN_PRICE_CUT WIEZEN_PRICES_OUTPUT
shasum -a 256 "$PROBE" > "$dir/probe.sha256"
echo '0 500 192 0 256' > "$dir/teacher.in"
echo '0 53 paired 192 501 3453846715391379265 4 2 2 0.05 0.5 A select 4 0 0' > "$dir/replay.in"
printf '%s\n' '0 53 710 720 730' '0 53,52 711 721 731' '0 53,52,52 712 722 732' > "$dir/reply.in"

check_responder() {
    local driver=table::responder::private_replies
    if [[ $1 == teacher ]]; then driver=table::ordered_fixtures::ordered_teacher; fi
    if [[ $1 == replay ]]; then driver=table::ordered_probe::ordered_bank; fi
    shasum -a 256 -c "$dir/probe.sha256" || return 1
    WIEZEN_TEACHER_INPUT="$dir/$1.in" WIEZEN_TEACHER_OUTPUT="$dir/$1.$2" \
    WIEZEN_ORDERED_INPUT="$dir/$1.in" WIEZEN_ORDERED_OUTPUT="$dir/$1.$2" \
    "$PROBE" --exact "$driver" --ignored --test-threads=1 --show-output \
        > "$dir/$1.$2.log" 2>&1
}
for step in teacher replay reply; do
    check_responder "$step" plain
    WIEZEN_VISIT_CAP=1000000000 check_responder "$step" capped
    cmp "$dir/$step.plain" "$dir/$step.capped"
    awk '$1=="charged"{n++; print; ok=$2>0 && $2+$3==1000000000}
         END{exit !(n==1 && ok)}' "$dir/$step.capped.log"
    if grep -q '^charged ' "$dir/$step.plain.log"; then exit 1; fi
    if WIEZEN_VISIT_CAP=1 check_responder "$step" short; then exit 1; fi
    grep 'visit cap exceeded by' "$dir/$step.short.log"
    if grep -q '^charged ' "$dir/$step.short.log"; then exit 1; fi
done
awk '$1=="reply"{n++; v+=$7} $1=="verified"{cases=$2} $1=="charged"{cost=$2}
     END{exit !(cases==3 && n==24 && cost==v)}' "$dir/reply.capped" "$dir/reply.capped.log"
shasum -a 256 -c "$dir/probe.sha256"
```
