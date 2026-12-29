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

## Natural mixed bidding histories

Use the Rust test driver to collect actual decisions through the first
physical lead, or through a redeal. Each line contains a decimal deal,
a first search seed, sweeps (1–4096), private effort (1–32) and four
absolute seat policies in order from zero. Each policy can be A, V2, G0,
G1 or G2. Bids and unjoined decisions use the **same all-action search**
as the independent label driver above. All seats use fixed Rust A for
exchange requests and the first lead. Keep the actual sampled alias.
A forced step consumes a turn index and no search. Block off 256 seeds
per line, beginning with the first search seed. The key for a search
is the base plus the zero-based turn. Keep fit and assessment deals,
teacher seeds, independent proxy seeds and review streams disjoint.
Every supplied fit file reserves its source deal and stream IDs on all
rows, including controls and inherited generations. A deal may repeat
with disjoint streams to measure seed noise or compare lineups. Treat
all such rows as a single deal cluster. Use separate invocations to
repeat streams across arms on matched deals.

With the environment and build from Reproduction, run a small check
in a coordinated slot. These settings test the driver only.

```sh
dir="$(mktemp -d)"
export WIEZEN_MIXED_INPUT="$dir/mixed.in" WIEZEN_MIXED_OUTPUT="$dir/mixed.out"
printf '0 1000 2 2 A V2 G0 A\n1 1256 2 2 G0 G0 G0 G0\n' > "$WIEZEN_MIXED_INPUT"
nice -n 10 uv run --no-sync cargo test --release --locked \
  --manifest-path rust/Cargo.toml --features rl table::aware::frozen_mixed \
  -- --exact --ignored --test-threads=1
```

Generate G0 histories first. Before running any G1 seats, collect **all**
eligible G0 bid prefixes for fitting with separate decision and proxy
streams in `frozen_auction`. Set `WIEZEN_MIXED_G1` to that complete G0
output. Repeat with pure G1 seats on new deals. Set `WIEZEN_MIXED_G2`
to the complete G1 output, including its inherited sources. Mixed
games using both generations need both files. Use separate held-apart
games to evaluate the resulting models and retain every exit. The
search never uses a realized partner hand to choose a bid.

Each `step` has the same fields as `ordered_teacher`, then two fields
for the executed policy and effective outer sample count of the bid.
The latter is absent (`-`) outside bid decisions. Both are absent on
forced turns. The legal list and group count distinguish one physical
choice from one group with several aliases. Each `end` gives the row
index, `lead` or `redeal`, contract and total tree visits. Check that
every row replays and that these totals sum to the starting
`WIEZEN_AWARE_CAP` minus the remaining visits printed after the row
count on the final `done` line. The cap is cooperative. A failed
command or missing final line invalidates the entire file.

## Exact private menu reuse check

The experimental reply model repeatedly asks how a bidder with the
same hand would value the same menu. A different observed action
selects a different probability from that vector. A cache hit must
still extract this probability, apply the full history normalization
and count the forecast and its backoff status.

In the frozen auction driver only, cache the complete one-world
post-transfer price vector. The observer, actor, actor hand, bid versus
unjoined choice and complete ordered sequence of earlier actor/action
IDs must match. A single sweep fixes the starting public state, so
replaying that sequence fixes the entire pre-action state and the
length fixes the event stream index. Keep the current observed action
and the rest of the trajectory out of this key. A new outer proposal
clears the entries. A new decision, including any seed, model, prior
generation, effort or setting change, starts with no table. Never accept
a partially computed price. Outer forecasts, mixed history generation
and the reference player are unchanged.

Run in an authorized fixed-work slot after building the release test
binary with feature rl. Set TEST to that executable. Keep actual
timings for a separate, quiet slot with the same executable and
identical streams. The two sweeps here exercise wiring only.

```sh
dir="$(mktemp -d)"
export WIEZEN_AWARE_INPUT="$dir/cases" WIEZEN_AWARE_ARM=G0 WIEZEN_AWARE_CAP=350000000
printf '0 - 1000 2000 2 2\n0 53 1001 2001 2 2\n0 72 1002 2002 2 2\n' > "$dir/cases"
for mode in off verify on
do
  unset WIEZEN_AWARE_REUSE
  if [ "$mode" != off ]; then export WIEZEN_AWARE_REUSE="$mode"; fi
  export WIEZEN_AWARE_OUTPUT="$dir/$mode.out"
  nice -n 10 "$TEST" --ignored --exact table::aware::frozen_auction \
    --test-threads=1 --nocapture 2>"$dir/$mode.log" || exit 1
  awk -v start="$WIEZEN_AWARE_CAP" '
    BEGIN { left=start }
    $1=="work" {
      left-=$2+$15
      if (left!=$16 || $4>$2) exit 1
      print $1,$2-$4,$3,$5,$7,$9,$11,$12,$13,$14,$15
      n++
      next
    }
    $1=="done" {
      if ($2!=n || n==0 || $3!=left) exit 1
      print $1,$2
      done++
      next
    }
    { print }
    END { if (done!=1) exit 1 }
  ' "$dir/$mode.out" > "$dir/$mode.decisions" || exit 1
  cmp "$dir/off.decisions" "$dir/$mode.decisions" || exit 1
done
cmp "$dir/off.out" "$dir/verify.out"
```

With verify, recompute every hit and compare the ordered legal actions,
raw price bits, final probability bits and support flags. With on, skip
these recomputations. The reuse diagnostic on standard error gives the
zero-based case index, verification flag, menu hits, misses, skipped
action prices and peak bytes for live entries (keys, values, prefixes
and menus). This excludes spare capacity, allocator and hash-table
overhead, transient copies and the rest of search. Retain all cases
and compare total and inner visits separately. Require all visits
outside inner pricing to match. The cap still covers each whole run.
Reject incomplete files. A reduction in visits alone does not measure
throughput or peak process memory.

### Paired pre-integration check

Use the engine at `54abd79519f3d8732e018ec700cfada8f35d3b6e420d06e9b653cad1899b10e0`.
The release test executable SHA-256 was
`5613ff97359a7eabbf2f28427f7b28249305b8aa80a82f8a48ac07780b2e88ea`.
Five focused tests passed. The smoke used the three cases above and
a visit cap of 20,000,000 per invocation. Repeat the commands with fresh
directories for G1 and G2, setting WIEZEN_AWARE_PARENT to the respective
G0 and G1 files below. Clear WIEZEN_AWARE_REUSE between commands.
These two tiny parent files came from the earlier mixed teacher smoke
at `2f9c842`, test executable SHA-256
`9896751d4cdcc75b6792c60c251f0eb4db9bf0475fd42e07bf95749507cfc7e7`.

| Fit file | frozen_auction arm | Input row | Parent |
|---|---|---|---|
| fit0.out | G0 | `10 - 10000 20000 2 2` | None |
| fit1.out | G1 | `11 - 11000 21000 2 2` | fit0.out |

| Model | Inner events | Without support | Reused menus | Visits off | Visits on |
|---|---:|---:|---:|---:|---:|
| G0 | 3,054 | 3,054 | 1,158 | 2,056,738 | 1,277,078 |
| G1 | 3,100 | 1,946 | 1,168 | 2,062,878 | 1,276,890 |
| G2 | 2,872 | 1,860 | 1,132 | 1,929,750 | 1,169,870 |

The ordinary and recompute files matched byte for byte. All 3,458
hits agreed on every action, price bit, probability bit and support flag.
Reusing those entries skipped 88,186 individual action prices. Across
nine decisions the visit total fell from 6,049,366 to 3,723,838. Inner
work accounted for the entire difference. All decisions, paired gaps,
sample counts, backoffs, branch counts and proxy outputs matched.
The first comparison incorrectly included the remaining visit budget
as a decision field. The command above now reconciles that field
separately on every row and on completion.

Peak live entry payload was 443,444 bytes in a single sweep. Extra
allocations and copying may offset the saved work. Only one synthetic
deal is represented, with three scripted prefixes at low effort. Keep
this path test-only until measuring memory and time on a separate
coordinated sample. These nine decisions establish no performance or
playing-strength bound.
