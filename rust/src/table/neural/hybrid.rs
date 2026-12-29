//! Offline training only. Reconstruct synthetic engine games, or collect fresh
//! learner visits against the learner and frozen Rust A. No live table state.
use super::{search, Episode, Exploration, Game, SCALE};
use crate::table::{baseline, game::Phase, player::Policy};
use crate::{budget, Card};
use pyo3::{exceptions::PyValueError, prelude::*};
use rand::{rngs::StdRng, RngExt, SeedableRng};
use std::time::Instant;

type Record = (Vec<usize>, Vec<usize>, Vec<f32>, u8);

fn targets(game: &Game, records: Vec<Record>) -> Result<Episode, String> {
    let points = game.scores()?;
    Ok((
        game.contract(),
        records
            .into_iter()
            .map(|(x, legal, pi, seat)| (x, legal, pi, points[seat as usize] / SCALE))
            .collect(),
    ))
}

// Don't teach the learner to prefer a random physical alias.
fn teacher(game: &Game, legal: &[usize], action: usize) -> Vec<f32> {
    if game.phase == Phase::Play {
        let group = baseline::card_choices(game, false).members(Card::from_index(action as u8));
        return legal
            .iter()
            .map(|&a| f32::from(group.contains(Card::from_index(a as u8))) / group.len() as f32)
            .collect();
    }
    legal.iter().map(|&a| f32::from(a == action)).collect()
}

fn replay(seed: u64, actions: &[usize], expected: [f32; 4]) -> Result<Episode, String> {
    let mut game = Game::deal(seed);
    let mut records = vec![];
    for &a in actions {
        let seat = game.actor().ok_or("trailing action")?;
        let legal = game.legal();
        if !legal.contains(&a) {
            return Err("illegal replay move".into());
        }
        if legal.len() > 1 {
            let pi = teacher(&game, &legal, a);
            records.push((game.features(), legal, pi, seat));
        }
        game.step(a)?;
    }
    if game.scores()? != expected {
        return Err("replay settlement mismatch".into());
    }
    targets(&game, records)
}

#[pyfunction]
pub(super) fn rl_replay(seed: u64, actions: Vec<usize>, expected: [f32; 4]) -> PyResult<Episode> {
    replay(seed, &actions, expected).map_err(PyValueError::new_err)
}

// A frozen evaluation callback may see only active features and the legal IDs.
// Keep the search, random streams, hidden draws and move selection in Rust.
struct Frozen<'py>(Bound<'py, PyAny>);
impl search::Predictor for Frozen<'_> {
    fn policy_value(&self, x: &[usize], legal: &[usize]) -> Result<(Vec<f32>, f32), String> {
        let (pi, v): (Vec<f32>, f32) = self
            .0
            .call1((x, legal))
            .and_then(|r| r.extract())
            .map_err(|e| e.to_string())?;
        if pi.len() != legal.len()
            || !v.is_finite()
            || pi.iter().any(|&p| !p.is_finite() || p < 0.)
            || (pi.iter().sum::<f32>() - 1.).abs() > 1e-4
        {
            return Err("invalid policy or value".into());
        }
        Ok((pi, v))
    }
}

type Match = (Episode, [f32; 4], u64, u64);
#[pyfunction]
pub(super) fn rl_hybrid(
    predict: Bound<'_, PyAny>,
    seed: u64,
    learner: u8,
    trials: u32,
    train: bool,
) -> PyResult<Match> {
    if !(1..=15).contains(&learner) || !(1..=256).contains(&trials) {
        return Err(PyValueError::new_err("invalid seats or trials"));
    }
    collect(&Frozen(predict), seed, learner, trials, train).map_err(PyValueError::new_err)
}

fn collect(
    net: &impl search::Predictor,
    seed: u64,
    learner: u8,
    trials: u32,
    train: bool,
) -> Result<Match, String> {
    let mut game = Game::deal(seed);
    let mut rng = super::super::table_rng(seed);
    let mut records = vec![];
    let mut visits = 0;
    let mut simulations = 0;
    while let Some(p) = game.actor() {
        let legal = game.legal();
        if let [a] = legal.as_slice() {
            game.step(*a)?;
            continue;
        }
        let key = rng.random();
        let action = if learner & (1 << p) == 0 {
            let mut plan = budget::Plan::timed(Instant::now(), 1, key);
            plan.fixed = if game.bidding() { 16 } else { 4 };
            budget::reset_visits();
            let a = baseline::select(&game, plan, &mut Policy::RustA.work(), None)?;
            visits += budget::last_tree_visits();
            Policy::RustA.execute(&game, &legal, a, key)
        } else {
            let mut local = StdRng::seed_from_u64(key);
            let mode = if train {
                Exploration::Standard
            } else {
                Exploration::Off
            };
            let n = if game.bidding() { 4 * trials } else { trials };
            let d = search::search(&game, &legal, net, (&mut local, key), n, None, mode)?;
            simulations += u64::from(d.visits);
            let pick = if !train {
                d.best
            } else if game.bidding() {
                search::draw_squared(&d.policy, &mut local)
            } else {
                search::draw(&d.policy, &mut local)
            };
            let a = d.execute(&legal, pick, key);
            if train {
                let pi = d.target(legal.len());
                records.push((game.features(), legal, pi, p));
            }
            a
        };
        game.step(action)?;
    }
    Ok((
        targets(&game, records)?,
        game.scores()?,
        visits,
        simulations,
    ))
}

#[test]
fn replay_requires_complete_legal_history_and_exact_settlement() {
    let seed = (0..100)
        .find(|&s| Game::deal(s).declaration.is_none())
        .unwrap();
    let pass = [52; 4];
    assert!(replay(seed, &pass[..3], [0.; 4]).is_err());
    assert!(replay(seed, &[99], [0.; 4]).is_err());
    assert!(replay(seed, &pass, [1.; 4]).is_err());
    let (_, rows) = replay(seed, &pass, [0.; 4]).unwrap();
    assert_eq!(rows.len(), 4);
    assert_eq!(rows[0].0, Game::deal(seed).features());
    assert!(rows.iter().all(|r| r.2.iter().sum::<f32>() == 1.));
}
