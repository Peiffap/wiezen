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
