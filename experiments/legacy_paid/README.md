# Historical tournament decision streams

This audit compares raw nonforced decision keys across the rand upgrade.
The current exporter uses `table_root` and `tournament::paid_keys`. The
standalone reader uses the root expression and `StdRng::gen::<u64>()` from
`6c575c6:rust/src/table/tournament.rs`, the parent of `f691271`.
Its lock contains the rand 0.8.5 dependency graph from that revision,
including the original checksums, without PyO3 or a change to the app.

Use only seeds from independently identified native tournament paths.
These include `rl_match` from `59ca243`, `rl_duel` from `56334d0` and
`four_clock_match` from `e203c92`. Record the source revision or mark it
unknown. A match between generators cannot identify a missing revision.
Keep old Python tournament schedules, training, position searches and
Practice next-deal draws separate.

Each rotation resets the stream. Every legal menu with more than one
action consumes one word, including exchanges and zero-visit decisions.
Reserve all 128 words when traces are incomplete. Even counting forced
turns, the auction starts with four responses and adds at most three for
each of eleven priority increases and four same-level Abondance raises
to the turned suit. Joining and matching only consume responses. At most
one unjoined decision or exchange follows, then at most 52 cards, for an
upper bound of 102 turns. This argument covers the earlier pass and
invitation rules as well as clockwise reopening. The prefix does not
reconstruct actual use, physical aliases or timed search descendants.

## Reproduce the synthetic check

From the project root with the locked development environment and
libpython configured as in [CI](../../.github/workflows/native-engine.yml),
run `uv run --no-sync bash experiments/legacy_paid/check.sh`. This checks
two synthetic seeds and rejects truncation, trailing rows, reordered
rows and an altered word. The regular Rust tests compare the first
prefix with all 128 keys from the existing duplicate reservation format.

## Independent audit

After separate authorization, set `WIEZEN_HISTORY_SEEDS` to a nonempty
file of strictly increasing unsigned decimal u64 seeds, one per line,
and `WIEZEN_HISTORY_KEYS` to a fresh output path.

```sh
uv run --no-sync cargo test --locked --manifest-path rust/Cargo.toml --release --features rl -- \
  --ignored --exact table::tournament::fixed::wire::historical_keys --nocapture
cargo run --locked --manifest-path experiments/legacy_paid/Cargo.toml
```

Each 1,040-byte row contains 130 little-endian u64 words in order,
the original seed, the transformed root, then ordinals 0 through 127.
Require a single passing export test, `exported ROWS BYTES` and
`verified ROWS 128` with the expected row count. Never accept partial
files. Record the input, output, source, lock and executable digests.
Keep the original fixed-match and key-export binaries pinned. Retire
this separate reader after the historical inventory is sealed, retaining
the reproducing revision and audit record.
