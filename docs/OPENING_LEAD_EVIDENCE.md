# Opening lead evidence stopped at the cost limit

**Retire the four-call design.** It exhausted four billion tree visits
before any deal finished both repeats. We collected no owner labels and
computed no forecast scores. Whether a voluntary lead helps the next
seat infer hidden cards remains open. Rust A stays the reference and
ordered_outer_v2 remains opt-in.

## What the pilot measured

Rust A played 16 consecutive synthetic auctions at 192 sweeps. Four
ended without play. None involved an exchange. Of 12 openings, five
were compulsory and seven voluntary. On each deal we kept the auction
and hands fixed and generated two leads, one by Rust A at 12 sweeps and
one uniformly among legal physical cards. Only the compulsory leads
coincided. This differs from [using bid evidence to choose the opening
lead](ORDERED_LEADS.md).

The next seat observed one card. For each of 128 legal completions,
the probe reconstructed the leader's pre-play information and asked
Rust A for four independent 12-sweep choices. It divided each matching
vote by the size of the observed card's group in that completion.
Compulsory leads required no search. The comparison called for two
independent banks per branch, keeping the same proposal tickets and bid
weights within each comparison.

| Stage | Tree visits |
|---|---:|
| All auctions | 1,103,813,332 |
| Both physical leads on each playable deal | 8,076,140 |
| Deal 01, first teacher bank | 1,025,580,708 |
| Deal 01, first uniform bank | 1,078,137,156 |
| **Four completed stages** | **3,215,607,336** |
| Deal 01, interrupted second teacher bank | 786,119,968 |
| **Total including interrupted work** | **4,001,727,304** |

The only completed pair spent 2,101,434,348 visits on lead choices
(99.89% of the pair) and 2,283,516 on bid evidence. The 1,024 lead
calls used 12,288 sweeps and 17,162,516 private draws. These describe
work already included in the visit totals. One pair cannot establish
a typical cost across contracts.

The next bank started with 784,392,664 visits left. The limit applied
at the end of a native call, accounting for the 1,727,304 visit overrun.
The failed process emitted no success charge. Its partial output adds
no matched coverage. There were no retries, replacements or extra funds.

## Archived reproduction

The study-specific Rust probe, cap, Python runner, readers and fixtures
were removed together. Keep the four completed stage records, failed
log, partial files and checksum list intact. Keep dd00–dd0f out of
future studies, including skipped and derived streams.

1. See the [original protocol](https://github.com/Peiffap/wiezen/blob/dec28cd/docs/OPENING_LEAD_EVIDENCE.md)
   and the [Rust interface at 539b1df](https://github.com/Peiffap/wiezen/blob/539b1df/docs/OPENING_LEAD_EVIDENCE.md#native-probe-interface).
   Use the locked release test binary with feature `rl`, a single test
   thread and the documented synthetic capped, uncapped and short-limit
   controls. Fixture labels are separate from the cost pilot.
2. Use the [b3d2532 harness and commands](https://github.com/Peiffap/wiezen/blob/b3d2532/docs/LEAD_COSTS.md)
   in a separate clean checkout. The inventory covered 377 request files,
   34,925 prior large keys and 883 sampler streams. It reserved 410,097
   pilot keys including unused slots. Any reproduction requires a fresh
   directory and independent verification of its own freeze.
3. For the archived stop, verify `stop.sha256` relative to the study
   directory. Reconcile the four ledger entries and add the failed
   process's remaining balance and recorded overrun. The terminal record
   is `incomplete.json`. The completion audit requires a full seal and
   cannot certify this partial run. Do not resume it or export truth.

| Archived record | SHA-256 |
|---|---|
| Rust executable | `69feeb7e1f37747f25f69d3075e3d7bf91c8fe752b18c40aaa164ab8baeb3f55` |
| Exclusions | `bad1c98c4dac2fddca296601d13ccd814988a42063c2ab04dc26ce23537d0afe` |
| Freeze | `fffbd6e8c9b79c180c3e8e7fb9de6beeeba9951b7e1fffda01262ff5d1fc8953` |
| Ledger | `40a87312d92c526e352d12feb41e2e45f7e717ec51e7bbbedf9ca5b9612eb913` |
| Incomplete record | `57fb775c6b53c1136ddbdc79ac115fe95f7c7153b90a71f0076873a78dfc2a2d` |
| Failed process log | `6663a45146455f89ca323ab2e744f4198ac0d4f942f002576c032d45666d5473` |
