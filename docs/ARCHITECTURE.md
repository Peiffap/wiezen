# Wiezen architecture

## Manual entry and persistence

The Streamlit entry point is `app.py`. Session state holds the active deal.
`manual_entry.py` projects public ownership and checks edits from the
`entry.js` picker. A revision orders rapid clicks and a token binds the
selection to a particular deal, phase, seat and request. The text fields
and picker share one draft. Partial exposure checks use the same legal
completion test as the full 13-card check at submission.
The [auction diagram](RULES.md#auction-state-diagram) follows the live
phases. Reveal the dealer's last card before declarations. Before play,
resolve the surviving contract's partner, exchange or exposed hands.
Assist keeps the opening leader and trump plus the ordered plays. Each move,
undo and redo uses Rust replay to restore the next seat, resolved trump,
partial trick, counts, voids and settlement. Undo removes advice for the
retracted play and increments the component revision. A different play clears
the redo list.
The pending result stays in Assist. Commit the confirmed score and its
review request together so corrections cannot leave stale jobs. `live_advice.py`
renders the ranked bids and legal plays. `practice_coach.py` selects the
deal and saved review for replay and requests analysis via
the shared SQLite queue. `game_review.py` builds Markdown and JSON
downloads from that snapshot for either table. A selected personal run
adds `posthoc_auction`, `posthoc_analysis` and `review_settings` at download time.

`rules.py` translates manual and stored records for the native rules.
Before recording a play, Assist checks the proposed seat and card,
turned card, refusals, exchange, exposed holdings and ordered plays.
The native validator builds the same constrained deal sampler used for
advice. It counts legal completions without drawing any cards. A positive
count means the recorded facts permit the play. A revoke can become
detectable only after a later play.

The Python generators `rules.ordinary_owners` and
`rules.declaration_owners` have been retired. Use `rules.validate_play`
to check a proposed play or `rules.validate_open_hands(..., partial=True)`
to check partial public holdings. Supply an anonymous declaration as
`(name, caller, None)` until the partner is known. Invalid evidence raises
`ValueError`. No guessed hand or partner is returned.

`data_paths.py` resolves the data directory once at startup. It defaults
to the directory containing the app. An explicit `WIEZEN_DATA_DIR` must
resolve to an existing absolute directory. Both histories and practice
checkpoint discovery under `tournament_results/` use this root. The worker
inherits the setting and receives the exact absolute SQLite path. Its
working directory stays with the release that launched it. Keep that
release and environment available until the worker exits.

Each table has its own durable session. `scoreboard.py` reads the latest
session for that mode without creating one. Starting a session inserts a
new row. Saving setup advances the current revision. Under the same SQLite
write lock, settlement checks the session and revision, saves the setup
used on the deal with its session ID, and advances the dealer. Repeated
submissions of the same deal do not add points twice. Another tab cannot
save a hand into a replacement session.

Standings come from settled deals indexed by session. Assist follows
trimmed, case-folded names across seat changes. A redeal rotates the
dealer but leaves the Assist game number unchanged. Play counts deals
and scores by seat, including identically named bots. Earlier SQLite
games have no session assignment. No historical game is rewritten.

## Auction state

The Python `rules.PRIORITY` table has been retired. Use
`dict(strategy.require_native().BID_PRIORITIES)` for the displayed order
and `rules.auction_view(bids, turned_card, base_contract, dealer=dealer)`
for the next seat and ordered choices in one projection. Assist passes the
choices directly to the table and groups them only for the dropdowns.
Only display grouping accepts records without seats.

`rust/src/bidding.rs` owns the menu, response clock, anonymous declarations
and contract resolution. `rust/src/public_auction.rs` projects these rules
for manual entry and replay. Preview accepts incomplete records without
filling in passes. Advice validates every bid with `AuctionState::replay`
and checks the seat and phase before search. An overcalled declaration
does not identify the partner. The bidding search stays in `auction.rs`.
Each clockwise round starts with four responses at opening, three
after a new bid or turned-suit upgrade and zero for Solo slim. Passing or
joining consumes one response. Historical passes remain public features
for the network. They impose no restrictions at a new level. The rank,
suit improvement and group limits bound the number of turns.

`resolve` requires zero outstanding responses. An unjoined Vraag then needs
the asker's decision before play. The separate `standing_contract` operation
prices a provisional outcome in private searches. A Troel declaration sets
a floor before ordinary bids. Each compatible sampled deal provides its
own partner if Troel survives.

## Decision flow

- `strategy.auction_tree_advice` analyzes seat 0. Callers rotate seats for a
  different actor. It validates a legal bid prefix, samples hidden deals and
  compares legal root actions through searched auction replies and card play.
  `expected_score` estimates actual seat points. Positive settlement counts
  as success. All-pass has value zero. The final `ask_alone` decision
  compares playing an unjoined Vraag with a zero-point redeal. Simulated
  askers make this decision on their own private draws. `stands_probability`
  tracks survival of the original bid through the auction. The conditional
  `contract_probability` and `contract_expected_score` use only those draws.
  A later bid by a displaced player cannot count as survival.
- `strategy.recommend` accepts the acting seat, complete remaining hand, all
  public plays, current trick, trick counts, voids, contract and public facts.
  All active candidates share each sampled deal.
  Advice reports actor-signed contract
  units and declaring-side success probability. Simultaneous contracts use
  personal points and probability of positive settlement. Candidates removed
  early retain their measured statistics. The display uses `expected_score`
  and `positive_probability` for the actor, including the threefold multiplier
  for a sole declarer. The clock takes precedence over the requested
  sample count, which guides the size of the first batch.
- `strategy.score_game` returns four seat deltas. For simultaneous Piccolo
  or either Miserie, `miserie_players` contains the two or three declarers,
  first bidder first, and `utility_per_opponent` is null.
- `practice_review.decisions` rebuilds
  the public position at each decision. Open hands are public from the
  opening lead. The separately labelled hindsight ranking uses actual
  remaining hands whenever the saved deal determines every card. For shorter records validate that
  the public position admits a legal completion and the score is final.
  Bid review reconstructs the bidding hand before any swap,
  strips the future partner and takes only the bids preceding each choice.

## Bounded private search

One simulation samples a legal outer deal. Each root action starts with a
copy of it. Only public plays and actual card transfers change that deal.
For every future choice, the actor compares its own expected seat points
using its own hand and a separate set of possible hidden hands. A private
trial can never replace the hands at the table. The choice and any resulting
public information are the only effects on the outer game.

- **Auction.** In `rust/src/auction.rs`, each responding seat compares
  legal actions using common private deals. The outer simulation follows
  overcalls and re-entry until the auction closes. Within a reply, ordinary
  contracts are valued as standing. For an open Vraag, also simulate
  subsequent invitations to join and the asker's decision to accept or
  redeal. This extra layer permits only joining and passing. To bound
  recursion, the innermost potential partner compares joining with the
  asker's play-or-decline choice assuming no later partner. If that seat
  passes, the enclosing invitation loop still checks the next eligible
  seat. Neural self-play uses the full auction state machine and samples
  opponent responses from the network instead. An asker makes
  one decision on private estimates across possible deals. Giving the asker
  the best decision on each actual deal would leak hidden information.
  Equivalent resolved contracts share one result within an outer deal.
- **Play.** In `rust/src/search.rs`, every actor with a choice runs a
  private search from the current trick and trick counts. Each distinct
  legal group is tested on each private deal. A forced move needs no search. Exposed
  cards, voids and the public play history follow the actual outer game.
  The table and every privately simulated seat use the same Rust
  `CardEstimate` ranking. Maximize the acting seat's mean points. Keep
  the first legal card in engine order on a tie (hearts, clubs, diamonds,
  spades, low to high within each suit). Use the lowest legal member for
  evaluation. When a simulated responder plays publicly, sample uniformly
  within the winning group from a separate stream derived from the reply
  seed. Forced leads override grouping and public cards interrupt runs.
  The simulated actor has a smaller search, so its estimates can differ.
- **Tree.** In `rust/src/tree.rs`, grow a tree of public card sequences
  across private samples for this decision. An edge accumulates its acting
  seat's normalized points. Selection considers only cards in the acting
  hand. It balances mean reward against exploration using upper confidence
  bounds (UCT) and counts visits on which the card was available.
  The number of branches grows roughly with the square root of visits.
  New branches use a deterministic order derived from the legal cards.
  Each trial continues to a fixed settlement or trick 13. Sparse nodes can
  get just one visit. This is a bounded approximation, and deeper nodes
  pool statistics across compatible hands.
- **Time.** `rust/src/budget.rs` propagates one deadline to the Rayon
  workers and nested searches. Each batch starts with the current effort
  (initially four draws per actor) and updates it using measured cost.
  Effort ranges from four to 32. The extra Vraag layer uses the rounded-up
  square root of that count. At expiry discard unfinished comparisons.
  If none finish, return an explicit error. Python deducts validation time
  before dispatch. Rust reserves 10% of the remaining budget, capped at
  15 ms, for scheduling and return overhead. Overruns are still possible.
  All clocks use the same search.
- **Settlement.** Stop score searches when all payouts are invariant, including
  failed Solo, decided Abondance, or all independent declarers exceeding their
  targets. Reaching a partnership target still leaves overtricks. Complete
  score-irrelevant suffixes only when callers need final trick counts.
  Play and the duplicate runner stop at the same completed trick.
  Assist continues recording all cards for review, with live advice off
  once the payout is fixed. Undo and redo recompute both conditions.
  Python and Rust both reject partial scores with unresolved payouts.
  The live bidder skips decided suffixes and omits expected trick counts.
- **Review.** Hindsight fixes the actual outer deal. Its actors still receive
  only the evidence available at their turn. Automatic and personal
  reviews share `strategy.replay_cards`, reconstruct remaining hands from
  the same prefix and run the same timed search per view.

Before the first lead in open Miserie, enter all other open declarers' hands.
The app reuses your own hand if you declare. All simulations expose those
hands only after the auction closes. `Evidence` removes played public cards
and records newly revealed voids. A Troel partner is identified only when
the declaration stands. Closed Miserie and Piccolo never expose hands.

## Where a card decision spends its time

The live slider defaults to nine seconds per turn. The app and tournament
skip a forced card. A direct recommendation call, including review, can
still estimate a forced card. Review spends its clock if the future
payout depends on play. A timed decision can first prove an invariant
payout across legal continuations. With up to eight cards left it can
check up to 90 compatible deals. Longer endings need a unique deal
and follow only compulsory replies outside the last three tricks.
The proof shares one deadline and node cap across all representatives.
A card that settles all payouts can be scored immediately even when
another card needs a rollout. Keep each proved payout and sample only
the unresolved representatives. Two proved payouts give an exact gap.
Against a proved payout, shift the sampled comparison with zero by the
known constant. Its paired sample count and error come solely from the
uncertain card. Exact rows have zero samples and attempts of their own.
The elapsed time and tree visits on a row describe the whole decision.
Fixed-work benchmarks and profiling keep their original sweep schedules.

Rust A removes completed tricks from rank order. Ordinarily it evaluates
the lowest card of each remaining run of same-suit legal private cards.
At a table decision, advice request or review, `Evidence::choices` splits
the winning run containing the highest live rank of the led suit or
trump in second and third hand. Each candidate plays its own physical
card into the shared sample. Future actors redraw from their own public
view of that card. Execution and the replay cursor use the same split.
Private reply selection and tree expansion retain the cheaper grouping. Each copied
position tracks the entire trick separately until its fourth card lands.
The entire current trick stays live. A missing live rank, suit boundary
or publicly identified card breaks a run. Turned, exchanged, refused
and exposed cards stay distinct, as do aces under a declaration and
higher hearts identified by a Troela lead. Both review views use only
the public prefix and the actor's legal choices for grouping. Actual
holdings affect only the outer sampler. Every legal card keeps its own row,
but only the representative contributes evaluated samples. Each worker can
reuse one empty tree allocation. No edge or visit survives a decision.

Native API 16 exposes `RANK_GROUPING = "winning_signals_v2"`. Record the
build as well as this policy marker. Historical Rust A results predate the
change. The named `contract_ranks` and `stratified_ranks` comparators use
strict adjacency, retaining the same public boundaries. The fixture
generator keeps the archived choice masks and RNG streams for reproducible
prefixes. Search on these positions uses the requested current engine.

`position_search` returns the canonical choice. For play, `representatives`
lists one representative action ID per legal ID in menu order. Profile
labels and review tuples retain every legal ID. Aliases share estimates,
draw counts, positive probabilities and paired errors. Their additional
profile time and visits are zero. `grouped` counts aliases and `full`
counts evaluated card continuations. A one-group fixed comparison still
runs the requested draws. A single legal card at the table bypasses search.

For practice and tournament play, `Player::choose` samples uniformly within
the selected legal group using a separate seed derived from the decision.
The frozen neural player shares this step. Its search sums the network's
legal probabilities per group, explores one edge per group at every
observer node and splits self-play target mass evenly among members.
Raw network predictions and the checkpoint action space stay unchanged. A singleton consumes no extra random draw. Record the
physical card in traces, observations and replay. Advice, position checks,
private tree paths, exchanges and human actions never resample the card.

1. For a choice, compare all active cards on one common hidden deal. Start
   each candidate with the same random stream. A worker completes the entire
   comparison or discards it. Keep the deal fixed as the game unfolds.
2. On each future turn with a choice, redraw unknown cards from that
   actor's perspective. Compare every distinct reply on each private draw.
   Use the full-depth tree above to bound recursion. Only the chosen card
   returns to the fixed game. The smaller trees within auction replies
   also bound recursion by playing out the standing contract with UCT.
3. At the table the first batch usually contains one deal. Subsequent
   batches use up to 16 Rayon workers. The duplicate runner uses one per
   game. The effort controller targets about twice the square root of the
   budget in milliseconds in batches, with a minimum target of eight.
   It doubles or halves private effort when measured batches cost less
   than half or more than twice the target time. This is a target, not a
   guaranteed sample count.
4. Rust A can stop sampling a card group after at least 16 effective
   paired draws if its loss to the active leader exceeds 3.25 paired
   standard errors plus a margin for unseen payouts. Compare on shared
   draws only. Retain the estimates for dropped cards and choose from
   the survivors. The 120-deal rule with separate bounds applies only
   to the older allocation. The all-action validation oracle skips pruning.
   The UI's Deals column counts completed comparisons per card. Tree visits
   include repeated and interrupted work.

## Hidden cards

`rust/src/sampling.rs` partitions possible deals by
forced opening or by ace locations when the table denied Troel. Already played
cards count towards original ownership. A suit shown void constrains remaining
cards and later plays. Earlier cards of that suit are legal. A declaration
continues to constrain ownership after an overcall.

The Rust sampler counts
per-suit allocations with multinomial weights. Each branch is chosen in
proportion to its number of completions. The unconstrained sampling helpers
also support synthetic positions where no declaration phase took place.

When a void is known, the outer sampler prepares cumulative completion
counts once per position. Branches may share a suffix only if suit, remaining
suit counts and seat capacities agree. The void masks belong to the plan.
Actual card identities stay on each branch. The draw path only reads this
table. Without voids the sampler skips it entirely. Manual validation and
the Assist picker use the same branch and suit constraints but stop at
the first feasible completion. They skip card materialization, retain
only impossible suffixes during the check and cannot draw from a partial plan.
When the actor's known cards and recorded plays account for all 13 cards,
the picker restricts candidates to that remaining hand. It still excludes
played cards and other owners' cards and validates each surviving choice.

Run `cargo test --release --locked --manifest-path rust/Cargo.toml constrained_sampling_streams -- --nocapture`
to compare with the seeded hands and RNG state frozen at `73afc04` and
inspect row and split counts. Split bytes exclude the map and its allocator.
For throughput checks measure setup, one draw and amortized repeated draws
separately, then include all work in a matched decision benchmark.

Reference card search gives compatible deals equal weight. In the
reference auction, each opponent re-evaluates their observed action from the proposed
hand and public prefix using four private draws. A deal receives weight
`exp(-mean(min(4, regret / 2)))` where regret is the actor's estimated loss
in points relative to their highest valued action. This approximate scale
keeps every legal hand possible. Own actions supply no evidence. All root
choices share that weight. A zero-length history gives unit weight.

The position benchmark can stratify the outer draws for bidding and
play. It uses the same completion counts to assign each legal partition
of unseen cards a distinct index. It spreads samples across this index
space and keeps the auction evidence weights unchanged. Private searches
inside each sampled deal and the live assistant use the ordinary sampler.

Private rollouts records `AUCTION_POLICY="selective_vraag_v2_meegaan_v1"`. When
Vraag is legal, use the full menu on shared draws. Weight each earlier
pass by the probability of declining to ask times the conditional
probability of passing over all higher bids. The latter is a frozen
conditional logit from 1,130 synthetic choices. See `auction/opening.rs`.
The historical population model uses a sigmoid centred at five tricks,
with width 0.6. Simulated replies in this comparison use ordinary private
prices as in training. Let T be the mean personal trick count over twelve
private trials, four per potential partner. Let D be the estimated points
for Vraag minus the best alternative. The invitation probability is
`sigmoid((T − 5.5) / 0.6 + 0.5 × D)`. Earlier passes affect the sampled
deals used to estimate D. There is no additional penalty per pass.
A separate seeded draw chooses between the two actions. The selected
row carries `vraag_probability`. Keep grades and ordering based on the
original point estimates. Archive the model separately from raw search.

The 32,768-opportunity fit was evaluated as the candidate at `8537e1c`
in `table::tournament::crossplay::transfer`. Reproduce the original fit and
pass model at `e434f00` via `joint::joint_policy` and `joint::export_fit`
with `WIEZEN_PRINT_PASS_FIT=1` and the original synthetic auction input
(SHA-256 `497d1f82d1ad90699396d6dd68bcd41b921e074db4d46c186a9e64e3ff733910`).
The position benchmark's `signal_only` control keeps the former bidder.

When Meegaan is available, use the same twelve-trial personal trick
feature T for the responding hand. After ordinary screening and
confirmation, D is the estimated points for Meegaan less the first
ranked nonjoin, including higher bids. Choose Meegaan with probability
`sigmoid((T − 2.5) / 0.6 + 0.125 × D)`. Otherwise choose that alternative.
The chosen row carries `meegaan_probability`, even when passing or
overcalling. This is the fitted responder from the joint optimisation.
Use one independent seeded choice per actual reference bid or player-view
review. Keep the point order and paired grading independent of this draw.
Historical reviews keep their recorded choices.

Inside simulations, retain `vraag_signal_v1` response pricing.
Each extra estimated trick doubles the relative likelihood of a proposed
asker hand, alongside other bid evidence. Actual-deal review omits
likelihood weighting. The ordered and uniform controls retain their own
beliefs. See [opening Vraag](POKER_LESSONS.md#opening-vraag-under-different-table-assumptions).

Outside the opening menu, Private rollouts screens bids
on paired points, always retaining Pass. After half the bidding budget
and at least eight completed comparisons, recheck Pass and up to three
surviving alternatives on fresh common draws with deeper replies.
Even Pass alone gets a new estimate. The
[screening rule](EXPERIMENTS.md#adaptive-auction-screening) describes the
uncertainty margin and its limitations. The position control
`fixed_shortlist` keeps the earlier three non-Pass slots and Pass.
The other named experiments retain their original auction allocation.
Record `build.rust_a_auction` and `build.paired_review` from the loaded
binary. The app checks both markers before play, scoring and simulation.
A stale extension blocks both live modes. Previously saved
results keep their original interpretation.

Initial-only alternatives stay visible separately. If no fresh sweep
completes, use the initial estimates of surviving bids. An unjoined
asker compares the weighted solo estimate directly with zero.
Card search compares paired losses with the contract's payout range.
Review follows this allocation and can keep the played option in the
comparison without enlarging the eligible list. Compare against the final
winner on actual shared draws. Only the explicit validation oracle prices
all legal options on every draw.

The private three-hidden-hand sampler groups cards by eligible seats and
counts subsets with a binomial lookup table. Impossible suit allocations get
zero mass. An ordinary draw can reject incompatible ace counts up to eight
times before falling back to exact ace enumeration. The public declaration
branches handle anonymous and identified Troel and Troela in both samplers.

An exchange fixes both destinations. Refusals establish ownership. Restore
original ownership for the ace constraints. A Rust dealer compares keeping
with requesting each missing card using private samples. In simulations a
co-declarer refuses and the dealer keeps the card after refusal. The live
UI allows further requests and withdrawal.

## Shared table and practice

`app.py` selects the mode before accessing the manual score log. Both tables
use `practice.py`, `practice.js` and `practice.css` for clickable legal bids,
suits and cards. `table_ui.py` combines the shared `table.js` and `table.css`
with either the playing or replay controls. The human seat stays at the
bottom. Each played card goes beside its seat regardless of lead order.
A shared four-colour deck and team markers distinguish partners from defenders.
Simultaneous independent bidders each have their own marker. The header pairs
the turned card with the trump suit, including the public Troel or Troela
opening when played. Live play sends the current and previous trick to the
table while advice and replay retain the full history.
The right panel holds actions and scores in play and estimates in review. Each click carries a position token. The manual adapter
checks the selection against the menu built from `rules.py`. Opponent plays
are entered and validated against public facts. Practice uses a per-session
`PracticeTable` in `rust/src/table/practice.rs`. Rust validates actor, version
and menu, controls the shuffle and retains hidden cards. Optional practice
hints use only the same private hand and public observations as a live turn.

Practice uses the tournament Game and timed policy selector, with a rotating
dealer and interactive exchanges. Bot co-declarers refuse. A bot dealer
keeps the turned card after refusal. A human dealer can retry or withdraw.
Practice scores are session-local. The ordinary wheel includes the Rust
`rl` feature. Frozen networks use native inference. Training stays separate.

## Automatic review

`review_store.py` owns SQLite transactions, snapshot encoding, archive
queries and estimate checkpoints in `practice_history.sqlite3`.
`practice_review.py` runs the worker, schedules jobs and supplies each
recorded turn to Rust. Rust owns the legal menu, estimates and coaching
verdict. The store imports neither Streamlit nor the engine.
Review lists saved SQLite deals from both tables. The selector
preserves the archive numbers used by offline tools. Manual standings
remain separate. Only after settlement may `completed_hands()` supply
the remaining bot-table cards. The archive can contain private hands.
After an early manual finish, recover a single unknown hand by exact
elimination if the other three are known. Otherwise omit actual-deal
analysis when ownership is incomplete.

Rust `PublicCursor.coordinates` assigns a seat and a zero-based turn to
each recorded bid, the separate unjoined Vraag response and each card.
Exchanges, declarations and alternate names for equivalent moves add no
slots. Replay, at-play estimates, review provenance and the effective
clock for each checkpoint share this index, as do the personal downloads.
For archived Vraag responses, Rust maps the recorded contract to the
canonical action and identifies the standing bidder. The catalog reuses
identical projections only within one read. Without the extension,
read-only display pairs saved rows in their original seat order. An
unrecognized outcome needs a matching saved action or player-view option.
Opening a game does not run search or change the archive.

An immediate SQLite transaction serializes enqueue, worker claims and
the final empty-queue check. One subprocess uses one Rayon thread. It
checkpoints each estimate and resumes incomplete jobs after interruption.
The worker takes manual games first, then explicit single decisions, then
practice jobs, oldest within each group. Only the stored snapshot's
`source="manual"` gets manual priority. A higher-priority arrival takes
over after the current estimate commits. A running manual review finishes
uninterrupted. Resume and retry keep the original queue position.

Saving Play archives the game without creating a job. Only a user
request starts work for one decision, the human or everyone. Assist
automatically queues human decisions and all known opponent hands.
Earlier unrequested Play jobs pause on reclaim. `jobs.requested` records
explicit retries, including those of unversioned games. Earlier personal
requests and individual position jobs keep their status.

`review_runs` records deal ID, model, clocks, confirmation threshold,
policy and SHA-256 digest of the loaded extension. Rust A is the default.
The optional `ordered_outer_v2` changes the weighting of unknown outer
deals with usable public auction evidence. Both call the same Rust search.
A build or policy mismatch pauses work. An older unversioned result has
no inferred build identity.

Rust `decision::Gap::assess` supplies the comparison for each native option.
`decision::Review::grade` compares the recorded choice with the recommendation.
Only a resolved player-view loss of at least the saved threshold on a human
choice can request a second search. Both searches must support the same
alternative for a revisit. The worker persists the final verdict and flag.
Browsing and downloads read them unchanged, including flags from earlier
versions that have no verdict. Presentation never initiates confirmation.

Each `review_estimates` row contains one decision in one perspective.
When scope expands or only one clock changes, `review_links` references
already priced views directly by owner run, seat, turn and perspective.
Only the clock for that decision matters. The worker checks for new
coverage again on claim. `review_values` resolves those references.
Count checkpoint keys by indexed run without fetching option bodies.

The original automatic review exposes partial results. A requested run
publishes only after its final checkpoint. Failure leaves previous results
visible. Individual requests use `position_jobs` in the same queue and
publish both perspectives together when the deal is known. `selected`
reads results, raw rows, progress and settings in one transaction. Use
`run=0` for the original and `include_positions=False` to see a version
without individual replacements. Downloads use that same selection.

Back up `practice_history.sqlite3`. Stop writers and allow workers to
finish before copying or switching releases. For an open database use
SQLite's backup API to include committed changes in the write-ahead log.
Older releases can read legacy results but cannot
see versioned estimates or safely process their jobs. Keep a separate
pre-upgrade backup for rollback and never share a queue across releases.

The selector polls requested progress independently of the selected replay. Replay checks for missing
estimates while reconstructing each seat's turns, using the worker's
criteria for forced moves and actual-deal results. The archive is readable
without Rust. Errors preserve completed work.
`practice_coach.py` polls only the relevant review fragment while work is
pending. `review.js` handles keyboard and click navigation locally and
preserves the selected turn when results arrive. Each review row groups
one auction round or one trick in play order. The auction state machine
starts a new row when a fresh offer resets responses, including an
Abondance suit upgrade. Opening passes get their own row. Joins and
matched bids continue the current row.
Declarations, the unjoined decision, exchanges and settlement stay
separate. Clicking the row label selects its first event. A bid or card
selects that exact event.

Rust API 17 adds `review_exchange`. A single call compares all legal options
on matched original allocations, with fresh private play from each resulting
position. Preserve public refusals and reverse an accepted swap only when
restoring pre-swap hands. The actual layout is available only in the separate
hindsight view. Append exchange choices to per-seat storage after existing
card slots, then display them in chronological order before the first trick.
Only voluntary decisions receive an estimate. Use the same exchange model
under either card-review setting.

For each actor, rotate the seat to zero and restore the pre-exchange hand
for bidding. Replay uses that same restored hand for bid retries. A missing
original stays unavailable. During play, `search::Cursor` holds one hand,
the current position and public evidence. `PublicCursor.before` exposes
the legal cards and representative groups before consuming the recorded
card. A pending live choice consumes no card. The cursor observes public
declarations, refusals and exposed hands at their proper time.
The viewer uses the same cursor for every seat. With `display_only=True`,
card turns keep just the current trick and trump in `inputs` for coaching
notes. Live advice and review workers still receive the full search inputs.

Player view samples legal hidden deals. Actual deal builds a separate
timeline of four remaining hand masks and supplies them to the same
Rust search, with a fresh continuation for each trial. Its future actors
still make private decisions. Both views report personal expected points
and the chance of a positive settlement. Whether a bid stands and whether
it succeeds when played are separate conditional statistics.

Automatic Assist review processes the human first and then the other
seats when known. All use 30 seconds per bid and 10 per card per view.
Previously saved runs retain their own clocks.
The settings sliders allow 1–120 seconds per bid and 1–30 seconds per card.
A deeper request doubles the displayed estimate's clock for one decision
in one view. Position jobs store the selected view in their settings.
An ordinary job without this field covers every available view. Overlay
the latest completed result independently for each perspective.
Only focused review searches can exceed live limits. The worker records
a start time for each position search, including any independent recheck.
The bar tracks elapsed time within that stage. Only committed estimates
count towards coverage. A longer search needs a new tree and fresh samples.
Forced moves get estimates without a grade. Exchanges and declarations
appear in sequence without a per-action estimate.

Keep each option's own estimate and sample count. Compare the played
choice with the final recommendation on shared deals using `paired_gap`,
`paired_se` and `paired_samples`. A solved position needs no samples.
The recommendation and its explicit aliases have zero loss. Other
contenders remain unresolved under Rust's sampling guard. An unpaired
difference is descriptive only. Recheck a resolved human loss of at
least half a point on a fresh public search. Only the same preferred
alternative clearing the threshold twice qualifies for coaching. Sampling
error cannot account for selection effects or bias in the bounded search.

## Shared decision path

The public advice wrappers parse and validate manual input. Native
tables already have a validated `Game`. In `rust/src/table/baseline.rs`
they select the actor's hand and public observations directly, rotating
auction seats so the actor is zero. Both paths use `auction::evaluate`
and `decision::cards`. Tables avoid serializing cards, acquiring the
Python interpreter lock and reparsing history for each decision.
`rust/src/scoring.rs` owns the native contract table, payout cutoff
and four seat changes. A settled Game computes the vector once, a search
reads the actor's entry and PyO3 also returns per-opponent units where
defined. Python has no alternative scoring table.
`BidAction::contract` supplies the resolved kind and trick target to the
auction and to `ContractKind::resolve` for recorded labels. The API 16
`contract_info` capability also exposes partnership and independent
declarer status. Saved targets stay in the compact catalog and replay,
including zero. Without a matching engine, Review shows recorded fields
and leaves unavailable goals and team relationships unspecified.
The manual card API converts
a single declarer's return to units per opponent for its existing callers.

`rl_duel` and `four_clock_match` both call `play_match` in
`rust/src/table/tournament.rs`. Python schedules duplicate rotations, persists
traces and reports results. The native table plays every matched game.

The default `rl_duel(..., trace=rows)` appends six fields per decision
(seat, action, legal count, microseconds, visits and expected seat points).
Callers checking `getattr(native, "RL_DUEL_TRACE_VERSION", 1) >= 2` may
pass the keyword `trace_version=2` to append phase and probability of
positive settlement, matching `four_clock_match`. Phases are `auction`,
`alone`, `exchange` and `play`. Missing forecasts remain null. The flag
changes serialization only. The benchmark session owns consumer adoption
and log versioning. The API remains 14.

`budget::Plan` controls the shared clock, deterministic fixed work or an
all-action review. `table/positions.rs` generates and replays private cases.
`table/benchmark.rs` times a single search and exports work counters.
Timed candidates use the table selector. Review collects paired moments
and all action values separately. Python schedules independent calls,
checks metadata, persists logs and renders the [dashboard](EVALUATION.md#private-position-benchmark).
Keep sampling, move choice and all simulated play in Rust.

## Native boundary

Maturin builds `rust/Cargo.toml` as `wiezen_core._wiezen_core` with
the `rl` feature and a locked Cargo graph. Maturin sets
`PYO3_BUILD_EXTENSION_MODULE` for the extension build. Cargo tests
still link the interpreter. `wiezen_core/__init__.py` returns
`None` if no extension is present. A direct import of a broken binary still
raises its loader error. `strategy` retains that error for
`require_native()`. Only saved records and downloads remain accessible
without an engine. A missing historical score cannot be reconstructed
and scoring guides require Rust. Play, Assist, scoring and simulations
require API 17 and callable entry points. Practice additionally checks for `PracticeTable`.

Practice retains completed bot estimates in Rust until settlement.
Only a finished table with estimates exposes `bot_decisions`. Each
record identifies the absolute seat, actual action and zero-based
public prefix length (prior bids for auction and unjoined decisions,
prior cards for play), policy, clocks, elapsed work and generation time.
Use the physical action even when the representative was evaluated.
Rust bots retain the same ranked estimates used at the table. Neural
bots provide only the chosen score and visits. Skip forced actions,
exchanges and failed searches. No hidden hand or random seed is part of
an estimate. Clear the records on the next deal.

API 16 returns both ranked options for an unjoined Vraag. Rust
`auction::evaluate` gives Redeal the zero tie and computes paired gaps
against that same winner. The exact Redeal row has zero standalone work
and shares the acceptance draws. Card rows include `expected_value` for
single-game exports. Rust `ContractSpec::export_value` expresses a sole
declarer's `expected_score` per opponent and preserves all other seat
scores. Stored reviews and downloads retain their original values.

API 15 moved card input conversion into `_wiezen_core.cards`. The Rust
`Card` index is 0 through 51, suits HCDS and ranks 2 through A. A
`Hand` uses the low 52 bits. ID zero is H2. Only `None` means missing.
The checked numeric interface rejects booleans, negative values,
out-of-deck IDs and high bits. A collection must pass duplicate checks
before becoming a hand. Order matters for `(seat, id)` play records
and the legal menu, so these stay ordered. The native search takes a
mask for each private, visible or fixed hand and returns numeric card
and representative IDs. Bid names and suit symbols remain text.
Direct API 14 callers must update and rebuild together. High-level
advice, manual input, table presentation, snapshots and downloads
retain card labels. Read-only archives use the labels they stored.

The manual rules in `rust/src/rules_api.rs` expose `legal_cards`,
`trick_winner`, `replay_prefix` and `payouts_fixed`. Rebuild extensions
missing the named prefix response before play. The ordered prefix uses
the search position's transitions and returns completed trick counts,
current leader, next seat, resolved trump, start of the current trick,
settlement and observed voids. A partial trick has a leading seat but contributes
no trick to the counts. Hand order survives follow-suit filtering.

The wrapper records the binary's device, inode, size and modification time
on the loaded module. Replacement or deletion blocks play, scoring and
new simulations even at the same API number. This check cannot
identify an old binary already on disk at startup or detect every in-place
change. Rebuild and restart the process after a native update.

The PyO3 adapter in `rust/src/bindings.rs` extracts named fields from
`strategy.Observation` and `strategy.SearchConfig`. Observation contains
the actor's hand, dealer, turned card, public declaration, phase, ordered
`(seat, action, joins, trump)` bids and optional `PlayState`. The latter
contains contract, exposures, exchange evidence, voids and ordered plays.
The public wrapper checks caller-supplied totals, turn and trick against
this prefix. `rust/src/evidence.rs` checks ownership, exchanges, refusals,
exposures and fixed hands at ingress. Ongoing public transitions stay in
`transitions.rs`. Rust replays it with `Position::play` and derives legal cards
with the same `Position::legal` as a native table. Search releases the GIL.

For cancellable advice, create one `strategy.search_cancel_token()` per
request and pass `cancel=token` to `auction_tree_advice` or `recommend`.
The factory checks for this feature and reports a stale build.
Calling `token.cancel()` from another thread is idempotent. It sets a
one-way flag shared by the root and its Rayon workers. Each worker installs
the flag alongside the existing deadline and restores its previous context
on exit. Nested bids, private rollouts and exact endings use the same checks.
A deadline permits completed sweeps. Cancellation discards the entire
answer and raises `concurrent.futures.CancelledError` (`strategy.SearchCancelled`).

When accepting a decision or changing position, invalidate the request and
cancel its token. Before applying a completed future, check both the request
identity and `token.cancelled()`. The result may already have returned when
the user acted. Cancelling a Python future alone cannot stop running Rust work.

Rust returns named options. `expected_score`, `positive_probability` and
`standard_error` refer to the acting seat. Sampling error is unavailable
for a single draw. `elapsed_ms` and `tree_visits` cover the whole search.
Use `evaluated_samples` to count work without double-counting aliases.
Conditional contract statistics use only bids that stand.

| Rust entry points | Purpose |
| --- | --- |
| `contract_utility_fast`, `score_game_fast` | Contract units and individual seat settlements |
| `evaluate(observation, config, profile=None, *, cancel=None)` | Timed bid, unjoined Vraag or card search in player view or hindsight |
| `last_tree_visits` | Positions visited by the latest timed call on this thread across Rayon workers |
| `PracticeTable`, `four_clock_match`, `rl_duel` | Stateful practice and complete native matches with feature `rl` |

The optional `SearchConfig.fixed_hands` setting is
reserved for postgame analysis. Each seat maps to a checked native hand mask.
The fixed view passes these masks directly from the reconstructed timeline
through the bid and card calls. Rust validates the holdings against the
public constraints before searching. Its absence selects ordinary private
sampling. See [evaluation](EVALUATION.md) for private position benchmarks.

## Build and verification

See the [playing server update procedure](ARCHITECTURE_AUDIT.md#safe-update-of-a-playing-installation)
before rebuilding a checkout with active games or review workers.

Run from the root with uv 0.14.0 or newer and rustup. The Python, Rust
and Node versions are in `.python-version`, `rust-toolchain.toml` and
`.node-version`. Use the project interpreter for PyO3. The root lock
includes the default app and dev groups. The standalone wheel contains
the native package only. The [separate RL lock](../rl/README.md#install-alongside-the-app)
selects that same local source as a non-editable wheel.

The fixed development library generated at `785ea8c` starts at seed
2^60. Its 3,048 records have SHA-256
`bec929d7473b0f5410e3932dd557fa8fdcc203fd11fbe17fe57482d602f5ac59`.
[Seeded draws](../rust/src/seeded.rs) preserve the historical selection
widths, rejection boundaries and shuffle order. A different unbiased sampler
can consume a different number of draws, changing every later hand.
Regenerate the library in a fresh directory, compare the bytes and replay
the old cases before accepting a generator upgrade. The archived bid and
play tests in `tests/test_positions.py` also check fixed-work decisions.

```sh
uv lock --check
uv sync --locked --reinstall-package wiezen-assistant
if [ "$(uname -s)" = Linux ]; then
    libdir=$(uv run --no-sync python -c "import sysconfig; print(sysconfig.get_config_var('LIBDIR'))")
    export LD_LIBRARY_PATH="$libdir${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
fi
uv run --no-sync ruff format --check .
uv run --no-sync ruff check .
cargo fmt --manifest-path rust/Cargo.toml -- --check
uv run --no-sync cargo check --locked --manifest-path rust/Cargo.toml --release --all-targets
uv run --no-sync cargo test --locked --manifest-path rust/Cargo.toml --release
uv run --no-sync cargo clippy --locked --manifest-path rust/Cargo.toml --release --all-targets -- -D warnings
uv run --no-sync cargo test --locked --manifest-path rust/Cargo.toml --features rl --release
uv run --no-sync cargo clippy --locked --manifest-path rust/Cargo.toml --features rl --release --all-targets -- -D warnings
node --test tests/*.mjs
uv run pytest -q
uv run --no-sync python -m experiments.duplicate --boards 1 --workers 1 --clocks-ms 75 100 125 150 --bid-multiplier 6 --output "$(mktemp -d)/smoke.jsonl"
```

The [CI workflow](../.github/workflows/native-engine.yml) also runs a fresh
checkout without the binary. Use `uv sync --locked --no-install-project`
followed by `uv run --no-sync python -m pytest -q tests/test_native_required.py` there. A binary already
present in the source directory remains importable even without installing the
project. See [coverage and limitations](ROADMAP.md) and the [experiment
commands](../README.md).

When updating dependencies, run `uv lock --upgrade` in both projects
and `cargo update --manifest-path rust/Cargo.toml`. Check the resolved
graphs with `uv tree --locked --outdated` for both interpreters. Streamlit
1.69 requires PyArrow below 27. SymPy 1.14 in RL requires mpmath below
1.4. Keep these limits in the upstream metadata. The Intel Mac RL
exception is documented alongside its installation commands.

The AppTest fixtures load the favicon and dataframe dependencies before
Streamlit starts timing widget interactions. On a cold environment the
first page can otherwise time out loading Pillow or NumPy, and the first
table component can time out loading pandas or PyArrow. Keep the actual
interaction deadlines enabled. Both history paths are temporary in every
Python test, and AppTest modules suppress real review workers.

### Experimental opponent beliefs

`rust/src/belief.rs` stores a small table of log weights per seat and card.
The fitted rank frequencies are frozen in `rust/src/likelihoods.rs`.
In the inference variant each real decision rebuilds the table from the
public history. A played card provides pairwise evidence against possible
alternatives, respecting follow suit and the compulsory lead. The same
historical evidence is reused throughout a search. New simulated plays
update card ownership and void constraints. Their strategic choice effects
are added on the next real decision. Each simulated bidder updates the
auction evidence as bids are made, and every actor excludes its own
actions when weighting private samples. Fixed or already played cards
contribute a constant across a set of alternatives. This also applies
to publicly exchanged cards.

Every candidate at a decision sees the same sampled hands and weight.
Keep scores, positive payoff probabilities and uncertainty estimates
weighted consistently. Cached bidder hands are reusable across alternative
prefixes, but their values must be recalculated. Two auctions reaching the
same contract can give different beliefs, so the inference variant cannot
reuse their completed trajectory. The control and current reference
keep their existing trajectory cache.
