# Historical private reply memory audit

Measure whether preserving partially priced bids in #56/#59 increases
peak live allocations, even when it reduces visits. Run only on a
coordinated, single-worker development slot. Keep this instrumented test
executable separate from timing, the app and current reference builds.
This is the historical comparison before later cache changes.

## Prepare a disposable archive

This is the canonical build and run sequence for the private reply panel
from [#151](https://github.com/Peiffap/wiezen/pull/151).
Use Bash from a clean checkout containing these probe files and the
benchmarking team's panel reader. Set LIBRARY to the frozen positions-001
development library and PANEL, LOGS and OUT to new absolute output paths
outside Git. Record both checkout and engine IDs. The 56 ordered
decisions are the 40 bids and 16 unjoined turns from the #27–29 panel.

```bash
set -euo pipefail
pin=af769ace363c64cbedf50d9a9ac97fc6fb27c3394570995c0b1189164de636ac
test "$(git rev-parse "$pin:rust")" = b31a8823340dd034ca05544361a4ace814c70baab337cd3277d739e5499604e8
mkdir "$LOGS"
git rev-parse HEAD > "$LOGS/harness"
git archive "$pin" rust rust-toolchain.toml | tar -xf - -C "$LOGS"
git -C "$LOGS" apply "$PWD/experiments/private_heap.patch"
cp experiments/private_heap.rs "$LOGS/rust/src/table/private_heap.rs"
uv run --no-sync python -m experiments.reply_panel "$LIBRARY" "$PANEL"
export MEM_CASES="$PANEL/cases"
(cd "$PANEL" && shasum -a 256 -c <<'DIGESTS'
2703d751f4ac8b00e9fbe1440cfc014ee648490d4b4927ff382599456338ac1f  cases
9501b3bae759365c0f6c7487282d00df792948d1f01f5a739d6aff5aed73f275  cases.jsonl
DIGESTS
)
```

The patch restores the release layout of `Trials` by removing a test-only
counter for oversized offline search depths. Run **only** the two named
tests below. They use 96 fixed outer sweeps, private effort four and
deeper confirmation at eight when applicable, well below that counter's
32-draw limit per private tree. The allocator and retention hooks compile
only into the archived test binary with the rl feature.

## Build and run after clearance

Use the pinned Rust toolchain, CPython 3.15.3 and jq. Keep each arm in a
fresh process, with case 614 cold and no resets between later rows. The
first test checks 192 allocated bytes, 64 zeroed bytes, a successful resize
from 192 to 448 and both frees. It requires peak 512, total 704, three
requests, one resize and final balance zero. It also checks a resumed
and a discarded price. Verify the executable digest before and after each
process. Stop on any failure and retain the incomplete run separately.

```bash
export PYO3_PYTHON="$(uv python find 3.15.3)" CARGO_TARGET_DIR="$LOGS/target"
export CARGO_BUILD_JOBS=1 RAYON_NUM_THREADS=1 RUST_TEST_THREADS=1
(
  cd "$LOGS"
  rustc -Vv > compiler.txt
  nice -n 15 cargo test --manifest-path rust/Cargo.toml --locked --release \
    --lib --features rl --no-run --message-format=json-render-diagnostics > build.jsonl
  binary=$(jq -ers '[.[] | select(.executable != null) | .executable] | if length == 1 then .[0] else error("test executable") end' build.jsonl)
  cp "$binary" heap-test
  shasum -a 256 heap-test > heap.sha256
)
```

### Run in the reserved fixed-work slot

Keep the same environment and existing build. Use fresh logs only.

```bash
(
  cd "$LOGS"
  set -C
  flags=(--exact --ignored --test-threads=1 --show-output)
  shasum -a 256 -c heap.sha256
  nice -n 15 ./heap-test table::private_heap::count_known_allocations "${flags[@]}" > known.log 2>&1
  shasum -a 256 -c heap.sha256
  grep -q '1 passed' known.log
  for arm in rust_a bounded_replies; do
    shasum -a 256 -c heap.sha256
    MEM_ARM="$arm" nice -n 15 ./heap-test table::private_heap::measure_private_heap \
      "${flags[@]}" > "$arm.log" 2>&1
    shasum -a 256 -c heap.sha256
    grep -qx 'verified 56' "$arm.log"
  done
)
uv run --no-sync python -m experiments.reply_memory "$PANEL" "$LOGS" "$OUT"
```

## Interpretation

Both arms call the archive's `baseline::select` with `Policy::RustA.work()`.
Only the bounded-reply flag differs. Validate the public prefix, fingerprint,
actor, legal order and stream before counting. Stop after dropping search
work, before formatting results. Require identical action, bitwise seat EV
and positive probability, stage counts, evaluations and eliminations.
Bounded visits may decrease. Check the common outputs again against the
separate uninstrumented comparison before interpreting cost.

The forwarding allocator records successful requested layouts on the
calling thread. A successful resize charges the full new size and removes
the old size from the live balance. Peak increase is relative to each
decision's starting balance. Adding the incoming spare vector capacities
gives the peak including the worker's spare. Report net change and subtract
the change in spare capacity to detect unexplained retention.

The suspended-price counter tracks edge and tail capacities in currently
parked trees. Boxes and metadata contribute to allocator totals only.
Never add the two peaks. They can occur at different times. Separate cold
and subsequent cases. These counts exclude allocator overhead, temporary
resize copies, stack, Python and other threads. They cannot establish
process RSS, throughput or playing strength.
