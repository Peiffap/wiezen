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
