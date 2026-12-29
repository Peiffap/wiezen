## Change and verification

What changed for the player or experiment? Which checks passed?

## Engine ownership

- [ ] All game and policy behavior stays in one Rust implementation. Python and JavaScript do not duplicate or override it.

For engine changes, name the shared Rust entry point and the fixed position
used to compare affected callers. Identify any retired implementation.
Update every repository caller and test together. Include the code and
reproduction steps for any new experiment.
