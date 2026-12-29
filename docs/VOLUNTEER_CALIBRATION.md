# Does deeper pricing predict a real invitation response?

> Run the archived `experiments.mechanism` commands from [c8109b6](https://github.com/Peiffap/wiezen/tree/c8109b655a5da4181d1bd7c56c48cbac41c7e41f6cc8a9c8d92650ce2edbf5d2/experiments).

Freeze this synthetic development diagnostic before generating labels.
The earlier asker study motivates the question. No reuse of its deals,
fitting, selection by realized response, timing inference or policy switch.

Use the release test executable from the [ordered probe](ORDERED_PROBE.md)
at b94b789bd4f1d817d4789f3cf3a6696bc6aee4baf79b8782d902a56bcd4abae0.
The recorded SHA-256 is
`889fb5088fd8ea199be360d89bc4f951a5d6d5c0dc35ef69bdd7d983d7f0f14b`.
Run one isolated worker with a fresh ROOT and a copy of this PROBE.

```sh
nice -n 15 uv run --no-sync python -m experiments.mechanism.volunteer "$PROBE" "$ROOT"
```

Generate 144 consecutive deals from dc90 (hexadecimal upper 16 bits,
low 48 bits 0 through 143). Rust A uses 192 sweeps at initial effort
four, through auction and any exchange. No card play. Preserve every
exit. Keep the first 64 opening Vraag deals or all if fewer. Keep
each voluntary pre-action menu offering Meegaan, even if the player
declines or the contract later changes. The label is the teacher's
actual choice at this turn. Never supply its action or subsequent
history to a forecast. Check all original Rust A choices against
paired replay at the same seed before independent runs. Require
identical actor, fingerprint, ordered menu, choice, draws and visits.

Each teacher seed is dc91 plus 256 times the deal index plus turn in
the low bits. Use the same offset for three independent Rust A repeats
(dc92–94), and three proxy calls with request keys dc95–97 and likelihood
keys dc98–9a. Pair seeds between four and sixteen worlds. Keep width
two, scale two, mixture .05 and exponent .5. Use full legal menus,
without cuts. Record inclusive tree visits once per option, including
nested work. Charge all teaching and parity visits separately from
incremental costs. Compare per call and for three calls.

## Planned analysis

Weight deals equally after averaging within deal. Use 10,000 paired
whole-deal bootstrap resamples and descriptive 95% percentile intervals.
Report joins and nonjoins, repeat disagreement and mean rates, overall
and support by ordered prefix and legal menu. Rank joins against
nonjoins within identical prefixes and menus across different hands
(ties half, equal weight per supported ordered hand pair). Report rank
uncertainty and bootstrap support. Compare raw and three-seed average
Brier losses against the original teacher, and log scores for soft
probabilities. Include the omitted-hand frequency check from the asker
study. Show paired 16 minus 4 differences. Use the mean of the three
fresh actor labels as an empirical forecast with Brier loss only.
Estimate the stochastic label floor from half the squared difference
averaged across the three distinct pairs of fresh actor labels. Subtract
this floor from mean-forecast Brier loss without clipping. The original
parity replay supplies no additional labels. Report sparse positives and
failed support explicitly. This measures bounded Rust A behavior on
reached offers. It cannot establish human response rates or points won.

## Offline verification

After the generation seal appears, use a fresh REPORT directory. The
reader only checks existing files. It reconciles the complete teacher
trajectories and selection, command streams, binary, harness, output
digests and every inclusive visit record against the paired or actor
output. A failed gate invalidates the run. The report includes all
matched offers and a JSON summary for independent inspection.

```sh
uv run --no-sync python -m experiments.mechanism.volunteer_report "$ROOT" "$REPORT"
```

## Observed response frequencies

Generation at 16ae7a0 reproduced 170 of 170 original searches exactly.
105 of 144 hands opened Vraag. On the first 64 such hands the teacher
joined 7 times and made 163 other choices. The first, second and third
responder joined 1/64, 3/57 and 3/49 times. Fresh actor repeats joined
8, 6 and 9 times. Charging every stage gives 23,425,171,708 visits.

| Equal-hand estimate | Four worlds | Sixteen worlds | Rust A repeats |
|---|---:|---:|---:|
| Join probability | .1261 | .0904 | .0512 |
| Within-view probability SD | .1001 | .0417 | .0241 |
| Single-call Brier | .0466 | .0276 | .0243 |
| Three-call mean Brier | .0320 | .0251 | .0150 |
| Mean Brier less noise floor | .0181 | .0112 | .0012 |
| Same-menu rank | .9835 | 1.0000 | .9917 |
| Tree visits per call | 3,628 | 14,511 | 18,658,754 |

The original label rate was .0547 [.0182, .1016] under equal hand
weighting. The two pricing depths overpredicted it by .0715
[.0451, .0960] and .0357 [.0047, .0609]. The actor noise floor
was .0139 [.0035, .0278]. The three-repeat actor forecast itself is
noisy. Rank comparisons used 363 ordered hand pairs, with bootstrap
support on 9,998 of 10,000 resamples. A sample with seven joins
cannot establish perfect discrimination. Resampling the observed
hands cannot introduce a missing inversion at sixteen worlds.

Sixteen worlds improved single-call Brier by .0189 [.0060, .0308]
at about four times the pricing work. With three calls averaged,
the paired Brier change was −.0069 [−.0168, +.0043] and log score
changed by +.0272 [+.0016, +.0504]. Depth reduces noise but leaves
systematic overprediction on this panel. Keep Rust A. Any change
to the model still needs independent decision evidence after charging
for its extra work.
