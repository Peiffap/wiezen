# Does an informed bid help the next player?

Follow the [governing design](ORDERED_MECHANISM.md) for selection,
comparisons, uncertainty and the decision rule. This document fixes
the native probe settings. Freeze both before collecting outcomes.

## Predeclared development diagnostic

Freeze this protocol before the first local pilot. Use synthetic deals
only. Do not select on either tested engine's bids, posteriors, errors
or disagreements. Keep the four-world, width-two ordered_outer_v2
against Rust A at API 16. Keep policy, proposal support, event order,
temperature, uniform mass and history normalization fixed. No change to
the reference is part of this test.

1. Draw an ordinary sequence of base deals independently of the models.
   Include compulsory declarations. Freeze the observer two seats
   clockwise from the opening bidder, dealer, turned card and public
   declaration. Resample hidden holdings with the native legal sampler.
   Run all generators on each of the same holdings. The observer retains
   the same original hand. Later observations can differ through public
   actions, exchanges and played cards.
2. Use the private Rust A search at 192 bid sweeps as a proxy for
   considered play and 12 as a shallow control. Use effort four before
   any reference confirmation increase. Compare with uniform choice
   among legal auction and unjoined options, independent of anyone's
   private cards. No generator gets a privileged deal during search.
   Use the same reference exchange and card policy across generators,
   with 12 card sweeps. Retain all trajectories, including redeals,
   missed opportunities and forced turns. Separate the first voluntary
   later bid, first voluntary play and first voluntary play after a new
   public void. Count equivalent legal cards once.
3. Before consulting labels, save matched forecasts on 128 common
   legal proposals. Score log probability and Brier loss of uncertain
   owners, including zero support with the frozen development scoring
   rule. Score original turned-suit count and high-card points for each
   other seat by ranked probability score. The latter counts ace four,
   king three, queen two and jack one solely for diagnostic reporting.
   Compare the strong, shallow and hand-independent results separately
   and on common eligible cases. Include empty evidence. A public-only
   auction is a negative control for voluntary bid information. Later
   leads, disclosures and voids can still reveal real information.
4. Use the reference at 96 sweeps and the candidate at a separately
   piloted number targeting equal total visits including pricing. Use
   two new decision streams. Show achieved ratios and sensitivity at
   five and ten percent imbalance. Freeze both choices before using
   actual holdings for evaluation.
5. For sensitivity generate two additional legal completions of the
   identical public view and acting hand, independent of actual hidden
   ownership. Compare all actions with 16 fixed sweeps per completion
   on each of two new streams. Cross-price the first stream's preferred
   actions on the second stream, then reverse streams. Report how often
   hidden holdings change the preferred action, the average cost of
   transferring a choice between completions and the corresponding
   within-completion repeat noise. Keep zero and negative contrasts.
   Do not use the candidates' disagreement to define sensitivity.
6. On the original hidden holding, use two independent streams of 32
   full-menu sweeps at effort four on the same deals for both choices.
   Price personal settlement, including losses, ties and overcalls.
   Subsequent actors use their own hands and private redraws. The
   ordinary bounded reply model still approximates bidding and card
   decisions. A rollout may stop once its settlement cannot change.
   This measures a one-action change against that continuation policy.

Reserve dc00 through dc1f as high seed words. Keep the initial 4 × 4
work and exposure pilot disjoint from assessment. Target 16 observer
hands × 8 redraws subject to affordability. Freeze the final budgets
and sample order using only costs and coverage before scoring. Separate
reopened joins, displaced Misérie and public void scripts from natural
observations. Match actor, holdings, legal moves, current contract and
hard facts explicitly. Include counterexamples and failures of support.

Average repeats within a view, hidden redraws within an observer,
then weight observers equally. Use 10,000 paired whole-observer
resamples and report 95% intervals, the lower fifth percentile, largest
loss and leave-one-observer-out influence. The proposed harm margin
requires a lower bound above −0.10 personal points per evaluated
decision for each primary scenario, with a credible mechanism and no
unexplained negative control or concentrated downside. Small constant
samples cannot establish safety. This margin does not establish a
per-game or per-seat bound, an Elo gain or a speed gain.

## Separate follow-up if the public-only control changes exposure

Preserve the uniform control and comparisons on common eligible cases.
Report how often each generator produces redeals, each family of
contracts and each eligible stage. A uniform choice across bids can
produce many high contracts and very little ordinary play.

Use the exposure rule frozen in the signal protocol at `6236e75`.
Flag a difference of at least ten percentage points in stage coverage
or contract total variation above 0.20. Check mismatched redraws in
the same stratum first. If adding a further trajectory control, freeze
a separate disjoint panel and cost envelope before looking at its
results. Draw two independent legal
worlds per observer and redraw index, conditional only on the original
observer hand, dealer, turned card and public declaration. Run the strong
teacher on the auxiliary world for the whole auction, including any
unjoined decision. Transfer only those legal actions to the evaluation
world. Resolve its own public partner, disclosures, exchange and play
there. The teacher never reads that world's hidden cards. Keep one
auxiliary world throughout the auction to preserve dependence between
earlier and later actions. Use a matched strong arm with the same seeds
and effort on the evaluation world.

Report all transfers and failures, common eligible and marginal results,
and signal, sensitivity and value under the governing analysis. In
particular, measure the strong-minus-transfer difference in forecast
gain before play. Later disclosures and eligibility can reintroduce
dependence. Never use a favorable result to replace the first control.
This additional generator is outside the initial pilot.

## Reproduction and data boundary

Use the [Rust test build](ORDERED_PROBE.md#running-the-probe) with
the same toolchain for generation, forecasting and evaluation. These
short synthetic examples check the interface only. Each output must
be new. Reject partial files after any error.

```sh
D=$(mktemp -d)
export CARGO_BUILD_JOBS=1 RAYON_NUM_THREADS=1
export WIEZEN_MECHANISM_INPUT="$D/input" WIEZEN_MECHANISM_OUTPUT="$D/steps"
printf '%s\n' '0@4@171 800 2 4 A 2 128 2000' \
    '0@4@171 800 2 4 UniformLegal 2 128 2000' > "$D/input"
uv run --no-sync cargo test --locked --manifest-path rust/Cargo.toml \
    --release --features rl --lib mechanism_teacher -- --ignored --test-threads=1
export WIEZEN_ORDERED_INPUT="$D/views" WIEZEN_ORDERED_OUTPUT="$D/results"
cat > "$D/views" <<'CASES'
0@4@171 52,52 outer 4 501 601 4 2 2 0.05 0.5
0@4@171 52,52 paired 2 701 3453846715391378441 4 2 2 0.05 0.5 B select 4 0 0
0@4@171@199 52,52 paired 2 702 602 4 2 2 0.05 0.5 A fixed 4 0 0
CASES
uv run --no-sync cargo test --locked --manifest-path rust/Cargo.toml \
    --release --features rl --lib ordered_bank -- --ignored --test-threads=1
export WIEZEN_LABEL_INPUT="$D/questions" WIEZEN_LABEL_OUTPUT="$D/labels"
echo '0@4@171 52,52' > "$D/questions"
uv run --no-sync cargo test --locked --manifest-path rust/Cargo.toml \
    --release --features rl --lib ordered_labels -- --ignored --test-threads=1
```

All inputs use decimal seeds. The composite fixture
`base@observer@world` fixes the original observer hand, dealer,
turned card and public declaration. Seats 0–3 are absolute. Relative
tokens in clockwise order are 5 for the opening bidder, 6 for second,
4 for third and 7 for fourth. This preserves the original third-bidder
and [asker](ORDERED_PROBE.md#matched-askers-and-volunteers) fixtures.
Draw a new legal deal
from those constraints using the world seed. Replay requires the
observer to act except when pricing a volunteer in their own view. Append `@alternate` only for counterfactual evaluation
to redraw from the current public facts, played cards, voids, exchange
constraints and observer hand, checking fingerprint and menu invariance.
The alternate may coincide with the original on fully determined views.

Teacher fields are fixture, auction stream, bid draws, effort, A or
UniformLegal, card draws, turn limit (1–256) and play stream. Add the
turn number to the auction stream and the number of cards already
played to the play stream. Exchange uses the play stream plus 52.
Use disjoint ranges. Only auction and unjoined choices differ in
policy. The uniform control draws from the complete legal menu.
The reference plays a seeded physical card within the selected group.

- `observer index seat dealer turned declaration caller` uses a dash for
  missing fields. Contract names use underscores for spaces.
- `step index turn phase fingerprint actor legal_count seed action visits draws played contract legal_csv groups void0 void1 void2 void3`
  reports the pre-action observation. Void bits use HCDS from low to
  high. Single legal moves have a dash seed. Exchange and uniform
  draws carry no root sweeps.
- `end index phase contract` records termination including Done Redeal.
  Report a non-Done limit exit separately.
- Composite label queries append `view actor phase contract played groups`
  and four `facts seat T H` rows. Only the separate scoring process
  reads the labels. Here T counts the original turned suit and H counts
  original high-card points, restoring played cards and undoing any swap.
- Composite outer banks with at least two samples add
  `forecast arm seat T|H bin:probability ...` for every other seat and
  every bin including zeros. Reference regret uses the bidder rotation
  of the native auction. The ordinary numeric fixture keeps its original
  seat order. Paired select uses the native decision, including screening
  and confirmation. Fixed mode holds the outer hands throughout the
  full-menu comparison. It does not expose them to private responders.
