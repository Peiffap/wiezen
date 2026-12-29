# Fixed private draw audit

Test the application feature set on synthetic positions. From the
repository root, use the [project toolchain](ARCHITECTURE.md) and a
coordinated slot. Save output outside Git in a fresh directory.

```sh
D=$(mktemp -d)
export CARGO_BUILD_JOBS=1 RAYON_NUM_THREADS=1
nice -n 10 uv run --no-sync cargo test --locked --release \
  --manifest-path rust/Cargo.toml --features rl --lib private_profile \
  -- --ignored --nocapture --test-threads=1 > "$D/profile"
```

The ignored Rust test uses the first eligible view in each of ten
synthetic scenario blocks from dc30, with dc31 search streams. It
runs Rust A and ordered outer v2 for four paired sweeps at effort four
through the existing [probe](ORDERED_PROBE.md). Keep every case.

Read each plan line as scenario and policy, class, constructions, draws,
partition preparations, positive splits and negative-declaration
attempts. Classes 0, 2, 4 and 6 mean ordinary, identified declarer and
lead, anonymous Troel and anonymous Troela. Add one for any known void.
An ordinary single pool needs no partition enumeration. Retries count
as attempts on the same actor view.

Compare case, digest and complete search rows across revisions. The
three ordered checksums include ticket width, bound, raw word and
acceptance, all four private hand masks in seat order, and actor plus
card at each private tree step. Only aggregate counts and checksums
are emitted. Keep counter runs separate from speed measurements.

Use `c279af1` for the unprepared control. The ten scenarios and both
policies made 31,296 private draws, including 2,880 with an identified
lead and partner. The 48 anonymous Troela draws considered 528 branches
before capacity checks. A public void required repeated partition
enumeration even on ordinary hands. These counts motivate moving the
work shared by repeated draws outside each local loop.

The candidate keeps each actor's fixed facts, partition counts and
cumulative weights only within its search. For each draw, visit the
same positive partitions in order and take the same reservoir tickets.
The first partition has no ticket. The usual subset draws, rejection
limit, pre-exchange ace limits and exact fallback are unchanged.
The new capacity lines give the number of plans that allocated extra
splits, total final capacity bytes and the largest single final capacity
for extra splits. These figures exclude inline fields, allocator overhead,
reallocation traffic and stack usage. Compare complete reports after
excluding plan and capacity lines and test runner boilerplate.

## First paired results

The release test executables used Rust 1.101.0, feature rl, revisions
`c279af1` and `01119aa`. Their SHA-256 digests were
`f6bf5430c5cab518bd3ad51a907c824d9b3adc2c8e8c525310761ccb0c70ae07`
and `15ff74e51572a38d6fc7e131bc078595c1b6bce4efa3c643cfba59b124bf0cd5`.
Compare the two profile files with this filter, retaining the whole
decision report and all stream digests.

```sh
for report in "$CONTROL/profile" "$CANDIDATE/profile"; do
    grep -v -E '^(capacity |plan |test result: )' "$report" | shasum -a 256
done
```

All 20 comparisons matched, including 31,296 private draws, 127,965
ticket words and 2,710,108 private tree steps. Both filtered reports
hashed to `1070ee061c1f2baa753b77d82603e082f4c744f45e68cb6d47cf32892391cfde`.

| Actor view | Draws | Plans before | Plans after | Splits before | Splits after |
| --- | ---: | ---: | ---: | ---: | ---: |
| Ordinary without voids | 16,480 | 16,480 | 5,618 | 0 | 0 |
| Ordinary with voids | 10,712 | 10,712 | 2,678 | 22,302 | 5,036 |
| Pinned declaration | 2,880 | 2,880 | 720 | 6,120 | 1,530 |
| Anonymous Troel | 1,176 | 1,176 | 294 | 4,144 | 1,036 |
| Anonymous Troela | 48 | 48 | 12 | 352 | 88 |

Total preparations fell to 9,322. Ordinary attempts remained 31,022.
The candidate used additional split storage on 1,300 plans, 538,880
bytes of final capacities in aggregate, at most 5,120 bytes in one
plan. These are small fixed cases. Extra allocation can offset fewer
preparations. Check elapsed time and memory separately before claiming
a speedup. The later integration with the pricing and awareness test
hooks is a separate build.

## Isolated sampler comparison

Use the shared sampling harness for the exact ignored test
`table::sampler_bench::panel` and the counted fixture below.
These overlays belong in fresh
historical archives, never in the app, a historical ordered probe, or
the [earlier private profile](#fixed-private-draw-audit). The two pins are
`c279af17df5b176dc5fc116325d135d6566e5e291ab045261e8a8bbeb61ba4f6`
before and `01119aa056559d6340fffa2556a35a096363f3113a2bd6325550b5e6fe1cefdc`
after. From the repository root, check the overlays without building
or generating a case.

```sh
set -eu
src="$PWD/experiments/sampling"
root=$(mktemp -d)
for side in before after; do
    rev=c279af1
    if [ "$side" = after ]; then rev=01119aa; fi
    mkdir "$root/$side"
    git archive "$rev" rust/src | tar -xf - -C "$root/$side"
    (
        cd "$root/$side"
        for patch in search private "private-$side"; do
            git apply --whitespace=error "$src/$patch.patch"
        done
        cp "$src/private.rs" rust/src/table/sampler_adapter.rs
        rustfmt --edition 2021 --config skip_children=true --check \
            rust/src/{auction,budget,decision,sampling,search,seeded,tree}.rs \
            rust/src/sampling/private_audit.rs \
            rust/src/table/{ordered_probe,sampler_adapter}.rs
    )
done
```

The same `search.patch` goes first for both historical outer sampler
pins (`73afc04` and `d1ddc86`). It removes unrelated ordered probe
measurements and restores the production `Trials` storage. With fixed
Rust A the shared driver uses `baseline::select` at 96 sweeps with no
ordered effort override. Private effort starts at four and doubles for
confirmation. Each standing price visits at most one trial per world,
even when resumed. The offline reset before trial 33 cannot fire here.
Keep the ordinary budget, visit count, seed order and caller's optional
review rows. Do not apply this overlay to the validation-only picker.

For the private comparison, use the same adapter and the same public
prefix on both sides. Define `sampler_candidate` only after the change.
Read `baseline::evidence` and the acting seat's current hand once. Each
iteration supplies those facts to `private_draw` for every draw before,
or constructs one `PrivateDraws` and calls `draw` repeatedly after.
Include construction and drop. Compare one and 32 draws separately.
There is no standalone construction on the control. Emit each deal to
the driver's in-process sink in absolute seat order. Keep the RNG
continuous within a batch.

On each counted build, run the standard test filter
`table::sampler_adapter::fixtures_private` without `--ignored`.
The fixture takes the first ordinary, Troel and Troela shuffle out of
16,384 synthetic dc4e seeds and uses dc4f draw streams. It compares
the adapter with every other seat's hand removed against the original
`Game::sample` on the full table. Repeat at the compulsory lead and
the next card. Require complete hand equality, attempts, ticket and
deal hashes, the next RNG word and the expected construction counts
across two iterations of each batch size.

Use the shared synthetic fixtures for ordinary negative ace constraints,
exchanges, open hands and voids. Separate anonymous Troel and Troela
by whether the actor holds the identifying card. Include displaced
declarations, the pinned forced lead, the next seat and later voids.
The resolver may label fixtures during discovery. Only the public
declaration and public evidence reach the sampler. Keep forced views for
the draw checks even when only one action group remains.

* With `sampler_counted`, compare completed draws, attempts, digest
  lengths and hashes, the next RNG word and full decision rows. Count
  ticket words including rejected ones and four-seat deals, keeping the
  original hashes over five and four words respectively. Tree steps
  count recorded actor/card pairs. The ticket digest covers every
  seeded ticket in the measured call. The deal digest covers private
  draws only. The driver validates emitted deals outside the sampler.
* Plan counts and positive splits measure preparation work. A retry in
  the control can repeat the split enumeration. The single ordinary
  pool needs none. Only the candidate reports summed final capacity in
  bytes for extra splits. An unsupported counter is absent from the
  counter header.
* With `sampler_heap` alone, mark retained allocations once per live
  candidate plan after its last draw and before drop. There is no
  retained plan boundary on the control. With neither measurement flag,
  all private audit hooks are compiled out and the driver owns timing.
  Require separate clearance, full parity and the quiet guard before
  interpreting elapsed measurements.

## Rollout-local overflow storage candidate

The private heap comparison at `c279af1` and `01119aa` covered 242
fixed searches. Requested bytes increased from 979,932,222 to
1,361,580,542, including 89,839,388 to 365,974,108 in play.
On view 128 the initial private plan used no overflow allocation.
The full search built 32,346 plans with summed final overflow
capacities of 13,878,400 bytes. Gross requests rose by 21,576,320
bytes there. A final capacity omits earlier growth of the vector.

The split layout and reservoir draw on `dec28cd` match `01119aa`.
The known-seat predicate and exact rejection fallback changed since
then. Use `dec28cd` as the fresh control. Commit the candidate and
record both full pins and the same overlay identities before a run.

The candidate moves an empty vector between consecutive replies
inside a single `Evidence::play`. Every choice starts with a new
inline partition, known masks, void constraints and weights. Consuming
the finished plan clears the overflow length. A forced reply can
skip the plan. On an error the incomplete plan and vector drop.
The rollout owns all remaining capacity until it returns, including
early settlement. No cross-rollout or worker storage is introduced.

Compare the same full frozen private panel on both pins. In counted
builds require identical case order, plan, split, attempt and draw
counts, ticket depths and digests, seat masks, complete tree paths,
visits, ordered actions, estimates, gaps and choices. Require matching
private profile stream digests too. The capacity field now sums
available bytes at plan construction, including reused space. A
nonempty capacity can appear even for an inline-only reply. This
counter cannot measure new allocations.

Use separate allocator builds to check allocation calls, gross
requested bytes, peak live bytes and residuals for all views,
including view 128 and each phase. Check per-view regressions and
peak changes from holding the largest vector until the rollout ends.
Reject on any parity failure or new residual. Require fewer requests
and lower gross bytes overall and in play, including the view 128
regression, and review peak tradeoffs before adoption. Keep the
historical comparisons separate. No timing conclusion follows.
