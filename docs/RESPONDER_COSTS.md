# Private responder cost ledger

This cost-only pilot implements the [private responder protocol](PRIVATE_RESPONDER.md).
It exercises the teacher, exact replay, three independent labels and one paired
forecast stream. No hidden truth, prediction scores, user histories or timing
estimates enter this study. Keep the synthetic controls and pilot out of any
subsequent assessment. Bench owns this temporary harness through the comparison
and archives its Git pins before removing it with the Rust probe.

## Required inputs

Use the isolated Rust test executable and the three [synthetic preflight](https://github.com/Peiffap/wiezen/blob/0ba091a/docs/PRIVATE_RESPONDER.md#synthetic-preflight)
workflows. Verify the source hash, executable digest and control logs
independently. Use a clean, separately pinned harness. Set PROBE to the
executable, SOURCE to its full source commit, SHA to its independently verified
SHA-256, SMOKE to the directory containing the three preflight logs and inputs,
and ROOT to a fresh path outside the repository. Set LIBRARY to the frozen
3,048-deal cases.jsonl and PREVIOUS to the sealed dcd0 study directory.

OUTER, PRIVATE and PICKER name the three [sampler roots](SAMPLER_PANEL.md).
Each needs both smoke and counts seals and the corresponding input rows.
The reader takes only deal and request keys from sampler files. It reserves
the entire dc40–dc4f range including rejected deals and fixture keys.
The required earlier inventory contains the 344 exact file digests from
the dcd0 freeze. Supply those original paths plus intervening synthetic
inputs, one path per line in INVENTORY. The reader adds all eleven dcd0
input files from the verified ledger and the new native preflight inputs.
It rejects prior keys in dce0–dcff and in the matching XOR domains.

## Verify and freeze

Use Bash from the repository root with its isolated project environment.
Keep inventories, native artifacts and generated files outside Git.

```bash
set -eu
uv run --no-sync python -m experiments.mechanism.responder preflight "$SMOKE"
prior=()
while IFS= read -r item; do prior+=("$item"); done < "$INVENTORY"
uv run --no-sync python -m experiments.mechanism.responder freeze \
    "$ROOT" "$PROBE" "$SOURCE" "$SHA" "$LIBRARY" "$SMOKE" "$PREVIOUS" \
    "$OUTER" "$PRIVATE" "$PICKER" "${prior[@]}"
```

Check the printed freeze digest independently against the source, compiler
and binary records, the 16 ordered teacher requests, prior input hashes and
the single four-billion-visit ceiling. Set FREEZE to that verified digest.

## Collect once in a reserved slot

```bash
nice -n 15 uv run --no-sync python -m experiments.mechanism.responder run "$ROOT" "$FREEZE"
uv run --no-sync python -m experiments.mechanism.responder audit "$ROOT" "$FREEZE"
```

Use one serial worker. The local index.html shows budget use after each
stage. An optional pause file at the root prevents the next stage.
A failure invalidates the run. Preserve the raw files and incomplete
ledger, including any last-call overshoot. Never restart, top up the cap
or substitute cases. An audit only rechecks files from a completed run.

Each stage carries the previous remaining balance and must reconcile all
row charges to the one native success line. Sum inclusive visits only.
The scoring visits in each reply are already included. Keep draws,
scorer calls and scored events separately. Report cost tails and support
from ledger.jsonl, including all auction exits and any shortfall.
Use no pilot outcomes to choose an assessment size or method. A later
assessment needs its own fresh inventory, freeze and resource approval.
