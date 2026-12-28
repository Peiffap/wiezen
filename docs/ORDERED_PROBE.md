# Synthetic auction proposal banks

This first stage of [ordered evidence validation](ORDERED_AUCTION_VALIDATION.md)
runs only in Rust tests with the `rl` feature. It prices observed auction
actions on shared proposals. It does not choose a live policy, expose a
setting, fit parameters or run a match. Keep every output outside Git.
Use only synthetic development fixtures. Holdouts, live histories and
assessment panels are excluded.

## Running the probe

From the repository root with the pinned Rust and Python toolchains,
use a new directory. On Linux first set the library path as in
[build and verification](ARCHITECTURE.md#build-and-verification).

```sh
D=$(mktemp -d)
export WIEZEN_ORDERED_INPUT="$D/cases" WIEZEN_ORDERED_OUTPUT="$D/banks"
cat > "$D/cases" <<'CASES'
0 - outer 4 501 601 2 1 2 0.05 0.5
0 53 outer 4 501 601 2 1 2 0.05 0.5
0 53,54,52,52 outer 4 501 601 2 1 2 0.05 0.5
0 53,54,52,52 inner 4 501 601 2 1 2 0.05 0.5
0 53,54,52,52 fixed 1 501 601 2 1 2 0.05 0.5
CASES
RAYON_NUM_THREADS=1 CARGO_BUILD_JOBS=1 uv run --no-sync cargo test \
    --locked --manifest-path rust/Cargo.toml --release --features rl \
    --lib ordered_bank -- --ignored --test-threads=1
```

Record the source revision, Rust test executable SHA-256, toolchains,
features and input file digest. The output path must be new. A malformed
case fails the run. Discard partial files. Run the same command with the
filter `ordered_probe` and without `--ignored` for the boundary tests.

Each line has eleven whitespace-separated fields. There is no header.

| Field | Meaning |
|---|---|
| 1–2 | Deal seed and comma-separated native action IDs before the decision. Use `-` for no actions. Native replay validates every step. |
| 3 | `outer` draws proposals using the root sampler. `inner` uses private draws for the actor at this prefix. `fixed` tests known-deal bypass. |
| 4 | Number of proposals, 1–4096. Use 1 for fixed. |
| 5–6 | Proposal seed and independent likelihood seed. Both must differ from each other and the deal seed. |
| 7–8 | Private worlds per priced action, 1–1024, and nested Vraag width, 1–32. Supply width explicitly, including for a coupled schedule. |
| 9–11 | Softmax scale in seat points, uniform mass and exponent a in the divisor m^a. Supply all three. Ranges 1–4, 0–1 and 0–1 cover the predeclared grid. |

## Reading the output

Lines follow case order. Seats and indices are zero-based. IDs use the
native legal menu, including 80 for accepting unjoined Vraag and 81 for
declining. A redeal has no subsequent play. Fingerprints serve only to
check alignment within a pinned build.

- `case index phase observation_digest` begins a new replay.
- `event proposal index seat observed reason view_digest log_factor worlds visits [menu...]`
  gives the ordered candidate contributions. Included entries list
  `action_id:raw_seat_points:probability` for every legal action, including
  Pass where available. The view digest covers the hypothetical bidder's
  original hand, anonymous declaration, dealer, turned card and earlier
  choices, excluding this action and the future. Skipped `own` and `fixed`
  entries have zero digest, factor and work, and list legal IDs only.
- `world proposal digest log_A log_B worlds_A visits_A worlds_B visits_B`
  gives the combined log weights before normalization. U has log weight
  zero. Worlds count requested private samples including nested invitations.
  Visits count private tree work. A uses the reference four-world regret
  discount only on outer bids. Its regret cap and history average remain
  inside the existing evaluator. The digest is zero on a known outer deal.
- `support observer count unique` counts distinct deals before weighting.
- `mass arm shift sum_w sum_w2 max_share ESS finite zero` reports moments
  after subtracting the maximum log weight from every log weight. Thus
  the largest unnormalized weight is one. B has no additional clipping
  or fallback. Invalid event mass stops the run.
- `owner arm card p0 p1 p2 p3` gives aggregate remaining ownership by seat,
  omitting the actor's and explicitly public cards. No owner rows for a
  single proposal. Exclude forced owners separately before calibration.
  No realized or sampled hand is printed.

## Controls and limits

A, U and B share every proposal in a bank. The reference prices are
computed on those proposals in table seat order. This measures weights,
not exact replication of a rotated Rust A search stream. Keep proposal
seeds fixed across likelihood repeats, verify world digests and compute
total variation on aligned normalized weights. For power sensitivity use
the same untempered event log factors. Mixture 1 gives constant likelihood
across the bank, independent of hypothetical holdings. Neither this control
nor high ESS alone establishes calibration.

The private bidder stops at standing contracts and bounded invitation
decisions. It never calls evidence scoring recursively. The compiled
tree can reuse at most 32 private draws safely. For larger test-only
world counts the scorer clears its tree cache after each 32 evaluated
standing trials, while retaining the complete sample mean. Report this
reuse convention and distinguish it from a single deeper tree. The old
pairwise likelihood table is never used. The example settings exercise
the interface only. Scale, mixture, exponent, effort, nested width and
the use of common event seeds across proposals require separate testing.
The inner bank is an isolated private observation. Full downstream action
sweeps and measured cost require a separate check.
