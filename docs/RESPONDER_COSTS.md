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

## Registered assessment on fresh hands

The separate pilot used 2,837,196,856 of four billion visits, including
5,785,932 for the paired reply calls. It had 21 offers across eight
retained opening hands. A 144-deal projection with 168 offers costs
24.09 billion visits at those stage means. At 192 offers the mean
projection is 25.86 billion and substituting the observed maximum for
every stage gives 34.49 billion. These scenarios do not bound future costs.

Freeze **144 consecutive dcf0 deals, up to 64 opening Vraag hands**.
Keep every exit, every eligible offer and any shortfall. After exact
192-sweep parity, collect three independent 192-sweep responses at each
retained view, then three matched forecasts. Each forecast includes
all four arms at both efforts. Offsets 5/8/b, 6/9/c and 7/a/d belong
to streams 0, 1 and 2. A single 36-billion-visit ceiling covers all eight
processes. No refill, replacements or scoring after a partial run.

Keep the six pilot request files in the exclusion set and recheck all
prior inventory entries, including the three preflight inputs, against
dcf0–dcff and companion namespaces. Use the same library, historical
study, sampler roots and Bash array as above. PILOT points to the
completed pilot directory, SMOKE to its preflight directory. Choose
a fresh ROOT. The harness verifies the original probe against the pilot
freeze before copying it. Only the six pilot input files and the
identification records are needed from that run.

```bash
uv run --no-sync python -m experiments.mechanism.responder freeze-assessment \
    "$ROOT" "$PILOT" "$LIBRARY" "$PREVIOUS" "$OUTER" "$PRIVATE" "$PICKER" \
    "${prior[@]}" "$SMOKE"/*.in
```

Obtain an independent freeze review and a separate slot before using
the same run and audit commands with the new FREEZE digest. Verify all
input and output hashes and the final balance before any release of
the native strength labels. This runner cannot request those labels.
A separate reader must check the seal before scoring.

Apply the [decision rule](PRIVATE_RESPONDER.md#decision-rule) unchanged.
For descriptive uncertainty resample whole opening hands with replacement
10,000 times from seed 0xdcfe000000000000, keeping all offers, efforts,
streams and teacher labels of a hand together. This statistical seed is
outside the native request offsets. Average each individual forecast loss
over streams, then offers, then openers. Report all nine independent
stream by teacher pairings separately. Use the actor’s absolute seat
and ordinal offer within the recorded auction for breakdowns. Compare
margins only within identical ordered prefixes and legal menus, report
support including missing classes and keep neutral and adverse cases.
Use the asker's original turned-suit count and high-card points for
separate unnormalized ranked probability scores. No production change.

## Separate assessment reader

Keep the clean generation checkout at 04aa010, the test executable at
0ba091a and the verified assessment freeze at f91ad907. The reader
only accepts this assessment. The pilot has no label export.

First run the collection audit from the generation checkout. Independently
check the collection’s complete.json digest, the freeze and ledger, the
eight stages with their input, output, manifest, status and log digests,
and the final balance. Set COMPLETE to the verified digest of complete.json.
Use a separate clean checkout of this reader. Set TRUTH and REPORT to
fresh paths outside the sealed evidence. Never modify ROOT.

Only after independent verification and clearance, export the native
asker labels once. It replays the first stream's exact inputs, emitting
the original asker's turned-suit length and high-card points for each
view. A nonzero charge, inconsistent repeated facts, changed seat,
mismatched view or incomplete count fails verification.

```bash
nice -n 15 uv run --no-sync python -m experiments.mechanism.responder_seal "$ROOT" "$COMPLETE" "$TRUTH"
```

Check the resulting truth seal separately, including the zero visit
charge and all five file digests. Set LABEL_SEAL to that verified digest.
The reporting command can then read both sealed sources. It never
launches a native job.

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --no-sync python -m experiments.mechanism.responder_report \
    "$ROOT" "$COMPLETE" "$TRUTH" "$LABEL_SEAL" "$REPORT"
```

The Markdown report contains the primary comparison, effort sensitivity
and seat and offer summaries. The JSON summary includes each of the
nine independent pairings and three original comparisons, leave-one-hand
ranges, class support per ordered prefix and menu, ranking intervals
and offers with a net increase in join disagreement after averaging across
streams against either the original or the repeat labels. Individual
stream changes that offset one another remain available in offers.jsonl.
The per-offer download keeps the input
prefix and seat metadata, choices, weights summarized by effective
sample size and maximum share, native work and individual forecast
losses. It omits the private cards. Measure teacher disagreement across
all six pairs of four choices, and separately across the three pairs
of independent labels. The verification replay is never an extra label.
Compare mean margins within identical prefixes and menus using distinct
ordered pairs of hands, scoring ties as half. No interval is available
without enough independent support.
