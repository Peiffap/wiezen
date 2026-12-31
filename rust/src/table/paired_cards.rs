//! Offline evaluation of frozen card choices. See docs/EVALUATION.md.
use super::{
    baseline,
    game::{Game, Phase},
    ordered_fixtures::fixed,
    player::Policy,
    positions,
};
use crate::{budget, Belief};
use rand::{rngs::StdRng, RngExt, SeedableRng};
use rayon::prelude::*;
use std::collections::{HashMap, HashSet};

const PILOT: usize = 16;
const NORMAL: usize = 64;
const EXTRA: usize = 256;

// Same root alias draw and a common key per subsequent physical turn, even
// if a forced reply on one path would otherwise shift the stream.
pub(super) fn finish(mut g: Game, action: usize, seed: u64) -> Result<(i32, u64), String> {
    let actor = g.position().next as usize;
    let mut rng = StdRng::seed_from_u64(seed);
    let mut work = Policy::RustA.work();
    let mut visits = 0;
    let mut root = Some(action);
    while g.phase == Phase::Play {
        let key = rng.random();
        let menu = g.legal();
        let pick = if let Some(id) = root.take() {
            id
        } else if let [only] = menu.as_slice() {
            *only
        } else {
            let id = fixed(&g, key, 8, &mut work)?;
            visits += budget::last_tree_visits();
            id
        };
        g.step(Policy::RustA.execute(&g, &menu, pick, key))?;
    }
    Ok((g.scores()?[actor] as i32, visits))
}

#[derive(Default, Debug, PartialEq)]
struct Gap {
    sum: i64,
    weighted: f64,
    squares: f64,
}

impl Gap {
    fn add(&mut self, delta: i32, weight: f64) {
        self.sum += i64::from(delta);
        let x = f64::from(delta) * weight;
        self.weighted += x;
        self.squares += x * x;
    }
    // Screen for a noisy sign, using the paired weighted numerator only.
    // Never use the pilot as part of the final estimate or its interval.
    fn uncertain(&self) -> bool {
        let n = PILOT as f64;
        let s2 = self.weighted.powi(2);
        s2 <= 4. * (n * self.squares - s2) / (n - 1.)
    }
}

#[derive(Debug, Default, PartialEq)]
struct Sample {
    draws: usize,
    distinct: usize,
    visits: u64,
    mass: f64,
    mass2: f64,
    gaps: Vec<Gap>,
}
impl Sample {
    fn effective(&self) -> f64 {
        if self.draws == 0 {
            0.
        } else {
            self.mass.powi(2) / self.mass2
        }
    }
    fn estimates(&self) -> impl Iterator<Item = (f64, f64)> + '_ {
        self.gaps.iter().map(|g| {
            if self.draws == 0 {
                (0., 0.)
            } else {
                (g.weighted / self.mass, g.sum as f64 / self.draws as f64)
            }
        })
    }
}

fn evaluate(g: &Game, actions: &[usize], seed: u64) -> Result<Sample, String> {
    if g.phase != Phase::Play
        || !(2..=13).contains(&actions.len())
        || !actions.iter().all(|id| g.legal().contains(id))
    {
        return Err("expected two or more legal card choices".into());
    }
    // The existing pairwise model uses other seats' bids and plays. It is
    // independent of both uniform and ordered-auction search rankings.
    let mut belief = Belief::default();
    baseline::observe_play(g, g.position().spec, &mut belief)?;
    evaluate_with(g, actions, seed, &belief)
}

pub(super) fn matched(
    g: &Game,
    actions: &[usize; 3],
    seed: u64,
    belief: &Belief,
) -> Result<String, String> {
    if g.phase != Phase::Play || actions.iter().any(|a| !g.legal().contains(a)) {
        return Err("illegal card".into());
    }
    let s = evaluate_with(g, actions, seed, belief)?;
    let mut row = format!("{} {}", s.draws, s.effective());
    for (weighted, uniform) in s.estimates() {
        row += &format!(" {weighted} {uniform}");
    }
    Ok(row)
}

fn evaluate_with(
    g: &Game,
    actions: &[usize],
    seed: u64,
    belief: &Belief,
) -> Result<Sample, String> {
    compare_actions(g, actions, seed, belief, None)
}

pub(super) fn screen(
    g: &Game,
    actions: &[usize; 3],
    seed: u64,
    belief: &Belief,
) -> Result<[(f64, f64); 2], String> {
    let s = compare_actions(g, actions, seed, belief, Some(32))?;
    let mut scores = s.estimates();
    Ok([scores.next().unwrap(), scores.next().unwrap()])
}

fn compare_actions(
    g: &Game,
    actions: &[usize],
    seed: u64,
    belief: &Belief,
    fixed: Option<usize>,
) -> Result<Sample, String> {
    let empty = || Sample {
        gaps: (1..actions.len()).map(|_| Gap::default()).collect(),
        ..Default::default()
    };
    if actions.iter().all(|&id| id == actions[0]) {
        return Ok(empty());
    }
    let observer = g.position().next;
    let sampler = g.private_draws()?;
    let batch = |start: usize, n: usize| -> Result<Sample, String> {
        let mut sample = empty();
        let mut seen = HashSet::with_capacity(n);
        for i in start..start + n {
            let (layout, play) = budget::sweep_seeds(seed, i as u64);
            let hands = sampler.draw(&mut StdRng::seed_from_u64(layout))?;
            seen.insert(hands.map(|h| h.0));
            let w = belief.weight(&hands, observer);
            if !(w > 0. && w.is_finite()) {
                return Err("invalid replay weight".into());
            }
            sample.mass += w;
            sample.mass2 += w * w;
            let mut scores = HashMap::with_capacity(actions.len());
            for &id in actions {
                if let std::collections::hash_map::Entry::Vacant(slot) = scores.entry(id) {
                    let (score, visits) = finish(Game { hands, ..g.clone() }, id, play)?;
                    sample.visits += visits;
                    slot.insert(score);
                }
            }
            for (gap, id) in sample.gaps.iter_mut().zip(&actions[1..]) {
                gap.add(scores[id] - scores[&actions[0]], w);
            }
        }
        sample.draws = n;
        sample.distinct = seen.len();
        Ok(sample)
    };
    if let Some(n) = fixed {
        return batch(0, n);
    }
    let pilot = batch(0, PILOT)?;
    let more = pilot.effective() < PILOT as f64 / 2.
        || pilot
            .gaps
            .iter()
            .zip(&actions[1..])
            .any(|(gap, &id)| id != actions[0] && gap.uncertain());
    let mut result = batch(PILOT, if more { EXTRA } else { NORMAL })?;
    result.visits += pilot.visits;
    Ok(result)
}

// One input line per decision, in panel order. Do not silently drop bad
// records or let a truncated run look complete.
fn row(line: &str) -> Result<String, String> {
    let (keys, ids) = line.split_once('|').ok_or("missing choices")?;
    let mut fields = keys.split_whitespace();
    let mut key = || {
        fields
            .next()
            .and_then(|v| v.parse::<u64>().ok())
            .ok_or("missing key")
    };
    let (seed, stream) = (key()?, key()?);
    let fingerprint = fields.next().ok_or("missing fingerprint")?;
    let parse = |s: &str| s.parse::<usize>().map_err(|_| "invalid action");
    let path = fields.map(parse).collect::<Result<Vec<_>, _>>()?;
    let ids = ids
        .split_whitespace()
        .map(parse)
        .collect::<Result<Vec<_>, _>>()?;
    let g = positions::replay(seed, &path)?;
    if positions::fingerprint(&g) != fingerprint {
        return Err("wrong actor view".into());
    }
    let sample = evaluate(&g, &ids, stream)?;
    let mut result = format!(
        "{seed} {stream} {fingerprint} {} {} {} {}",
        sample.draws,
        sample.distinct,
        sample.effective(),
        sample.visits
    );
    for (weighted, uniform) in sample.estimates() {
        result += &format!(" {weighted} {uniform}");
    }
    Ok(result)
}

#[test]
#[ignore = "frozen benchmark choices only"]
fn rescore() -> Result<(), Box<dyn std::error::Error>> {
    let text = std::fs::read_to_string(std::env::var("WIEZEN_PAIRED_CARDS")?)?;
    let lines: Vec<_> = text.lines().collect();
    assert!(!lines.is_empty());
    let mut streams = HashSet::new();
    for line in &lines {
        let stream = line
            .split_whitespace()
            .nth(1)
            .ok_or("missing stream")?
            .parse::<u64>()?;
        assert!(streams.insert(stream), "repeated evaluation stream");
    }
    for chunk in lines.chunks(24) {
        let rows = chunk
            .par_iter()
            .map(|s| row(s))
            .collect::<Result<Vec<_>, _>>()?;
        for result in rows {
            println!("paired {result}");
        }
    }
    println!("complete {}", lines.len());
    Ok(())
}

#[test]
fn paired_scores_depend_only_on_the_view() {
    for seed in 0..100 {
        let mut path = vec![53, 54, 52, 52];
        let Ok(mut g) = positions::replay(seed, &path) else {
            continue;
        };
        while g.records.len() < 44 {
            let id = g.legal()[0];
            path.push(id);
            g.step(id).unwrap();
        }
        let choices = baseline::card_choices(&g, false).kept;
        if choices.len() < 2 {
            continue;
        }
        let other = g.sample(&mut StdRng::seed_from_u64(51)).unwrap();
        if other.hands == g.hands {
            continue;
        }
        let mut ids = choices.cards().map(|c| c.index() as usize);
        let (a, b) = (ids.next().unwrap(), ids.next().unwrap());
        let same = evaluate(&g, &[a, a], 89).unwrap();
        assert_eq!((same.draws, same.visits), (0, 0));
        assert_eq!(same.estimates().next(), Some((0., 0.)));
        assert!(evaluate(&g, &[999, 999], 89).is_err());
        let s = evaluate(&g, &[a, b, a], 89).unwrap();
        assert!(matches!(s.draws, NORMAL | EXTRA));
        assert!(s.distinct > 1 && s.effective() > 0.);
        assert_eq!(s.estimates().nth(1), Some((0., 0.)));
        assert_eq!(s, evaluate(&other, &[a, b, a], 89).unwrap());
        let (x, y) = s.estimates().next().unwrap();
        assert_eq!(
            evaluate(&g, &[b, a], 89).unwrap().estimates().next(),
            Some((-x, -y))
        );
        let prefix = path
            .iter()
            .map(usize::to_string)
            .collect::<Vec<_>>()
            .join(" ");
        let line = format!(
            "{seed} 89 {} {prefix} | {a} {a}",
            positions::fingerprint(&g)
        );
        assert!(row(&line).unwrap().ends_with(" 0 0 0 0 0 0"));
        assert!(row(&line.replace(&positions::fingerprint(&g), "wrong")).is_err());
        return;
    }
    panic!("no ambiguous late fixture");
}

#[test]
fn evidence_can_reverse_a_uniform_gap() {
    let mut gap = Gap::default();
    assert!(gap.uncertain());
    gap.add(-2, 1.);
    gap.add(1, 5.);
    let s = Sample {
        gaps: vec![gap],
        draws: 2,
        mass: 6.,
        mass2: 26.,
        ..Default::default()
    };
    assert_eq!(s.estimates().next(), Some((0.5, -0.5)));
    let mut clear = Gap::default();
    for _ in 0..PILOT {
        clear.add(1, 1.);
    }
    assert!(!clear.uncertain());
}
