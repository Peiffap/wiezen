# Fixed work for the opening lead pilot

This is the cost and support gate for the [paired lead study](OPENING_LEAD_EVIDENCE.md).
It does not register a label driver or calculate predictive scores. Use
only synthetic inputs. Keep the 16 cost deals out of any later assessment.

## Inputs and exclusion checks

Use a clean checkout, the isolated Rust test binary and separate output
paths outside Git. Set PREVIOUS to the sealed #172 collection, TRUTH to
the #173 export and OUTER, PRIVATE and PICKER to the sampler roots with
both smoke and counted seals. Only input files and provenance are needed.
Set LIBRARY to the frozen 3,048-deal cases.jsonl. INVENTORY lists absolute
paths, one per line, for every input in the previous 364-file inventory
and all intervening synthetic checks. This includes the #172 base list,
eleven dcd0 stage inputs, six dce0 stage inputs and three responder smoke
requests. Add the new native preflight inputs before freezing. The audit
itself adds all eight #172 inputs and the duplicated #173 label request.
File multiplicity matters. Never include player histories.

Set SMOKE to the synthetic control directory from #179. The offline check
uses `{teacher,pair,bank}.{in,plain,capped,plain.log,capped.log,short.log}`
and the fixed third card from the native control. It does not read truth.
Check the files against the separately verified native checksum manifest
before running the reader.

```bash
uv run --no-sync python -m experiments.mechanism.lead_preflight "$SMOKE"
```

Set EXCLUSIONS to a new file. Review the exact list, digests and native
[preflight](OPENING_LEAD_EVIDENCE.md#native-probe-interface) independently.

```bash
set -euo pipefail
set -C
uv run --no-sync python -m experiments.mechanism.lead_streams \
    "$PREVIOUS" "$TRUTH" "$OUTER" "$PRIVATE" "$PICKER" "$LIBRARY" "$INVENTORY" > "$EXCLUSIONS"
shasum -a 256 "$EXCLUSIONS"
```

The check reserves dd00–dd1f against recorded request keys and both the
ordered pricing and physical alias XOR companions. It checks all 883
recorded sampler streams. For the pilot it enumerates 410,097 distinct
64-bit keys including skipped turns and calls, all 256 event slots,
the physical alias, proposal offsets and the twelve lead sampler and
continuation streams per search. Draw zero is the request seed. The two
branches deliberately reuse corresponding forecast keys. Hash these
integers in iteration order as eight big-endian bytes each. The complete
assessment key audit waits for a separately approved size. This inventory
covers recorded request namespaces and the specified derivations. It does
not reconstruct every internal random word of historical searches.

## Freeze before measurement

Set ROOT to a fresh absolute directory, PROBE to the reviewed test binary,
SOURCE to its full commit, SHA to its independently verified binary digest
and INVENTORY_SHA to the approved digest of EXCLUSIONS.

```bash
uv run --no-sync python -m experiments.mechanism.lead_cost freeze \
    "$ROOT" "$PROBE" "$SOURCE" "$SHA" "$EXCLUSIONS" "$INVENTORY_SHA"
```

Verify the printed freeze digest, 16 inputs, native and harness revisions,
and all exclusions before assigning FREEZE. Collection requires separate
clearance and the original clean checkout. Use one low-priority worker.
The stage dashboard is ROOT/index.html. A pause file at ROOT prevents
the next process from starting.

```bash
nice -n 15 uv run --no-sync python -m experiments.mechanism.lead_cost run "$ROOT" "$FREEZE"
uv run --no-sync python -m experiments.mechanism.lead_cost audit "$ROOT" "$FREEZE"
```

All auctions come first, including unjoined actions and exchanges. Keep
each Play and Done exit. Next generate the teacher and uniform physical
lead together for every Play exit. For each such deal in order, process
repeat zero, then repeat one, each with teacher first and uniform second.
Each branch gets its own 128-proposal file even when the observed cards
match. Identical realized leads require byte-identical results on the
same repeat. The reader checks event and call keys, vote coverage, both
zero-work controls, fallback, probability support and every visit charge.
A constant emitted factor must preserve the baseline mass, owner and count
distributions exactly. For varying factors the audit checks the shift and
weight moments against the baseline using the values emitted by Rust.

## Stop and retain

The single ceiling is 4,000,000,000 tree visits. Charge the teacher and
paired lead work once, then the native bid, lead and control work in each
bank. Private draws are counts, never additional visits. At most 512
lead calls of 12 sweeps enter one bank. Every process receives the
remaining budget. Stop on any failure. A cap failure can overshoot by
the final native call. Keep the failed log and partial files, never top
up the ledger or launch a replacement. For an overrun, incomplete.json
states the failed stage, verified prior cost, overshoot, total including
failed work, completed banks, matched branch pairs and complete deals.
A failure without a native overrun amount may leave total cost unknown.
A lone completed teacher bank is charged but contributes no matched pair.
Only a complete verified run has a complete.json seal. No timing,
playing-strength or promotion conclusion follows from this pilot.
