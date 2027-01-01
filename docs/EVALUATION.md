# Comparing Wiezen players

## Default score for card decisions

**How many more points would this choice earn the acting seat, given what
the player could see?** Freeze the players' choices first. For each
disagreement, play the alternatives on the same plausible hidden deals.
Average candidate minus reference seat points within the decision, then
give each eligible decision one vote, including exact zeros for agreements.
A missing choice blocks a complete comparison. Report 95% paired intervals
by resampling whole original deals, keeping all their positions and clocks
together. Show differences by contract, role, clock and tricks remaining.

Use the Rust `table::paired_cards::rescore` release test with feature `rl`,
`--exact --ignored --nocapture` and `WIEZEN_PAIRED_CARDS` pointing to frozen
rows in this format (decimal seeds and action IDs, hexadecimal view hash).

```text
deal_seed fresh_stream fingerprint prefix... | reference candidate [other...]
```

- Replay the public prefix and verify the actor view. Supply selected card
  group IDs before physical substitution. Draw with replacement under the
  usual hand, public card, void, exchange and declaration constraints.
  Weight layouts using the existing pairwise evidence from other seats'
  bids and plays. This is a proxy fitted on 8,192 simulated deals.
- Use common random numbers per turn, normal group execution and eight
  private rollout sweeps at each subsequent nonforced choice. Keep the
  sampled deal fixed. Settle with the usual four-seat scoring rules.
- Discard a 16-draw pilot. Use 256 fresh draws if its effective sample size
  is below eight or any differing choice's weighted gap numerator lies
  within two standard errors of zero. Otherwise use 64. Each distinct
  choice is played once per draw. Charge all work including the pilot.
- Each `paired` row echoes the first three fields, then final draw count,
  distinct layouts, effective weight count, total search visits and a
  weighted and uniform gap per candidate. Require exact row coverage and a
  final `complete N`. Report uniform sensitivity, signs, influential deals
  and leave-one-deal-out range alongside the primary estimate.
- Check actual duplicate games separately. Large disagreements with the
  uniform result or with real play warrant investigation. The evidence
  model and the continuation policy can both be wrong. Keep earlier
  registered endpoints intact and label later rescoring exploratory.

## Choosing the reference

Start with the decision the player needs to make. State what information or
work changes, what observable consequence should follow and when it should
disappear. Write down what would falsify the idea. Before examining outcomes,
freeze the population, baseline, clocks, work accounting, practical loss
tolerance in the relevant units, endpoints and independent evaluation deals.
Report uncertainty over whole deals, including ties and redeals.

A new reference can earn its place through a tournament **or** a representative
decision benchmark. Promote when there is a sound explanation, a credible reason
to expect a benefit in the intended use and evidence against material regression
at comparable cost. A significantly positive Elo gap is optional. A wide
interval containing zero alone cannot rule out harm. If a broad result looks
flat, test the proposed explanation directly. Report failures and remaining
uncertainty. Keep the existing reference when the risk is unresolved and name
the smallest useful next test. Distinguish forecast gains, decision value,
throughput and match strength in every report.

For an implementation-only change, check identical outputs on fixed work,
then measure useful work per second and resource use under comparable load.
For a policy change, include bidding and play, representative and high-risk
cases, paired seat points and all work charged against the turn. Use
independent scoring and account for both screening errors and saved work.
Record revision, policy and effective settings. Switch the reference across
all callers together and remove superseded production paths. Preserve old
results under their original identities.

### Example of a mechanism test for bidding evidence

1. Hold the observer's hand and public constraints fixed. Sample compatible
   hidden deals before generating the bids. Use a separate bidder acting
   from its own hand and the public prefix. Compare a stronger bidder with
   a noisy one and a control that chooses among public legal actions
   independently of hidden strength. Never tune the teacher to favor a model.
2. Keep the legal auction in every arm. Compare use of its evidence against
   ignoring the soft signal on the same deals. Match final contracts where
   possible. Include a reopened invitation, a displaced Misérie, an
   uninformed opening and later play after a void. Check how much the bid
   predicts about actual ownership and partner strength using held-out log
   scores or Brier scores. Forced facts alone should give no extra signal.
3. Identify decisions whose preferred action changes with a hidden holding
   using independent continuation estimates before inspecting either
   candidate's choices. Keep an ordinary sample alongside these cases.
   Score both chosen actions on the same deals with independent continuations.
   Never give a live actor the true hidden deal. Report paired expected points
   and downside at equal turn cost. Report enriched cases separately without
   counting their frequency as natural.
4. A poor teacher is a hypothesis. Test whether more informative bidding
   improves forecasts and whether those gains survive action selection and
   the cost of inference. Publish contrary results. A forecast can improve
   while the optimal action stays the same.

## New candidate comparisons

The reference is the current Rust full-rollout player (`rust_a`). All
automated matches use the same Rust `Game`, action selector and settlement.
The Python drivers schedule games, check outputs and write reports. Each
deal is replayed four times. Each player gets each hand once. A six-board
cycle covers all 24 seat assignments. A redeal earns zero in that rotation.

### Two search policies

Use at least 100 boards, normally 102, and 1 second per card and 15 per
bid or more. Run from the repository root with the current app wheel.
Use a fresh directory and disjoint seeds for each match.

```sh
export PYTHONPATH="$PWD" RAYON_NUM_THREADS=1
RUN=tournament_results/compare-43100000
uv run --no-sync python rl/evaluate.py --engine inference --reference live --trace --boards 102 --workers 4 --seed 43100000 --card-ms 1000 --bid-ms 15000 --output "$RUN/games.jsonl"
```

In another terminal use `uv run --no-sync python rl/match_dashboard.py "$RUN" --boards 102`.
Open the local index.html. Each side occupies two seats per game. The
board gap divides the difference of the two totals by eight seats per side.
Use one sign per board for Elo and resample whole boards for uncertainty.
Use [reference selection](#choosing-the-reference) for new changes.
The [league protocol](EXPERIMENTS.md#clockwise-reopening-league)
documents the stricter historical strength experiment.

| Match engine | Difference from the reference |
| --- | --- |
| `rust_a` | Full continuations, observed-bid weighting, fresh bid shortlist and late card elimination |
| `inference` | Weights possible hands using public bids and played cards |
| `uniform` | Control for inference. Only hard public constraints restrict hands |
| `contraction` | Strict adjacency only, called `contract_ranks` on the position dashboard. Rust A also skips completed ranks |
| `neural` | Frozen network with native search. See [training and evaluation](../rl/README.md) for the separate PyTorch environment |

Use `--reference-engine uniform` with `--reference live` for the
inference control. Match logs retain names for retired historical runs.

The [native duel trace](ARCHITECTURE.md#shared-decision-path) defaults to
six fields. For new tooling, detect support before opting into version 2
and record the selected format. Preserve earlier logs. A missing probability
is unknown, including for a forced play.

### Four clocks

```sh
uv run --no-sync python -m experiments.duplicate --boards 102 --workers 4 --seed 43200000 --clocks-ms 1000 1500 2000 4000 --bid-multiplier 15 --output tournament_results/clocks-43200000.jsonl
```

Four instances of the reference use different clocks. Each worker calls
`four_clock_match` once per rotation. It shares the native loop with
`rl_duel`. Open the sibling `.live.html` for scores and visit counts.
The schema 8 JSONL records the deal seed, seating, search counters,
per-seat payouts and chronological trace. Each trace row contains seat,
action ID, legal count, microseconds, visits, personal EV, phase and
probability of positive settlement. The phase distinguishes exchanges
from card plays. Keep the matching engine revision for exact deal replay.

The final `.steps.csv` names each action. The `.report.md` compares bid
frequencies, visits, point and probability forecasts, and decisions
with identical histories. A forecast is matched with that seat's own
settlement. Count payouts only once per game for scoring. Relative Elo
fits all six pairwise comparisons of total points on each board, with one
extra draw per pair and a mean rating of 1500. These ratings apply to this
field only. Short CI runs verify the interface and do not measure strength.

## Historical measurements

Older studies used different clocks and policies. Their original drivers
and command lines are preserved in Git at revision `14bc29d`. The current
runners use the shared native game loop.

## Full-depth private tree results

The same 60 shuffles (seed 221178, six processes, one Rayon thread each)
produced 240 auctions. All original hands, dealers and turned cards matched
the earlier audit at `14bc29d`.
The run used the tree and timing parameters of `ff4604b` at both clocks.
A short-budget branch in the test build was never used in this match and
was removed before commit. The bid budget was tripled, and both auction
replies and card search changed. This measures the combined system.
Use fresh boards to verify any improvement.

### Conditional results

Count individual declarations in simultaneous contracts and one result
per partnership. Use the same deciding seats as in the earlier audit.
All attempts have both forecasts. Points are personal, per declaring seat.
For simultaneous contracts an individual's points also depend on the
other declarers. Repeated rotations and co-declarers are correlated.

| Contract | Attempts | Shuffles | Predicted made | Made | Predicted points | Actual points |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Vraag alone | 5 | 3 | 94.0% | 4/5 (80.0%) | +11.27 | +10.20 |
| Vraag + meegaan | 18 | 8 | 86.2% | 15/18 (83.3%) | +1.87 | +1.44 |
| Abondance 9 | 10 | 4 | 71.9% | 2/10 (20.0%) | +6.58 | −9.00 |
| Piccolo | 49 | 17 | 61.0% | 15/49 (30.6%) | +3.53 | −5.82 |
| Abondance 10 | 2 | 1 | 64.9% | 0/2 | +5.36 | −18.00 |
| Miserie | 38 | 13 | 63.7% | 9/38 (23.7%) | +6.32 | −9.58 |
| Abondance 11 | 4 | 2 | 72.2% | 0/4 | +10.67 | −24.00 |
| Open Miserie | 14 | 7 | 63.1% | 2/14 (14.3%) | +11.03 | −30.00 |
| Troel | 27 | 7 | 72.3% | 22/27 (81.5%) | +3.28 | +7.78 |
| Solo | 2 | 1 | 65.4% | 0/2 | +23.08 | −75.00 |

No Abondance 12, Troela or Solo slim was played. Several rows represent
only one or two distinct shuffles. These data do not establish population
rates. The large errors extend beyond Piccolo.

### What changed for Piccolo and Vraag

- Of 34 Piccolo misses, 33 took at least two tricks and one took zero.
  The selected bids averaged 32.7 standing samples. For each of the 49
  declarations, reconstruct the public prefix, rotate to the bidder's seat,
  retain that bid's clock and add 87514049 times 1, 2 and 3 to its original
  seed. Record the Piccolo row regardless of what ranks first. All 147
  repeats returned a forecast. The means fell to **48.9% and −0.20**.
  Only 60 of 147 repeats still ranked Piccolo first. Noisy selection is a
  material source of optimism. The remaining gap to play may include
  shallow simulated defense, different bidding behavior, repeated hands
  and ordinary sampling error. The repeat cannot isolate these effects.
- The shorter-clock declarers made 4/26 Piccolos against 63.9% predicted.
  The longer-clock declarers made 11/23 against 57.8%. They chose
  different bids on different hands. For the 11 combinations of shuffle,
  declarer and co-declarer group represented at both clocks, average the
  repetitions within each combination first. The corresponding success
  rates were 9.1% and 40.9%. Opponent assignments vary. Both splits are
  descriptive and the sample is small.
- Of 147 asks, 53 were overcalled before a join, 18 were joined and 76
  reached a solo decision. Five accepted and 71 declined. Six other deals
  passed out. Declined solo alternatives averaged 4.1% predicted success
  and −20.72 points. Accepting more weak solos would be expensive under
  that model. Their actual outcomes are unknown.
- Every ask now had at least one simulated standing result, up from
  33/207. The average predicted standing rate was 24.5%, compared with
  23/147 (15.6%) in play. Redeals fell from 129 to 77, but actual joins
  also fell from 39 to 18. More overcalls and fewer asks both contributed.
  The lower redeal count alone cannot validate the reply model.

### Time and strength

| Card / bid clock | Points over 480 seats | Positive | Mean draws per bid | Median draws on trick one | Mean draws per searched play |
| --- | ---: | ---: | ---: | ---: | ---: |
| 100 / 300 ms | −406 | 173 (36.0%) | 26.2 | 18 | 283.1 |
| 250 / 750 ms | +406 | 203 (42.3%) | 55.6 | 33 | 584.7 |

Pooling the two replicas per budget and resampling whole shuffles, the
longer clocks gained **1.69 points per seat per deal** (95% interval +0.25
to +3.32) and 6.25 percentage points in positive scores (+1.46 to +11.25).
Both clocks changed together. A factorial comparison would be needed to
isolate the extra bidding time. Cheap settled outcomes inflate mean counts.
Median draws over all searched card decisions were 21 and 35.

The measured call exceeded its budget for 7/1,096 bids and 36/6,711 plays.
The largest excesses were 49.01 and 59.02 ms respectively. This local run
overlapped builds and tests. The controller discards incomplete comparisons
but cannot force the operating system to schedule the worker on time.

### Deadline follow-up

With one worker and two boards (seed 371227), five of 79 measured
decisions exceeded the original budget. The revised clock deducts Python
validation time before dispatch and reserves 10% of the remaining budget,
up to 15 ms, inside Rust. The same seed then produced 40 bids and no
played games. To exercise card decisions as well, use two additional
shuffles with compulsory declarations (seed 221225). Those produced 32
bids and 318 searched plays. **All 390 calls** across both follow-up runs
finished within budget. The card means were 88.9 and 233.6 ms. These are
timing checks with one worker. The entire six-worker match has not been
repeated with the revised margin, and elapsed-time limits remain best effort.

## Four-clock Rust A comparison, seed 150427

At `6ca0038` the same Rust A policy played 48 boards with four rotations
and 15× bidding time. Every player held every hand once per board and
each of the 24 seat assignments occurred eight times. The final audit
checked all 192 games, including legal play, cards, settlement and the
original deal for each rotation.

| Card / bid ms | Points | Relative Elo | Points declaring / defending | Mean bid visits | Mean card visits | Median full draws with ≥7 moves |
|---|---:|---:|---:|---:|---:|---:|
| 50 / 750 | −127 | 1453 | −99 / −28 | 3.85M | 0.22M | 4 |
| 200 / 3000 | −63 | 1502 | −59 / −4 | 15.58M | 0.93M | 15 |
| 500 / 7500 | +23 | 1507 | −9 / +32 | 39.03M | 2.46M | 37 |
| 1500 / 22500 | +167 | 1538 | +99 / +68 | 117.17M | 7.52M | 77 |

Visits count repeated positions in private search. The means cover
searched decisions, including the unjoined Vraag decision for bids.
Six of the 980 card decisions with seven or more moves reached 120
effective samples for the winning card. None eliminated a candidate.
See the [short lookahead study](EXPERIMENTS.md#retired-search-variants).

The 1,500 ms player outscored the 50 ms player by 1.53 points per game
(95% paired board bootstrap interval +0.01 to +3.07), the 200 ms player
by 1.20 (+0.06 to +2.42), and the 500 ms player by 0.75 (−0.48 to
+2.03). These are exploratory pairwise intervals. Elo compares board
totals inside this field. Longer clocks improved the observed ordering
but adjacent clocks are hard to distinguish.

Eight games ran concurrently with two training runs and other local
work. The retained games include five individual search retries. Eleven
other games exhausted both attempts at a card decision. We replayed
only these rotations, four at a time, retaining the original clocks, seeds
and seat assignments. The log marks games 28, 34, 41, 50, 98, 116, 125,
145, 149, 167 and 190. Removing their entire boards leaves 37 boards
with totals −91, −11, +3 and +99 in ascending clock order. The longest
versus shortest interval widens to −0.31 to +2.97. Concurrent scheduling
affects available work, especially at short clocks.

### Where the points came from

- The longest clock earned +75 in Piccolo and +63 in closed Miserie,
  including defense. It declared Piccolo six times and succeeded four
  times. The other clocks made 7/18, 5/13 and 4/10 respectively. The
  500 ms player earned +56 in Troel but lost 33 elsewhere.
- On board 15, after the same first Vraag, the same hand became Piccolo
  twice and Miserie twice. The 1,500 ms and 500 ms players chose Miserie
  and earned +21 and −21 respectively. Removing this board alone reduces
  the longest versus shortest margin to 1.20 [−0.19, +2.61].
- On board 28 each player declared Piccolo with the same hand. Only
  the longest clock won. It took the first trick with the ace of hearts
  and shed the king of diamonds under the ace on trick five. The other
  three took a second trick. The defenders also changed their cards.
- Pooling clocks, Piccolo forecast 57.6% success and +2.51 points against
  42.6% and −1.81 realized. Closed Miserie forecast 61.8% and +5.00
  against 45.5% and −1.91. Joined Vraag was much closer at 83.2% and
  +1.78 against 85.7% and +1.86. Repeated hands limit the sample.

### Vraag and Pass

Of 151 asks, 21 found partners and 42 were overcalled before a join.
The remaining 88 askers played alone twice. All 86 redeals came from
declining to play alone. The 86 initial asks averaged +0.37 against
−0.36 for Pass, with Pass below zero 68 times. Once unjoined, playing
alone averaged a predicted 8.1% success and −19.26 points against zero
for a redeal. Declined outcomes are unobserved.

In game 34 the asker held five clubs including the king and both red
aces with clubs turned. Asking was estimated at +2.34 against −0.17
for Pass. After both remaining seats declined to join, playing alone
was estimated at −0.34. The initial comparison allows a partner or
redeal, while the final choice only allows solo play or zero. Audit the
predicted response to Vraag and the conditional strength of hands after
passes before changing any bidding thresholds.

### Replaying the declined hands

We then forced Vraag alone on those 86 declined rotations (44 unique
board and asker combinations on 27 boards). For each, the correct leader
chose one card using normal advice with 500 ms and only public information
plus their own hand. We held that lead and the recorded hands fixed for 32
continuations using the Rust review kernel with eight private draws per
actor. Lead seed was 1234567 + 1024 × game number, followed by the next
32 seeds. These simulations use the same search family as the forecasts.
They do not recreate every player's tournament clock.

The asker made five tricks or more in 274 of 2,752 continuations (10.0%).
Mean payout was −18.92 against the forecast −19.26 and the observed
redeal payout of zero. Only games 3, 4 and 155 had positive simulated
means, representing two different hands. Game 34 made 13/32 with mean
−5.63. These fixed-deal replays support declining most of these asks.
They cannot establish whether those same hands should have asked in
the first place or what an unchosen Pass would have earned.

## Private position benchmark

Use the same private decisions to screen changes before paying for a full
match. Keep [duplicate boards](#new-candidate-comparisons) for Elo and for
confirming that a better decision score transfers to live opponents. An
engine can change the auctions and positions it encounters in real play.

### Development pilot

The local `tournament_results/reopen-league/positions-pilot/` separates
48 legal replays from the review estimates already collected in
`probes-007/timed.jsonl`. Each of 16 deals contributed three decisions.
All use the current reopening auction. The frozen 2,700,032-deal network
had 15 seconds per bid and 1 second per card. The Rust full rollout
reviewer had 60 seconds and 10 seconds, respectively.

| Decision | Same move | Mean estimated gap in seat points | Loss of at least one estimated point |
|---|---:|---:|---:|
| First reply to Vraag | 13/16 | −0.71 | 2/16 |
| Reply after passing | 11/16 | −1.35 | 4/16 |
| Lead in joined Vraag or Piccolo | 2/16 | −0.46 | 1/16 |

The gap is the reviewer's estimate for the network's move minus its
estimate for the reviewer's move. Bids use initial all-action values for
both choices, even when the final selection uses a second search. This
small, constructed sample illustrates why exact agreement alone can
mislead. Exclude these deals from future confirmation sets.

### Reproducible position library

Run from the root with the app wheel installed. Use a fresh directory
for generation. Review and candidate jobs can run concurrently in
separate processes. Open the directory's self-refreshing `index.html`.
For a paused job repeat its command with the original build and settings.

```sh
export RAYON_NUM_THREADS=1
D=tournament_results/positions-new
uv run --no-sync python -m experiments.positions generate "$D"
uv run --no-sync python -m experiments.positions review "$D" --workers 2
uv run --no-sync python -m experiments.positions confirm "$D" --workers 2
uv run --no-sync python -m experiments.positions run "$D" --workers 1 --name full --limit 150
uv run --no-sync python -m experiments.positions run "$D" --workers 1 --name grouped --engine contract_ranks --limit 150
uv run --no-sync python -m experiments.positions report "$D"
```

- The library has 1,000 bidding decisions including unjoined Vraag and
  2,000 card choices, each from its own deal. The first 2,000 mixed cases
  are for development. Reserve the other 1,000 for confirmation. The
  reviewer may label them in advance. Candidates default to development.
  To continue a capped development run, repeat its command with
  `--extend` and a higher limit, or omit `--limit` to finish that split.
  This preserves earlier results and requires identical builds and settings.
  Use a **new run name** with `--split holdout` for shortlisted changes.
- Keep the 1,400 ordinary histories separate from 1,600 constructed
  stress cases. Ordinary play uses a bounded Rust policy and a legal
  decision filter, so its contract mix need not mirror human tables.
  Constructed cases exercise reopened auctions, suit raises, simultaneous
  contracts, swaps, refusals, voids, exposed hands, defense and rare bids.
  The first cases cover every scenario before shuffled sampling continues.
  Use `--split diagnostic` for 32 forced moves and 16 exchanges. These
  test correctness and timing without a score label.
- Rust replays the prefix, verifies the observation and searches from the
  acting seat. Python checks the actor, legal actions and other metadata.
  Only the harness sees the original deal seed. Candidate streams are
  paired by case and independent of the deal, review and confirmation.
  Archive `manifest.json`, `cases.jsonl`, settings and outputs together.
  A resume rejects a changed library, auction version, native binary or
  configuration. Preserve the actual wheel for long runs. The writer lock
  uses POSIX flock. Completed JSON lines survive interruption.
- Run confirmation after the first review finishes. It repeats every
  tenth case plus a subset of close calls on separate draws. Keep both
  estimates. The fresh-deal comparison fixes the original player and
  reviewer choices and values both on confirmation draws. This reduces
  the advantage of choosing the highest noisy review estimate. The
  confirmation subset overrepresents close calls. The reviewer prices
  all legal actions on common hidden deals without root elimination or bid shortlisting. These estimates
  share the engine's model assumptions and have sampling error.
- To compare sampling methods, run `--engine stratified` against
  `rust_a` and `--engine stratified_ranks` against `contract_ranks`.
  Use the same binary and clocks for each pair. The report holds rank
  grouping constant in these comparisons. Fixed draw limits also work
  with both samplers. Expect different choices when the samples change.
- To isolate implementation costs use `--fixed 16` with `rust_a` or
  `contract_ranks` on both builds. Set distinct names. Fixed work disables the
  clock and controls the maximum number of draws. Forced and resolved
  situations can use less. Check decisions, values and counts for parity.

See the [paired choice design](PAIRED_CHOICES.md) for reusing frozen
reviews and retaining exact agreements when a full review is absent.

### Reading the dashboard

The top row explains each player and its clock. A **full rollout**
continues a sampled deal until the payout is settled. With
`completed_tricks_v1`, Rust A searches one representative per legal
private run in remaining rank order. The strict comparator only merges
adjacent ranks in the original deck. Preserve the build identity on both
sides. Historical Rust A runs can predate grouping. Count each group once
for work, even though its estimate appears on every legal card. Deep review uses the same information
with a longer clock to score every option. Confirmation repeats selected
positions using independent samples.

Choose **Bidding**, **Unjoined Vraag**, **Card play**, **Forced moves**
or **Exchange** above the results. Each table shows only that decision
type. The last two switch to diagnostic cases. Choose a position set to
separate ordinary play from constructed cases.

Each comparison has its own **Table / Graph** switch. In **Decision
quality**, point gaps are signed and thin lines show approximate 95%
intervals across deals. In **Search speed**, select one metric at a time.
The 1× line on ratio charts marks equal performance. **Choices** groups
bid rates by contract and shows how often each was available. **Coverage**
shows counts. Missing estimates are omitted. Selections survive automatic
refresh. Opening an explanation pauses the page until you click
**Resume updates**. Searches continue while the page is paused.

**Deep review** summarizes every reviewed auction decision in the selected
position set. Share of bids divides by all those decisions, including
passes. Chosen when legal divides by opportunities for that bid, counting
multiple suits only once. An action can be overcalled. Compulsory Troel
and Troela are outside this count.

Below the summary, the board table follows the selected decision type.
Search by the original zero-based board index within this selection.
The highlighted move is the recorded choice. Each legal option shows
the acting seat's estimated points and P+ in descending order of expected
points. Graphs scale each board independently. Forced moves and exchanges
have no per-option estimates. Searching or scrolling inside the table
pauses refresh so the board stays in view. Confirmation draws stay separate.

Visits count inner card positions, including repeated states and work
interrupted at the deadline. Draws count completed outer samples, shared
across actions. Evaluations count completed action searches. Search
rates divide totals by summed native search seconds. Wall time includes
the native replay and Python call. Compare matched cases because late
play and settled outcomes can have very different costs per sample.
A speedup can also come from searching fewer positions per decision.

EV is expected settlement for the acting seat. P+ is its probability of
gaining points, which differs from declarer success. Optimism compares
the player's estimate to deeper review **for that same move**. The
decision gap instead uses the reviewer's values for both moves. A small
gap can make a disagreement unimportant. The noise check uses 1.96
paired standard errors on shared draws. It is descriptive after selecting
the winner. Bid frequencies divide choices by legal opportunities, once
per level even with several legal suits. Compare on matching scenarios.
Record realized points and Elo separately in duplicate matches.

### Scoring a change

1. **Implementation speed.** Give both builds identical draws, random
   streams and work limits. Verify equivalent decisions, values and counts.
   Alternate execution order. Report elapsed time and visits per second
   separately for bidding and play.
2. **Decision quality.** Freeze a higher-budget review of every legal
   action, sharing hidden hands across alternatives. Use 60 seconds per
   bid and 10 per card for the first pass. Use separate random draws to
   confirm close or high-impact decisions and check a random subset twice
   to measure reviewer noise. Keep estimates, sample counts, uncertainty,
   reviewer build and seeds separate from candidate inputs. An unreviewed
   action has no score. Never assign it zero.
3. **Equal clocks.** Compare both builds at 15 seconds per bid and 1 per
   card. Average the reviewer's estimated points for the new choice minus
   those for the previous choice, paired by deal. Include a 95% interval
   over deals, frequency of losses of at least one point, hidden deals
   per second, completed continuations and deadline overruns. Show exact
   agreement as a secondary metric. Give verified equivalent moves equal
   credit. Run a smaller check at target clocks with independent deeper
   review. Keep unresolved comparisons visible.
4. **Promotion.** Check the untouched set once per shortlisted change.
   Refresh it after repeated use. Use fresh duplicate boards to confirm
   claims of match strength. A deep search can share biases with a player
   and does not establish optimal play. Only label a decision solved when
   it has an exact proof from the actor's available information.

The first review costs about 22.2 single-worker hours at full
budgets. An equal-clock pass for one build costs about 4.7 hours. Reuse
the frozen reviews across builds. First run a balanced subset for cheap
screening, then evaluate the full set for promising changes. Measure
actual throughput before estimating elapsed time under parallel load.

### Three disagreements from the first development screen

On library `bec929d7473b` with reviewer `b4e0113a1605`, we picked three
unusually large gaps from the first 34 completed reviews and froze the
full-rollout player's one-second choice and the reviewer's ten-second
choice. We repeated the ten-second review with four independent streams
(`62 * 2**56 + 1000 * repeat + id`, repeat 0 to 3). The table shows
expected seat points for the player's card minus the original review
card. Keep these exploratory repeats separate from the planned
confirmation sample.

| Case and decision | Player | Review | Initial | Four fresh gaps |
|---|---|---|---:|---|
| 25, open Miserie declarer follows ♣8 and ♣9 | ♣7 | ♣4 | −6.77 | +4.91, −4.64, −1.74, +3.67 |
| 23, defense after a refused swap | ♦4 | ♦7 | −0.95 | +0.69, −0.44, +0.50, −0.25 |
| 0, defender leads trick three in Piccolo | ♥J | ♦2 | −0.67 | −0.32, −0.12, −0.32, −0.23 |

In case 25 the exposed hand holds ♣4 through ♣7. All four lose to
the current trick and no opponent holds a rank between them. The
original review had only 211 hidden draws and picked the highest
estimate among six options. The four repeat picks were ♣7, ♣6, ♣5
and ♣5. Inspect rank-dependent exploration and sample variance before
attributing any point loss to the original move. In Piccolo the
reviewer's original card consistently outscored the player's on fresh
draws, though none of the repeats ranked it first. These cases were
selected for disagreement, so they cannot measure a population effect.

### Comparing opponent inference

Run the [head-to-head comparison](#two-search-policies) on fresh boards.
For a position study, use the same extension and distinct run names for
`--engine uniform` and `--engine inference`. The prefix includes previous
bids, exchanges and plays. Even an overcalled bid remains evidence.

## Time per bid or card

Use `experiments.search_profile` to replay decisions with the current
Rust full-rollout player. It runs one worker and leaves the normal
shortlist and elimination rules enabled. The defaults are 60 seconds
per bid and 10 seconds per card. Choose a fresh output path.

```sh
uv run --no-sync python -m experiments.search_profile --library tournament_results/positions-001 --cases 11 6 0 3 --output tournament_results/exploration.jsonl
uv run --no-sync python -m experiments.search_profile --deal 7 --seat 0 --turn 1 --output tournament_results/deal-7-turn-1.jsonl
```

The second command uses the number shown in **Review**. Seats start
at zero for you and proceed clockwise. The turn number counts that seat's
bids and cards starting at one. Omit `--turn` to profile the whole hand.
The search sees only that player's hand and public observations before
each decision. This is a new timed run, independent of the original
opponent, clock and archived assessment. Forced moves skip search.
Exchanges use a separate policy and have no root cost comparison.
The output includes private cards. Keep it local.

Open the sibling HTML dashboard. Select a decision, move the time slider
and optionally combine trump suits at each bid level. **Compare all
decisions** links directly to individual runs. The dashboard updates on
disk after each decision. Refresh to see newly completed positions.
Regenerate it from a timing log with `--report path/to/timing.jsonl`.

For bids, **Screen** counts completed evaluations per bid in the initial
search. **Recheck** counts fresh evaluations and shows a dash before that
stage begins. **Samples** adds the two. A zero recheck alone tells you
nothing about when a bid stopped receiving samples in the first stage.
Compare its screen count with the longest running bid on the same hand.
Grouping adds evaluations across suits that may share a sampled deal.
Use individual rows to inspect close bids or rare alternatives.
The [paired allocation audit](PAIRED_ALLOCATION_AUDIT.md) checks those
counts against native traces and prices excluded bids on independent deals
sampled from the same private observation.

The hand belongs to the acting seat. Seats in the dashboard start at
one. Read the public Troel or Troela declaration and its caller separately
from the clockwise bids preceding the decision. A declaration can restrict
the opening menu before anyone bids. Older profiles without that field
show “Declaration unrecorded”. Never infer it from the winning contract
or fill in a partner using the full deal.

A Rust `SearchProfile` records inclusive time and inner tree visits per
root option. Each frame stores elapsed milliseconds, a recheck flag and
one row per label in engine order. The six fields are completed samples,
effective samples, mean seat points, estimated standard error, cumulative
milliseconds and cumulative visits. A recheck starts fresh estimates
while the time and visit counters continue. Interrupted search still
costs time. Only complete comparisons update the estimates. Sampling,
bid likelihoods and bookkeeping remain shared costs. If options reach
the same contract, the first pays for any trajectory later reused.
The timing probes add some overhead and the diagnostic uses one worker
so durations are additive. Ordinary decisions do not enable these probes.

**After flag** counts time spent on an option after the first checkpoint
at which its upper estimate fell below the largest lower estimate in the
same stage. The diagnostic requires 30 effective deals for both estimates
and uses the mean plus or minus 3.25 standard errors. Playing an unjoined
Vraag has a known zero alternative. A checkpoint occurs roughly every 5%
of the budget and at stage boundaries. Repeated looks, noisy variance and
rare payouts can produce false signals. Later work can reverse a ranking.
See the [initial measurements](EXPERIMENTS.md#time-spent-on-trailing-options).

## Bridge-style terminal labels

The terminal auction experiment freezes full private auctions before it
scores the resulting contracts. It compares Vraag and Meegaan with Pass
and with the highest-rated non-offer when it differs from Pass. The keys
for paired plays depend on the original deal and turn. The independent
private targets use different keys from the cheap private label.

- In an isolated export of `79c21489`, copy
  `experiments/terminal_auctions.rs` and `experiments/terminal_wire.rs`
  into `rust/src/table/`. Add the test-only module `terminal_auctions` to
  `table/mod.rs` and compile release tests with `rl`.
- In an isolated export of solver revision `ce6e648`, copy
  `experiments/terminal_exact.rs` and `experiments/terminal_wire.rs` to the
  same location. Include `terminal_exact.rs` as a test-only child of
  `positions::double_dummy` with that explicit path. Compile with
  `ending-clock`.
- Run the ignored `table::terminal_auctions::freeze` with new
  `WIEZEN_TERMINAL_SEED` and `WIEZEN_TERMINAL_CASES=24`. Use a separate
  smoke seed with one case per role. Validate the receipts with
  `python -m experiments.terminal_report RUN 48 freeze`.
- Point `WIEZEN_TERMINAL_INPUT` at the resulting `branches.in`. Run the
  ignored `table::terminal_auctions::private_returns` and
  `table::positions::double_dummy::terminal_exact::exact_returns`. Save
  complete standard output to `private.log` and `solver.log`.
  Run `python -m experiments.terminal_report RUN 48 report`.
- Require identical restored public views. Price only contracts already
  settled by the private auction. Count unresolved solver labels and use
  the paired cheap private value for them. Report exact coverage and
  error in the offer-versus-alternative gap against the deeper private
  reference. This tests a training label. Confirm downstream bidding on
  matched private play and human-compatible partners.
