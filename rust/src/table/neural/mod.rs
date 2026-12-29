//! Self-play and training. Match and practice players use the same search
//! without training exploration or temperature sampling.
pub(super) const SEARCH: &str = "observer_puct_v1";

mod curriculum;
mod hybrid;
mod network;
mod search;

use super::game::{Game, ACTIONS};
use network::SCALE;
pub(super) use network::{Net, Weights};
use pyo3::{exceptions::PyValueError, prelude::*};
use rand::{rngs::StdRng, SeedableRng};
use rayon::prelude::*;
use search::Exploration;
use std::time::Instant;

impl Net {
    pub(super) fn choose(
        &self,
        game: &Game,
        legal: &[usize],
        seed: u64,
        simulations: u32,
        deadline: Option<Instant>,
    ) -> Result<(usize, u64, f64), String> {
        let n = if game.bidding() {
            4 * simulations
        } else {
            simulations
        };
        let choice = search::search(
            game,
            legal,
            self,
            (&mut StdRng::seed_from_u64(seed), seed),
            n,
            deadline,
            Exploration::Off,
        )?;
        Ok((
            choice.canonical(legal),
            choice.visits.into(),
            choice.expected_points,
        ))
    }
}

type Example = (Vec<usize>, Vec<usize>, Vec<f32>, f32);
type Episode = (&'static str, Vec<Example>);
// Chosen action, most visited action, chosen visits and actor settlement.
// Keep bid diagnostics outside replay and the network's input.
type BidTrace = (usize, usize, u32, f32);
type TrainingOutcome = (Episode, Vec<BidTrace>, Vec<f32>);

fn episode(
    net: &Net,
    seed: u64,
    trials: u32,
    exploration: Exploration,
    bid_temperature: f32,
) -> Result<TrainingOutcome, String> {
    play_episode(
        net,
        Game::deal(seed),
        (&mut StdRng::seed_from_u64(seed ^ 0xa5adbd25f93), seed),
        trials,
        exploration,
        bid_temperature,
        false,
    )
}

fn play_episode(
    net: &Net,
    mut game: Game,
    (rng, seed): (&mut StdRng, u64),
    trials: u32,
    exploration: Exploration,
    bid_temperature: f32,
    practice: bool,
) -> Result<TrainingOutcome, String> {
    let mut records = Vec::new();
    let mut bids = Vec::new();
    let mut turn = 0u64;
    while let Some(p) = game.actor() {
        turn += 1;
        let legal = game.legal();
        let action = if legal.len() == 1 {
            legal[0]
        } else {
            let n = if practice && game.bidding() && game.bids.is_empty() {
                trials * 8
            } else if game.bidding() {
                trials * 4
            } else {
                trials
            };
            let decision_seed = seed.wrapping_add(turn.wrapping_mul(0x9e37_79b9_7f4a_7c15));
            let decision = search::search(
                &game,
                &legal,
                net,
                (rng, decision_seed),
                n,
                None,
                exploration,
            )?;
            // Temperature affects the action only. Keep the full search
            // distribution as the policy target, including rare probes.
            let choice = if game.bidding() && bid_temperature == 0.5 {
                search::draw_squared(&decision.policy, rng)
            } else {
                search::draw(&decision.policy, rng)
            };
            let picked = decision.execute(&legal, choice, decision_seed);
            if !practice && game.bidding() {
                let visits = (decision.policy[choice] * n as f32).round() as u32;
                bids.push((picked, decision.canonical(&legal), visits, p));
            }
            // Practice conditions the deal on the opener's private hand.
            // Avoid teaching opponents about that artificial distribution.
            if !practice || p == 0 {
                let target = decision.target(legal.len());
                records.push((game.features(), legal, target, p));
            }
            picked
        };
        game.step(action)?;
    }
    let scores = game.scores()?;
    let examples = (
        game.contract(),
        records
            .into_iter()
            .map(|(x, legal, pi, p)| (x, legal, pi, scores[p as usize] / SCALE))
            .collect(),
    );
    let trace = bids
        .into_iter()
        .map(|(a, b, n, p)| (a, b, n, scores[p as usize]))
        .collect();
    // Count each partnership once and every independent declarer separately.
    // The final spec also covers compulsory declarations and trump overcalls.
    let mut declarers = Vec::new();
    if let Some(spec) = game.spec {
        for (seat, points) in scores.into_iter().enumerate() {
            if seat == spec.declarer.0 as usize || spec.independent[seat] {
                declarers.push(points);
            }
        }
    }
    Ok((examples, trace, declarers))
}

#[pyfunction]
#[pyo3(signature=(weights,seed,games,simulations,bid_temperature=0.5))]
fn rl_self_play(
    py: Python<'_>,
    weights: Weights,
    seed: u64,
    games: usize,
    simulations: u32,
    bid_temperature: f32,
) -> PyResult<Vec<Episode>> {
    Ok(rl_training_outcomes(
        py,
        weights,
        seed,
        games,
        simulations,
        false,
        bid_temperature,
    )?
    .into_iter()
    .map(|(game, _, _)| game)
    .collect())
}

#[pyfunction]
#[pyo3(signature=(weights,seed,games,simulations,active_bids=false,bid_temperature=0.5))]
fn rl_training_outcomes(
    py: Python<'_>,
    weights: Weights,
    seed: u64,
    games: usize,
    simulations: u32,
    active_bids: bool,
    bid_temperature: f32,
) -> PyResult<Vec<TrainingOutcome>> {
    if !matches!(bid_temperature, 0.5 | 1.0) {
        return Err(PyValueError::new_err("bid_temperature must be 0.5 or 1"));
    }
    let exploration = if active_bids {
        Exploration::ActiveBids
    } else {
        Exploration::Standard
    };
    if !(1..=4096).contains(&games) || !(1..=1_000_000).contains(&simulations) {
        return Err(PyValueError::new_err(
            "invalid training batch or simulation count",
        ));
    }
    let net = Net::new(weights).map_err(PyValueError::new_err)?;
    py.detach(|| {
        (0..games)
            .into_par_iter()
            .map(|i| {
                episode(
                    &net,
                    seed.wrapping_add(i as u64),
                    simulations,
                    exploration,
                    bid_temperature,
                )
            })
            .collect::<Result<_, String>>()
    })
    .map_err(PyValueError::new_err)
}

// Compare the exported CPU network directly against PyTorch before training.
#[pyfunction]
fn rl_predict(
    weights: Weights,
    features: Vec<usize>,
    legal: Vec<usize>,
) -> PyResult<(Vec<f32>, f32)> {
    if features.iter().any(|&i| i >= 1024)
        || legal.is_empty()
        || legal.iter().any(|&i| i >= ACTIONS)
    {
        return Err(PyValueError::new_err("invalid feature or action"));
    }
    Ok(Net::new(weights)
        .map_err(PyValueError::new_err)?
        .predict(&features, &legal))
}

pub(super) fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("RL_SEARCH", SEARCH)?;
    m.add_function(wrap_pyfunction!(hybrid::rl_replay, m)?)?;
    m.add_function(wrap_pyfunction!(hybrid::rl_hybrid, m)?)?;
    m.add_function(wrap_pyfunction!(hybrid::rl_pool, m)?)?;
    m.add_function(wrap_pyfunction!(curriculum::rl_practice, m)?)?;
    m.add_function(wrap_pyfunction!(rl_self_play, m)?)?;
    m.add_function(wrap_pyfunction!(rl_training_outcomes, m)?)?;
    m.add_function(wrap_pyfunction!(rl_predict, m)?)?;
    Ok(())
}
