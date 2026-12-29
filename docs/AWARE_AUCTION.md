# Frozen auction responses

This is a synthetic development diagnostic in the Rust test build only.
It asks whether responders should account for the strength implied by
earlier actions, and whether choices from that search can improve the
next likelihood estimate. Keep it separate from timed play and from
the [ordered proposal study](ORDERED_PROBE.md).

## What changes

All arms use one fixed, complete auction comparison via
`baseline::select` and `auction::evaluate`. All actions share the same
deals within a decision. A uses the reference regret weighting. V2 and
V16 use the ordered outer likelihood with four and sixteen worlds per
event, respectively, both with invitation width two. They price earlier
actions by comparing standing bids on the actor's hypothetical hand.
For instance Pass with no standing contract has a proxy price of zero.
The proxy does not run the remaining full auction.

G0 and G16 add evidence to the private draws used to respond to each
candidate bid. This includes passes, an initial Vraag, later invitations,
and the private choice of the asker to play alone. A respondent sees
only its own hypothetical holding and the ordered prefix at its turn.
An actor's own decisions still advance the public state and supply no
likelihood. Each changed prefix invalidates cached prices. No hypothetical
reply changes the real prefix. The private join/pass comparison still
approximates Pass by letting the asker decide immediately. It records
that pass without inventing passes from the remaining seats.

To bound work, the likelihood used to reweight each private reply uses
one world and width one, a separate seed and the ordinary standing-bid
proxy. The proxy does not in turn condition its own replies. Preserve
the same physical constraints, outer normalization, scoring, card
continuations and common draws. Measure the extra cost and variation
before considering higher effort. A single world can give a very noisy
weight. No effort or statistical control here has been calibrated.

## Previous-generation labels

The separation of earlier and current policies follows the general idea
in [Hu et al., Off-Belief Learning](https://proceedings.mlr.press/v139/hu21c.html).
Wiezen has individual payoffs and changing coalitions. This bounded
search uses no reinforcement learning and inherits no convergence result.

Freeze the G0 choices on one fit block before running G1. Freeze G1
choices on a second block before G2. G1 and G2 use the four-world outer
configuration. Labels are actual selected bids from independent native
searches. The separate proxy stream forecasts each action on that same
actor view. It never uses the selection to build the price vector.
Only the ordered legal menu, world count, raw proxy probabilities and
previously chosen action enter the next model. Deal IDs and seeds serve
as disjointness checks only. The driver erases other private hands and
any hidden declaration partner before the search.

For a new raw probability vector p, give each previous example with the
same ordered menu and likelihood effort weight dot(p, p_previous).
Add these weights to the respective chosen actions, starting with p
as one unit of prior mass, then normalize. This is a deliberately small
test of transfer. It retains all positive mass and responds to relative
prices even with the same top action. Zero matching examples give p
unchanged. Report the exact support and backoff fraction. Different
prefixes can still share a menu, and highly concentrated vectors can
hide distinctions between hands.

## Reproduction

Run from the root with a compatible project environment. Use the
[standard build environment](ARCHITECTURE.md#build-and-verification)
and a free fixed-work slot. The directory must be new.

```sh
export WIEZEN_AWARE_DIR="$(mktemp -d)/pilot" WIEZEN_AWARE_CAP=350000000
export RAYON_NUM_THREADS=1 CARGO_BUILD_JOBS=1
nice -n 10 uv run --no-sync cargo test --release --locked \
  --manifest-path rust/Cargo.toml --features rl frozen_ -- --test-threads=1
nice -n 10 uv run --no-sync cargo test --release --locked \
  --manifest-path rust/Cargo.toml --features rl frozen_pilot -- --ignored --test-threads=1 --nocapture
```

The pilot takes the lowest and highest actor trump counts in the first
sixteen ordinary deals with dealer 3, turned S2 and each scripted prefix.
It writes cases0.in and cases1.in (eight views each), fit0.out and
fit1.out. Cases in cases2.in cover eight prefixes, two hands each and
two independent repeats, including unjoined Vraag and a displaced
Misérie. Each arm writes ARM.out on these same 32 rows. Two sweeps at
private effort two are a mechanism check only. These are scripted
prefixes, not naturally selected evidence of calibration or strength.

For independent panels run the ignored `frozen_auction` test instead.
Set WIEZEN_AWARE_ARM, WIEZEN_AWARE_INPUT, WIEZEN_AWARE_OUTPUT and
WIEZEN_AWARE_CAP. Only G1 and G2 take WIEZEN_AWARE_PARENT, the complete
immediate parent's fit output including inherited sources. Use a fresh
output file and disjoint ancestor deals and streams. One input per line
has six whitespace-separated fields. Supply decimal synthetic deal seed,
comma-separated action IDs (or - for opening), decision seed, independent
proxy seed, sweeps (1–4096) and private effort (1–32). Use unique streams
within the file. The cap counts tree visits including standalone probes
across the invocation. Cancellation is cooperative. A final trial can
cross the cap. Any overrun fails the invocation and incomplete files
must never be used.

## Output

Each arm header precedes inherited source rows. Each new view writes
source (deal, search and proxy seeds), then the following records.

- `case` gives index, actor-view fingerprint, zero-based seat, prefix,
  chosen action, sweeps, effort and effective sample count.
- `price` gives action, seat EV, samples, positive probability, paired
  standard error, gap from the selected action and paired samples.
  A dash means unavailable.
- `vraag` counts joined, accepted alone, declined and displaced branches
  for a root Vraag. All four are zero where that action is absent.
- `fit` gives proxy worlds, actual chosen ID and each ID:rawProbability.
  The corresponding `proxy` row gives worlds, highest raw price ID,
  matching example count, total overlap and ID:EV:rawP:adjustedP.
  Both resolutions are recorded. These forecasts are distinct from
  frequencies of the native search choices.
- `work` gives decision visits, outer and inner evidence visits, outer
  and inner sampled worlds, invitation conditioning calls and visits,
  opt-out conditioning calls and visits, outer forecast and unsupported
  counts, inner forecast and unsupported counts, separate standalone
  proxy visits and remaining cap. The invitation and opt-out charges
  are subsets of inner visits. Both evidence costs are included in
  the decision. The standalone probes are charged separately.
- A final `done` records the number of cases and remaining cap.

Compare independent action log loss, paired actor EVs, changes in the
chosen bid and branch counts. Compare drift across generations with
independent-stream disagreement and runs that return to G0 after a G1
change. Report work, effective samples, unsupported contexts and
uncertainty by deal. A return to an earlier choice on noisy repeats is
insufficient evidence for a cycle.

## First frozen diagnostic

Use `87ec2e0` for the original pilot, test executable SHA-256
`846f4fa48c629aad3f6004ace695a6ad134db53c92ec1098d989ae0baefa31b2`
and reader `546020c`. Keep that run separate from the API 16 rebuild.
The latter uses the shared native Redeal row and zero-point tie rule.

Each generation fit had eight labels. At two sweeps and effort two on
16 other scripted holdings, rerunning G0 changed 10 of 16 decisions.
G1 and G2 each changed 11 of 16. With identical streams, G0 to G1
changed 5 of 32 choices and G1 to G2 changed 6 of 32. Three returned
to a displaced G0 action. Sampling noise exceeds the observed changes.

| Arm | Decision visits | Outer evidence | Private evidence |
| --- | ---: | ---: | ---: |
| V2 | 3,136,278 | 461,760 | 0 |
| V16 | 4,526,630 | 1,852,112 | 0 |
| G0 | 23,742,268 | 461,760 | 19,677,660 |
| G16 | 25,132,620 | 1,852,112 | 19,677,660 |
| G1 | 24,062,876 | 461,760 | 19,981,564 |
| G2 | 23,732,470 | 461,760 | 19,574,924 |

Evidence costs are included. Standalone diagnostics are excluded. G0
spent 82.9% of its visits on private evidence. Changing the outer depth
alone left that cost intact. For ten same-top four-world comparisons,
mean total variation between contrasting hands fell from 0.117 to 0.056
and 0.055. One quarter of standalone queries lacked donors. Private
forecasts backed off on 31.3% and 30.3% of calls. On independent V2
choices the four-world log score changed by −0.533 [−0.731, −0.334]
and −0.092 [−0.429, +0.311] for G1 and G2.

Two independent full-menu streams at 128 sweeps and effort four rated
G0 decisions 1.25 and 1.23 points below V2 under A and V2 reviewers.
G1 lost 0.58 and 0.61, G2 lost 1.80 and 1.80. Both reviewers omit the
new reply conditioning. Neither these synthetic contrasts nor lower
variation establish calibrated beliefs or a fixed point. Keep the
reference. Test exact reuse of repeated evidence and independent
natural teachers before increasing the depth of private reasoning.
