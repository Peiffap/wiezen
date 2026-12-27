# Wiezen Assistant

A simple Streamlit app for tracking a family Wiezen game. The interface follows the table sequence:

1. Enter four player names, starting with yourself and moving left.
2. Select the dealer (defaults to you). After a completed game the dealer rotates one seat left.
3. Enter your 13 cards.
4. Record Troel/Troela declarations in clockwise order starting left of dealer; confirm the partner.
5. If there is no Troel/Troela, enter the dealer's turned-up card to set trump.
6. Record bidding in order, then enter cards as they are played.
7. Complete the score and rotate dealer. Abandon/redeal keeps the same dealer and applies no points.

## Run with uv

```bash
uv sync
uv run streamlit run app.py
```

Card notation: `H9 C10 DA SJ` (H/C/D/S followed by 2–10/J/Q/K/A).

## Notes

- Contract priority is an explicit Wikipedia-based approximation. Wiezen rankings vary by family; the priority list is displayed in the app.
- Troel/Troela trump is inferred from the partner's forced opening card.
- Scoring is entered manually per opponent to avoid silently imposing a scoring variant.
- `strategy.py` contains the experimental Monte Carlo recommendation engine; it is not a solved or optimal player.


### Auction-informed recommendations

The Monte Carlo adviser now conditions sampled hidden hands on the recorded auction.
A Vraag makes a hand with around five or more expected tricks more likely;
a Meegaan makes a hand with around three or more expected tricks more likely.
The likelihood curves are deliberately soft, so these rules of thumb never
exclude a deal outright. The adviser reports an effective sample size because
very uneven likelihood weights can make the nominal simulation count misleading.
This remains an approximate opponent model, not a solved Wiezen strategy.

### Strategy simulation budget

Card analysis uses a wall-clock budget of approximately 9 seconds. It continues
sampling valid hidden deals after its initial minimum sample count until that
budget is reached. Every candidate card is evaluated against the same sampled
deal, reducing comparison noise. All four simulated seats use the same
information-limited tactical rollout policy: it follows suit, recognises when a
partner is already winning, spends the cheapest useful winning card, and treats
Miserie/Piccolo differently from trick-taking contracts. This is a practical
heuristic opponent model, not a mathematically solved optimal Wiezen player.
The recommendation output reports the number of simulations and elapsed time.

Each candidate is evaluated over the **entire remainder of the hand**, not just
the current trick. The engine completes the current trick, then simulates every
subsequent trick until all cards are exhausted, and scores the resulting final
trick totals under the contract. A locally winning card can therefore rank lower
if its consequences damage the declaring side's eventual result. A regression
test asserts that every candidate evaluation accounts for all 13 tricks.

### Simulation performance

The rollout hot path uses precomputed card-rank/suit lookups and a single-pass
trick-winner comparison, rather than repeatedly allocating comparison tuples.
Candidate winning-card checks compare directly against the current winning card,
and each simulated hand precomputes its partnership/contract policy context once.
In a fixed-seed, 0.75-second mid-hand benchmark on the development runtime, this
increased sampled deals from an average of about 469 to 556 (+19%), while
returning the same top-ranked card in all three paired runs. This is a local
benchmark, not a guarantee of the same speedup on every machine or position.
