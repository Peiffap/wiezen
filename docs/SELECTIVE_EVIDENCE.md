# Hidden hands after a selective auction

Offline only. Generate 4,096 full games with the deployed selective bidder
and private continuations at 16/4 sweeps. No assigned contracts, earlier
opportunistic table, old likelihood arrays or human data. Keep the first
2,048 deals for fitting and the rest for evaluation, including redeals
in the denominator when reporting coverage.

Fit log frequency ratios for rank and trump status in the original bidder's
hand versus a random hand with the same public turn. Separate bids that
stood from displaced bids, and passes before, during and after an offer.
Include a separate decision to play alone. A played card gives soft
evidence against remaining alternatives the player often prefers. Estimate
the preference from voluntary selections versus uniform legal choices in
training, by side, contract family and lead, follow or discard. Preserve
known ownership, open hands, exchanges and voids as hard constraints.
Ignore the observer's own actions in likelihoods. Forced observations with
no competing remaining card contribute no relative evidence.

This is a smoothed rank approximation. It does not reconstruct the exact
probability of a whole auction. At play, alternatives are scored only on
cards still held. Known cards and their owners are constant across legal
layouts. On 128 identical private layouts at each prefix compare uniform,
auction only, and auction plus prior plays. Score hidden card ownership
with raw multiclass Brier loss, squared error of remaining high card
points and effective sample count. Exclude fully resolved positions from
loss statistics. Average within deal before computing paired intervals.

Run the ignored release tests (feature rl) table::selective::traces then
table::selective::forecasts with SELECTIVE_DEALS set to the same fresh
path. Rows start with the index and contain only synthetic action IDs.
Forecasts print held-out index, contract family, target, cards played,
hidden count, then three triples in the order above. These predictions
alone cannot establish strength. Test decisions by paired replay separately.
