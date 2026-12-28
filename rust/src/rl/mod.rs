//! Shared search, practice table and PyTorch self-play environment.
mod baseline;
mod benchmark;
mod curriculum;
mod game;
mod incumbent;
mod network;
mod positions;
mod practice;
mod race;
mod search;

use game::Game;
use network::{Net, Weights, ACTIONS, SCALE};
use pyo3::{exceptions::PyValueError, prelude::*};
use rand::{rngs::StdRng, Rng, SeedableRng};
use rayon::prelude::*;
use search::Exploration;
use std::time::{Duration, Instant};

// Stable mode index shared by rl/evaluate.py and the human table.
const CONTRACT_RANKS: u8 = 5;
const INFERENCE: u8 = 6;
const UNIFORM: u8 = 7;

type Example = (Vec<usize>, Vec<usize>, Vec<f32>, f32);
type Episode = (&'static str, Vec<Example>);
// Chosen action, most visited action, chosen visits and actor settlement.
// Keep bid diagnostics outside replay and the network's input.
type BidTrace = (usize, usize, u32, f32);
type TrainingGame = (Episode, Vec<BidTrace>);
type TrainingOutcome = (Episode, Vec<BidTrace>, Vec<f32>);
type Match = (&'static str, [f32; 4], [u64; 4], [f64; 4]);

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
        &mut StdRng::seed_from_u64(seed ^ 0xa5adbd25f93),
        trials,
        exploration,
        bid_temperature,
        false,
    )
}

fn play_episode(
    net: &Net,
    mut game: Game,
    rng: &mut StdRng,
    trials: u32,
    exploration: Exploration,
    bid_temperature: f32,
    practice: bool,
) -> Result<TrainingOutcome, String> {
    let mut records = Vec::new();
    let mut bids = Vec::new();
    while let Some(p) = game.actor() {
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
            let decision = search::search(&game, &legal, net, rng, n, None, exploration)?;
            // Temperature affects the action only. Keep the full search
            // distribution as the policy target, including rare probes.
            let choice = if game.bidding() && bid_temperature == 0.5 {
                search::draw_squared(&decision.policy, rng)
            } else {
                search::draw(&decision.policy, rng)
            };
            let picked = legal[choice];
            if !practice && game.bidding() {
                let visits = (decision.policy[choice] * n as f32).round() as u32;
                bids.push((picked, legal[decision.best], visits, p));
            }
            // Practice conditions the deal on the opener's private hand.
            // Avoid teaching opponents about that artificial distribution.
            if !practice || p == 0 {
                records.push((game.features(), legal, decision.policy, p));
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
    Ok(rl_training_batch(
        py,
        weights,
        seed,
        games,
        simulations,
        false,
        bid_temperature,
    )?
    .into_iter()
    .map(|(episode, _)| episode)
    .collect())
}

#[pyfunction]
#[pyo3(signature=(weights,seed,games,simulations,active_bids=false,bid_temperature=0.5))]
fn rl_training_batch(
    py: Python<'_>,
    weights: Weights,
    seed: u64,
    games: usize,
    simulations: u32,
    active_bids: bool,
    bid_temperature: f32,
) -> PyResult<Vec<TrainingGame>> {
    Ok(rl_training_outcomes(
        py,
        weights,
        seed,
        games,
        simulations,
        active_bids,
        bid_temperature,
    )?
    .into_iter()
    .map(|(game, bids, _)| (game, bids))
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
    py.allow_threads(|| {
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

#[pyfunction]
#[pyo3(signature=(candidate,reference,seed,mask,card_ms,bid_ms,simulations,policy_only=false,reference_clock=None))]
#[allow(clippy::too_many_arguments)]
fn rl_match(
    py: Python<'_>,
    candidate: Weights,
    reference: Option<Weights>,
    seed: u64,
    mask: u8,
    card_ms: u64,
    bid_ms: u64,
    simulations: u32,
    policy_only: bool,
    reference_clock: Option<(u64, u64)>,
) -> PyResult<Match> {
    rl_duel(
        py,
        Some(candidate),
        reference,
        seed,
        mask,
        card_ms,
        bid_ms,
        simulations,
        policy_only,
        reference_clock,
        0,
        0,
        None,
    )
    .map(|d| d.0)
}

/// Keep the timed tournament and human practice opponents on one policy.
#[allow(clippy::too_many_arguments)]
fn choose_action(
    game: &Game,
    legal: &[usize],
    model: Option<&Net>,
    hybrid: u8,
    cards: u64,
    bids: u64,
    simulations: u32,
    policy_only: bool,
    decision_seed: u64,
    work: &mut race::Work,
    visits: &mut u64,
) -> Result<usize, String> {
    let start = Instant::now();
    let ms = if game.bidding() { bids } else { cards };
    let action = match (model, hybrid) {
        (Some(model), 0) if policy_only => model.greedy(&game.features(), legal),
        (Some(model), 0) => {
            let deadline = (simulations == 0).then(|| start + Duration::from_millis(ms));
            let n = if game.bidding() {
                4 * simulations
            } else {
                simulations
            };
            let choice = search::search(
                game,
                legal,
                model,
                &mut StdRng::seed_from_u64(decision_seed),
                n,
                deadline,
                Exploration::Off,
            )?;
            *visits += u64::from(choice.visits);
            work.estimate = Some(choice.expected_points);
            legal[choice.best]
        }
        (model, _) => {
            let incumbent = matches!(hybrid, 3 | 4);
            work.contract_ranks = hybrid == CONTRACT_RANKS;
            work.inference = hybrid == INFERENCE;
            work.uniform = hybrid == UNIFORM;
            work.auction.prune = hybrid == 4;
            let use_screen = game.phase == game::Phase::Play
                && (incumbent
                    || (matches!(hybrid, 1 | 2) && legal.len() >= 4 && game.records.len() < 36));
            let choice = if use_screen {
                let mut run = || {
                    if incumbent {
                        return incumbent::choose(game, legal, cards, decision_seed, work);
                    }
                    race::choose(
                        game,
                        model.ok_or("missing screening model")?,
                        legal,
                        cards,
                        decision_seed,
                        work,
                        hybrid == 2,
                    )
                };
                match run() {
                    Err(e) if e == "card budget expired before a complete comparison" => run()?,
                    result => result?,
                }
            } else {
                baseline::choose(
                    game,
                    if game.bidding() { bids } else { cards },
                    decision_seed,
                    work,
                )?
            };
            if game.phase != game::Phase::Exchange {
                let count = crate::budget::last_tree_visits();
                *visits += count;
                if game.phase == game::Phase::Play {
                    work.plays += 1;
                    work.play_visits += count;
                    work.play_us += start.elapsed().as_micros() as u64;
                } else {
                    work.bids += 1;
                    work.bid_us += start.elapsed().as_micros() as u64;
                    work.bid_visits += count;
                }
            }
            choice
        }
    };
    Ok(action)
}

type Counters = std::collections::BTreeMap<&'static str, u64>;
#[pyfunction]
#[pyo3(signature=(candidate,reference,seed,mask,card_ms,bid_ms,simulations,policy_only,reference_clock,paired,reference_paired,trace=None))]
#[allow(clippy::too_many_arguments)]
fn rl_duel(
    py: Python<'_>,
    candidate: Option<Weights>,
    reference: Option<Weights>,
    seed: u64,
    mask: u8,
    card_ms: u64,
    bid_ms: u64,
    simulations: u32,
    policy_only: bool,
    reference_clock: Option<(u64, u64)>,
    paired: u8,
    reference_paired: u8,
    trace: Option<&Bound<'_, pyo3::types::PyList>>,
) -> PyResult<(Match, [Counters; 4])> {
    if paired > UNIFORM
        || (paired >= 3) != candidate.is_none()
        || reference_paired > UNIFORM
        || ((paired != 0 || reference_paired != 0) && simulations != 0)
        || ((paired != 0 || reference_paired != 0) && policy_only)
        || (reference_paired != 0 && (reference_paired >= 3) != reference.is_none())
    {
        return Err(PyValueError::new_err(
            "paired search requires a frozen model and a clock",
        ));
    }
    if let Some((cards, bids)) = reference_clock {
        if reference.is_some()
            || simulations != 0
            || !(1..=30000).contains(&cards)
            || !(1..=120000).contains(&bids)
        {
            return Err(PyValueError::new_err(
                "reference clock requires a timed live opponent",
            ));
        }
    }
    if mask >= 16
        || mask.count_ones() != 2
        || simulations > 1_000_000
        || (simulations == 0
            && (!(1..=30000).contains(&card_ms) || !(1..=120000).contains(&bid_ms)))
        || (simulations != 0 && reference.is_none())
    {
        return Err(PyValueError::new_err("invalid seats or clocks for match"));
    }
    let net = candidate
        .map(Net::new)
        .transpose()
        .map_err(PyValueError::new_err)?;
    let other = reference
        .map(Net::new)
        .transpose()
        .map_err(PyValueError::new_err)?;
    let logging = trace.is_some();
    let mut history = Vec::new();
    let result = py
        .allow_threads(|| -> Result<_, String> {
            let mut work: [race::Work; 4] = Default::default();
            let mut game = Game::deal(seed);
            let mut streams = StdRng::seed_from_u64(seed ^ 0x9d8f8c7c40e);
            let mut visits = [0; 4];
            let mut seconds = [0.; 4];
            while let Some(actor) = game.actor() {
                let p = actor as usize;
                let legal = game.legal();
                if legal.len() == 1 {
                    if logging {
                        history.push((actor, legal[0], 1, 0, 0, None));
                    }
                    game.step(legal[0])?;
                    continue;
                }
                let start = Instant::now();
                let decision_seed = streams.gen();
                let candidate_seat = mask & (1 << p) != 0;
                let model = if candidate_seat {
                    net.as_ref()
                } else {
                    other.as_ref()
                };
                let hybrid = if candidate_seat {
                    paired
                } else {
                    reference_paired
                };
                let (cards, bids) = if candidate_seat {
                    (card_ms, bid_ms)
                } else {
                    reference_clock.unwrap_or((card_ms, bid_ms))
                };
                let prior = visits[p];
                work[p].estimate = None;
                let action = choose_action(
                    &game,
                    &legal,
                    model,
                    hybrid,
                    cards,
                    bids,
                    simulations,
                    candidate_seat && policy_only,
                    decision_seed,
                    &mut work[p],
                    &mut visits[p],
                )?;
                let elapsed = start.elapsed();
                seconds[p] += elapsed.as_secs_f64();
                if logging {
                    history.push((
                        actor,
                        action,
                        legal.len(),
                        elapsed.as_micros() as u64,
                        visits[p] - prior,
                        work[p].estimate,
                    ));
                }
                game.step(action)?;
            }
            Ok((
                (game.contract(), game.scores()?, visits, seconds),
                work.map(|w| {
                    Counters::from([
                        ("bids", w.bids),
                        ("bid_us", w.bid_us),
                        ("bid_visits", w.bid_visits),
                        ("bid_draws", w.auction.draws),
                        ("bid_confirmations", w.auction.confirmations),
                        ("bid_eliminated", w.auction.eliminated),
                        ("bid_skipped", w.auction.skipped),
                        ("bid_private_skips", w.auction.private_skips),
                        ("plays", w.plays),
                        ("play_visits", w.play_visits),
                        ("play_us", w.play_us),
                        ("draws", w.draws),
                        ("grouped_cards", w.grouped_cards),
                        ("decisions", w.decisions),
                        ("full", w.full),
                        ("short", w.short),
                        ("capped", w.capped),
                        ("eliminated", w.eliminated),
                        ("skipped", w.skipped),
                        ("rechecks", w.rechecks),
                        ("restored", w.restored),
                    ])
                }),
            ))
        })
        .map_err(PyValueError::new_err)?;
    if let Some(log) = trace {
        for entry in history {
            log.append(entry)?;
        }
    }
    Ok(result)
}

/// Rebuild a decision from public play and the original deal seed. The
/// search receives the same private view it would at the live table.
#[pyfunction]
fn rl_recheck(
    py: Python<'_>,
    seed: u64,
    prefix: Vec<usize>,
    millis: u64,
    search_seed: u64,
) -> PyResult<(u8, usize, Option<f64>)> {
    let game = positions::replay(seed, &prefix).map_err(PyValueError::new_err)?;
    let actor = game.actor().unwrap();
    if !(1..=120000).contains(&millis) {
        return Err(PyValueError::new_err("invalid replay clock"));
    }
    let mut work = race::Work::default();
    let action = py
        .allow_threads(|| baseline::choose(&game, millis, search_seed, &mut work))
        .map_err(PyValueError::new_err)?;
    Ok((actor, action, work.estimate))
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
    m.add_function(wrap_pyfunction!(positions::position_case, m)?)?;
    m.add_function(wrap_pyfunction!(positions::position_view, m)?)?;
    m.add_function(wrap_pyfunction!(benchmark::position_search, m)?)?;
    m.add_class::<practice::PracticeTable>()?;
    m.add("AUCTION_RULES", "clockwise_reopen_v1")?;
    m.add_function(wrap_pyfunction!(rl_recheck, m)?)?;
    m.add("RL_SEARCH", "observer_puct_v1")?;
    m.add_function(wrap_pyfunction!(curriculum::rl_practice, m)?)?;
    m.add_function(wrap_pyfunction!(rl_self_play, m)?)?;
    m.add_function(wrap_pyfunction!(rl_training_batch, m)?)?;
    m.add_function(wrap_pyfunction!(rl_training_outcomes, m)?)?;
    m.add_function(wrap_pyfunction!(rl_match, m)?)?;
    m.add_function(wrap_pyfunction!(rl_duel, m)?)?;
    m.add_function(wrap_pyfunction!(rl_predict, m)?)?;
    Ok(())
}
