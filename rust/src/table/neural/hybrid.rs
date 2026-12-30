//! Offline training only. Reconstruct synthetic engine games, or collect fresh
//! learner visits against the learner and frozen Rust A. No live table state.
use super::{search, Episode, Exploration, Game, SCALE};
use crate::table::{baseline, game::Phase, player::Policy};
use crate::{budget, BidAction, Card};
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
    Ok(rl_pool(
        predict,
        seed,
        learner,
        trials,
        train,
        std::array::from_fn(|_| "reference".to_owned()),
        false,
    )?
    .0)
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Style {
    Reference,
    Pass,
    Ask,
    Join,
    Raise,
    Ordered,
}

impl Style {
    fn parse(name: &str) -> PyResult<Self> {
        match name {
            "reference" => Ok(Self::Reference),
            "pass" => Ok(Self::Pass),
            "ask" => Ok(Self::Ask),
            "join" => Ok(Self::Join),
            "raise" => Ok(Self::Raise),
            "ordered" => Ok(Self::Ordered),
            _ => Err(PyValueError::new_err("unknown training style")),
        }
    }

    fn favors(self, b: BidAction) -> bool {
        match self {
            Self::Pass => b == BidAction::Pass,
            Self::Ask => b == BidAction::Vraag,
            Self::Join => b == BidAction::Meegaan,
            Self::Raise => matches!(
                b,
                BidAction::Piccolo
                    | BidAction::Abondance(_)
                    | BidAction::Miserie
                    | BidAction::MiserieOpTafel
                    | BidAction::Solo
                    | BidAction::SoloSlim
            ),
            _ => false,
        }
    }

    // Only the acting seat's own final comparisons can change a choice.
    // Preserve the best confirmed action if the preferred type is too costly.
    fn choose(self, ordinary: usize, capture: baseline::Capture) -> usize {
        let baseline::Capture::Bids(_, rows) = capture else {
            return ordinary;
        };
        let best = rows[0].stats.mean();
        rows.iter()
            .filter(|r| r.finalist == Some(true) && r.confirmed_count > 0)
            .find(|r| self.favors(r.bid.action) && best - r.stats.mean() <= 1.5)
            .map_or(ordinary, |r| super::super::game::bid_id(r.bid))
    }
}

// Per absolute seat: voluntary auction turns, deviations from Rust A,
// Vraag opportunities, asks, Meegaan opportunities and joins.
type Counts = [[u32; 6]; 4];
#[pyfunction]
#[pyo3(signature=(predict,seed,learner,trials,train,styles,*,strong=false))]
pub(super) fn rl_pool(
    predict: Bound<'_, PyAny>,
    seed: u64,
    learner: u8,
    trials: u32,
    train: bool,
    styles: [String; 4],
    strong: bool,
) -> PyResult<(Match, Counts)> {
    if !(1..=15).contains(&learner) || !(1..=256).contains(&trials) {
        return Err(PyValueError::new_err("invalid seats or trials"));
    }
    let mut pool = [Style::Reference; 4];
    for (item, name) in pool.iter_mut().zip(styles) {
        *item = Style::parse(&name)?;
        if train && *item == Style::Ordered {
            return Err(PyValueError::new_err("ordered is evaluation only"));
        }
    }
    collect(&Frozen(predict), seed, learner, trials, train, pool, strong)
        .map_err(PyValueError::new_err)
}

fn collect(
    net: &impl search::Predictor,
    seed: u64,
    learner: u8,
    trials: u32,
    train: bool,
    pool: [Style; 4],
    strong: bool,
) -> Result<(Match, Counts), String> {
    let mut counts = [[0; 6]; 4];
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
        let stats = &mut counts[p as usize];
        if game.phase == Phase::Auction {
            stats[0] += 1;
            stats[2] += u32::from(legal.contains(&53));
            stats[4] += u32::from(legal.contains(&54));
        }
        let action = if learner & (1 << p) == 0 {
            let mut plan = budget::Plan::timed(Instant::now(), 1, key);
            // Double only the Rust outer budget. Keep the learner and historical replay unchanged.
            let cards = if strong { 8 } else { 4 };
            plan.fixed = if game.bidding() { 4 * cards } else { cards };
            budget::reset_visits();
            let style = pool[p as usize];
            let policy = if style == Style::Ordered {
                Policy::named("ordered")?
            } else {
                Policy::RustA
            };
            let mut work = policy.work();
            if game.phase == Phase::Auction && !matches!(style, Style::Ordered | Style::Reference) {
                work.capture = baseline::Capture::Requested;
            }
            let ordinary = baseline::select(&game, plan, &mut work, None)?;
            visits += budget::last_tree_visits();
            let a = style.choose(ordinary, work.capture);
            stats[1] += u32::from(a != ordinary);
            policy.execute(&game, &legal, a, key)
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
        if game.phase == Phase::Auction {
            stats[3] += u32::from(action == 53);
            stats[5] += u32::from(action == 54);
        }
        game.step(action)?;
    }
    Ok((
        (
            targets(&game, records)?,
            game.scores()?,
            visits,
            simulations,
        ),
        counts,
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
