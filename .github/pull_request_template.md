## Change and verification

What changed for the player or experiment? Which checks passed?

## Engine ownership

- [ ] All game and policy behavior stays in one Rust implementation. Python and JavaScript do not duplicate or override it.

For engine changes, name the shared Rust entry point and the fixed position
used to compare affected callers. Identify any retired implementation.
Update every repository caller and test together. Include the code and
reproduction steps for any new experiment.

## Reference and cleanup review

- [ ] Name the single Rust owner of each changed calculation. Check for duplicate logic in Rust, bridges, UI and experiments.
- [ ] Identify dead code removed and remaining performance costs. For optimizations, report equal-work parity and measured cost, or state what is still unmeasured.
- [ ] For a temporary path, give its owner, comparison and removal condition. At selection, remove the alternative and its switches.

For a reference change, apply `docs/EVALUATION.md` and link the evidence.
What signal should matter, when should it disappear, and what would disprove
the explanation? Give paired effects, uncertainty, costs, risks, the previous
revision and the decision for all callers.
