//! One match driver for four-clock tournaments and duplicate duels.
use super::{
    baseline::Work,
    game::{Game, Phase},
    neural::Weights,
    player::{valid_clock, Clock, Player, Policy},
};
use pyo3::{exceptions::PyValueError, prelude::*};
use rand::RngExt;
use std::time::{Duration, Instant};

#[cfg(test)]
mod crossplay;
#[cfg(test)]
mod fixed;

type Match = (&'static str, [f32; 4], [u64; 4], [f64; 4]);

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

fn paid_keys(seed: u64) -> impl FnMut() -> u64 {
    let mut rng = super::table_rng(seed);
    move || rng.random()
}

fn play_deal(seed: u64, players: [&Player; 4], logging: bool) -> Result<RecordedMatch, String> {
    let mut history = Vec::new();
    let (result, work) = play_match(
        Game::deal(seed),
        seed,
        players,
        logging.then_some(&mut history),
        Player::choose,
    )?;
    Ok((result, work, history))
}

// Caller-owned history keeps completed turns available if a paid call stops.
fn play_match(
    mut game: Game,
    seed: u64,
    players: [&Player; 4],
    mut history: Option<&mut Vec<Decision>>,
    mut choose: impl FnMut(&Player, &Game, &[usize], u64, &mut Work) -> Result<(usize, u64), String>,
) -> Result<(Match, [Counters; 4]), String> {
    let mut work = players.map(|p| p.policy.work());
    let mut next_key = paid_keys(seed);
    let mut visits = [0; 4];
    let mut seconds = [0.; 4];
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
            let (action, count) = choose(players[p], &game, &legal, next_key(), w)?;
            (action, count, start.elapsed())
        };
        visits[p] += count;
        seconds[p] += elapsed.as_secs_f64();
        if let Some(history) = history.as_deref_mut() {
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
    ))
}

fn valid_mask(mask: u8) -> bool {
    mask < 16 && mask.count_ones() == 2
}

fn seats<'a>(mask: u8, candidate: &'a Player, reference: &'a Player) -> [&'a Player; 4] {
    std::array::from_fn(|p| {
        if mask & (1 << p) != 0 {
            candidate
        } else {
            reference
        }
    })
}

fn clock_players(clocks: Vec<Clock>) -> Result<[Player; 4], &'static str> {
    let clocks: [Clock; 4] = clocks.try_into().map_err(|_| "expected four seat clocks")?;
    if !clocks.into_iter().all(valid_clock) {
        return Err("invalid card or bid clock");
    }
    Ok(clocks.map(|clock| Player::timed(Policy::RustA, clock)))
}

#[pyfunction]
pub(super) fn four_clock_match(
    py: Python<'_>,
    seed: u64,
    clocks: Vec<Clock>,
) -> PyResult<RecordedMatch> {
    let players = clock_players(clocks).map_err(PyValueError::new_err)?;
    py.detach(|| play_deal(seed, std::array::from_fn(|p| &players[p]), true))
        .map_err(PyValueError::new_err)
}

#[pyfunction]
#[pyo3(signature=(candidate,reference,seed,mask,card_ms,bid_ms,simulations,reference_clock,mode,reference_mode,trace=None,*,trace_version=1))]
#[allow(clippy::too_many_arguments)]
pub(super) fn rl_duel(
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
    trace_version: u8,
) -> PyResult<(Match, [Counters; 4])> {
    if !matches!(trace_version, 1 | 2) {
        return Err(PyValueError::new_err("unsupported duel trace version"));
    }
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
    if !valid_mask(mask) || simulations > 1_000_000 || (simulations == 0 && !valid_clock(clock)) {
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
    let players = seats(mask, &candidate, &reference);
    let logging = trace.is_some();
    let (result, work, history) = py
        .detach(|| play_deal(seed, players, logging))
        .map_err(PyValueError::new_err)?;
    if let Some(log) = trace {
        for decision in history {
            if trace_version == 2 {
                log.append(decision)?;
            } else {
                let (seat, action, legal, us, visits, estimate, _, _) = decision;
                log.append((seat, action, legal, us, visits, estimate))?;
            }
        }
    }
    Ok((result, work))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::table::game::ACTIONS;

    fn pass_weights() -> Weights {
        let mut logits = vec![0.; ACTIONS + 1];
        logits[52] = 100.;
        (vec![0.; 1024], vec![0.], vec![0.; ACTIONS + 1], logits)
    }

    #[test]
    fn modes_do_not_silently_change_engines() {
        for id in 0..=u8::MAX {
            assert_eq!(Policy::duel(id, None).is_ok(), matches!(id, 0 | 5..=9));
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
        let ((name, scores, visits, _), _, trace) = play_deal(seed, [&player; 4], true).unwrap();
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
