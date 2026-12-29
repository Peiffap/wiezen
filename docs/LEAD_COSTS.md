# Fixed work for the opening lead pilot

This is the cost and support gate for the [one-sweep study](LEAD_ONE_SWEEP.md).
It does not register a label driver or calculate predictive scores. Use
only synthetic inputs. Keep the 16 dd20 cost deals out of any later assessment.

## Inputs and exclusion checks

Use a clean checkout, the isolated Rust test binary and separate output
paths outside Git. Set PREVIOUS to the sealed #172 collection, TRUTH to
the #173 export and OUTER, PRIVATE and PICKER to the sampler roots with
both smoke and counted seals. Only input files and provenance are needed.
Set LIBRARY to the frozen 3,048-deal cases.jsonl. INVENTORY lists absolute
paths, one per line, for every input in the previous 364-file inventory
and all intervening synthetic checks. This includes the #172 base list,
eleven dcd0 stage inputs, six dce0 stage inputs and three responder smoke
requests. Add the four #179 synthetic inputs and, separately, all four new native
preflight inputs. Keep the two sets in different paths even if their bytes match.
Set STOPPED to the frozen dd00 folder containing incomplete.json.
The audit recovers all 410,097 old keys including skipped slots,
the partial bank request and all four prior completed requests.
It also adds all eight #172 inputs and the duplicate #173 label request.
File multiplicity matters. Never include player histories.

Set SMOKE to the synthetic control directory from #187. The offline check
uses `{teacher,pair,bank}.{in,plain,capped,plain.log,capped.log,short.log}`
and the fixed third card from the native control. It does not read truth.
Check the files against the separately verified native checksum manifest
before running the reader. On deal 15 after actions 79 and 30, require
64 calls, 64 draws, 64 misses and fallback to the bids-only bank.
This requirement applies only to the synthetic control.

```bash
uv run --no-sync python -m experiments.mechanism.lead_preflight "$SMOKE"
```

Set EXCLUSIONS to a new file. Review the exact list, digests and native
[preflight](LEAD_ONE_SWEEP.md#synthetic-rust-preflight) independently.

```bash
set -euo pipefail
set -C
uv run --no-sync python -m experiments.mechanism.lead_streams \
    "$PREVIOUS" "$TRUTH" "$STOPPED" "$OUTER" "$PRIVATE" "$PICKER" "$LIBRARY" "$INVENTORY" > "$EXCLUSIONS"
shasum -a 256 "$EXCLUSIONS"
```

The check reserves dd20–dd3f against recorded request keys and both the
ordered pricing and physical alias XOR companions. It checks all 883
recorded sampler streams. For the pilot it enumerates 18,929 distinct
64-bit keys including skipped turns and calls, all 256 event slots,
the physical alias, proposal offsets and the twelve teacher sampler and
continuation keys plus the one hypothetical draw and continuation per
called or skipped proposal. Draw zero is the request seed. The two
branches deliberately reuse corresponding forecast keys. Hash these
integers in iteration order as eight big-endian bytes each.
The dd20 list has SHA-256
`5922d02ce4f6c31716b76541cd7dd820003b2a70f0513c284bd6ca226e824ac2`.
The historical dd00 digest stays
`5214e28658d5065de9ceec8aac063c060bbcc1af714d9fe10e2bb3cd3a6469b2`.
Both sets of controls count separately even though the four native inputs
match. There are at least 386 request files including skipped and failed
stages where a request was written. The complete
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
Each branch gets its own 64-proposal file even when the observed cards
match. Identical realized leads require byte-identical results on the
same repeat. The reader checks event and call keys, vote coverage, both
zero-work controls, fallback, probability support and every visit charge.
For every voluntary proposal, twice the smoothed factor minus the raw
factor must equal the uniform physical probability within rounding error.
Forced proposals retain unit factors.
A constant emitted factor must preserve the baseline mass, owner and count
distributions exactly. For varying factors the audit checks the shift and
weight moments against the baseline using the values emitted by Rust.

## Stop and retain

The single ceiling is 4,000,000,000 tree visits. Charge the teacher and
paired lead work once, then the native bid, lead and control work in each
bank. Private draws are counts, never additional visits. At most 64
lead calls with one fixed sweep each enter one bank. Every process receives the
remaining budget. Stop on any failure. A cap failure can overshoot by
the final native call. Keep the failed log and partial files, never top
up the ledger or launch a replacement. For an overrun, incomplete.json
states the failed stage, verified prior cost, overshoot, total including
failed work, completed banks, matched branch pairs and complete deals.
A failure without a native overrun amount may leave total cost unknown.
A lone completed teacher bank is charged but contributes no matched pair.
Only a complete verified run has a complete.json seal. No timing,
playing-strength or promotion conclusion follows from this pilot.

Completion and coverage are separate. At the end require two full
teacher–uniform repeats per Play exit. Sufficient coverage requires
at least six publicly voluntary deals, at least four of which had
different physical leads. All rows stay in the ledger even when
coverage falls short. A shortfall ends the pilot with no additional
deals, labels or scores.
