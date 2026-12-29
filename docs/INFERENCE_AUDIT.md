# Why inference finished below uniform

> The audit runner and Rust probe are archived at [c8109b6](https://github.com/Peiffap/wiezen/tree/c8109b655a5da4181d1bd7c56c48cbac41c7e41f6cc8a9c8d92650ce2edbf5d2/experiments).

**Decision, 28 December 2026.** Keep Rust A. The 102-board result is
compatible with sampling variation in either direction. The bidding
history contains useful information about hidden hands. Its value for
choosing moves remains uncertain. There is also a reproducible numerical
problem in weighted card search, even on deals where the evidence cannot
distinguish any two legal holdings.

## Accounting and comparable decisions

The frozen API 11 match used `13684a89`, binary `75873d2f3d9d`, four
workers, 15 s bids and 1 s cards. The [audit](https://github.com/Peiffap/wiezen/blob/c8109b655a5da4181d1bd7c56c48cbac41c7e41f6cc8a9c8d92650ce2edbf5d2/experiments/inference_audit.py)
pins the complete hashes and uses the league's rotation validation.
A release build from the archived source reproduced all 12,640 actions,
legal counts, actors, contracts and 1,632 seat scores. All six two-seat
masks occur 68 times, and every seat plays twice per policy on each deal.

Wins brought +214 and losses −286 for inference (15/73/14). Against the
opposite score on 816 seats per side, the gap is 2 × −72 / 816 = −0.176
points per seat [−0.79, +0.40]. Board Elo is +3.37 [−33.84, +40.66].
Intervals resample 102 whole boards 2,000 times with seed 20261228.
Totals by settled contract are Troel −92, open Miserie −56, Vraag alone
−46, joined Vraag −6, redeal 0, Troela +4, closed Miserie +14,
Abondance 9 +20 and Piccolo +90. These groups depend on the bids.

Pair rotations 0/2 and 1/3, which swap both policies on every seat.
Add the inference scores across each pair. The first different action
locates where histories diverged. Later play, different partnerships and
clock noise all contribute to the final score.

| First difference | Pairs | Positive / zero / negative | Total |
|---|---:|---:|---:|
| None | 76 | 0 / 76 / 0 | 0 |
| Auction | 34 | 14 / 15 / 5 | +56 |
| Opening card | 43 | 6 / 30 / 7 | −28 |
| Reply immediately after mandatory lead | 26 | 3 / 21 / 2 | −56 |
| Later card | 25 | 2 / 18 / 5 | −44 |

Auction differences contribute +0.14 [−0.31, +0.52] to the overall seat
gap. Play differences contribute −0.31 [−0.73, +0.07]. Grouping all four
rotations instead, the 75 identical auctions and exchanges total −128,
the other 27 total +56. These two partitions happen to give the same sums.

- On 31040006 the first different play in rotations 1/3 was ♥7 vs ♥8
  after the compulsory ♥A. Seat 3 lost 20 more points as inference and
  the two-seat score fell 40. On 31040062 the corresponding ♠5 vs ♠2
  cost 28 across the pair. Both first decisions had neutral evidence.
  On 31040101 the first difference came later, ♠8 vs ♠2, for −32.
- Partnership matters. On 31040071 seat 1 scored ten fewer points as
  inference in both pairs, yet the policy totals were +20 and −20.
  On 31040084 the first divergent actor gained 14 while the policy
  lost 28. The game objective remains personal points. Across seats 0–3
  the inference minus uniform sums were +27, −13, −173, +15. Relative
  to dealer then clockwise they were +45, +23, −127, −85. Each set
  totals twice −72. The large seat 2 loss includes −96 on 31040073.
  Balanced masks remove fixed seat offsets but cannot guarantee equal
  outcomes when play changes.

Match by deal, actor and full ordered prefix, excluding compulsory turns
and exchange requests. Among 449 shared auction observations, 56 alone
decisions and 175 plays, the two observed choice sets were disjoint
7, 0 and 93 times. Restricting to observations reached in all rotations
gives a comparison to repeated searches by the same policy.

| Phase | Observations | Cross-policy differences | Within inference | Within uniform |
|---|---:|---:|---:|---:|
| Auction | 381 | 67/1,524 | 13/381 | 11/381 |
| Alone | 37 | 0/148 | 0/37 | 0/37 |
| Play | 55 | 149/220 | 21/55 | 17/55 |

These pairs are dependent. The streams start identically at the same
prefix but completed work varies. On common actions, absolute forecast
error against pooled observed settlement changed by −0.02 [−0.07,+0.04]
for bids and −0.30 [−0.53,−0.08] for plays, averaging within board first.
This selects agreements and the later policies differ. See also the
[selected rare bids](EXPERIMENTS.md#frozen-evidence-before-the-new-screen).
Legacy traces omit rejected actions' values, positive probabilities,
per-turn draw sequences, inner effort, sampled hands and weights.

## Reconstructing the overcall on 31040073

At seat 2 after two passes on a Troel deal, uniform passed twice
(−1.38 and −1.30 forecast, +6 realized). Inference bid open Miserie
twice (−1.08 and +0.56 forecast, −42 realized). A negative estimate
can win against still lower alternatives. The four policy totals were
0, −12, −28 and −28. Removing this board leaves −4, a sensitivity
check only. Both inference Pass estimates are lost.

The following **reconstructions** compare Pass and open Miserie on
128 common sweeps per row, effort four, evaluating all eight bids
without finalist selection. Stream A uses the original third nonforced
decision seed 6050339710272739955. B uses 81 × 2⁵⁶. Reweighting the
uniform trajectories isolates the direct effect on the outer deals.
All other nonuniform rows also apply that outer weight. The two
switches control private bidders and the players after the auction.
Simulated bids are still recorded when the bidders use uniform draws.

| Evidence applied | A Pass / open | B Pass / open |
|---|---:|---:|
| Uniform | −2.13 / −2.52 | +0.81 / −3.06 |
| Outer only | −2.12 / −2.55 | +0.81 / −3.02 |
| Outer and private bidders | −1.78 / +1.08 | +0.81 / −2.25 |
| Outer and card players | −1.89 / −3.14 | +0.53 / −2.41 |
| All three | −1.55 / −2.58 | +0.53 / +1.85 |

The passes use row 2 of the frozen likelihoods because Troel is already
standing. Effective draws were 127.98 and 127.99. Outer weighting alone
moved the open-minus-Pass gap by at most 0.041 points. On B, even
removing the outer weight from the inference trajectories leaves
+0.53 / +1.86. Changing private replies and later play can move the
ranking in either direction. The all-evidence reconstruction picked
Pass on A. The two timed overcalls cannot be attributed uniquely to
weights, a clock cutoff or a particular simulated reply.

Relative to uniform, toggling private bidders alone changed open payouts
on 11 and 13 of the 128 draws. Toggling only card continuation beliefs
changed 53 and 33. Both together changed 61 and 43. The interaction
matters. In particular, once an open bid stands, its hand is public and
its own rank factors are common to all draws. Further differences can
come from the other seats' passes, different resolved auctions and the
numerical effect below.

## A control that should agree exactly

Take the first 64 fresh Troel or Troela deals from 87 × 2⁵⁶ on which
the second player has a choice after the mandatory lead. All four passed
and each seat received the same likelihood row. For any observer the
other three hands have a fixed union, so summing the same per-card
factors over those hands gives a constant. The frozen model skips the
mandatory lead and adds no simulated card evidence. This proof applies
again at every simulated turn, even though the constant can change
between actors.

Use 12 common outer draws, seed 88 × 2⁵⁶ plus the case index. The original
frozen binary changed 20/64 choices and 64/64 visit counts vs uniform.
A different uniform stream (89 × 2⁵⁶ plus the index) changed 44 choices.
The instrumented source also changed 20. A parallel accumulator inside
each private choice verified that every weight was identical across
its draws. It then compared the weighted winner with the winner from
the same outcomes at weight one. **1,602 private choices flipped, all
on exact ties in integer payouts.** The largest artificial lead was
3.56 × 10⁻¹⁵ points. A control using an empty belief, which evaluates
to one, matched uniform choices and visits in all 64 cases.

Multiplication by the common floating-point weight and summation in
different orders can turn an integer tie into a strict preference in
`CardEstimate::order`. The chosen card then changes the trajectory.
This identifies a mechanism capable of moving decisions at fixed work.
The pre-fix API 14 build from `f1255ed` (library `3b4460a895eb`)
also changed 20 choices on these seeds with `inference` vs `uniform`.
Run the same sequence of `position_case`, `position_view` and fixed
`position_search` calls with that wheel to compare. The separate
`follow_count` policy changed 35, but its simulated card evidence
is deliberately informative after the first voluntary follow.
The −56 after compulsory leads cannot be assigned to rounding. Timing,
later voluntary plays and the other seats' policies also changed.

## Signal, work and information boundaries

Deduplicate nonforced observations by seed and prefix across the four
rotations. At each, score the actual remaining holdings against 127
compatible private redraws, conditional on the acting hand and public
facts. With actual weight w and sum S across the alternatives, the gain
over uniform is log(128w/(w+S)). This compares relative likelihoods on
sampled worlds. It does not certify absolute probabilities. Effective
sample size S²/Σw² excludes the true deal. Average observations within
each board before resampling boards.

| Phase and evidence | Observations / boards | Gain in nats [95%] | Mean effective / 127 | Below half |
|---|---:|---:|---:|---:|
| Auction | 546 / 102 | +0.07 [+0.03,+0.11] | 120.75 | 2 |
| Alone | 67 / 58 | −0.02 [−0.03,−0.01] | 126.74 | 0 |
| Play, bids | 7,988 / 62 | +0.18 [+0.13,+0.22] | 118.32 | 6 |
| Play, cards | 7,988 / 62 | +0.00 [−0.00,+0.01] | 126.72 | 0 |
| Play, both | 7,988 / 62 | +0.18 [+0.14,+0.23] | 118.14 | 5 |

Card evidence added +0.00274 [−0.00317,+0.00854] nats beyond bids.
A collapse of the outer weights across the match looks unlikely.
A few concentrated positions remain, with minima 39.18 in bidding
and 56.84 in play. These are fresh draws. They cannot diagnose every
original short private search.

In the frozen auction, seat order rotates around the actor. Only the
actor's hand, turned card and public declarations constrain the initial
draw. Inference excludes the observer's own holdings, keeps overcalled
bids and updates simulated bids. It clears cached bidder prices and
disables terminal contract reuse across different auction histories.
That extra work is logical because the responder's evidence changed.
Nested Vraag invitations still use uniform worlds. In play, the outer
deal stays fixed. Each future actor redraws other hands using public
evidence and their own cards. Observed card likelihoods stay frozen
during the simulated continuation. Void and public ownership constraints
continue to update. Tree statistics can still reflect a single observer's
hand inside that actor's search.

Inference completed 267,134 initial bid draws and 173,024 confirmations
versus 269,599 and 188,652. Play drew 12.71M versus 12.92M. On shared
decisions the difference in visits per microsecond was −0.27
[−0.36,−0.18] for bids and +0.05 [−0.30,+0.40] for cards. Visits include
interrupted work. These are historical rates, confounded by allocations,
cache use, trajectory length and system load. They cannot assign an EV
cost to the extra computation.

## Fresh development decisions

Use the first 128 eligible ordinary play positions from 82 × 2⁵⁶.
Compare the same 12 outer deals and four private draws per decision
across modes, using search streams 83 and 86 times 2⁵⁶ plus the case
index. Replacing hidden opponents by compatible samples preserved both
the fingerprint and the uniform and inference choices on all repeats.
This checks one information boundary. It cannot prove the absence of
all leakage in deeper searches.

Only after selection, evaluate each chosen card on the actual development
deal using four shared continuations with uniform private search, effort
eight, starting from 85 × 2⁵⁶. The evaluator's private players never
receive another seat's hand. Average the two streams per deal first.
These are hindsight outcomes against a bounded policy. No rating hand
or review holdout entered this experiment.

| Evidence vs uniform | Changes / 256 | Mean personal points difference [95%] |
|---|---:|---:|
| Bids only | 90 | −0.01 [−0.53,+0.42] |
| Cards only | 90 | +0.04 [−0.24,+0.31] |
| Both | 103 | +0.08 [−0.36,+0.52] |

Changing the stream changed 71/128 uniform choices and 67/128 inference
choices. Despite the useful bid signal, the fixed-work card comparison
does not establish an EV gain or loss. Nor does it price the clock cost.

## Reproduction and follow-up

From the repository root, set `results` to the original checkout's
`tournament_results` directory. Use isolated CPython 3.11 for the
archived PyO3 build and the original extension, independently of the
app's Python version. NumPy is the only third-party Python dependency.
The first invocation only reads the log. The second compiles a test
in a disposable archive and checks the preserved CPython 3.11 macOS
x86-64 binary. Omit `--binary` and its path on other platforms.
Full Git history through `13684a89` is required for `--probe`.

```sh
run="$results/reopen-league/inference-uniform-31040000"
uv run --isolated --no-project --python 3.11 --with numpy==2.4.6 \
  python -m experiments.inference_audit "$run"
uv run --isolated --no-project --python 3.11 --with numpy==2.4.6 \
  python -m experiments.inference_audit "$run" --probe \
  --binary "$results"/position-build/belief-fit.bA3SMP/frozen/wiezen_core/_wiezen_core.*.so
```

The [Rust probe](https://github.com/Peiffap/wiezen/blob/c8109b655a5da4181d1bd7c56c48cbac41c7e41f6cc8a9c8d92650ce2edbf5d2/experiments/inference_probe.rs) runs entirely outside
the app. The runner inserts checked hooks in the temporary auction and
search files for the two switches, sweep logging and shadow sums. The
original binary is used only for the separate control. No policies are
added to the installed engine. Treat the observed match as explanatory
evidence only. Do not select or tune a player from it.

The next test should make constant weights exactly neutral, including
nested choices, preserving relative weights on informative observations.
Check parity against uniform on independent neutral deals and measure
the effect on fresh ordinary deals before asking benchmarking for time.
