# Decisions

## Test the same auction evidence during bidding and play

In the [candidate player](PLAYER_MODELS.md#experimental-choices), keep
each voluntary commitment as evidence even when superseded. Interpret
passes more cautiously. Never infer hidden cards from the observer's own
action. Respect hard facts such as voids, known placements and declarations
before weighting the remaining deals. Keep actual-deal review separate.

The same capped loss can flatten every likelihood for a rare bid. Test a
softer lower bound for individual trick targets. Only where the point-based
likelihood falls below exp(−4), use the larger of that likelihood and
exp(−4) times the private mean of exp(−tricks missed). Count distance
in either direction for exact targets and shortfall for minimum targets.
The one-trick error scale is provisional. Halve the resulting log weights
for individual contracts to limit concentration. Retain the joint
partnership model for invitations and joins. Leave all settlements unchanged.

Check hidden-card forecasts on independent choices, effective sample sizes,
then equal-clock points against plausible partners. Monitor each contract,
including rare ones. A larger shift in the forecast alone cannot establish
that it is better. Keep the candidate off the live table during validation.

## Test partner behaviour inside the auction

In the candidate engine, the acting player chooses the highest estimated
seat payout among the finalists. The trained invitation and response
probabilities describe other players inside each simulation. When replaying
an observed invitation or join, use that actor's hypothetical private hand
and public history to update the deal weights once. An actor's own choices
never provide evidence about other hands.

Fit the two roles simultaneously against paired seat payouts and plausible
styles. Use the same learned probabilities when sampling a reply and when
interpreting the corresponding past bid. Preserve an observed Vraag’s
likelihood even after passes, with a floor for unexpected invitations.
Keep the earlier pass evidence separate. See the [fit](PARTNERSHIP_FIT.md).

Keep the deployed trained player as the comparison. Before promotion, test
predicted points against playing out competing choices on the same deals,
including passes, overcalls and redeals. Check natural offers separately
from assigned ones. A consistent choice and displayed value alone cannot
establish calibration or better play.

## Undo and redo within a live deal

Assist steps through confirmed inputs, including declarations, auction
rounds, the decision to play alone, exchanges, open hands and cards.
Undoing the final bid reopens the auction even after it started play.
Use Undo and Redo on the table or the left and right arrow keys.
A different move discards the old future. Invalid inputs leave it intact.

In Play, undo returns to the last human turn. Redo restores the same bot
responses and advice without running another search. Rust retains the
hidden cards and random stream. The player can remember information seen
before undoing, so this is a practice tool. Settlement ends this history.
Neither table rewrites an archived deal or reverses a session reset.

## Review the auction after a redeal

When everyone passes or an unjoined asker declines, Assist can record
the other hands before rotating the dealer. Two more complete hands
identify the fourth. Review can then analyse every bidder from their
own perspective and separately show the actual deal. The revealed
cards stay out of public bidding history. Skipping entry keeps the
usual redeal. Neither path changes scores or the game number.

## Compare card choices from the acting player's view

Use [paired expected seat points](EVALUATION.md#default-score-for-card-decisions)
for new card-decision benchmarks. A move can be reasonable even if the
particular hidden deal punishes it. Keep actual game results and the
unweighted comparison visible. This changes offline evaluation only.

## Reference for invitations and replies

Keep the longer-trained Vraag policy and private card play. Use the
Meegaan rule from the 4,096-opportunity joint fit for the actual
responder. Preserve the previous reference at `d2d096f`. The fitted
asker was not promoted. Preserve expected-point grading, with the
trained choice shown separately in new player-view reviews.

On 4,096 held-out openings, changing one responder gained 0.02279 points
per potential responder across 16 simulated styles (paired 97.5% interval
+0.00553 to +0.04004). Most of the gain came after three passes. With
all responders switched, 74.6% of invitations found partners versus
50.2%, and 76.6% of partnerships that stood made the contract versus
73.5%. These are different sets of partnerships. On 96 fresh late
invitations at one second per response, the change in points was
−0.016 (95% interval −0.352 to +0.320). The change prioritises the
larger screen and partnership behaviour. Human transfer remains untested.

Assist derives the auction search seed from its random deal identifier,
phase and bid count. Using one constant seed across deals had effectively
turned both fitted probabilities into fixed thresholds. Refreshing the
same decision preserves the draw while additional search may change
the estimates. Show how often the bidder would choose Vraag or Meegaan
separately from the chance of gaining points.

### Previous asker decision

The longer-trained asker (`selective_vraag_v2`) retained the previous
responder and private card play. On 16,384 fresh deals against the previous
reference, changing one seat gained 0.01197 points per randomly assigned
seat per deal (paired 95% interval +0.00949 to +0.01444). This includes
unreached seats, overcalls and redeals. The next seat lost 0.00985 points
on average. The [fixed-work study](https://github.com/Peiffap/wiezen/blob/8537e1c/docs/ASK_TRANSFER.md)
used 32 bid sweeps and eight card sweeps. Longer clocks, all seats switching
together and human partners remain separate questions. Preserve the old
policy at `fe13311`. Keep review rankings based on estimated points.

The first promotion compared the jointly trained asker with the earlier
opportunistic player. On 768 unseen, position-balanced opportunities against simulated
players, changing the asker gained 0.438 seat points per opportunity
(95% paired interval +0.045 to +0.843). It asked 12.1% of the time versus
40.5%, with estimated contribution 5.47 versus 4.05 tricks. Switching
only the responder lost 0.525 points per opportunity. These are fixed-work
results with one seat changed. Human partners and tables where every
bidder changes remain open tests. The initial convention gained 0.417,
so the advantage of further tuning is still uncertain.

An alternative that could only veto a top-ranked Vraag gained 0.032
(−0.204 to +0.266) on 512 different timed opportunities. Use the full
trained choice between Vraag and the strongest alternative. Preserve raw
search scores and show which bid the policy recommends. Keep the endgame
solver experimental until combined comparisons support a change.

## Player names

Use a descriptive name in Play, Assist, Review and new comparisons. Give each
new model a plain-language definition in the [player guide](PLAYER_MODELS.md)
or its experimental protocol before benchmarking. Identify the information it
uses, how it chooses and what changes from the comparison player. Preserve
stored engine IDs and read older table settings without requiring a reset.

## Table rules and settlement

Follow the [IWWA rules and scoring table with the agreed extensions](RULES.md).
Use Rust to score both tables. Recorded seat changes are data.
Only the engine may reconstruct missing results from contract and trick information.
Extend the published shortfall progression to zero tricks. Piccolo sits
between Abondance 9 and 10 and pays five points per opponent for exactly one
trick. It shares the three-declarer limit and settlement mechanics of Miserie.

Assist records all 52 cards of every played contract. Keep validating cards
and tracking the actual winners after payouts become fixed. Skip live advice
then, and wait for confirmation after trick 13 before saving and reviewing.
Bot games and duplicate games still end when every payout is fixed.
Preserve partial archives. Hindsight requires the complete deal.

## Unjoined Vraag and card export units

Rust ranks acceptance against an exact zero Redeal, including in private
auction simulations. Accept only with positive expected seat points.
Show both options in advice and review. Use paired acceptance draws for
the difference. Rust also supplies the per-opponent card value alongside
the actual seat estimate. API 16 requires a matching engine and callers.
Existing review data and exports need no migration.

## Reference for Vraag

Use the paired Vraag convention in Rust A for Play, Assist, Review and new
comparisons. The goal is to play and advise at tables where Vraag
signals strength. Responders give more weight to stronger possible asker
hands. The asker expects them to do so. Neither role has a minimum trick
requirement. Apply the same convention after any number of initial passes.
A pass counts as evidence against hands where another legal bid would
have been preferable. It never rules out joining a later Vraag. Keep
declarations, the alone decision and settlement unchanged.

On 102 reused development deals, changing responders alone raised joins
from 13 to 24 on the same 56 opening asks. Changing the opener's expectation
reduced asks from 56 to 27 and increased the estimated own contribution
among asks from 3.37 to 4.35 tricks. With both changes there were five joins
on those 27 asks. In the responder-only comparison, the first divergent
response in 14 of 28 changed auctions involved no join on either side.
These results cover first-seat asks only. The extension to later asks is
a product choice. Human calibration and benefits to each role remain open
questions.
See the [four combinations](POKER_LESSONS.md#opening-vraag-under-different-table-assumptions).

## Auction and public information

A pass applies only to the current bid. This is a table decision about
a case the IWWA text leaves implicit. Every fresh bid or improvement to
the turned suit reopens all three other seats, including previous passers.
Joining Vraag or matching Piccolo or either Miserie consumes a response
without restarting the round. Solo slim closes immediately. See the
[state diagram](RULES.md#auction-state-diagram).

Always show the dealer's card. Only identify the Troel partner if the contract
survives. Each simulated world must derive the partner from the actual cards
in that world. Before the opening lead, expose all open declarers or complete
the dealer's optional closed Miserie exchange. Store refusals and swaps to
reconstruct the information available to players.

Cross out a bid when another bid displaces it. A match or a join keeps
the standing calls visible. Replay applies the change at the overcall.

Review the closed Miserie dealer’s choice and each optional reply using
the bid clock. Preserve the dealer’s original hand until a swap succeeds.
Each refusal establishes ownership for subsequent choices and play.
A compulsory swap has no alternative. For the forecast a co-declarer
refuses by default and the dealer then keeps, matching tournament play.
A recorded retry, withdrawal or voluntary acceptance gets its own comparison.

## Manual entry and storage

Keep UI and player names in Python. Use one SQLite store for both tables.
Reject impossible transitions before updating the session. A hidden hand
can only be checked for consistency with public facts. Mandatory declarations,
including a negative round, constrain the deal before any card exchange.

Match standings by trimmed, case-insensitive name so changing seats preserves
totals. Four distinct names are required. A rename is a different identity.
Start both tables at Game 1 on upgrade and keep every SQLite review.
Earlier games have no reliable session identity. Leave them unassigned.
Never read, write or import manual logs. Each table resumes its own setup
and standings until an explicit new session. Keep previous sessions for
viewing. Save the session ID and actual settings with each game. Play
totals follow seats so identical names cannot merge two players.
Reject stale saves in the same transaction that stores the game.

Play waits for **Deal cards** after opening an idle table or confirming
a reset. **Next deal** is itself an explicit request. **Discard hand**
requires confirmation, drops the unsaved hand and its hints, and preserves
the session. **New session** resets the scoreboard and settings after
confirmation. Both leave prior reviews intact. An idle Play screen allows
a guarded UI update when no other tab, Assist draft or worker blocks it.
Keep unfinished hands protected across navigation and pending confirmations.

Use one optional startup setting, `WIEZEN_DATA_DIR`, for the database
and practice checkpoint discovery. Preserve checkout-local defaults.
Never silently fall back to another directory or migrate a user's data
when a configured directory is unavailable.

## Python and native execution

Require a compatible Rust extension for Play, Assist, scoring and analysis.
Use the same native bidding, follow-suit, trick, replay and settlement
rules at both tables. Check manual card ownership with the native deal
constraints without drawing a hand or revealing an anonymous partner.
Python owns input, display, storage and
exports. Permit reading recorded scores and downloading saved data when
the extension fails to load. Leave unavailable derived values blank.
Require a server restart after binary replacement, including rebuilds
with the same API number.
Let maturin configure extension linking during wheel builds. Cargo tests
use ordinary interpreter linking. Support Python 3.12–3.15. Keep the
native wheel independent of the app and RL dependency groups so both
environments can install the same API with their own interpreter and NumPy.

Treat the interpretation of a saved seed as part of the archive format.
Verify existing deals, action prefixes and fixed-work searches after
upgrading a random number dependency. Never rewrite historical positions
to make a new generator pass.

A single declarer and optional partner cannot represent simultaneous
Piccolo or Miserie. Carry an ordered list of declarers through resolution, play, scoring,
logs and replay. Native auction, play, scoring and hindsight support the full list.
Pass pre-exchange ownership and public refusals consistently to Rust.

Rust owns each search, the budget, game transitions and entire simulated
matches. SQLite owns review transactions and uniqueness. Python launches
the worker, schedules independent jobs and adapts storage to Streamlit.
Keeping manual archives accessible without the engine avoids a second
database implementation. A future standalone native service could take
over that boundary if the app no longer needs independent access.

Use one Rust full-rollout reference for advice, practice and review.
Duplicate matches and practice share native game transitions and timed
selection. Keep comparisons and the optional neural opponent behind
explicit choices. Preserve retired experiments in Git and reports.

## Postgame coaching

Archive Play at settlement and Assist after confirmation. Keep manual
standings independent. Review manual games before bot games, oldest
queued first within each group. Let a running bot review finish and save
its current estimate before switching. Resume with the first missing
estimate. Within a game, prioritize the human seat. Preserve the replay
cursor when the background worker reports progress.

Add review runs without rewriting old records. Reuse an analysis only for
the same deal, clocks, policy and native build. Checkpoint each perspective
independently. Publish a complete personal run in one transaction and keep
earlier runs selectable. Load estimates for the selected deal only.

Keep physical cards distinct when a player can show the highest remaining
rank in a suit by taking the lead in second or third hand. Evaluate each
card in that winning run on the same deals. The following seats observe
only the card shown. This can change a partner's decision to trump, or
an opponent's decision to spend a high card. Do not prescribe which
rank to play. Use this rule in advice, table decisions, execution, replay
and both review views. Keep the compact approximation inside simulated
replies and low-level trees. Leads, discards and fourth hand retain the
ordinary grouping, so longer-term signalling remains an approximation.

Group legal private ranks in one suit, skipping
only cards from completed tricks. Preserve live public identities and the
whole current trick. Estimate each group once so interchangeable cards
cannot create false coaching flags. Keep every legal card selectable.

Use the lowest rank for evaluation. Always executing it could reveal the
bot's other cards. Sample uniformly within the selected group on a separate
decision-seeded stream for public replies and bot moves. A tie between
different groups keeps the original ordering. Preserve the actual played
card in records and never regroup stored estimates retrospectively.

Show Review estimates in descending expected seat points in both views
and recorded advice. Keep exact ties in saved order and unavailable
estimates last. Highlight the played option in its ranked position.
Preserve the engine's recorded choice and keep blind retry menus neutral.

Grade decisions with information available at the time. For a known deal,
repeat searches with actual holdings to distinguish the effect of the deal
from a possible decision error. Never use later actions as a prescribed
continuation. Show positive seat settlement as the win event in both views.
Use repeated estimates on independent draws for individual coaching flags.

## Visibility in simulation

A sampled deal exists to drive the simulation. Each simulated player may
use only their own cards and information already public at their turn.
For open Miserie this includes all declarers' remaining hands once the
auction closes. Never feed an actual later exposure back into a bid model.
Closed Miserie and Piccolo keep hands private.

## Monte Carlo interpretation

Treat card ownership, capacities and observed voids as hard constraints.
Sample compatible deals uniformly. Preserve the observed auction for legal
responses and resolution. The reference weights deals with bid evidence during the auction.
The research inference variant also weights deals during play. Evaluate candidates on shared deals until all payouts are fixed.
Keep estimates for candidates eliminated early. Sign card values for the
actor so defenders benefit from defeating the contract. Compare auction bids
in actual seat points since partnership and single-declarer stakes differ.

An observed opening card supplies public ownership and play information.
Keep that evidence. The [one-sweep estimate of the leader's choice](LEAD_ONE_SWEEP.md)
worsened owner forecasts on both teacher and uniform leads. Do not apply
that extra weight in play, advice or review.

Keep the square-root divisor for the opt-in ordered model. [Averaging
log evidence over the full history](AUCTION_LENGTH.md) increased effective
sample size but weakened both strength forecasts. The primary ownership
comparison was inconclusive. Keep Rust A as the reference and close this
comparison without a decision trial.

Separate decisions made with the evidence then available from diagnostics
using revealed hands. Timed runs can draw different numbers of deals with
the same seed. A rollout match checks a policy implementation. It does not
show that the policy is optimal or that a reported probability is calibrated.

## Experiments

Keep diagnostic scripts independent of Streamlit. Rotate roles as well as
hands and budgets. The four-player duplicate schedule gives each agent all four
hands once per shuffle. Across six shuffles all 24 seat assignments appear.
Treat a shuffle as the independent unit for future strength
comparisons. Record the tournament schema separately from the scoring
version. Prefer fresh output paths to keep earlier measurements reproducible.

## Private search before full-information search

Keep one outer deal while allowing each simulated player to reason over
possible hidden cards independently. Nested choices use the actor's settlement.
Bound the recursion with a full-depth tree. At a new node the search
expands a legal action, then learns from the acting player's final score.
Repeated visits can favor better continuations. A single shared deadline
limits both the number of outer deals and work on simulated decisions.
Discard incomplete comparisons so root order cannot bias the sample counts.
This leaves a measurable gap between a simulated decision and a live one.
Fixed-work benchmarks use the same decision kernels as live play.

Use [paired experiments](EXPERIMENTS.md) for time and engine changes. A future experiment can compare a second Rust player with access to the sampled hands
during continuation play. Knowing all cards and computing an exact solution
are separate capabilities. Preserve the same root information in both players.

## Bid estimation

The live bidder rechecks leading bids against Pass on independent deals
and uses a soft likelihood for previous opponent actions. See the
[settlement match](SETTLEMENT_AUDIT.md) and the [rare contract
audit](RARE_CONTRACTS.md) for historical results. Keep initial-only
alternatives separate from rechecked estimates. Do not fit contract
penalties to the same shuffles used for evaluation.

## One card ranking for real and simulated turns

The earlier defender search kept the last card on an unresolved tie,
while live play kept the first. With few private draws this could repeatedly
discard winning cards. Use the same point comparison and deterministic
order in both places. Keep the live A rule. The settlement timing
experiment showed no clear advantage and its switch has been removed.
A private search still has less effort and uses a tree to finish trials.
Keep results from before this change separate when evaluating strength.

## Learned player and benchmark progression

Keep the [experimental player](../rl/README.md) isolated from live advice.
PyTorch fits a policy and a value for the acting seat. Rust runs self-play,
search, inference and matches. Each search trial samples one compatible
deal. Opponents act from their own observations using the learned policy.
Use the observer's value at its next new decision or its exact settlement
if play ends first. In a four-seat auction an opponent's value cannot be
converted into ours by flipping the sign.

Use the latest batch weights for all four self-play seats, following the
checkpoint choice in [MuZero Appendix D](https://arxiv.org/pdf/1911.08265#page=13).
The disk save interval and evaluation schedule are independent of this
refresh. Continue training without a promotion tournament. Reserve scarce
evaluation time for substantial new versions against a strong predecessor
or live Rust A. Skip untrained opponents.

During evaluation, keep a frozen opponent until the paired comparison shows a sustained
advantage in decisive boards and points. When the [screening criteria](../rl/README.md#when-to-add-a-stronger-mcts-opponent)
are met, run both opponents on the same deals and keep separate relative
rating curves. Keep the candidate clock fixed and verify that the challenger
is harder on fresh boards. Report redeals alongside Elo so a tendency to
pass is visible even if the player beats the initial weights.

## Shared Rust game logic

A position must receive the same treatment in a benchmark and at the
table. Even a small Python adjustment to a score or tie can make the
benchmark evaluate a different player. Apply the [Rust merge rule](../AGENTS.md#rust-engine-merge-rule)
to experiments as soon as they influence a decision. For example, Rust
must rank playing alone against a redeal. Streamlit can format those
ranked rows. A report can independently check their recorded values
without feeding an adjustment back into play.

The supported code consumers are the ones in this repository. Migrate
them together instead of keeping parallel APIs. Commit reusable experiment
code and its invocation. Preserve historical runs by pinning the code and
data versions. This policy does not change stored games or exports.

## Native card representation

Use Rust's existing Card and Hand for all numeric conversion. Keep the
numeric PyO3 interface and the consuming app in the same release. Direct
callers of evaluate and rule operations must encode their input through
the native cards module. Preserve ordered moves, the public visibility
boundary, and readable history and downloads. Historical measurement
builds keep their pinned code and extension.

## One review library

Use one selector for Play (bots), Review (both tables) and Assist (manual).
Keep the live tables and any pending score in session while browsing.
List only deals saved in SQLite, once per deal ID. Keep pending scores
in Assist until confirmed. Replay, personal recalculation and downloads
use the same selected snapshot for Play and Assist. Coaching flags
belong to individual decisions.

Store personal reviews for both tables in SQLite through the shared
review queue. Show the selected result in replay and project it into the
existing Markdown and JSON downloads. Preserve earlier results while a
recalculation runs or after a failure. A personal review changes only the
human estimates. Saving or browsing a Play game never requests a review.
Play offers analysis for my moves or everyone. Open saved deals and
request individual decisions in Review. In Play and replay, distinguish
who took the trick from which side made the contract. Show separate
outcomes for independent declarers alongside the native seat totals. Reuse existing work
only for the same deal, actor, decision, perspective, model, engine build,
policy and effective clock. Keep all earlier versions selectable. Rust A
remains the default. Ordered auction evidence is an explicit experiment.
Keep automatic Assist coverage for every seat with known cards. Use one
worker and report progress from committed estimates.

In Assist, a terminal card creates a session-only preview. Applying the
score confirms the result and queues analysis once. Until then the player
can undo through the opening lead, including across completed tricks.
Discard later advice and redo choices when the recorded line changes.
Assist redeals also enter the queue. Play redeals wait for a request.

Use 30 seconds per bid and 10 per card by default for requested reviews
and automatic Assist analysis for every seat and each available view. Allow explicit doubling for an unresolved comparison,
a changed recheck or competing distinct options. Use the displayed model
and double the clock for that decision and perspective only. Keep the other
view unchanged. Preserve both perspectives and every
previous version. Keep live clocks unchanged.

## Reading saved reviews

Show the actual result separately from each actor’s expected points. Use
the saved representative in each perspective to display interchangeable
cards together and count samples once. Leave rows without that evidence
separate, even if estimates tie. Publicly identified cards and missing
ranks can break a run. Keep the played card distinct within a top group.

Display an exact payout separately for each proved card, even when
the other cards need samples. A known score can still have an uncertain
gap to the best estimate. Preserve earlier reviews as recorded.

Show the standard error for an individual estimate where available. It
does not measure uncertainty in the gap between correlated options. Use
the paired difference on shared trials against the final recommendation.
Leave unresolved and unpaired differences ungraded. An identical card
representative gives zero loss even if other groups remain credible.
Require two resolved player-view comparisons with the same alternative
before flagging a missed move. Keep standing probability, conditional
success and conditional points separate from the overall chance of gaining
points. Hindsight has no coaching flags. Preserve the stored estimates.

## Reference bidding

On builds marked `paired_screen_v2` or `vraag_signal_v1`, use the same paired screening for
bidding and play in advice, bots, reviews and Rust A benchmarks.
Only the validation oracle disables pruning. Identify the allocation by
the recorded native build. Preserve the earlier shortlist as an explicit
position control and leave archived estimates intact.

## Live entry

Use four fixed suit groups for manual card entry with ranks two to ace.
Keep each suit on one line on desktop. On narrow screens, wrap after
the seven for larger touch targets. Leave unavailable ranks in place.
Show only eligible choices. Keep unplayable cards visible in your own
hand. Distinguish known holdings from possible plays at an opponent's
seat. An edit before the first bid keeps compatible selections and resets
declarations and advice tied to the previous hand or turned card.

Keep the full hand visible while following suit. Only legal cards can
send a play. For another seat at a manual table, offer all cards that
pass the existing public validator and check the submitted card again.
The picker describes possibilities, never actual hidden holdings. Keep
typed entry and individual declarations available. A single action may
record all remaining negative declarations after the table confirms them.

Leave manual card advice automatic by default. Allow on-demand advice
independently of automatic bid analysis. Neither choice changes the
background review policy. Show the trick target from the shared rules
once the contract is fixed.

Keep Assist interactive during analysis. Each request owns a snapshot of
one decision and its own Rust cancellation token. Stop unfinished work
when the player makes a legal move, corrects the deal, changes the clock
for this decision, refreshes the analysis or leaves Assist. Check for
completed advice when accepting the move, even between panel updates.
Only the advice panel should refresh while the player is entering a move.

### Shared search and focused review

Use the same decision policy for advice, table play and review. Hindsight
changes the outer information set only. Keep every legal estimate, focus
comparisons on the played action and plausible alternatives, and reserve
exhaustive allocation for explicit validation. Compare only on shared
draws against the final recommendation, indicating missing support.
Preserve existing saved estimates. The paired allocation candidate and
the reference switch are reviewed separately.
