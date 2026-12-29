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

## Continuing auction follow-up

The [independent comparison](CONTINUATION_PILOT.md) tested whether
overcalls after a join explain the gap between forecasts and observed
responses. Allowing later bids increased the modeled return from joining
but did not reliably improve forecasts. Keep the existing historical
bidder. The ordinary Rust A decision already includes subsequent bids.
