//! Optional PyTorch self-play environment. No registration in the app build.
mod baseline;
mod curriculum;
mod game;
mod incumbent;
mod network;
mod race;
mod search;

use game::Game;
use network::{Net, Weights, ACTIONS, SCALE};
use pyo3::{exceptions::PyValueError, prelude::*};
use rand::{rngs::StdRng, Rng, SeedableRng};
use rayon::prelude::*;
use search::Exploration;
use std::time::{Duration, Instant};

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
    )
    .map(|d| d.0)
}

type Counters = std::collections::BTreeMap<&'static str, u64>;
#[pyfunction]
#[pyo3(signature=(candidate,reference,seed,mask,card_ms,bid_ms,simulations,policy_only,reference_clock,paired,reference_paired))]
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
) -> PyResult<(Match, [Counters; 4])> {
    if paired > 4
        || (paired >= 3) != candidate.is_none()
        || reference_paired > 3
        || ((paired != 0 || reference_paired != 0) && simulations != 0)
        || (paired != 0 && policy_only)
        || (reference_paired != 0 && (reference_paired == 3) != reference.is_none())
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
    py.allow_threads(|| -> Result<_, String> {
        let mut work: [race::Work; 4] = Default::default();
        let mut game = Game::deal(seed);
        let mut streams = StdRng::seed_from_u64(seed ^ 0x9d8f8c7c40e);
        let mut visits = [0; 4];
        let mut seconds = [0.; 4];
        while let Some(actor) = game.actor() {
            let p = actor as usize;
            let legal = game.legal();
            if legal.len() == 1 {
                game.step(legal[0])?;
                continue;
            }
            let start = Instant::now();
            let ms = if game.bidding() { bid_ms } else { card_ms };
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
            let action = match (model, hybrid) {
                (Some(model), 0) if candidate_seat && policy_only => {
                    model.greedy(&game.features(), &legal)
                }
                (Some(model), 0) => {
                    let deadline = (simulations == 0).then(|| start + Duration::from_millis(ms));
                    let n = if game.bidding() {
                        4 * simulations
                    } else {
                        simulations
                    };
                    let choice = search::search(
                        &game,
                        &legal,
                        model,
                        &mut StdRng::seed_from_u64(decision_seed),
                        n,
                        deadline,
                        Exploration::Off,
                    )?;
                    visits[p] += u64::from(choice.visits);
                    legal[choice.best]
                }
                (model, _) => {
                    let (cards, bids) = if candidate_seat {
                        (card_ms, bid_ms)
                    } else {
                        reference_clock.unwrap_or((card_ms, bid_ms))
                    };
                    let incumbent = hybrid >= 3;
                    work[p].auction.prune = hybrid == 4;
                    let use_screen = game.phase == game::Phase::Play
                        && (incumbent
                            || (hybrid != 0 && legal.len() >= 4 && game.records.len() < 36));
                    let choice = if use_screen {
                        let mut run = || {
                            if incumbent {
                                return incumbent::choose(
                                    &game,
                                    &legal,
                                    cards,
                                    decision_seed,
                                    &mut work[p],
                                );
                            }
                            race::choose(
                                &game,
                                model.ok_or("missing screening model")?,
                                &legal,
                                cards,
                                decision_seed,
                                &mut work[p],
                                hybrid == 2,
                            )
                        };
                        match run() {
                            Err(e) if e == "card budget expired before a complete comparison" => {
                                run()?
                            }
                            result => result?,
                        }
                    } else {
                        baseline::choose(
                            &game,
                            if game.bidding() { bids } else { cards },
                            decision_seed,
                            &mut work[p],
                        )?
                    };
                    if game.phase != game::Phase::Exchange {
                        let count = crate::budget::last_tree_visits();
                        visits[p] += count;
                        if game.phase == game::Phase::Play {
                            work[p].plays += 1;
                            work[p].play_visits += count;
                            work[p].play_us += start.elapsed().as_micros() as u64;
                        } else {
                            work[p].bids += 1;
                            work[p].bid_us += start.elapsed().as_micros() as u64;
                            work[p].bid_visits += count;
                        }
                    }
                    choice
                }
            };
            seconds[p] += start.elapsed().as_secs_f64();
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
