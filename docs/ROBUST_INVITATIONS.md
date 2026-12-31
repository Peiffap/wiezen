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

## Adjusting to the previous passes

The initial grid fit on 512 opportunities moved towards more asks and
fewer joins. It failed to improve either role reliably on the next 512.
Use those as development data for this alternative. Append `context` to
the reader invocation. Without the flag the original fit is unchanged.

At every step keep half the deployed choice probability. Start the
remaining half at the soft five and three estimates with a quarter of
the point margin in the log odds. Change the log odds by a learned
linear correction. In order, the terms are an intercept, centred
personal tricks divided by two, signed point margin divided by six
(both clipped to ±1), number of passes before Vraag divided by 1.5
minus one, passes since Vraag divided by two and an indicator that
the best alternative would raise. An asker uses zero for passes since
Vraag. The public counts follow from the opening position assigned
before play and the actual reply index. An alternative comes from the
seat's private search before any future actions or outcomes.

On the same training trees compute the signed advantage of asking over
the best other bid and joining over the continuation after the best
other bid. Multiply each responder's advantage by the probability of
reaching their offer and divide by three. Take the derivative of each
role's own gain, holding all other seats fixed at the start of the step.
Use half the external training population and half the latest pair.
Update both roles together 16 times from zero, adding the average
gradient to 90% of the previous coefficients and clipping each to
±0.75. This regularises the change without fixing a minimum trick count.
Check the derivatives against finite differences on an entire tree.

Fit once on the separate 4,096 training rows and evaluate on the same
4,096 fresh test rows as the original grid. These are paired challengers
on one sample. Treat this second analysis as exploratory. Keep the
original primary comparison intact. Check adverse styles and both
roles before any further trial at interactive budgets.
