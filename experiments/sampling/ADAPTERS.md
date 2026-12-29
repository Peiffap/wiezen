# Historical outer sampler and Assist controls

These adapters are test modules for disposable source archives. Never link
them into the app. Use the same compiler, feature `rl`, release flags,
one test thread and `RAYON_NUM_THREADS=1` on each side.

| Pair and adapter | Before | After | Unit of work |
| --- | --- | --- | --- |
| `outer.rs` | `73afc0435379dc543d2225ee67cc0339a3d9d724bfdf8ffce91b6cda917fd5ab` | `d1ddc8629d32a5e4525f2cb49d683b01147af9c2bd07413337baae2de58986b7` | One plan and 0, 1 or 32 regular or stratified draws |
| `picker.rs` | `2b6cd0ae5558aef1384b45eb5591b6072c6e19afca13ec344cb70bd0bb77759a` | `8cb2302036e3685323ef28b4b93d127d96bc75c61cbcb8e779f876dffb30e14c` | One play menu or three request menus, no draws |

## Reproduce the controls

The benchmark harness copies the selected adapter into
`rust/src/table/sampler_adapter.rs` alongside `sampler_bench.rs` and
`sampler_fixtures.rs` from the common driver and discovery modules.
Register the adapter as a test-only `pub(crate)` module so the counted
hooks can reach it. For outer and private, apply the harness's common
`search.patch` first in every build to remove test-only ordered telemetry
and restore production `Trials` storage. Skip that patch for picker.

Only the counted build uses `--cfg sampler_counted`,
`counted.rs` alongside the adapter and the matching `*-counted.patch`
files. Apply the pair's counted patch with `git apply` at the archive root.
For outer only, apply the corresponding before or after patch second.
The two extra patches observe the old recursive counts and the new stored
splits respectively. Heap and timing builds omit all counter patches.

Set `COUNTED` to each resulting counted test executable in turn. Run the
following before comparing any panel output.

```sh
export RAYON_NUM_THREADS=1
"$COUNTED" table::sampler_adapter::fixtures --test-threads=1
```

Expect two tests per adapter. For both outer executables
also run the historical controls. Compare all twelve stream fingerprints
from the before test with the constants asserted in the after test.

```sh
"$COUNTED" sampling::tests::constrained_sampling_streams --exact --nocapture
"$COUNTED" sampling::tests::indexed_sampling_covers_each_exact_deal_once --exact
"$COUNTED" sampling::tests::stratification_keeps_rare_deals_at_their_exact_mass --exact
```

## Interpretation

- **Outer** uses the acting hand and public evidence. Auction and unjoined
  decisions use actor-relative seats internally, play uses table seats and
  emitted hands always use table seats. A stratified batch consumes one
  shift byte and starts at ordinal zero. Construction alone consumes no RNG.
  The small control checks six unrestricted assignments and both exact
  ranks after adding three voids. Hidden partner swaps at two observers
  must leave both draw streams and the next RNG word unchanged.
- **Picker** uses seat zero's hand and public evidence for an opponent's
  turn. A compulsory opening is unknown until played. Compare all four
  masks exactly alongside the digest of seat zero's actual picker inputs.
  Play puts the menu in slot zero, requests use each
  owner's slot with the dealer empty. Only after producing the masks do
  counted checks consult the full deal. Controls include Troel, Troela,
  exposed hands, a refusal followed by an exchange and multiple voids.
  This comparison covers validation only.
- **Counted work** is scoped to the calling thread. Both outer pins use
  width one for fixed work. Compare ordered branch masses, fixed owners,
  total mass and assigned ranks via `steps` and `path_hash`. Compare
  `attempts` (all 128-bit ticket trials), `tickets` (accepted trials) and
  `ticket_hash` (bound, both product words and acceptance). This excludes
  32-bit shuffle words. Compare the assigned hands via `deals`, `deal_hash`,
  emitted hands and the next RNG word. Hashes are within-toolchain checks.
  Require identical search results at identical work before timing.
- **Costs** may differ. Outer plans count successful builds. Picker plans
  count validation plans started, including unsuccessful ones. Splits
  count positive DP edges computed in the old recursion or materialized
  in the new rows. Capacity sums the stored split payload in bytes across
  plans. Neither hash-table overhead nor temporary allocations enter this
  field. Use the separate heap build for live bytes. A witness has no
  sampling mass, so the picker reports no ticket or deal counters.

## Compact suit rows

Compare `703bf6f` and `00fb779` in fresh archives using the same `outer.rs`
adapter. For counted builds only, after the common search patch and the
module copies above, apply `compact-counted.patch` at each archive root
instead of the historical outer counter patches. Use the same outer fixture
and stream checks. On the candidate also run the exact tests
`sampling::tests::suit_split_preserves_endpoints_and_all_suit_counts` and
`sampling::tests::private_ace_fallback_keeps_the_exact_deal_and_rng_position`.
Keep the compact patch out of heap and plain builds.

The search panel admits only bidding and play with at least two action
groups. Each call to `baseline::select` creates one root sampler in
`auction::evaluate` or `baseline::play`. Fixed work disables the timed
exact-play shortcut. The budget draws once per sweep with width one and
no stratification. Shortlist confirmation reuses the auction sampler.
Declining an unjoined Vraag scores zero on the same sweeps as accepting.
Together the initial and confirmation draws consume exactly 96 sweeps.

After eight rejected private proposals, `PrivateDraws::sample` builds
another exact sampler for a single draw. The counted patch checks the
number of these calls against both `plans - 1` and `draws - 96` on each
search. It also checks that no such calls occur in component runs. All
successful exact plans contribute their ordered masses and stored splits.
For each view, divide the regular zero-draw component split count by its
plan count exactly to obtain the root count. Subtract that from the
search split count for the cumulative private fallback contribution.

Require equality of every counted field except `capacity`. This field
sums positive row lengths times the compiled entry size across plans
(32 bytes before, 24 after). An unconstrained root has zero suit splits.
Heap and plain rows have no split counters. Read peak and retained
bytes only from the heap panel.
