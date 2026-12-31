# Can both sides use the same invitation?

Development benchmark only. No human hands, live policy change or neural training.
The reference is the longer-trained asker with the existing responder.
The earlier experiment changed just the first potential partner. Here the
same fitted reply rule applies to every reached Meegaan decision. A pass
can move the offer to someone else. A raise ends the offer.

## What gets held fixed

Use one independent deal per opportunity, equally many in each opening
position. Within each 2,048-seed block take the first opportunity reached
after ordinary reference actions. No filtering by eventual bid, hand
strength, outcome or partner. Report per eligible opportunity, not per
random deal. Use 16 bidding and four card sweeps, the same Rust private
search, physical actions, exchange, solo decision and settlement throughout.

Cache one continuation for each distinct branch. Compare Vraag with the
best other bid. After Vraag compare joining with the best other bid at
each response, including passes, overcalls and later re-entry. Once the
offer closes use the reference for everyone. Match future search seeds
by phase and turn on the same board. Record seat points, successful and
failed standing partnerships and displacement. Choices use only local
hand strength, the private menu's point gap, and public position. Never
select a move using the hidden deal. Keep declines and unaltered decisions.

## Fit and check

Search soft policies centred around five and three estimated personal
tricks with different reliance on the private point gap, including the
unchanged reference. Integrate every action probability exactly. Simulated
partners can ask or join more readily or cautiously. Fit against all nine
combinations of invitation centres 4.5, 5, 5.5 and reply centres 2.5, 3,
3.5, plus the reference. These are behavioural hypotheses, not human data.

For each pair measure two unilateral changes. Change the asker facing
fixed responders. Separately change one potential responder while the
asker and all other responders stay fixed. Average across all three
potential responders, counting zeros even when never reached. Include
the proposed counterpart as well as the external population. For each
role use half the advantage with the proposed counterpart and half the
population advantage. Penalize the worst external loss by one quarter
of its magnitude. Require a nonnegative penalized score for both roles,
then maximize the sum. An unchanged role scores zero. No joint benefit
is inferred just from the two players transferring points to each other.

Lock each fit before its disjoint evaluation. The evaluation crosses
unseen centres 4.60, 4.85, 5.15, 5.40 and 2.60, 2.85, 3.15, 3.40,
including mismatches. Coefficients on the gap are 0.175 for the outer
centres and 0.375 for the inner ones, versus 0.25 for training partners.
Exclude the old opportunistic baseline even from the training population. Also report the deployed counterpart and the
joint pair separately. Primary endpoints are the two external averages
over those 16 styles with paired whole-deal normal intervals by opening
position (97.5% each for a 95% family). Other results are descriptive.
Show the worst style and gains/losses separately. A high join rate alone
does not qualify a rule. No promotion on a development fit alone.

## Reproduction

Run the ignored release test
`table::tournament::crossplay::robust::response_trees` with feature
`rl`, one test thread, and PAIR_START, PAIR_COUNT, PAIR_FILE set.
Initial screen uses indices 0–511 for fitting and 512–1023 for evaluation.
Larger replication uses 8192–12287 and 12288–16383 respectively. No
overlapping deal blocks. Never score a partial block. Training and evaluation
each use one terminal per branch, so the estimate retains deal and rollout
noise. These are private search decisions against simulated bidding styles,
not a new model of every downstream auction or of human card play.

Compile with `rustc --edition 2021 -O experiments/robust_pair.rs -o "$OUT/fit"`
and run `"$OUT/fit" screen "$OUT/train" "$OUT/test"` or use
`replication` with its corresponding files. Each line contains the index,
seed, opening view and non-ask outcome, one to three responder views
and their join outcomes, the no-join outcome and total visits. Each view
records partner-assumed personal strength, target minus alternative
point estimate, reference probability and the alternative ID. Outcomes
are four scores clockwise from the asker and a standing partnership bit.
The first row of the held-out file is row zero in diagnostics. Retire
the generator and reader together after the decision.

## Does the fitted reply transfer after three passes?

The 4,096 held-out openings gave +0.02279 points per potential responder
[+0.00553, +0.04004]. The subsequent split was exploratory. After three
passes it gave +0.08967, elsewhere +0.00049. Counting each opening position
equally gives late opportunities more weight than they typically have.

For a separate check, keep the current selective bidder and use the first
naturally chosen Pass, Pass, Pass, Vraag in each of 96 new blocks numbered
65536 through 65631. Keep 16 fixed sweeps for these preceding actions.
Run the ignored tests `late_invitations` and then `late_replies` in the
same fresh working directory. Use one Rayon thread in the second test.
It reads `invitations` and writes `late.rows` in order. Each row has the
same format as the ordinary response tree without the opening quote and
its alternative. Both reply policies share each one-second search menu.
A separate cheap strength estimate is computed outside that menu clock.
All subsequent settlements still use 16 bidding and four card sweeps.

Condition on the actual invitation. Compare the frozen fitted joiner
(centre 2.5, gap coefficient 0.125, full mix) to the current choice.
Average the unilateral change for each of the three potential respondents
including zero if unreached. Integrate over the four evaluation response
styles. The asker is fixed, so the four sender profiles no longer apply.
Use a paired normal 95% interval by deal. Check the worst style, deployed
counterparts and sensitivity to removing the best deal. Keep this separate
from the abandoned repeat at 32768 and never use its partial outcomes.

The 96 invitations produced 257 reply menus. Changing a single responder
gave **−0.016 points** per assigned seat across the four styles (approximate
95% interval −0.352 to +0.320). The four separate means ranged from
−0.039 to −0.002. With the other seats using the deployed replies, the
change was +0.049 (−0.245 to +0.342). Keep the current reply policy.

With *all* responses changed, the estimated join rate moved from 82.3%
to 82.0%. Of joined partnerships, 17.7% vs 15.8% were displaced. Of
those that stood, 75.4% vs 81.8% made eight tricks. This last comparison
selects different contracts and misses costly passes. For example, on
opportunity 65557 each of the three possible joiners would have won
three points, while declining all three times left the asker to win
alone and each defender to pay seven. Reducing the chance of joining
was expensive for every seat in that example. The simulations provide
one paired continuation per branch. No speed or human-play conclusion
follows from these rates.
