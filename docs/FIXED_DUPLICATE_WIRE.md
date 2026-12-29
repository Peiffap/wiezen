# Fixed-work duplicate records

This [synthetic driver](../rust/src/table/tournament/fixed/wire.rs) uses
the [ordinary match loop](../rust/src/table/tournament.rs) with fixed
sweeps. The [comparison proposal](FIXED_DUPLICATE.md) still needs a
separate inventory, host limits and launch decision. This interface
allocates no study keys or budget.

## Input and execution

On an isolated release test executable built with feature `rl`, select
`--exact table::tournament::fixed::wire::fixed_duplicate --ignored --nocapture --test-threads=1`.
Set `WIEZEN_DUPLICATE_INPUT` to a nonempty request file,
`WIEZEN_DUPLICATE_OUTPUT` to a fresh path and `WIEZEN_VISIT_CAP` to one
positive unsigned 64-bit decimal visit ceiling for the file.
Supply eight unsigned decimal fields on each line.

```text
board_id seed bids cards m0 m1 m2 m3
```

All rows are checked before search. Each sweep limit is 1 through 4096.
A board may occur once per distinct pair of limits with the same seed
and ordered masks. A seed belongs to one board. Masks use two of the
four seat bits for ordered. Pairs 0/2 and 1/3 are complements and masks
0 and 3 share seat zero. Independently check the exact order against
[rotations(board_id)](../rl/rotations.py) before and after execution.
Keep absolute IDs in subsets and freeze eligible profiles separately.

## Output in request order

```text
board i board_id seed bids cards m0 m1 m2 m3 dealer turned declaration caller ordered_outer_v2 rust_a
game i r mask
step i r t phase actor n action visits ev positive
call i r t policy key obs legal_csv selected draws confirmations
end i r contract s0 s1 s2 s3 v0 v1 v2 v3
seat i r p bids bid_visits bid_draws bid_confirmations bid_full plays play_visits draws grouped_cards full eliminated
total i visits used
```

- Indices are zero-based. Each request `i` has four games `r` in mask
  order. Seats are absolute. Turned is a card ID. Declaration and caller
  are `Troel` or `Troela` and the declaring seat, or both `-`.
- Turn `t` includes forced steps. Phases are `auction`, `alone`,
  `exchange` and `play`. Action is the executed ID. A singleton menu
  has zero visits, no forecast and no call. Every larger menu has an
  immediate call, even for zero visits. EV is actor points and positive
  is the estimated probability of positive settlement. Unavailable
  values use `-`, including both on exchange.
- A set bit assigns `ordered_outer_v2`, a clear bit `rust_a`. The match
  restarts the standard RNG at each rotation using `seed ^ 0x9d8f8c7c40e`.
  Each call takes one key for selection and physical execution. The
  [actor fingerprint](../rust/src/table/positions.rs) is 16 lowercase
  hexadecimal digits. The ordered legal CSV contains `n` action IDs.
  Selected is the search choice before any physical equivalent is drawn.
- Counters are unsigned decimal. On calls, draws exclude fresh
  confirmations. Together they sum to the bid limit for auction and
  alone, or the card limit for play. Alone and play have zero confirmations.
  Exchange has zero sweeps and consumes its own measured visits.
- End records include the contract with spaces replaced by underscores,
  four signed seat deltas summing to zero and four visit totals.
  Retain every Redeal. Four seat rows in order 0 through 3 follow each
  end and are flushed together. Seat bids include alone, bid draws
  exclude confirmations and seat draws cover only plays. The two full
  counts measure evaluated options. Reconcile each seat's bid and play
  visits plus exchange step visits to its end total. Count nested work
  once. A flushed total gives this request's visits and cumulative use.

## Completion and stops

Require a successful test exit, a complete matching file and exactly
one stdout `charged used remaining` after the final flush. The shared
[visit ledger](../rust/src/table/ledger.rs) checks the balance before
each paid decision and charges actual visits before reporting errors.
Forced steps and settlement may finish on an empty balance.

On a search stop the file keeps completed games and the current game's
prior steps and calls. Its final line and the test error include

```text
stopped i r t actor key call_visits used excess reason
```

The blocked call has no step. For `exhausted`, no search ran and
call visits and excess are zero. For `overrun`, used includes the whole
call, including excess. For `failed`, the native error follows the reason.
No stop emits a success marker. Preserve incomplete files for diagnosis
and reject the whole comparison on any failure.

## Reserve keys before play

Use a separately pinned test executable with the same locked RNG. Select
`--exact table::tournament::fixed::wire::duplicate_keys --ignored --nocapture --test-threads=1`
with the same input format and a fresh output path. The exporter checks
all rows first and accepts at most 32 bid or card sweeps. It deals no
cards, calls no policy and needs no visit limit. Require a successful
single-test exit and complete newline-terminated output through EOF.
There is no terminal record or charge receipt.

```text
root board_id seed tournament_root
key board_id j K physical_alias
sweeps board_id j deals_csv rollouts_csv rust_a_parents_csv
events board_id j B ordered_events_csv
```

Each distinct board appears once in first occurrence order. After its
root come 128 consecutive triples, j from 0 to 127. All values are
decimal unsigned 64-bit integers. Each sweeps CSV has 32 entries. The
events CSV has 128. Count **28,930** slots per board, including both
roots and 226 per ordinal. The only repeated field within these slots
is K as the first deal seed. Count it once. Reject other collisions
across boards, prior reservations and independent scheduling keys.

- Reserve the deal seed and [table stream root](../rust/src/table/mod.rs).
  All rotations and tiers reset the same stream. Check actual call keys
  in paid order from zero for each game, even after paths diverge.
  Forced turns consume none. Exchange uses K directly. Keep each
  [physical alias](../rust/src/decision.rs) even when no draw is needed.
- The [sweep keys](../rust/src/budget.rs) cover outer deals and rollout
  streams, including later confirmation ordinals. Reserve the corresponding
  [Rust A pricing parents](../rust/src/auction.rs) even for empty histories.
  B is the [ordered model](../rust/src/ordered.rs) seed for K. Event slots
  use absolute history indices, including skipped actors and acceptance.
  The same event stream is shared across proposals.
- Keep unused ordinals. The [auction](../rust/src/bidding.rs) starts
  with four turns. Each raise adds at most three. Ten ordinary levels
  and four same-level Abondance trump raises bound the count of raises.
  Passes and matching bids consume remaining turns. Even allowing both
  one unjoined decision and one exchange, plus 52 plays, gives at most
  100 turns. Reject a call or event outside the reserved range.
- Random child draws for simulated bidders, hidden hands, exchange and
  physical replies are internal to the reserved parent streams. They
  receive no independently assigned keys. This preflight does not certify
  individual child values as distinct. Keep scheduling, subsampling and
  resampling keys separate and audit them independently.
