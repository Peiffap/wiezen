# Opening lead assessment registration

Collect forecasts for **144 consecutive synthetic deals** in dd30–dd3f.
The [one-sweep design](LEAD_ONE_SWEEP.md) defines the branches, observations
and primary comparison. Use the same reviewed native source
`3fc19fbadff089bd3d7b11fb474292aa70bc954f0fdd0edf0f797398dfc66b5a`.
The original executable has SHA-256
`6150049e66a8ccb0c83b9336e71e1e451fe1b7a841f08907d46f28b008302709`.
This registration contains no label driver or scorer.

## Pilot decision

Use the [d48897d checkout and instructions](https://github.com/Peiffap/wiezen/blob/d48897d/docs/LEAD_COSTS.md)
for the 16-deal dd20 cost pilot. That pilot used 1,347,631,016 visits.
Thirteen deals reached play with eight voluntary leads, seven of which
differed across branches. All 52 banks completed. Three of the 32
voluntary banks had no raw support, all on the same Piccolo deal (04).
Retain these records in the pilot only.

Both pilot coverage thresholds passed. Nine times that work projects
12,128,679,144 visits. With just eight voluntary deals, the contract mix
and work per search could change substantially. Use **one 18 billion
visit ceiling**. Neither pilot nor its skipped slots may enter the assessment.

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
Set STOPPED to the frozen dd00 folder containing incomplete.json and
PILOT to the completed dd20 folder containing complete.json. The latter
must match seal `cdbd070e` and ledger `1a20f40f`.
The audit recovers all 410,097 old keys including skipped slots,
the partial bank request and all four prior completed requests.
It also adds all eight #172 inputs, the duplicate #173 label request and
every dd20 input in ledger order (54 total). The resulting inventory has
440 request paths, including six historical meter aliases. Deduplicate
keys, preserving each request's digest.
File multiplicity matters. Never include player histories.

Set SMOKE to the synthetic control directory from #187. The offline check
uses the original four-billion synthetic cap and
`{teacher,pair,bank}.{in,plain,capped,plain.log,capped.log,short.log}`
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
    "$PREVIOUS" "$TRUTH" "$STOPPED" "$PILOT" "$OUTER" "$PRIVATE" "$PICKER" "$LIBRARY" "$INVENTORY" > "$EXCLUSIONS"
shasum -a 256 "$EXCLUSIONS"
```

The check reserves dd30–dd3f against recorded request keys and both the
ordered pricing and physical alias XOR companions. It checks all 883
recorded sampler streams. For the assessment it enumerates 170,353 distinct
64-bit keys including skipped turns and calls, all 256 event slots,
the physical alias, proposal offsets and the twelve teacher sampler and
continuation keys plus the one hypothetical draw and continuation per
called or skipped proposal. Draw zero is the request seed. The two
branches deliberately reuse corresponding forecast keys. Hash these
integers in iteration order as eight big-endian bytes each.
The dd30 list has SHA-256
`2ff87240402d52327eb8c8440882581fab1acb34db58217439c7a158713df741`.
The 144 teacher requests, one per line including a final newline, have SHA-256
`796cb3c2f57bd5cd7376e78dc778ba76d1f9e7efbf257e878272299799f93581`.

Reconstruct both earlier key sets on exactly 16 deals each, including
all 18,929 dd20 reservations. Exclude all of dd00–dd2f and check both
historical sets for collisions with derived keys outside their domains.
The two prior digests begin `5214e286` and `5922d02c`. This check
covers request namespaces and the specified derivations. It does
not reconstruct every internal random word of historical searches.

## Freeze before measurement

Set ROOT to a fresh absolute directory, PROBE to the reviewed test binary,
SOURCE to its full commit, SHA to its independently verified binary digest
and INVENTORY_SHA to the approved digest of EXCLUSIONS.

```bash
uv run --no-sync python -m experiments.mechanism.lead_cost freeze \
    "$ROOT" "$PROBE" "$SOURCE" "$SHA" "$EXCLUSIONS" "$INVENTORY_SHA"
```

Verify the printed freeze digest, 144 inputs, native and harness revisions,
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

The single ceiling is 18,000,000,000 tree visits. Charge the teacher and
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
playing-strength or promotion conclusion follows from this collection.

## Separate release gates

Require two full teacher–uniform repeats per Play exit. Keep every
low-support bank, compulsory opening, coincident card and exchange.
Do not apply a minimum coverage filter, select deals by forecast or
replace any exit. A changed input, failed check or incomplete run
stops the assessment. Never expose labels for a partial collection.

Independently verify the completion seal, every stage and the ledger
before authorizing a separate native truth export. Verify that export
against the observation on each branch and both repeats before a
separate scoring decision. The primary statistic is the difference
in mean owner negative log loss, smoothed minus bids alone, on voluntary
teacher leads with uncertain remaining cards. Average by card, repeat
and then deal. Lower favors lead evidence. Use the registered feasible
owner mixture 0.001 and report 0.0001 and 0.01 alongside raw zeros.
Use 10,000 paired whole-deal bootstrap resamples with seed dd3a offset
zero. Follow the [registered diagnostics](LEAD_ONE_SWEEP.md#what-a-later-assessment-would-measure),
including both branch populations, their common cards and the uniform
control. Do not select the score or floor after seeing labels.
