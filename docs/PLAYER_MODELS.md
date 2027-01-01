# How the players decide

**Private rollouts** is the current Play and Assist player. A model answers two
different questions. Which hidden hands look plausible? How will people play
if those are their hands? We can change either answer independently.

## In the app

| Player | How it chooses |
|---|---|
| **Private rollouts** (formerly Rust A, `rust_a`) | Samples legal deals and estimates each choice's points by playing forward. Future players use their own cards and public information. Bids and passes help price later bids. During play the deal sampler uses known cards and legal constraints such as failure to follow suit. |
| **Auction-weighted rollouts** (formerly Ordered bids v2, `ordered_outer_v2`) | Rates each possible deal by replaying the other players' earlier auction choices from their own seats. Uses those weights in both bidding and card play. An experimental Review option on supported builds. |
| **Network-guided search** | A trained network suggests moves and estimates points during a search. Play shows this option when a compatible checkpoint is available. |

### How the trained asker and joiner choose

While Vraag is available, **Private rollouts** compares it with the best
alternative on the same sampled deals. The bidder estimates how many tricks
its own hand could contribute with a partner. A stronger hand or a larger
points advantage makes an invitation more likely. Each earlier pass changes
the odds of the hidden hands used to estimate the points gap. The
bidder can invite even when another option has a small lead in raw points.
There is no required 5/3 split.

After a Vraag, the responder gives more weight to stronger possible
hands for the asker. The trained joiner weighs its own estimated
contribution and the points advantage of joining over the best other
bid. At equal points, 2.5 estimated tricks gives a 50% chance of joining.
If it declines, it chooses the best alternative, which may be an overcall.

Card play is unchanged. Review shows the trained choice and its policy's
selection probability for Vraag or Meegaan separately from the point
ranking. A new review can sample a different choice from the live one. A review
with all the actual hands supplied is a separate hindsight view.

## Experimental choices

These names describe what changes in the comparison. They are not additional
settings in the live app.

**Auction-aware private play** (research branch, `joint_auction_play_v3`).
For each possible deal, replay the other players' bids in order. At each
turn, give that bidder only their hypothetical hand and the information
available then. Hands where the bid was close to the best legal choice get
more weight. A later overcall does not erase the earlier evidence. Passes
provide weaker evidence and a player's own actions provide none.

For example, after Abondance 10 in clubs, the engine compares that call
with the bidder's alternatives, including other suits. When every trial
loses the same points, a hand that could nearly take ten tricks still
explains the bid better than a hand far short. This changes how likely
the hand looks. The table still pays the same fixed loss.

For Vraag and Meegaan, one jointly fitted pair of probabilities describes
both observed and simulated invitations and responses. Inputs include
expected personal tricks with a partner, bidding order and whether the
best alternative is a raise. The deeper invitation simulation compares
joining with passing. Neither player has a minimum trick requirement.

Each actual bid or card search uses the resulting weights to estimate seat
points before choosing. Card search restores the original hands of each
sample from public play and any exchange. Each continuation keeps the
sampled deal fixed and lets future players search privately. It does
not repeat the entire auction calculation inside every simulated turn.
The deployed player described above remains the control.

| Card player | What happens after sampling a legal deal |
|---|---|
| **Sampled double dummy** | Both sides see that hypothetical layout and play optimally. Average each card's payout across layouts before choosing one card. The player never receives the actual hidden hands. |
| **Auction-weighted double dummy** | As above, giving greater weight to layouts consistent with earlier bids. |
| **History-weighted double dummy** | Also considers how well earlier card choices fit those layouts. |
| **Private correction** | Uses double dummy on many layouts and estimates the difference from a private continuation on a subset. |
| **Common next lead** | If the player keeps the lead, requires one next lead across compatible layouts instead of choosing separately with sight of each layout. |

The most promising use is **joined Vraag endings**. Partners share an
objective. Perfect play can still rely on a partner finding a card they
cannot see is needed. A two-trick lookup table speeds up some exact searches.
It answers the same question on the same layout, leaving the odds of that
layout unchanged. Grouping interchangeable ranks is another search shortcut.
Which physical card to show can still matter to the other players.

| Auction variant | How it interprets a partnership |
|---|---|
| **Neutral** | Retains the auction evidence and removes the extra strength assumption for Vraag. |
| **Standard** | Each additional estimated trick of personal contribution doubles the relative weight of that hypothetical asker hand. This is the current private player's convention. |
| **Selective** | Each extra trick multiplies that weight by four. |
| **Bounded** | Strength matters around average hands, but the boost levels off for unusually strong hands. |
| **Frozen asker profile** | Uses the observed relative frequency of asking in prior synthetic games, grouped by estimated strength and preceding passes. No fitting to a person at the table. |
| **Open partnership** | Lets simulated bidders judge a partnership with sight of the sampled hands. A diagnostic for the cost of uncertainty. |

For a human-facing comparison, hold the same observer hand and public history
fixed. Choose one action before revealing the table's style. Show how that
choice fares separately with neutral, standard and selective players, including
declines and overcalls. A bot that cooperates well with its own copies can
still give poor advice against people.

## Reading a signal

Both defenders in bridge still have private hands. [Lia's carding conventions](https://intobridge.com/blog/lias-carding-explained/)
illustrate why the same high card can encourage a suit, indicate its length,
or serve another purpose. In [Skat research](https://ieee-cog.org/2019/papers/paper_123.pdf),
the likelihood of an observed move under possible hands helps distinguish them.

For Wiezen, keep the expensive search shared within a group. Test the choice
of high or low separately for leads, follows, ruffs and discards. Compare
people who ignore the rank, read the intended convention or read it the other
way. Let opponents use the same public clues. A forced card gives no evidence
of rank preference. Score actual points after everyone responds.

[Experimental methods and results](https://github.com/Peiffap/wiezen/blob/e1decd3c4439969c1ae1bf7a8c91146f631e81ec33fc02fc9b6a85ed422a081c/docs/ENDGAME_SEARCH.md)
