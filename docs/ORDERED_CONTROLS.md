# Does an earlier bid still matter after an overcall?

> **Archived experiment.** Run the historical Python commands below in a separate
> worktree at [dd74364](https://github.com/Peiffap/wiezen/tree/dd74364300041bbde4e4c45fc378e99e5093fc2b93cb64401e5088032adfb521).
> Keep the original engine and data revisions specified for each run.

This is a fixed synthetic audit alongside the [ordinary, matched
observer study](ORDERED_MECHANISM.md). Scripted bidding makes the
response measurable. It does not supply ground truth for a bidding
policy, prediction accuracy or a reference switch.

Freeze the first 16 distinct eligible deals per ordinary category
with at least two legal actions, trying the first 256 seeds in order.
Use dc10 and separate blocks of 256. Ask Rust to check the full
prefix on a physical deal. Only compare matching actor, physical
holding, played count, contract, legal menu, voids, known cards,
constraints and ownership. Report missing support. Reopened Vraag
swaps the first two seats' partnership roles. Count this as a joint
change in roles and history, never an isolated effect of passes.
The opening control must be unrestricted. The post-swap case is
one fixed development fixture from the private draw audit.

| Block | First history | Second history |
|---|---|---|
| 0 | Empty opening | No new evidence |
| 1 | Vraag, join, two passes | Pass, Vraag, two passes, join |
| 2 | Misérie, bid 64, three passes | Pass, bid 64, three passes |
| 3 | Pass, Vraag, join, Pass | Two passes, Vraag, Pass, join |
| Single post-swap | Three passes, Misérie, identical suffix | Vraag, two passes, Misérie, identical suffix |

With the study's API 16 extension and a fresh copy of the exact native
probe, use two independent 128-proposal banks per history, dc11 and
dc12 for proposals and historical prices. All policies and both
histories share the proposal stream within a pair. Check matching
world keys and require agreement of the legal proposal baseline
and Rust A on card play. Require the candidate and both controls to
agree on the opening. Preserve every diagnostic, including zero effect.
Compare total variation in proposal mass across histories against
the same-history change on repeating the pricing seed alone, keeping
the proposal stream fixed. Report effective sample sizes and mean
owner probability shifts. Average repeats within a deal before
whole-deal intervals. No candidate choice enters selection. Exclude
this panel from estimation on naturally bid hands.

Run in a dedicated environment with a copy of the study's matching
extension. The input folder contains the frozen probe and probe.json.
Use a fresh destination outside the repository.

```sh
RAYON_NUM_THREADS=1 nice -n 15 uv run --no-sync python -m experiments.ordered_study.controls "$STUDY" "$DESTINATION"
```

## Supplemental replay after an unsupported pair

At 3c707c4 block 3 yielded zero eligible play pairs. Both scripts
still had one voluntary bid before play. The native position view
returned Auction and different actors. No probability estimates were
produced for that block. Keep its missing result and use a separate
fresh block 4 for the completed histories. Its pairs are
`52,53,54,52,52` and `52,52,53,52,52,54`. Rust confirms the same
opening actor, physical menu and contract. The two partnership roles
are reversed. Run the above command with a new destination and
`--group previous_pass` for this supplemental cohort only. No
estimate is pooled with the original groups.

## Observed support and response

The ordinary controls used harness `3c707c4` and the supplemental
replay used `232255b`. Both used the same `a7ccdbc` test probe
(`1ddbda9280ad`) and API 16 bridge (`854436c9d4fe`). Each TV is
total variation, half the sum of absolute changes in probabilities.
Here the first two TV columns describe the distribution over 128
indexed proposals. Brackets give 95% whole-deal intervals. The
owner columns average TV over remaining hidden cards.

| Block | Eligible deals | History TV | Repeat TV | Owner history / repeat | Mean ESS |
|---|---:|---:|---:|---:|---:|
| 0 empty | 16 | 0 | 0 | 0 / 0 | 128 |
| 1 reopened, roles reversed | 16 | .315 [.306, .322] | .321 [.309, .333] | .048 / .047 | 82.9 |
| 2 displaced Misérie | 16 | .291 [.258, .329] | .204 [.186, .224] | .080 / .057 | 80.5 |
| 3 unfinished scripts | 0 | — | — | — | — |
| Post-swap public void | 1 | .251 | .210 | .031 / .026 | 103.2 |
| 4 supplemental, roles reversed | 16 | .427 [.419, .435] | .413 [.401, .427] | .069 / .063 | 68.6 |

The opening retained uniform probabilities exactly. Displaced
Misérie shifted predicted ownership despite a common standing
contract. The post-swap result is one example. The two joined
comparisons also reverse the partners' roles. Across these cases
the shifts are comparable in size to changing only the price seed.
Both distances are descriptive. Subtracting them does not estimate
signal, and similar magnitudes cannot establish that information
is absent. Scripted bids cannot tell us which posterior is better.
