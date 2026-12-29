//! Frozen policy inversion on a first bidding turn, before observing its action.
use super::super::{fixed, Policy};
use super::*;
use std::io::{BufRead, BufReader};
use std::process::{Command, Stdio};
use std::sync::Arc;

fn queries(
    g: &Game,
    proposals: &[Deal],
    writer: &mut impl Write,
) -> Result<Vec<usize>, Box<dyn std::error::Error>> {
    let actor = g.actor().unwrap();
    let local = g.auction.relative_to(actor);
    assert!(!g.bids.is_empty() && g.bids.iter().all(|&(seat, _)| seat != actor));
    writeln!(writer, "{}", proposals.len() * g.bids.len())?;
    let mut sizes = Vec::new();
    for (i, &hands) in proposals.iter().enumerate() {
        let mut shadow = Game::start(hands, local.dealer, local.turned);
        assert!(shadow.declaration.is_none());
        for &(seat, bid) in &g.bids {
            assert_eq!(shadow.actor(), Some((seat + 4 - actor) % 4));
            let menu = shadow.legal();
            if i == 0 {
                sizes.push(menu.len());
            }
            write!(writer, "{} {}", bid_id(bid), menu.len())?;
            for i in menu.into_iter().chain(shadow.features()) {
                write!(writer, " {i}")?;
            }
            writeln!(writer)?;
            shadow.step(bid_id(bid))?;
        }
        assert_eq!(shadow.actor(), Some(0));
        assert_eq!(shadow.features(), g.features());
    }
    writer.flush()?;
    Ok(sizes)
}

fn decide(
    g: &Game,
    key: u64,
    policy: &Policy,
    model: Option<auction::BidLikelihood>,
    ledger: &mut Ledger,
) -> Result<usize, String> {
    let legal = g.legal();
    if let [a] = legal.as_slice() {
        return Ok(*a);
    }
    let mut work = policy.work();
    work.auction.likelihood = model;
    let a = ledger.measure(|| {
        budget::reset_visits();
        let a = fixed(g, key, if g.bidding() { 16 } else { 4 }, &mut work);
        (a, budget::last_tree_visits())
    })?;
    Ok(policy.execute(g, &legal, a, key))
}

fn settle(
    mut g: Game,
    action: usize,
    base: u64,
    others: &Policy,
    ledger: &mut Ledger,
) -> Result<f32, String> {
    let focal = g.actor().unwrap();
    g.step(action)?;
    for turn in 1..128 {
        let Some(p) = g.actor() else {
            return Ok(g.scores()?[focal as usize]);
        };
        let policy = if p == focal { &Policy::RustA } else { others };
        let a = decide(&g, base + turn, policy, None, ledger)?;
        g.step(a)?;
    }
    Err("incomplete continuation".into())
}

fn candidate(b: &Bank, weights: &[f64]) -> auction::BidLikelihood {
    let frozen: Vec<_> = b
        .proposals
        .iter()
        .copied()
        .zip(weights.iter().copied())
        .collect();
    Arc::new(move |_, h| {
        frozen
            .iter()
            .find(|(p, _)| p == h)
            .expect("draw outside frozen bank")
            .1
    })
}

#[test]
#[ignore = "fresh synthetic boards and frozen residual checkpoint"]
fn transfer() -> Result<(), Box<dyn std::error::Error>> {
    let mut child = Command::new("rl/.venv/bin/python")
        .args(["-B", "rl/bid_likelihood.py"])
        .arg(env::var("WIEZEN_FROZEN")?)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()?;
    let mut input = std::io::BufWriter::new(child.stdin.take().unwrap());
    let mut reply = BufReader::new(child.stdout.take().unwrap()).lines();
    let mut out = fs::File::create_new(env::var("WIEZEN_TRANSFER")?)?;
    let mut ledger = Ledger {
        limit: Some(12_000_000_000),
        used: 0,
    };
    let mut views = 0;
    for board in 0..192 {
        let first = Game::deal(0xeb96_0000_0000_0000 + board);
        let base = 0xeb97_0000_0000_0000 + 256 * board;
        for (style, other) in [Policy::RustA, Policy::named("ordered")?]
            .iter()
            .enumerate()
        {
            let mut g = first.clone();
            if g.declaration.is_some() {
                writeln!(out, "skip {board} {style} declaration")?;
                continue;
            }
            for turn in 0..=board % 3 {
                if g.phase != Phase::Auction {
                    break;
                }
                let a = decide(&g, base + turn, other, None, &mut ledger)?;
                g.step(a)?;
            }
            if g.phase != Phase::Auction || g.legal().len() < 2 {
                writeln!(out, "skip {board} {style} menu")?;
                continue;
            }
            let key = base + 16;
            let b = bank(&g, board as usize, key, &mut ledger)?;
            let sizes = queries(&g, &b.proposals, &mut input)?;
            let raw: Vec<f64> = reply
                .next()
                .ok_or("lost inference worker")??
                .split_whitespace()
                .map(str::parse)
                .collect::<Result<_, _>>()?;
            assert_eq!(raw.len(), DRAWS * g.bids.len());
            assert!(raw.iter().all(|p| (0.0..=1.).contains(p)));
            // Fixed contamination model prevents a confident error excluding a
            // deal. The geometric half-power limits compounding on rebids.
            let logs: Vec<f64> = raw
                .chunks_exact(sizes.len())
                .map(|row| {
                    row.iter()
                        .zip(&sizes)
                        .map(|(&p, &n)| (0.95 * p + 0.05 / n as f64).ln())
                        .sum()
                })
                .collect();
            let soft = probabilities(logs.iter().map(|x| 0.5 * x));
            let before = ledger.used;
            let current = decide(&g, key, &Policy::RustA, None, &mut ledger)?;
            let mid = ledger.used;
            let trial = decide(
                &g,
                key,
                &Policy::RustA,
                Some(candidate(&b, &soft)),
                &mut ledger,
            )?;
            let after = ledger.used;
            let points = if current == trial {
                0.
            } else {
                settle(g.clone(), trial, base + 32, other, &mut ledger)?
                    - settle(g.clone(), current, base + 32, other, &mut ledger)?
            };
            write!(
                out,
                "view {board} {style} {} {current} {trial} {points} {} {}",
                b.kind,
                mid - before,
                after - mid
            )?;
            for w in [
                vec![1. / DRAWS as f64; DRAWS],
                probabilities(b.current.iter().copied()),
                probabilities(logs.iter().copied()),
                soft,
            ] {
                let (owner, ess, hcp) = score(&b, &w);
                write!(out, " {owner} {ess} {hcp}")?;
            }
            writeln!(out)?;
            views += 1;
        }
        println!("progress {} {views} {}", board + 1, ledger.used);
    }
    drop(input);
    assert!(reply.next().is_none() && child.wait()?.success());
    writeln!(out, "complete {views} {}", ledger.used)?;
    Ok(())
}

#[test]
fn same_observation_gives_identical_queries_and_choices() -> Result<(), Box<dyn std::error::Error>>
{
    let g = (0..100)
        .find_map(|s| positions::replay(s, &[52, 53, 52]).ok())
        .unwrap();
    let redraw = g.sample(&mut StdRng::seed_from_u64(42))?;
    assert_ne!(g.hands, redraw.hands);
    let mut ledger = Ledger::default();
    let b = bank(&g, 0, 124, &mut ledger)?;
    let mut text = vec![];
    let mut other = vec![];
    queries(&g, &b.proposals, &mut text)?;
    queries(&redraw, &b.proposals, &mut other)?;
    assert_eq!(text, other);
    let model = candidate(&b, &probabilities(b.current.iter().copied()));
    let natural = decide(&g, 124, &Policy::RustA, None, &mut ledger)?;
    assert_eq!(
        natural,
        decide(&redraw, 124, &Policy::RustA, Some(model), &mut ledger)?
    );
    Ok(())
}
