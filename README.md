# Wiezen Assistant

Record a four-player Wiezen game in Streamlit, get optional Monte Carlo advice
and keep a local leaderboard. You enter your own hand and every public bid
and play. The assistant checks the information available at the table.

## Run locally

Use uv 0.14.0 or newer and rustup. The checkout selects Python 3.15.3
and Rust 1.101.0. Python 3.12–3.15 is supported.
From the repository root run

```sh
uv sync --locked
uv run streamlit run app.py
```

The default installation includes the app and developer tools. To run
only the app, use `uv sync --locked --no-dev` and
`uv run --locked --no-dev streamlit run app.py`.

After editing Rust or pulling a change to the native interface, rebuild with
`uv sync --locked --reinstall-package wiezen-assistant` and restart Streamlit.
An existing server keeps its loaded version of Rust across page reloads.
Finish in-progress hands and queued reviews before changing that checkout.
To test an update while playing, use a separate worktree with its own
environment and histories on an unused port, for example
`uv run streamlit run app.py --server.port 8505`.

**Play, Assist and scoring require the current Rust extension.** If the
extension is missing, incompatible or replaced, use Review to read saved
results and download games. Rebuild and restart before playing or running
new analyses. Without the engine, downloads retain recorded points and
omit calculated payout tables and reconstruction of missing scores.
Review also omits trick winners and counts it cannot read from the record.
See the [build guide](docs/ARCHITECTURE.md).

## Keep data across releases

By default the app looks beside `app.py` for `practice_history.sqlite3`
and `tournament_results/`. To use a separate
location, point `WIEZEN_DATA_DIR` at an existing absolute directory
before starting the server. For example, with an existing data folder,

```sh
WIEZEN_DATA_DIR="$HOME/WiezenData" uv run streamlit run app.py
```

The app and review worker use that directory. Nothing is copied or migrated.
An empty directory starts an empty table history. A missing or relative
directory causes a startup error. Explicit experiment output paths stay
unchanged. Use a single playing server per data directory. Finish hands
and let reviews drain before switching releases. See the
[update procedure](docs/ARCHITECTURE_AUDIT.md#safe-update-of-a-playing-installation).

## Play against three bots

Choose **Play** at the top or open `/?mode=practice`.
Opening Play waits for **Deal cards**. In the sidebar, choose
your name, each bot and its card and bid clocks, then **Save table settings**.
Saving settings leaves the cards undealt. Select **Deal cards** when ready.
You start left of the dealer in a new session. Changes before the first
action keep the same cards. After that, finish or discard the hand first.
Choose the reference Rust full-rollout player or a frozen network.
Turn on **Play with assistant** to request advice on your turn. The default
bot clocks are 0.25 seconds per card and 2 seconds per bid. Tournament minimums apply separately.

The app discovers local numbered safetensors checkpoints in training
directories under `tournament_results/`. Only the network with the most
cumulative training deals appears in the opponent list. **Refresh checkpoints**
updates that option without changing the current table. If the saved network
is missing or its contents have changed, choose and save the opponents again.
Self-play uses a rolling replay buffer without fixed epochs. The app
loads frozen weights into the Rust search and needs no PyTorch installation.

Choose a legal bid and, when needed, a suit. During play, click a legal card.
Cards follow hearts, clubs, diamonds and spades from two through ace.
Cards you cannot play stay in place, dimmed and unavailable.
**Undo my move** (←) takes back your last bid, exchange decision or card
and any replies since then. **Redo my move** (→) restores the same replies.
Playing a new move clears redo. Once the hand ends, the result is saved.
The table shows open hands and the last trick. **Next deal** keeps practice
totals by seat and rotates the dealer.

## Sessions

Each mode keeps its own players, settings, clocks, dealer, next game number
and standings in SQLite across restarts. The unfinished hand lives in the
current browser session. Switch pages freely, and finish the hand before
reloading. In either sidebar, **New session** asks for confirmation before
discarding the current hand and resetting that mode to default settings,
Game 1 and zero scores. Cancel to keep playing. The other table is unaffected.
In Play, **Discard hand** asks you to confirm or keep playing. Discarding
keeps the session scores, game number, dealer and saved settings. Both
discarding a hand and resetting Play return to **Deal cards**.

In **Review**, expand **Session standings** to see earlier scoreboards.

## Review a deal

Open **Review** or `/?mode=review` to browse bot and manual games together.
Blue **Play** labels with a robot mark games against bots. Purple **Assist**
labels with two people mark manually entered games. These labels follow each
game into the library and replay in both Streamlit themes.

Switching between **Play**, **Review** and **Assist** keeps your live table,
analysis clocks and pending manual score in this session.

**Play** saves each finished deal without starting analysis. Choose **Next
deal** to skip review, **Review my moves** to analyze your own decisions or
**Review all moves** to include the bots. Both requests use **Private rollouts** with up
to 30 seconds per bid and 10 seconds per card per view. You can keep playing.
Open **Review** and select the saved game to replay it without starting analysis.

If a comparison stays unresolved, the recheck changes its pick or another
move is still in contention, choose **Deeper analysis** in Review. Only
the displayed view of this decision runs again. Each click doubles its
own time. A card can go from 10 to 20 to 40 seconds in Player view while
Actual deal stays at 10. A bid starts at 30 and doubles to 60, then 120. Watch the current
search's time bar and select earlier versions under **Individual moves**.
Matching estimates are reused. Longer searches start fresh.

**Assist** keeps a manual settlement available for correction until you
apply the score. That saves the game and automatically queues every seat
when all hands are known. With partial hands it queues your player view.
Assist reviews take priority after the current estimate finishes.
**Review last deal** opens the most recent saved manual game in this session.

Scroll through the game cards in **Review**. Search by **Play** or **Assist**, player, contract, suit, trick
target, date or game number. Try `assist solo hearts` or `game 12`.
Accents and capitalization are optional. Hover over a card or focus it
with Tab for players and review coverage. Open a card for its replay and
downloads. **Back to games** restores the search, session and scroll position. The table game number can repeat
in a new session. Filter by session or type `session 2 game 1`. Earlier
games without a session appear under **Unassigned**. The archive number (#)
distinguishes saved deals.

The progress bar counts requested moves with every required view saved.
Green means complete, teal running, amber queued, orange paused or incomplete,
and red an error. Play confirms a request once. Open Review for live progress.
Untouched Play deals show **No review requested**. Open a game and choose
**Review settings** to change the model and the seconds per bid and play.
**Private rollouts** uses earlier bids and passes during bidding. During card
play it samples hands consistent with the known cards and rules. On supported
builds, **Auction-weighted rollouts** also weighs those hands by the auction
during card play. Actual-deal review fixes all four hands.
See the [player guide](docs/PLAYER_MODELS.md) for examples and experimental players.

Choose **Review my moves** or **Review all moves**. In a Play game, you
can also select any recorded bid or card and choose **Analyze this position**
for that move alone. Requests reuse estimates from the same model, engine
build and applicable clock. Browsing, changing settings and switching views
start no searches. **Resume review** retries interrupted work.

The move list marks your decisions in Player view. **!** means two paired
comparisons confirmed the same better move, **=** marks interchangeable
top choices, **?** means unresolved and **↔** means the recheck preferred
another move. **…** means pending. The marks reflect the verdict saved by
Rust. Older flags without a verdict remain in the details and Markdown as
**Earlier flag**. Opening an archive never regrades a move.

Hover, focus or tap **?** for help with the estimates, views, graph and move
list. Escape closes the explanation. Play and Assist also offer **Reading
estimates** under the live comparisons.

**Try again** hides the answer to your current decision. Pick a card or
bid to compare it with the saved player-view estimates. **Try next
decision** opens another eligible turn without showing its answer first.
Escape returns to the replay. Only your decisions with multiple saved
options are available. Retry stays in the browser, leaves the recorded
game unchanged and starts no analysis.
After an exchange, bidding and bid retry use the original hand supplied
by Rust. Without the engine, that hand and bid retry are unavailable.
Saved estimates, card play and downloads remain accessible.

**Review history** opens a completed game review on its own. **Individual
moves** can add the latest saved moves, one specific earlier run or none.
Switching versions keeps the replay on the same move. The history picker
shows when each run finished. Each estimate shows its own model, effective
clock and generation time when recorded. A reused estimate can be older
than the run that includes it.

In **Player view**, **At play** shows the recorded hint or bot estimate
separately from later analysis. Expand **Recorded at play** for saved
alternatives and search details. Displayed advice may differ from the move
actually played. Missing, skipped and cancelled estimates stay unavailable.
**Actual deal** shows hindsight separately.

Download a Markdown report or JSON for the selected game below the replay.
Each file contains the estimates available when the view last updated.
Play and Assist use the same SQLite archive, replay and download formats.
JSON includes the recorded deal, scores and selected results. Markdown
separates player view from actual-deal hindsight. Both files may contain private cards
and names. Check before sharing.

Opening passes form a row. Each new offer starts
another row with its responses. Joins and matching bids stay on that row.
Select a row to jump to its start, click any bid or card, or
select a point on the charts. Use the arrow keys to step, **My turn**
to skip ahead or **Revisit** to find choices worth a second look. On small
screens the decision appears before the charts. **Pts** estimates the acting
player’s final points and **Gain** estimates their chance of finishing above
zero. A higher average can come with a lower chance of gaining points.
**Your result** shows the actual settlement for your seat.

Each option shows its own sample count. Search can spend more time on
the played move and close alternatives. The **paired gap** compares the
engine choice with another option using only deals evaluated for both.
It can differ from subtracting the two displayed averages. **SE** estimates
sampling error in points. It excludes model bias. Close or unpaired
estimates can leave the comparison unresolved. The initial and recheck
counts show how much work went into a bid. A played bid can receive extra
comparisons even if it missed the shortlist. Earlier two-stage bid
reviews retain their initial and rechecked estimates.

- **Player view** uses that player's cards and what was public before the
  decision. This is the view to use for coaching.
- **Actual deal** fixes the cards as dealt, then simulates new continuations.
  Future moves are unknown and each simulated player still sees only
  their own hand and public facts. The difference between the two views
  can help explain a good decision that went badly.

Review defaults to 30 seconds per bid and 10 seconds per card for
each available view of every reviewed seat. **Assist** reviews you first,
then the other seats when the hands are known. In a review, private cards
of one suit share an estimate when no live rank separates them. For
example, ♥5 and ♥7 share one search if ♥6 was played in a completed
trick. If ♥6 is still in a hand or on the table this trick, they stay
separate. Publicly identified cards also break a run. Equivalent
cards share one row in the comparison. Gold marks the played card and green
outlines mark other cards in the engine’s preferred group.
An exact payout needs no simulations. Earlier saved estimates keep their
original search settings. Exchanges and declarations
appear without estimates. Large personal gaps get an independent check in
player view. The archive fills in as decisions finish.
Small gaps can be noise. Adding gaps across turns double-counts related decisions.

New bot games record remaining cards only after settlement. For a manual
game that stopped early, two exposed opponents can still identify the
fourth hand exactly. If holdings remain unknown, including in older bot
records, only your player view is analyzed. The archive lives in
`practice_history.sqlite3`, shared across sessions on the local server.
This database includes both tables’ standings and can contain private hands.
Nothing is uploaded.

## At the table

Choose **Assist** for manual entry. This is the default when you open the app.

Choose **Save players and continue** to update seating and keep the current
standings. Assist tracks points by player name. Use **New session** to start
fresh with default names and clocks.

**You can move while Assist is thinking.** Click a bid or card, use the
dropdowns, type a card or decide whether to play Vraag alone. A legal move
stops that search immediately. An invalid entry leaves it running. Only
completed advice is recorded with the move. Refreshing analysis replaces
the current search. Switching away from Assist also stops unfinished advice
and leaves your deal in place.

1. **Enter the deal.** Enter four distinct names clockwise, starting with you.
   Choose the dealer. Select your 13 cards by suit. On narrow screens
   each suit wraps after the 7. Tap a selected card again to remove it.
   You can also paste codes such as
   `H9 HJ HA C2 C10 CQ DK D8 S3 S9 SJ SQ SA`. Select the turned card from
   cards that could belong to the dealer. Before the first bid, **Edit hand**
   and **Edit turned card** let you correct the selections. Confirm the
   four Troel declarations again after a correction. When everyone has denied Troel,
   **Everyone says No Troel** records all four responses in one step.
2. **Compare bids.** Click a legal bid or use the dropdowns. On your turn click
   **Analyse auction**, or turn on automatic analysis in the sidebar. Set
   1–120 seconds per decision, initially 30. The engine ranks the remaining
   contenders by expected points after simulating the rest of the auction.
   **Bid stands** counts how often you get to play that bid. **Make if played**
   and **Points if played** condition on those deals. Passing can still pay
   as a defender. You can compare an unjoined Vraag with a redeal separately.
3. **Play the hand.** Identify a surviving Troel partner, record a dealer's
   exchange or enter the hands of all other open Miserie declarers. Select
   a seat to assign cards and switch seats to correct them before confirming.
   Cards assigned elsewhere leave the picker. Your hand is reused if you
   also bid open. Everyone, including simulated
   players, sees the exposed cards from the first lead. Closed Miserie
   requires no hand entry for opponents. Record all 13 tricks, even if the
   score is already fixed. Advice then stops, but card validation continues.
   This lets Review reconstruct all four hands.
   The assistant tracks the lead, legal plays, current trick and trick counts.
   On your turn it compares legal cards automatically, using 9 seconds by
   default (adjustable from 1 to 30). Turn off **Analyse cards automatically**
   to request help only when needed. Forced plays skip the search.
   Each rank has a fixed column. Click a card or type its code. On your
   turn, dimmed cards cannot be played. For other seats, known cards are
   listed separately from options consistent with public facts and your hand. Hidden ownership can
   still rule out a play later. Each simulated player searches from
   their own information. The search uses observed outcomes to guide later
   choices in the tree. Even high probabilities are estimates.
4. **Check and save.** Use **Undo** (←) and **Redo** (→) for the hand,
   turned card, declarations, bids, exchanges, open hands and cards.
   You can go back into the auction from the first lead or take back the
   last card before scoring. Click outside text fields to use the shortcuts.
   A new choice clears redo. Confirming a redeal or applying a score ends
   the deal's history. Review the pending result and apply the score
   to finish. The sidebar tracks cumulative points. The dealer rotates left
   after scoring, an all-pass auction or a declined Vraag.
5. **Review a confirmed game.** Select **Review last deal** or open the
   saved game in **Review**. Until you apply the score, return to **Assist**
   to check the result or correct a card.

[Table rules](docs/RULES.md) includes an auction diagram, IWWA scoring and
the local Piccolo extension. Both tables save completed games, scores and
reviews in `practice_history.sqlite3`. Back up this private database with
SQLite's backup API. The first Assist scoreboard starts at Game 1 with
zero points. Earlier SQLite games remain in Review. Existing files from
the former manual log are left untouched. Standings follow
trimmed, case-insensitive player names across seat changes. A different
spelling can create a separate identity.

## Experiments

Use the [evaluation guide](docs/EVALUATION.md) for private positions,
head-to-head comparisons, four-clock tournaments, dashboards and ratings.
Every automated game runs in Rust. Python schedules jobs, trains the
[neural network](rl/README.md) and renders the reports. Training is
optional and runs separately from the app.

See [architecture](docs/ARCHITECTURE.md), [decisions](docs/DECISIONS.md),
[roadmap](docs/ROADMAP.md) and the [research log](docs/EXPERIMENTS.md).
