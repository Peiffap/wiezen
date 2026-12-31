//! Private card decisions following current-reference auctions. Offline only.
use super::{
    baseline::{self, Inference},
    game::{Game, Phase, ACCEPT},
    player::Policy,
    positions,
};
use crate::{
    budget::{self, Plan},
    ordered, ContractKind, DealSampler,
};
use rand::{rngs::StdRng, RngExt, SeedableRng};
use rayon::prelude::*;
use std::time::Instant;

const N: usize = 4096;
const FIX: usize = 32;
const BASE: u64 = 0xec18_0000_0000_0000;
// These are legal mechanics controls, never evidence of natural bidding.
const SCRIPTS: &[&[usize]] = &[
    &[53],
    &[53, 54],
    &[],
    &[],
    &[55],
    &[72],
    &[73],
    &[56],
    &[60],
    &[64],
    &[68],
    &[74],
    &[79],
    &[53, 54, 55, 55],
    &[72, 72],
    &[73, 73],
    &[53, 55, 60],
];
const TOTAL: usize = N + 24 * SCRIPTS.len();

fn step(g: &mut Game, key: u64, n: usize) -> Result<usize, String> {
    let p = Policy::RustA;
    let id = super::ordered_fixtures::fixed(g, key, n as u64, &mut p.work())?;
    let action = p.execute(g, &g.legal(), id, key);
    g.step(action)?;
    Ok(action)
}

fn script(index: usize) -> usize {
    (index - N) / 24
}

fn start(index: usize) -> (u64, Game) {
    let key = BASE + (index as u64) * 65536;
    for seed in key..key + 65536 {
        let g = Game::deal(seed);
        if index < N
            || match script(index) {
                2 => g.declaration.is_some_and(|x| x.0 == "Troel"),
                3 => g.declaration.is_some_and(|x| x.0 == "Troela"),
                _ => g.declaration.is_none(),
            }
        {
            return (seed, g);
        }
    }
    panic!("no compatible fixture")
}

fn make(i: usize) -> Result<String, String> {
    let (seed, mut g) = start(i);
    let mut rng = StdRng::seed_from_u64(seed ^ 0x97be_c3da_0246_83ef);
    let mut path = vec![];
    let stage = i % 3;
    loop {
        let id = match g.phase {
            Phase::Done => {
                return Ok(match g.spec {
                    Some(s) => format!(
                        "settled {i} {seed} {:?} {stage} {}",
                        s.kind,
                        path.iter()
                            .map(usize::to_string)
                            .collect::<Vec<_>>()
                            .join(" ")
                    ),
                    None => format!("redeal {i} {seed} {stage}"),
                })
            }
            Phase::Play
                if g.records.len() >= stage * 16
                    && baseline::card_choices(&g, false).kept.len() > 1 =>
            {
                break
            }
            Phase::Auction | Phase::Alone if i >= N => {
                let id = if g.phase == Phase::Alone {
                    ACCEPT
                } else {
                    *SCRIPTS[script(i)].get(path.len()).unwrap_or(&52)
                };
                g.step(id)?;
                id
            }
            _ => {
                let sweeps = if g.bidding() { 16 } else { 4 };
                step(&mut g, rng.random(), sweeps)?
            }
        };
        path.push(id);
    }
    let ids = path
        .iter()
        .map(usize::to_string)
        .collect::<Vec<_>>()
        .join(" ");
    let fp = positions::fingerprint(&g);
    assert_eq!(fp, positions::fingerprint(&positions::replay(seed, &path)?));
    Ok(format!("case {i} {seed} {fp} {ids}"))
}

fn read(line: &str) -> Result<(usize, Game), String> {
    let mut f = line.split_whitespace();
    assert_eq!(f.next(), Some("case"));
    let i: usize = f.next().unwrap().parse().unwrap();
    let seed = f.next().unwrap().parse().unwrap();
    let fp = f.next().unwrap();
    let path = f.map(|s| s.parse().unwrap()).collect::<Vec<_>>();
    let g = positions::replay(seed, &path)?;
    assert_eq!(fp, positions::fingerprint(&g));
    assert_eq!(g.phase, Phase::Play);
    assert!(baseline::card_choices(&g, false).kept.len() > 1);
    Ok((i, g))
}

fn arm(weighted: bool) -> Policy {
    if weighted {
        Policy::Inference(Inference::Ordered)
    } else {
        Policy::RustA
    }
}

fn events(g: &Game) -> usize {
    let a = g.actor().unwrap();
    let s = g.spec.unwrap();
    g.bids.iter().filter(|(p, _)| *p != a).count()
        + usize::from(s.kind == ContractKind::VraagAlone && s.declarer.0 != a)
}

fn bank(g: &Game) -> Result<DealSampler, String> {
    let actor = g.actor().unwrap() as usize;
    let mut known = g.public;
    known[actor] = g.hands[actor];
    DealSampler::with_exchange(
        known,
        &g.records,
        g.voids,
        g.declaration,
        baseline::evidence(g).opening,
        true,
        g.exchange,
    )
}

// Recover the exact outer layouts from the search's sweep stream. Compare
// multiclass owner Brier loss over remaining non-observer, nonpublic cards.
fn losses(g: &Game, key: u64, weights: &[f64]) -> Result<[f64; 2], String> {
    let sampler = bank(g)?;
    let observer = g.actor().unwrap() as usize;
    let mut mass = [[[0.; 52]; 4]; 2];
    for (i, &w) in weights.iter().enumerate() {
        let (seed, _) = budget::sweep_seeds(key, i as u64);
        let sample = sampler.draw(&mut StdRng::seed_from_u64(seed))?;
        for (p, h) in sample.iter().enumerate() {
            for card in h.cards() {
                mass[0][p][card.index() as usize] += 1.;
                mass[1][p][card.index() as usize] += w;
            }
        }
    }
    let totals = [weights.len() as f64, weights.iter().sum()];
    let mut n = 0.;
    let mut loss = [0.; 2];
    for (p, h) in g.hands.iter().enumerate() {
        if p == observer {
            continue;
        }
        for card in h.cards() {
            let c = card.index() as usize;
            if g.public[p].0 & (1 << c) != 0 {
                continue;
            }
            n += 1.;
            for k in 0..2 {
                for (j, seat) in mass[k].iter().enumerate() {
                    loss[k] += (seat[c] / totals[k] - f64::from(j == p)).powi(2);
                }
            }
        }
    }
    if n > 0. {
        for x in &mut loss {
            *x /= n;
        }
    }
    Ok([n, loss[1] - loss[0]])
}

#[derive(Default)]
struct Choice {
    id: usize,
    draws: u64,
    visits: u64,
    us: u128,
    miss: bool,
}

fn choose(g: &Game, key: u64, ms: u64, weighted: bool) -> Result<Choice, String> {
    let mut work = arm(weighted).work();
    let start = Instant::now();
    let mut plan = Plan::timed(start, ms.max(1), key);
    if ms == 0 {
        plan.fixed = FIX;
        plan.review = true;
    }
    let result = baseline::select(g, plan, &mut work, None);
    let us = start.elapsed().as_micros();
    let (id, miss) = match result {
        Ok(id) => (id, false),
        Err(e) if ms > 0 && e == "card budget expired before a complete comparison" => (
            baseline::card_choices(g, false)
                .kept
                .cards()
                .next()
                .unwrap()
                .index() as usize,
            true,
        ),
        Err(e) => return Err(e),
    };
    assert!(g.legal().contains(&id));
    Ok(Choice {
        id,
        draws: work.draws,
        visits: budget::last_tree_visits(),
        us,
        miss,
    })
}

fn payoff(mut g: Game, id: usize, seed: u64) -> Result<i32, String> {
    let seat = g.actor().unwrap() as usize;
    let mut rng = StdRng::seed_from_u64(seed);
    g.step(Policy::RustA.execute(&g, &g.legal(), id, rng.random()))?;
    while g.phase == Phase::Play {
        step(&mut g, rng.random(), 8)?;
    }
    Ok(g.scores()?[seat] as i32)
}

fn compare(i: usize, g: &Game, ms: u64) -> Result<String, String> {
    let key = (BASE + i as u64) ^ 0x863a_7b49_af1d_09e4;
    let first = (i / 3 + usize::from(ms == 1000)) % 2;
    let mut decisions = [Choice::default(), Choice::default()];
    let mut traces = [ordered::Trace::default(), ordered::Trace::default()];
    for j in [first, 1 - first] {
        let run = || choose(g, key, ms, j == 1);
        decisions[j] = if ms == 0 {
            let (choice, trace) = ordered::collect(4, run);
            traces[j] = trace;
            choice?
        } else {
            run()?
        };
    }
    let [a, b] = decisions;
    let mut diag = [0.; 2];
    if ms == 0 {
        let [x, y] = traces;
        assert_eq!(x.samples.len(), y.samples.len());
        assert_eq!(y.outer.events, (FIX * events(g)) as u64);
        assert_eq!(y.outer.calls, FIX as u64);
        assert_eq!(a.draws, FIX as u64);
        assert_eq!(b.draws, a.draws);
        for (u, v) in x.samples.iter().zip(&y.samples) {
            assert_eq!((u.index, u.points), (v.index, v.points));
            assert_eq!(u.weight, 1.);
        }
        let w = y
            .samples
            .iter()
            .filter(|s| s.index == 0)
            .map(|s| s.weight)
            .collect::<Vec<_>>();
        assert_eq!(w.len(), FIX);
        diag = losses(g, key, &w)?;
    }
    let mut delta = [0; 4];
    if a.id != b.id {
        for (j, d) in delta.iter_mut().enumerate() {
            let seed = (key ^ 0x4abc_1fd9_0ab3_b8f6).wrapping_add((j as u64) << 44);
            *d = payoff(g.clone(), b.id, seed)? - payoff(g.clone(), a.id, seed)?;
        }
    }
    let s = g.spec.unwrap();
    let actor = g.actor().unwrap();
    let team = s.declarer.0 == actor
        || s.partner.is_some_and(|p| p.0 == actor)
        || s.independent[actor as usize];
    let mut row = format!(
        "score {i} {ms} {:?} {} {} {} {} {} {} {} {} {}",
        s.kind,
        s.target,
        g.records.len(),
        u8::from(team),
        events(g),
        g.bids.len(),
        s.independent.iter().filter(|&&b| b).count(),
        first,
        diag[0],
        diag[1]
    );
    for c in [a, b] {
        row += &format!(
            " {} {} {} {} {}",
            c.id,
            c.draws,
            c.visits,
            c.us,
            u8::from(c.miss)
        );
    }
    for d in delta {
        row += &format!(" {d}");
    }
    Ok(row)
}

fn emit(rows: Vec<Result<String, String>>) -> Result<(), String> {
    for row in rows {
        println!("{}", row?);
    }
    Ok(())
}

#[test]
#[ignore = "new private positions and same-sample control"]
fn panel() -> Result<(), String> {
    for start in (0..TOTAL).step_by(16) {
        emit(
            (start..TOTAL.min(start + 16))
                .into_par_iter()
                .map(|i| {
                    let row = make(i)?;
                    if row.starts_with("case ") {
                        let (_, g) = read(&row)?;
                        Ok(format!("{row}\n{}", compare(i, &g, 0)?))
                    } else {
                        Ok(row)
                    }
                })
                .collect(),
        )?;
    }
    Ok(())
}

#[test]
#[ignore = "paired card clocks on the locked panel"]
fn clocks() -> Result<(), Box<dyn std::error::Error>> {
    assert_eq!(rayon::current_num_threads(), 1);
    let text = std::fs::read_to_string(std::env::var("WIEZEN_CARD_CASES")?)?;
    let mut seen = 0;
    for row in text.lines() {
        let (i, g) = read(row)?;
        assert!(i >= seen && i < TOTAL);
        seen = i + 1;
        println!("{}", compare(i, &g, 200)?);
        if i % 5 == 0 {
            println!("{}", compare(i, &g, 1000)?);
        }
    }
    assert!(seen > N);
    Ok(())
}

#[test]
fn every_family_uses_the_same_rollouts_on_identical_layouts() {
    for j in 0..SCRIPTS.len() {
        let row = make(N + j * 24 + 2).unwrap();
        let (i, g) = read(&row).unwrap();
        compare(i, &g, 0).unwrap();
    }
}

// Reset to the first card, before any choice of a position or score.
// One preassigned seat changes policy on every card. Other seats use
// fixed reference play. Share keys by actor and trick even after a fork.
fn opening(row: &str) -> Result<(usize, Game), String> {
    let mut f = row.split_whitespace();
    let tag = f.next().unwrap();
    let i = f.next().unwrap().parse().unwrap();
    let seed = f.next().unwrap().parse().unwrap();
    match tag {
        "case" => {
            f.next().unwrap();
        }
        "settled" => {
            f.next().unwrap();
            f.next().unwrap();
        }
        _ => return Err("missing auction".into()),
    }
    let mut g = Game::deal(seed);
    while g.phase != Phase::Play {
        g.step(f.next().ok_or("short prefix")?.parse().unwrap())?;
    }
    Ok((i, g))
}

fn whole(i: usize, g: &Game, ms: u64) -> Result<String, String> {
    let seat = (i / 8 % 4) as u8;
    let first = i / 32 % 2;
    let mut arms = [String::new(), String::new()];
    for k in [first, 1 - first] {
        let mut table = g.clone();
        let (mut calls, mut misses, mut late, mut draws) = (0, 0, 0, 0);
        while table.phase == Phase::Play {
            let actor = table.actor().unwrap();
            let ordinal = table.records.len() / 4 * 4 + actor as usize;
            let key = 0xec19_0000_0000_0000 + (i * 64 + ordinal) as u64;
            let legal = table.legal();
            if actor == seat && legal.len() > 1 {
                let c = choose(&table, key, ms, k == 1)?;
                calls += 1;
                misses += usize::from(c.miss);
                late += usize::from(c.us > u128::from(ms) * 1000);
                draws += c.draws;
                table.step(Policy::RustA.execute(&table, &legal, c.id, key))?;
            } else {
                step(&mut table, key, 8)?;
            }
        }
        let points = table.scores()?;
        assert_eq!(points.iter().sum::<f32>(), 0.);
        arms[k] = format!("{} {calls} {misses} {late} {draws}", points[seat as usize]);
    }
    let s = g.spec.unwrap();
    Ok(format!(
        "game {i} {:?} {} {seat} {first} {} {}",
        s.kind, s.target, arms[0], arms[1]
    ))
}

#[test]
#[ignore = "entire card phase from the same natural or assigned auction"]
fn games() -> Result<(), Box<dyn std::error::Error>> {
    assert_eq!(rayon::current_num_threads(), 1);
    for line in std::fs::read_to_string(std::env::var("WIEZEN_CARD_GAMES")?)?.lines() {
        let (i, g) = opening(line)?;
        assert_eq!(i % 8, 0);
        println!("{}", whole(i, &g, 200)?);
    }
    Ok(())
}

#[test]
fn actor_is_blind_to_the_true_completion() {
    let row = make(N + 16 * 24 + 2).unwrap();
    let (_, g) = read(&row).unwrap();
    let mut other = g.clone();
    other.hands = bank(&g)
        .unwrap()
        .draw(&mut StdRng::seed_from_u64(111))
        .unwrap();
    assert_ne!(other.hands, g.hands);
    assert_eq!(positions::fingerprint(&g), positions::fingerprint(&other));
    let check = |state| ordered::collect(4, || choose(state, 511, 0, true).unwrap());
    let (a, t) = check(&g);
    let (b, u) = check(&other);
    assert_eq!((a.id, a.visits, a.draws), (b.id, b.visits, b.draws));
    assert_eq!(t.samples.len(), u.samples.len());
    for (x, y) in t.samples.iter().zip(u.samples) {
        assert_eq!((x.points, x.weight), (y.points, y.weight));
    }
    assert_eq!(opening(&row).unwrap().1.records.len(), 0);
}
