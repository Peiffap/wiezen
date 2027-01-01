//! Freeze private auctions before measuring either terminal evaluator.
use super::{
    baseline,
    game::{bid_id, Game, Phase},
    ordered_fixtures::fixed,
    player::Policy,
    positions,
};
use crate::budget;
use std::collections::HashSet;
use std::io::{self, Write};

#[path = "terminal_wire.rs"]
mod terminal_wire;
use terminal_wire::{number, Branch};

const ASK: usize = 53;
const JOIN: usize = 54;
const PASS: usize = 52;
const MAX_TURNS: usize = 96;

fn key(seed: u64, step: usize) -> u64 {
    (seed ^ 0x1c78_02b5_e956_3134).wrapping_add(step as u64)
}

fn choose(g: &Game, seed: u64, effort: u64) -> Result<usize, String> {
    let legal = g.legal();
    if let [only] = legal.as_slice() {
        return Ok(*only);
    }
    let policy = Policy::RustA;
    let action = fixed(g, seed, effort, &mut policy.work())?;
    Ok(policy.execute(g, &legal, action, seed))
}

fn find_view(seed: u64, role: usize, first: usize) -> Result<Option<(Game, Vec<usize>)>, String> {
    let mut game = Game::deal(seed);
    let mut prefix = Vec::new();
    while game.phase == Phase::Auction && prefix.len() < MAX_TURNS {
        if game.legal().contains(&role) && (role == JOIN || first == prefix.len()) {
            return Ok(Some((game, prefix)));
        }
        if (role == ASK && prefix.len() >= first) || (role == JOIN && !game.legal().contains(&ASK))
        {
            return Ok(None);
        }
        let act = choose(&game, key(seed, prefix.len()), 16)?;
        game.step(act)?;
        prefix.push(act);
    }
    Ok(None)
}

fn terminal_view(game: &Game) -> Result<String, String> {
    match game.phase {
        Phase::Done if game.spec.is_none() => Ok("redeal".into()),
        Phase::Play if game.records.is_empty() => Ok(positions::fingerprint(game)),
        _ => Err("expected a settled auction before play".into()),
    }
}

fn best_alternative(g: &Game, seed: u64, offer: usize) -> Result<usize, String> {
    let mut work = Policy::RustA.work();
    work.capture = baseline::Capture::Requested;
    fixed(g, seed, 16, &mut work)?;
    let baseline::Capture::Bids(_, rows) = work.capture else {
        return Err("missing full menu".into());
    };
    rows.iter()
        .map(|r| bid_id(r.bid))
        .find(|&action| action != offer)
        .ok_or_else(|| "missing alternative to the offer".into())
}

#[test]
#[ignore = "registered matched auction panel"]
fn freeze() -> Result<(), Box<dyn std::error::Error>> {
    let base: u64 = number(&std::env::var("WIEZEN_TERMINAL_SEED")?)?;
    let count: usize = number(&std::env::var("WIEZEN_TERMINAL_CASES")?)?;
    if !matches!(count, 1 | 24) {
        return Err("expected a one-case smoke or 24 cases per role".into());
    }
    let mut out = io::stdout().lock();
    let mut branches = 0;
    for (group, role) in [ASK, JOIN].into_iter().enumerate() {
        let mut offset = 0;
        for i in 0..count {
            let (seed, game, prefix) = loop {
                if offset >= 1024 {
                    return Err("registered inventory exhausted".into());
                }
                let seed = base + (group * 1024 + offset) as u64;
                offset += 1;
                if let Some((g, p)) = find_view(seed, role, i % 4)? {
                    break (seed, g, p);
                }
            };
            let at = prefix.len();
            let seat = game.actor().ok_or("missing focal seat")? as usize;
            let other = best_alternative(&game, key(seed, at), role)?;
            let mut options = vec![role, PASS];
            if other != PASS {
                options.push(other);
            }
            writeln!(out, "op {group} {i} {seed} {seat} {other}")?;
            for action in options {
                let mut terminal = game.clone();
                let mut path = prefix.clone();
                terminal.step(action)?;
                path.push(action);
                while matches!(
                    terminal.phase,
                    Phase::Auction | Phase::Alone | Phase::Exchange
                ) {
                    if path.len() >= MAX_TURNS {
                        return Err("auction exceeded turn ceiling".into());
                    }
                    let act = choose(&terminal, key(seed, path.len()), 16)?;
                    terminal.step(act)?;
                    path.push(act);
                }
                let branch = Branch {
                    id: format!("{group}-{i}-{action}"),
                    seed,
                    seat,
                    action,
                    at,
                    view: terminal_view(&terminal)?,
                    path,
                };
                writeln!(out, "branch {branch}")?;
                branches += 1;
            }
            out.flush()?;
        }
    }
    writeln!(out, "frozen {} {branches}", 2 * count)?;
    Ok(())
}

fn rollout(mut game: Game, actor: usize, stream: u64, sweeps: u64) -> Result<(i32, u64), String> {
    let mut visits = 0;
    while game.phase == Phase::Play {
        let seed = key(stream, game.records.len());
        budget::reset_visits();
        let act = choose(&game, seed, sweeps)?;
        visits += budget::last_tree_visits();
        game.step(act)?;
    }
    Ok((game.scores()?[actor] as i32, visits))
}

#[test]
#[ignore = "settle frozen branches using common private continuations"]
fn private_returns() -> Result<(), Box<dyn std::error::Error>> {
    let requests = std::fs::read_to_string(std::env::var("WIEZEN_TERMINAL_INPUT")?)?;
    let mut ids = HashSet::new();
    for row in requests.lines() {
        let r = Branch::parse(row)?;
        if !ids.insert(r.id.clone()) {
            return Err("duplicate terminal branch".into());
        }
        let prefix = positions::replay(r.seed, &r.path[..r.at])?;
        if prefix.actor() != Some(r.seat as u8) || !prefix.legal().contains(&r.action) {
            return Err("wrong actor or root action".into());
        }
        let mut game = Game::deal(r.seed);
        for &action in &r.path {
            if matches!(game.phase, Phase::Play | Phase::Done) {
                return Err("action after the frozen auction ended".into());
            }
            game.step(action)?;
        }
        if terminal_view(&game)? != r.view {
            return Err("terminal view changed".into());
        }
        let labels = [
            rollout(game.clone(), r.seat, r.seed ^ 0x8ebe_d34f_5c07_21a6, 8)?,
            rollout(game.clone(), r.seat, r.seed ^ 0xb176_3814_297a_cf58, 24)?,
            rollout(game.clone(), r.seat, r.seed ^ 0x2a04_845c_d3a9_8e62, 24)?,
        ];
        println!(
            "private {} {} {} {} {} {} {} {}",
            r.id,
            game.contract().replace(' ', "_"),
            labels[0].0,
            labels[1].0,
            labels[2].0,
            labels[0].1,
            labels[1].1,
            labels[2].1,
        );
    }
    println!("private_complete {}", ids.len());
    Ok(())
}
