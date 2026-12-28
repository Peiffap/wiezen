//! Time one private decision. Reconstruct the table outside the measured
//! interval. Only the harness sees the original deal seed or the future.
use super::{baseline, choose_action, game::Phase, positions, race, CONTRACT_RANKS};
use crate::budget::{self, Plan};
use pyo3::{exceptions::PyValueError, prelude::*, types::PyDict};
use std::time::Instant;

#[pyfunction]
#[pyo3(signature=(seed,prefix,observation,engine,ms,search_seed,fixed=0))]
#[allow(clippy::too_many_arguments)]
pub(super) fn position_search<'py>(
    py: Python<'py>,
    seed: u64,
    prefix: Vec<usize>,
    observation: &str,
    engine: &str,
    ms: u64,
    search_seed: u64,
    fixed: usize,
) -> PyResult<Bound<'py, PyDict>> {
    let g = positions::replay(seed, &prefix).map_err(PyValueError::new_err)?;
    if positions::fingerprint(&g) != observation || search_seed == seed {
        return Err(PyValueError::new_err(
            "changed position or reused deal seed",
        ));
    }
    let legal = g.legal();
    let review = engine == "review";
    let stratified = matches!(engine, "stratified" | "stratified_ranks");
    let mode = match engine {
        "rust_a" | "review" | "stratified" => 0,
        "inference" => super::INFERENCE,
        "uniform" => super::UNIFORM,
        "incumbent_v1" => 3,
        "incumbent_v2" => 4,
        "contract_ranks" | "stratified_ranks" => CONTRACT_RANKS,
        _ => return Err(PyValueError::new_err("unknown Rust player")),
    };
    if fixed > 4096
        || (fixed > 0 && matches!(mode, 3 | 4))
        || !(1..=if g.bidding() { 120000 } else { 30000 }).contains(&ms)
    {
        return Err(PyValueError::new_err("unsupported clock or fixed work"));
    }
    let mut counters = race::Work {
        contract_ranks: mode == CONTRACT_RANKS,
        inference: mode == super::INFERENCE,
        uniform: mode == super::UNIFORM,
        ..Default::default()
    };
    let mut visits = 0;
    let mut details = baseline::Review::default();
    let (choice, elapsed) = py
        .allow_threads(|| -> Result<_, String> {
            let start = Instant::now();
            let choice = if legal.len() == 1 {
                legal[0]
            } else if review || fixed > 0 || stratified {
                let plan = Plan {
                    started: start,
                    millis: ms,
                    seed: search_seed,
                    fixed,
                    review,
                    stratified,
                };
                let id = baseline::select(&g, plan, &mut counters, review.then_some(&mut details))?;
                if g.phase != Phase::Exchange {
                    visits = budget::last_tree_visits();
                }
                id
            } else {
                choose_action(
                    &g,
                    &legal,
                    None,
                    mode,
                    ms,
                    ms,
                    0,
                    false,
                    search_seed,
                    &mut counters,
                    &mut visits,
                )?
            };
            Ok((choice, start.elapsed().as_secs_f64() * 1000.))
        })
        .map_err(PyValueError::new_err)?;
    let out = PyDict::new(py);
    out.set_item("choice", choice)?;
    out.set_item("value", counters.estimate)?;
    out.set_item("positive", counters.positive)?;
    out.set_item("elapsed_ms", elapsed)?;
    out.set_item("visits", visits)?;
    out.set_item(
        "draws",
        counters.draws + counters.auction.draws + counters.auction.confirmations,
    )?;
    out.set_item("confirmations", counters.auction.confirmations)?;
    out.set_item("full", counters.full + counters.auction.full)?;
    out.set_item("grouped", counters.grouped_cards)?;
    out.set_item(
        "eliminated",
        counters.eliminated + counters.auction.eliminated,
    )?;
    if review && legal.len() > 1 && g.phase != Phase::Exchange {
        // Paired moments index the unsorted legal actions, not the ranking.
        let actions = legal
            .iter()
            .map(|id| {
                details
                    .actions
                    .iter()
                    .find(|row| row.0 == *id)
                    .copied()
                    .ok_or_else(|| PyValueError::new_err("review missed a legal action"))
            })
            .collect::<PyResult<Vec<_>>>()?;
        let best = legal
            .iter()
            .position(|&a| a == choice)
            .ok_or_else(|| PyValueError::new_err("illegal choice"))?;
        let means: Vec<_> = actions.iter().map(|r| r.1).collect();
        out.set_item("gap_se", details.pairs.errors(&means, best))?;
        out.set_item("effective", details.effective)?;
        out.set_item(
            "positive_actions",
            actions.iter().map(|r| r.3).collect::<Vec<_>>(),
        )?;
        out.set_item(
            "actions",
            actions.iter().map(|r| (r.0, r.1, r.2)).collect::<Vec<_>>(),
        )?;
    } else {
        out.set_item("actions", Vec::<usize>::new())?;
    }
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;
    use rand::{rngs::StdRng, SeedableRng};
    #[test]
    fn fixed_search_ignores_actual_opponent_cards() {
        for scenario in [
            "opening", "reopened", "alone", "swapped", "multi", "late", "troel", "open",
        ] {
            let (seed, prefix) = (0..200)
                .find_map(|s| positions::generate(s, scenario).unwrap().map(|r| (s, r.0)))
                .unwrap();
            let g = positions::replay(seed, &prefix).unwrap();
            let other = g.sample(&mut StdRng::seed_from_u64(31)).unwrap();
            let run = |game, stratified, inference| {
                let mut work = race::Work {
                    inference,
                    ..Default::default()
                };
                let mut review = baseline::Review::default();
                let plan = Plan {
                    started: Instant::now(),
                    millis: 1,
                    seed: 54321,
                    fixed: 3,
                    review: true,
                    stratified,
                };
                let id = baseline::select(game, plan, &mut work, Some(&mut review)).unwrap();
                assert_eq!(review.actions.len(), g.legal().len());
                assert!(review.actions.iter().all(|row| row.2 == 3));
                (id, review.actions, budget::last_tree_visits())
            };
            for (stratified, inference) in [(false, false), (true, false), (false, true)] {
                assert_eq!(
                    run(&g, stratified, inference),
                    run(&other, stratified, inference),
                    "{scenario}"
                );
            }
        }
    }
    #[test]
    fn paired_gap_tracks_the_winner_in_original_order() {
        let mut pairs = crate::decision::Comparison::default();
        pairs.record(&[0., 3., 5.], 1.);
        pairs.record(&[4., 7., 5.], 1.);
        assert_eq!(
            pairs.errors(&[2., 5., 5.], 2),
            [Some(2.), Some(2.), Some(0.)]
        );
        assert_eq!(
            pairs.errors(&[2., 5., 5.], 1),
            [Some(0.), Some(0.), Some(2.)]
        );
    }
}
