#!/usr/bin/env bash
# CI only. No tournament data or match execution.
set -euo pipefail
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
export WIEZEN_HISTORY_SEEDS="$tmp/seeds" WIEZEN_HISTORY_KEYS="$tmp/keys"
printf '0\n1\n' > "$WIEZEN_HISTORY_SEEDS"
cargo test --locked --manifest-path rust/Cargo.toml --features rl --release -- \
  --ignored --exact table::tournament::fixed::wire::historical_keys --nocapture

check=(cargo run --quiet --locked --manifest-path experiments/legacy_paid/Cargo.toml)
"${check[@]}"
reject() {
  if WIEZEN_HISTORY_KEYS="$tmp/bad" "${check[@]}"; then
    echo "accepted corrupt prefix: $1" >&2
    exit 1
  fi
}
head -c 2079 "$tmp/keys" > "$tmp/bad"
reject truncated
cat "$tmp/keys" "$tmp/keys" > "$tmp/bad"
reject trailing
tail -c 1040 "$tmp/keys" > "$tmp/bad"
head -c 1040 "$tmp/keys" >> "$tmp/bad"
reject reordered
cp "$tmp/keys" "$tmp/bad"
dd if=/dev/zero of="$tmp/bad" bs=8 seek=2 count=1 conv=notrunc
reject changed_ordinal
