# Ordinary Vraag decisions on the same private view

The [voluntary sender](VRAAG_POLICIES.md) needs two independent ordinary
decisions that disagree on whether to ask. This is a synthetic CI check
of that measurement only. There is no study launcher, visit allowance,
potential estimator, switch or listener change.

## What is repeated

The test-only [teacher](../rust/src/table/ordered_fixtures.rs) starts a
normal deal and selects D with Rust A at fixed sweeps. On each pre-action
auction menu containing the native Vraag ID, E uses a fresh Rust A work
record with the same initial effort and sweeps on the same immutable
game. Both call `baseline::select`, which uses the actor's hand and
public state. Only D advances the game. Keep passes, overcalls, re-entry,
the final unjoined choice and auctions with no opportunities. Stop as
soon as bidding ends, before any exchange or card play. These exits
provide no evidence about trick strength or seat payoffs.

[Bid::choices](../rust/src/bidding.rs) permits Vraag at level zero.
An opening declaration excludes it. Only passes can precede a legal
Vraag. At most four seats can see that menu, each at most once.
The test inspects the actual ordered menu on every turn. It never uses
the chosen action to select a repeat.

## In-memory fixture records

Use `teach` with `[deal, D_base, sweeps, 0, limit]` and
`Teacher::Support { repeat: E_base, effort }`. The two unsigned key
ranges each reserve `limit` slots, including forced, skipped and unused
turns. Require disjoint ranges, no wraparound and no reuse of the deal
seed. Keys are base plus absolute zero-based turn. These checks cover
one deal. Any future panel needs a separate inventory across deals and
all derived keys.

```text
deal i deal dealer turned declaration caller vraagID D_base E_base sweeps effort limit
step i turn phase obs actor size D_key D_choice visits draws played contract menu groups v0 v1 v2 v3
support i turn position hand opportunity E_key
work i turn arm key choice screen confirm visits trials cache invites iw iv it accepts aw av at worlds tickets
skip i turn arm
end i phase contract opportunities D_visits E_visits
```

- Each step retains the ordinary teacher columns and four void masks.
  The ordered public prefix is exactly the preceding step choices.
  Seats are absolute, position is clockwise from dealer's left and
  opportunity is the zero-based within-deal index or `-`. Both decision
  keys are reserved even when unused. A forced D has key `-`.
- `obs` is the [native observation fingerprint](../rust/src/table/positions.rs).
  The extra hand checksum folds the actor's card indices in native order
  with the existing synthetic mix, starting at zero. These are replay
  checks for generated fixtures. They offer no privacy protection.
- Each support line has two following lines, D then E. Each is a work
  line or an explicit skip. Distinguish an executed zero-visit call from
  a skip. Capture D before E can reset counters. Screen plus confirmation
  equals the requested sweeps per executed decision.
- Use the [price meter](../rust/src/ordered/meter.rs) without price cuts.
  Visits are inclusive. Count each work line once. The D visits on the
  step are a cross-check. Trials count contract evaluations, cache counts
  hits and worlds count private bidder draws. Invitations and acceptances
  each report calls, worlds, visits and trials. Invitation totals exclude
  nested acceptances. These subsets add no further charges. Tickets give
  the private stream checksum. This meter does not count storage lifetimes.
- Require a final Play, Exchange or Done and both work totals. Reject
  incomplete auctions. A later study must separately handle caps, failed
  work, one-short failures and exact debits before collecting anything.

The [Rust controls](../rust/src/table/ordered_fixtures/support.rs) compare
D steps with the ordinary teacher, vary legal hidden completions, check
the four pass positions, anonymous declarations, unjoined decisions,
stream conflicts and incomplete exits. Scripted prefixes only exercise
rules and recording. They cannot estimate natural disagreement.
