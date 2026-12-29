# Can ordinary choices support a stronger Vraag signal?

**Design only.** Before changing the [sender](VRAAG_POLICIES.md), check
how often two independent ordinary decisions disagree on asking. With
too little disagreement even the best possible distribution of hand
potential cannot shift the mean enough. This proposal assigns no seeds,
authorizes no run and leaves the bidder unchanged.

## One fixed screen

Propose 128 fresh independent consecutive deals. Run ordinary Rust A
(D) through **all bidding**, including the unjoined decision, at 192
fixed sweeps and initial private effort four. Stop at the first Play,
Exchange or Done. Record that exit without exchanging or playing cards.
Keep declarations, all passes, raises, zero opportunities and every
non-ask. Only D advances the game.

Whenever the actual ordered menu contains Vraag, take a second ordinary
choice E on the identical frozen actor view at the same effort. D and E
must be conditionally independent and identically distributed. Reserve
separate absolute-turn streams including skips. Never let E advance D's
stream. Capture D's counters before E. Bind each pair to the original
deal, dealer, actor, hand and observation digests, public prefix, native
menu in order, actual action IDs and work. No potential draws, switches
or listener model.

[Native bidding](../rust/src/bidding.rs) permits Vraag only at level
zero. Each deal has at most four opportunities, once per opening
position, and at most one natural D ask. For each position, public
prefix and exact menu show deals reached, both ask, D only, E only,
neither and both full choice distributions. Retain the four positions
even if empty. Count absent opportunities separately from non-asks.
Report zero or sparse discordance explicitly. No pooling to rescue an
unusable stratum. A missing or one-sided sample cannot establish support
in both directions.

## A necessary bound, without estimating tricks

For each ordinary opportunity let q be the conditional chance of Vraag,
w = q(1−q) and t the expected own tricks in the hypothetical partnership.
Write S(f) for the population expectation of the **sum** of f over
ordinary opportunities per deal. The full denominator S(q) is the
probability of any natural ask, including asks where a future switch
would be disabled. Half the number of D/E asking disagreements per deal
estimates S(w), counting both directions. Report its mean and the
corresponding mean of the two ask counts. Keep all rows of a deal
together.

With exact w-weighted population centers c in the supported strata,
the increase in mean potential among askers on these frozen views is

```text
(0.75/13) S(supported × w × (t−c)²) / S(q)
    ≤ (0.75 × 13/4) S(w) / S(q) = 2.4375 r  tricks.
```

Within each centered stratum, t lies in [0,13], so its w-weighted
variance is at most 13²/4. Allowing all opportunities in the upper
bound is conservative. This does not bound a finite fitted center,
changed reach from earlier policy switches, partnership success or
seat payoffs. Passing this screen cannot show that potential varies
where the choices disagree.

## One precision and stopping rule

For inference let N count deals where D asks and K count those where
E does **not** ask at that exact opportunity. Prior passes may affect
reach, but at each reached view the probability of D only is w.
The D-ask events are mutually exclusive within a deal. Therefore
K conditional on N is binomial with probability r = S(w)/S(q) for
independent identically distributed original deals and fixed effort.
Do not count E-only cases as additional independent trials.

At completion only, report K/N and the one-sided 95% exact upper
limit U. For K < N solve P(Binomial(N,U) ≤ K) = 0.05. Use U = 1 for
K = N. Zero asks leaves the question unresolved. No interim inference.

Propose **0.10 expected own trick per ask** as the smallest shift worth
the extra private searches, equivalent to one expected trick across ten
asks. This is a provisional research threshold, unrelated to a trick
quota or settlement. Freeze it before any sampling. Stop development
of this mechanism on these views if 2.4375 U < 0.10. Otherwise report
the range still possible and support gaps. A wide limit or missing
strata provide no reason to proceed automatically.

| K | Minimum natural asks N to rule out 0.10 | Share of 128 deals |
|---:|---:|---:|
| 0 | 72 | 56.25% |
| 1 | 114 | 89.06% |

At r = 0.10/2.4375 the corresponding lower tails are 0.048990 and
0.049563. Two D-only asks would need 152 natural asks, outside this screen.
[89 of 144](CONTINUATION_PILOT.md#matched-comparison) and
[107 of 144](VOLUNTEER_SCALE.md) historical deals opened Vraag.
These marginal counts, repeated responder choices and repeated
openings with [fixed streams](ASKER_STUDY.md#exposure-pilot) do not
identify independent asker disagreement. Published evidence cannot
rule out the proposed shift.

## Cost and integrity

Use [10,077,543,692 visits across 144 auctions](LEAD_ONE_SWEEP.md)
as a proxy for full D including later bidding. That earlier stage also
included three exchange steps. Allow another [576,265,368 visits per
32 starts](ASKER_STUDY.md#support-result) for each E opportunity on
average. Opening costs can differ from costs after passes, and the
number of opportunities is unknown.

| Deals | Full D | D + 1.5 E per deal | D + 2 E | D + 4 E |
|---:|---:|---:|---:|---:|
| 96 | 6.72 B | 9.31 B | 10.18 B | 13.63 B |
| 128 | 8.96 B | 12.42 B | 13.57 B | 18.18 B |

Propose one **16 billion** visit ceiling for 128 deals. Four E calls
per deal at the proxy cost would exceed it. The smaller 96-deal
alternative at 12 billion requires 75% natural asks even with K = 0
and cannot exclude the threshold with K = 1. Choose once before launch.

Require separate synthetic controls for unchanged D trajectories, view
and menu identity, skips, stream separation and exact and one-short
debits. Record their cost separately. Charge every actual study call
once, including nested work, confirmations and failed work. Report D
and E totals separately. Stop on any mismatch, missing call, overflow,
failure or cap breach. Preserve partial records and overshoot. No
replacement, refill, retry or inference from an incomplete panel.
