//! Shared search, practice table and PyTorch self-play environment.
mod baseline;
mod benchmark;
mod curriculum;
mod game;
mod network;
mod positions;
mod practice;
mod search;

use baseline::Work;
use game::{Game, Phase};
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

// The numeric mode is part of the Python interface. Retired IDs stay invalid.
enum Policy {
    RustA,
    ContractRanks,
    Inference,
    Uniform,
    Neural(Net),
}

impl Policy {
    fn duel(mode: u8, weights: Option<Weights>) -> Result<Self, String> {
        match (mode, weights) {
            (0, Some(w)) => Net::new(w).map(Self::Neural),
            (0, None) => Ok(Self::RustA),
            (5, None) => Ok(Self::ContractRanks),
            (6, None) => Ok(Self::Inference),
            (7, None) => Ok(Self::Uniform),
            _ => Err("invalid engine mode or weights".into()),
        }
    }

    fn named(engine: &str) -> Result<Self, String> {
        match engine {
            "rust_a" => Ok(Self::RustA),
            "contract_ranks" => Ok(Self::ContractRanks),
            "inference" => Ok(Self::Inference),
            "uniform" => Ok(Self::Uniform),
            _ => Err("unknown Rust player".into()),
        }
    }

    fn work(&self) -> Work {
        Work {
            contract_ranks: matches!(self, Self::ContractRanks),
            inference: matches!(self, Self::Inference),
            uniform: matches!(self, Self::Uniform),
            ..Default::default()
        }
    }
}

type Clock = (u64, u64);
fn valid_clock((cards, bids): Clock) -> bool {
    (1..=30_000).contains(&cards) && (1..=120_000).contains(&bids)
}

struct Player {
    policy: Policy,
    clock: Clock,
    simulations: u32,
}

impl Player {
    fn timed(policy: Policy, clock: Clock) -> Self {
        Self {
            policy,
            clock,
            simulations: 0,
        }
    }

    /// The tournament and human practice opponents use the same search.
    fn choose(
        &self,
        game: &Game,
        legal: &[usize],
        seed: u64,
        work: &mut Work,
    ) -> Result<(usize, u64), String> {
        let start = Instant::now();
        let ms = if game.bidding() {
            self.clock.1
        } else {
            self.clock.0
        };
        if let Policy::Neural(model) = &self.policy {
            let deadline = (self.simulations == 0).then(|| start + Duration::from_millis(ms));
            let n = if game.bidding() {
                4 * self.simulations
            } else {
                self.simulations
            };
            let choice = search::search(
                game,
                legal,
                model,
                &mut StdRng::seed_from_u64(seed),
                n,
                deadline,
                Exploration::Off,
            )?;
            work.estimate = Some(choice.expected_points);
            return Ok((legal[choice.best], choice.visits.into()));
        }
        let action = baseline::choose(game, ms, seed, work)?;
        if game.phase == Phase::Exchange {
            return Ok((action, 0));
        }
        let count = crate::budget::last_tree_visits();
        let micros = start.elapsed().as_micros() as u64;
        if game.bidding() {
            work.bids += 1;
            work.bid_visits += count;
            work.bid_us += micros;
        } else {
            work.plays += 1;
            work.play_visits += count;
            work.play_us += micros;
        }
        Ok((action, count))
    }
}

type Counters = std::collections::BTreeMap<&'static str, u64>;
fn counters(w: Work) -> Counters {
    Counters::from([
        ("bids", w.bids),
        ("bid_us", w.bid_us),
        ("bid_visits", w.bid_visits),
        ("bid_draws", w.auction.draws),
        ("bid_confirmations", w.auction.confirmations),
        ("bid_full", w.auction.full),
        ("plays", w.plays),
        ("play_visits", w.play_visits),
        ("play_us", w.play_us),
        ("draws", w.draws),
        ("grouped_cards", w.grouped_cards),
        ("full", w.full),
        ("eliminated", w.eliminated),
    ])
}

// Actor, action, legal count, microseconds, visits, personal points,
// phase and probability of positive settlement. Forced moves have no forecast.
type Decision = (
    u8,
    usize,
    usize,
    u64,
    u64,
    Option<f64>,
    &'static str,
    Option<f64>,
);
type RecordedMatch = (Match, [Counters; 4], Vec<Decision>);

fn play_match(seed: u64, players: [&Player; 4], logging: bool) -> Result<RecordedMatch, String> {
    let mut work = players.map(|p| p.policy.work());
    let mut game = Game::deal(seed);
    let mut streams = StdRng::seed_from_u64(seed ^ 0x9d8f8c7c40e);
    let mut visits = [0; 4];
    let mut seconds = [0.; 4];
    let mut history = Vec::new();
    while let Some(actor) = game.actor() {
        let p = actor as usize;
        let legal = game.legal();
        let w = &mut work[p];
        w.estimate = None;
        w.positive = None;
        let (action, count, elapsed) = if let [only] = legal.as_slice() {
            (*only, 0, Duration::ZERO)
        } else {
            let start = Instant::now();
            let (action, count) = players[p].choose(&game, &legal, streams.gen(), w)?;
            (action, count, start.elapsed())
        };
        visits[p] += count;
        seconds[p] += elapsed.as_secs_f64();
        if logging {
            let phase = match game.phase {
                Phase::Auction => "auction",
                Phase::Alone => "alone",
                Phase::Exchange => "exchange",
                Phase::Play => "play",
                Phase::Done => unreachable!("no actor after settlement"),
            };
            history.push((
                actor,
                action,
                legal.len(),
                elapsed.as_micros() as u64,
                count,
                w.estimate,
                phase,
                w.positive,
            ));
        }
        game.step(action)?;
    }
    Ok((
        (game.contract(), game.scores()?, visits, seconds),
        work.map(counters),
        history,
    ))
}

fn clock_players(clocks: Vec<Clock>) -> Result<[Player; 4], &'static str> {
    let clocks: [Clock; 4] = clocks.try_into().map_err(|_| "expected four seat clocks")?;
    if !clocks.into_iter().all(valid_clock) {
        return Err("invalid card or bid clock");
    }
    Ok(clocks.map(|clock| Player::timed(Policy::RustA, clock)))
}

#[pyfunction]
fn four_clock_match(py: Python<'_>, seed: u64, clocks: Vec<Clock>) -> PyResult<RecordedMatch> {
    let players = clock_players(clocks).map_err(PyValueError::new_err)?;
    py.allow_threads(|| play_match(seed, std::array::from_fn(|p| &players[p]), true))
        .map_err(PyValueError::new_err)
}

#[pyfunction]
#[pyo3(signature=(candidate,reference,seed,mask,card_ms,bid_ms,simulations,reference_clock,mode,reference_mode,trace=None))]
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
    reference_clock: Option<Clock>,
    mode: u8,
    reference_mode: u8,
    trace: Option<&Bound<'_, pyo3::types::PyList>>,
) -> PyResult<(Match, [Counters; 4])> {
    let candidate = Policy::duel(mode, candidate).map_err(PyValueError::new_err)?;
    let reference = Policy::duel(reference_mode, reference).map_err(PyValueError::new_err)?;
    let neural = matches!(candidate, Policy::Neural(_));
    let neural_reference = matches!(reference, Policy::Neural(_));
    if simulations != 0 && !(neural && neural_reference) {
        return Err(PyValueError::new_err(
            "fixed simulations require neural players",
        ));
    }
    if reference_clock.is_some_and(|clock| neural_reference || !valid_clock(clock)) {
        return Err(PyValueError::new_err(
            "reference clock requires a timed live opponent",
        ));
    }
    let clock = (card_ms, bid_ms);
    if mask >= 16
        || mask.count_ones() != 2
        || simulations > 1_000_000
        || (simulations == 0 && !valid_clock(clock))
    {
        return Err(PyValueError::new_err("invalid seats or clocks for match"));
    }
    let candidate = Player {
        policy: candidate,
        clock,
        simulations,
    };
    let reference = Player {
        policy: reference,
        clock: reference_clock.unwrap_or(clock),
        simulations,
    };
    let players = std::array::from_fn(|p| {
        if mask & (1 << p) != 0 {
            &candidate
        } else {
            &reference
        }
    });
    let logging = trace.is_some();
    let (result, work, history) = py
        .allow_threads(|| play_match(seed, players, logging))
        .map_err(PyValueError::new_err)?;
    if let Some(log) = trace {
        for (seat, action, legal, us, visits, estimate, _, _) in history {
            log.append((seat, action, legal, us, visits, estimate))?;
        }
    }
    Ok((result, work))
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
    let mut work = Work::default();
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
    m.add_function(wrap_pyfunction!(rl_training_outcomes, m)?)?;
    m.add_function(wrap_pyfunction!(four_clock_match, m)?)?;
    m.add_function(wrap_pyfunction!(rl_duel, m)?)?;
    m.add_function(wrap_pyfunction!(rl_predict, m)?)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn pass_weights() -> Weights {
        let mut logits = vec![0.; ACTIONS + 1];
        logits[52] = 100.;
        (vec![0.; 1024], vec![0.], vec![0.; ACTIONS + 1], logits)
    }

    #[test]
    fn modes_do_not_silently_change_engines() {
        for id in 0..=u8::MAX {
            assert_eq!(Policy::duel(id, None).is_ok(), matches!(id, 0 | 5..=7));
            assert_eq!(Policy::duel(id, Some(pass_weights())).is_ok(), id == 0);
        }
        assert!(Policy::named("stratified").is_err());
    }

    #[test]
    fn clock_match_requires_four_valid_seat_clocks() {
        let clocks = [(1, 1), (250, 4000), (500, 7500), (30_000, 120_000)];
        let players = clock_players(clocks.to_vec()).unwrap();
        assert!(players.iter().all(|p| matches!(p.policy, Policy::RustA)));
        assert_eq!(players.map(|p| p.clock), clocks);
        for n in [0, 3, 5] {
            assert!(clock_players(vec![(100, 1500); n]).is_err());
        }
        for bad in [(0, 1000), (1, 0), (30_001, 1), (1, 120_001)] {
            let mut invalid = clocks;
            invalid[2] = bad;
            assert!(clock_players(invalid.to_vec()).is_err());
        }
    }

    #[test]
    fn shared_driver_records_forced_plays_without_stale_estimates() {
        let seed = (0..)
            .find(|&s| Game::deal(s).declaration.is_some())
            .unwrap();
        let player = Player {
            policy: Policy::duel(0, Some(pass_weights())).unwrap(),
            clock: (0, 0),
            simulations: 1,
        };
        let ((name, scores, visits, _), _, trace) = play_match(seed, [&player; 4], true).unwrap();
        let mut replay = Game::deal(seed);
        let mut counted = [0; 4];
        assert_eq!(trace.len(), 4 + 52);
        assert_eq!(trace[4].2, 1);
        for (seat, action, legal, micros, count, estimate, phase, positive) in trace {
            assert_eq!(replay.actor(), Some(seat));
            assert_eq!(replay.legal().len(), legal);
            assert_eq!(phase, if replay.bidding() { "auction" } else { "play" });
            if legal == 1 {
                assert_eq!((micros, count, estimate, positive), (0, 0, None, None));
            } else {
                assert!(estimate.is_some());
                assert_eq!(count, if replay.bidding() { 4 } else { 1 });
            }
            counted[seat as usize] += count;
            replay.step(action).unwrap();
        }
        assert_eq!(visits, counted);
        assert_eq!(name, replay.contract());
        assert_eq!(scores, replay.scores().unwrap());
    }
}
