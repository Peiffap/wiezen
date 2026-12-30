//! Development-only bid inference on archived synthetic auctions.
//! The fit sees truth only on OTHER deal sources. Nothing here selects a move.
use super::{bid_id, budget, feasible, positions, Card, DealSampler, Game, Hand, Phase};
use crate::{auction, table::ledger::Ledger, AuctionState, Bid, PlayerId, Rank};
use rand::{rngs::StdRng, SeedableRng};
use std::{collections::BTreeSet, env, fs, io::Write};

pub(in crate::table) mod choice;
mod transfer;

const DRAWS: usize = 64;
const WIDTH: usize = 7;
type Features = [f64; WIDTH * 7];
type Deal = [Hand; 4];
type Event = (AuctionState, u8, Bid);

fn group(b: Bid) -> usize {
    match bid_id(b) {
        52 => 0,      // Pass
        53 => 1,      // Vraag
        54 => 2,      // Meegaan
        55 => 3,      // Piccolo
        56..=71 => 4, // Abondance
        72 | 73 => 5, // Misérie
        _ => 6,       // Solo
    }
}

// Features are symmetric under relabelling seats. A proposal supplies each
// previous actor's own hand, never the hands of its potential partners.
fn features(events: &[Event], deal: &Deal) -> Features {
    let mut x = [0.; WIDTH * 7];
    for &(prefix, seat, b) in events {
        let suit = b.trump.unwrap_or(prefix.turned.suit);
        let mut lengths = [0; 4];
        let mut a = [0.; WIDTH];
        for c in deal[seat as usize].cards() {
            lengths[c.suit as usize] += 1;
            let high = (c.rank as usize).saturating_sub(Rank::Ten as usize) as f64;
            a[0] += high / 4.;
            a[1] += f64::from(c.rank == Rank::Ace);
            a[2] += f64::from(c.rank <= Rank::Four) / 2.;
            if c.suit == suit {
                a[3] += 0.5;
                a[4] += high / 3.;
            }
        }
        a[5] = f64::from(*lengths.iter().max().unwrap()) / 2.;
        a[6] = lengths.into_iter().filter(|n| *n <= 1).count() as f64;
        for (i, v) in a.into_iter().enumerate() {
            x[group(b) * WIDTH + i] += v / events.len() as f64;
        }
    }
    x
}

fn dot(x: &Features, w: &Features) -> f64 {
    x.iter().zip(w).map(|(a, b)| a * b).sum()
}

fn probabilities(logs: impl Iterator<Item = f64>) -> Vec<f64> {
    let mut p: Vec<_> = logs.collect();
    let top = p.iter().copied().fold(f64::NEG_INFINITY, f64::max);
    for v in &mut p {
        *v = (*v - top).exp();
    }
    let sum = p.iter().sum::<f64>();
    assert!(sum.is_finite() && sum > 0.);
    for v in &mut p {
        *v /= sum;
    }
    p
}

struct Bank {
    events: Vec<Event>,
    board: usize,
    kind: &'static str,
    proposals: Vec<Deal>,
    current: Vec<f64>,
    prior: Vec<f64>,
    x: Vec<Features>,
    truth: Deal,
    observed: Features,
    unknown: Hand,
}

// Conditional logit. Within each training view discriminate the observed
// allocation from legal draws. Use fixed regularization, no validation tuning.
fn fit(banks: &[Bank], held: usize) -> Features {
    let train: Vec<_> = banks.iter().filter(|b| b.board / 102 != held).collect();
    assert!(!train.is_empty());
    let mut w = [0.; WIDTH * 7];
    for _ in 0..60 {
        let mut grad = [0.; WIDTH * 7];
        for b in &train {
            let options = b.x.iter().chain([&b.observed]);
            let p = probabilities(options.clone().map(|x| dot(x, &w)));
            for (x, prob) in options.zip(p) {
                for ((g, a), v) in grad.iter_mut().zip(b.observed).zip(x) {
                    *g += prob * (a - v);
                }
            }
        }
        for (weight, g) in w.iter_mut().zip(grad) {
            *weight += 0.4 * (g / train.len() as f64 - 0.03 * *weight);
        }
    }
    w
}

fn kind(g: &Game) -> &'static str {
    match group(g.auction.bid) {
        0 => "pass",
        1 if g.bids.last().is_some_and(|(_, b)| group(*b) == 0) => "delayed",
        1 => "offer",
        2 => "joined",
        3 => "piccolo",
        4 => "abondance",
        5 => "miserie",
        _ => "solo",
    }
}

fn bank(g: &Game, board: usize, seed: u64, ledger: &mut Ledger) -> Result<Bank, String> {
    draw(g, board, seed, Some(ledger))
}

fn draw(
    g: &Game,
    board: usize,
    seed: u64,
    mut ledger: Option<&mut Ledger>,
) -> Result<Bank, String> {
    let actor = g.actor().ok_or("no actor")?;
    let local = |s: u8| (s + 4 - actor) % 4;
    let dealer = local(g.auction.dealer);
    let mut state = AuctionState::new(PlayerId(dealer), g.auction.turned, &[], None)?;
    let mut events = vec![];
    for &(seat, bid) in &g.bids {
        let p = local(seat);
        if p != 0 {
            events.push((state, p, bid));
        }
        state.advance(p, bid);
    }
    let listen = !events.is_empty() && state.roots(false)?.iter().any(|b| group(*b) == 2);
    let mut known = [Hand::default(); 4];
    known[dealer as usize].insert(state.turned)?;
    known[0] = g.hands[actor as usize];
    let sampler = DealSampler::new(known, &[], [0; 4], None, None, true)?;
    let mut proposals = Vec::new();
    let mut current = Vec::new();
    let mut prior = Vec::new();
    for i in 0..DRAWS {
        let (draw, rollout) = budget::sweep_seeds(seed, i as u64);
        let h = sampler.draw(&mut StdRng::seed_from_u64(draw))?;
        proposals.push(h);
        let Some(ledger) = ledger.as_deref_mut() else {
            continue;
        };
        let (base, w) = ledger.measure(|| {
            let before = budget::last_tree_visits();
            let result =
                auction::evidence_weight(&events, &h, None, rollout, false).and_then(|v| {
                    if listen {
                        Ok((v, v * auction::convention::signal(0, state, &h)?))
                    } else {
                        Ok((v, v))
                    }
                });
            (result, budget::last_tree_visits() - before)
        })?;
        assert!(w.is_finite() && w > 0.);
        current.push(w.ln());
        prior.push(base.ln());
    }
    let x = proposals.iter().map(|h| features(&events, h)).collect();
    // Labels and scoring support are separate from drawing and pricing.
    let mut truth = g.hands;
    truth.rotate_left(actor as usize);
    let observed = features(&events, &truth);
    let mut unknown = Hand::default();
    let mut absolute = known;
    absolute.rotate_right(actor as usize);
    for i in 0..52 {
        let c = Card::from_index(i);
        if !known.iter().any(|hand| hand.contains(c)) && feasible(g, absolute, c).count_ones() > 1 {
            unknown.insert(c)?;
        }
    }
    Ok(Bank {
        events,
        board,
        kind: kind(g),
        proposals,
        current,
        prior,
        x,
        truth,
        observed,
        unknown,
    })
}

fn score(b: &Bank, weights: &[f64]) -> (f64, f64, f64) {
    assert_eq!(b.proposals.len(), weights.len());
    let mut loss = 0.;
    let mut strength = [0.; 3];
    let mut n = 0;
    for card in b.unknown.cards() {
        for seat in 1..4 {
            let p: f64 = b
                .proposals
                .iter()
                .zip(weights)
                .filter(|(h, _)| h[seat].contains(card))
                .map(|(_, w)| w)
                .sum();
            let error = p - f64::from(b.truth[seat].contains(card));
            loss += error.powi(2);
            strength[seat - 1] +=
                error * (card.rank as usize).saturating_sub(Rank::Ten as usize) as f64;
        }
        n += 1;
    }
    assert!(n > 0);
    (
        loss / f64::from(n),
        1. / weights.iter().map(|p| p * p).sum::<f64>(),
        strength.iter().map(|v| v * v).sum::<f64>() / 3.,
    )
}

fn replay(
    input: &str,
    mut ledger: Option<&mut Ledger>,
    mut visit: impl FnMut(&Game, usize, usize),
) -> Result<Vec<Bank>, Box<dyn std::error::Error>> {
    let mut kept = BTreeSet::new();
    let mut seeds = BTreeSet::new();
    let mut banks = vec![];
    assert_eq!(input.lines().count(), 408 * 4);
    for (row, line) in input.lines().enumerate() {
        let mut fields = line.split_whitespace();
        let seed: u64 = fields.next().unwrap().parse()?;
        let mask: u8 = fields.next().unwrap().parse()?;
        let board = row / 4;
        assert_eq!(
            seed,
            [31010000, 31030000, 31040000, 31050000][board / 102] + (board % 102) as u64
        );
        assert!(mask < 16 && mask.count_ones() == 2);
        let mut g = Game::deal(seed);
        for (turn, id) in fields.enumerate() {
            assert!(turn < 128);
            assert!(g.phase == Phase::Auction);
            let actor = g.actor().unwrap();
            if !g.bids.is_empty()
                && g.declaration.is_none()
                && mask & (1 << actor) == 0
                && g.legal().len() > 1
                && kept.insert((board, kind(&g)))
            {
                let key = 0xeb91_0000_0000_0000 + (row as u64) * 128 + turn as u64;
                assert!(seeds.insert(key));
                banks.push(draw(&g, board, key, ledger.as_deref_mut())?);
            }
            let id = id.parse()?;
            if g.declaration.is_none() && g.legal().len() > 1 {
                visit(&g, board, id);
            }
            g.step(id)?;
        }
        assert!(g.phase != Phase::Auction);
        if row % 24 == 23 {
            println!(
                "progress {} {} {}",
                row + 1,
                banks.len(),
                ledger.as_ref().map_or(0, |l| l.used)
            );
        }
    }
    Ok(banks)
}

// Input is one recorded auction per rotation. Keep the first Rust A view
// of each type per board, before reading its action. No outcome filters.
#[test]
#[ignore = "archived development only"]
fn ranges() -> Result<(), Box<dyn std::error::Error>> {
    let input = fs::read_to_string(env::var("WIEZEN_RANGE_INPUT")?)?;
    let mut out = fs::File::create_new(env::var("WIEZEN_RANGE_OUTPUT")?)?;
    let mut ledger = Ledger {
        limit: Some(4_000_000_000),
        used: 0,
    };
    budget::reset_visits();
    let banks = replay(&input, Some(&mut ledger), |_, _, _| {})?;
    for fold in 0..4 {
        let w = fit(&banks, fold);
        for b in banks.iter().filter(|b| b.board / 102 == fold) {
            let plain = score(b, &[1. / DRAWS as f64; DRAWS]);
            let prior = score(b, &probabilities(b.prior.iter().copied()));
            let current = score(b, &probabilities(b.current.iter().copied()));
            let learned = score(b, &probabilities(b.x.iter().map(|x| dot(x, &w))));
            writeln!(
                out,
                "{} {} {} {} {} {} {} {} {} {} {} {} {}",
                b.board,
                b.kind,
                b.unknown.0.count_ones(),
                plain.0,
                current.0,
                learned.0,
                current.1,
                learned.1,
                prior.0,
                plain.2,
                current.2,
                learned.2,
                prior.2
            )?;
        }
    }
    assert_eq!(ledger.used, budget::last_tree_visits());
    writeln!(out, "complete {} {}", banks.len(), ledger.used)?;
    Ok(())
}

#[test]
fn labels_cannot_change_predictions() {
    // All hands share the same public prefix and observer cards. Only the
    // other three hands are changed for the second evaluation.
    let g = (0..100)
        .find_map(|s| positions::replay(s, &[52, 53, 52]).ok())
        .unwrap();
    let other = g.sample(&mut StdRng::seed_from_u64(84)).unwrap();
    let mut ledger = Ledger::default();
    let mut a = bank(&g, 0, 532, &mut ledger).unwrap();
    let b = bank(&other, 0, 532, &mut ledger).unwrap();
    assert_eq!(a.kind, "delayed");
    assert_ne!(a.truth, b.truth);
    assert_eq!(a.proposals, b.proposals);
    assert_eq!(a.x, b.x);
    assert_eq!(a.current, b.current);
    assert_eq!(a.prior, b.prior);
    assert_ne!(a.prior, a.current);
    assert_eq!(a.unknown, b.unknown);
    a.board = 102;
    let mut banks = [a, b];
    let w = fit(&banks, 0);
    banks[1].observed.fill(999.);
    assert_eq!(w, fit(&banks, 0));
    assert_ne!(w, [0.; WIDTH * 7]);
    let mut capped = Ledger {
        limit: Some(0),
        used: 0,
    };
    assert!(bank(&g, 0, 532, &mut capped).is_err());
}

#[test]
fn no_evidence_leaves_the_legal_distribution_intact() {
    let g = (0..100)
        .map(Game::deal)
        .find(|g| g.declaration.is_none())
        .unwrap();
    let mut ledger = Ledger::default();
    let b = bank(&g, 0, 502, &mut ledger).unwrap();
    assert_eq!(ledger.used, 0);
    assert_eq!(b.current, [0.; DRAWS]);
    assert!(b.x.iter().all(|x| *x == [0.; WIDTH * 7]));
    let weights = probabilities(b.current.iter().copied());
    assert_eq!(weights, vec![1. / DRAWS as f64; DRAWS]);
    assert_eq!(score(&b, &weights).1, DRAWS as f64);
}

// Separate information about the asker from incidental changes to defenders.
// This uses archived development auctions only. Seat style labels never enter bank().
#[test]
#[ignore = "archived Vraag observer diagnostic"]
fn asker_strength() -> Result<(), Box<dyn std::error::Error>> {
    let input = fs::read_to_string(env::var("WIEZEN_RANGE_INPUT")?)?;
    assert_eq!(input.lines().count(), 408 * 4);
    let mut out = fs::File::create_new(env::var("WIEZEN_RANGE_OUTPUT")?)?;
    let mut ledger = Ledger {
        limit: Some(4_000_000_000),
        used: 0,
    };
    budget::reset_visits();
    let mut kept = BTreeSet::new();
    for (row, line) in input.lines().enumerate() {
        let mut fields = line.split_whitespace();
        let seed: u64 = fields.next().unwrap().parse()?;
        let mask: u8 = fields.next().unwrap().parse()?;
        let board = row / 4;
        assert_eq!(
            seed,
            [31010000, 31030000, 31040000, 31050000][board / 102] + (board % 102) as u64
        );
        assert!(mask < 16 && mask.count_ones() == 2);
        let mut g = Game::deal(seed);
        for (turn, id) in fields.enumerate() {
            assert!(turn < 128 && g.phase == Phase::Auction);
            let observer = g.actor().unwrap();
            if g.declaration.is_none() && mask & (1 << observer) == 0 && g.legal().contains(&54) {
                let asker = g.auction.primary.unwrap();
                let style = (mask >> asker) & 1;
                if kept.insert((board, style)) {
                    let key = 0xeb98_0000_0000_0000 + row as u64 * 256 + turn as u64 * 2;
                    let first = bank(&g, board, key, &mut ledger)?;
                    let second = bank(&g, board, key + 1, &mut ledger)?;
                    let relative = ((asker + 4 - observer) % 4) as usize;
                    assert_ne!(relative, 0);
                    let describe = |deal: &Deal| {
                        let mut hcp = 0;
                        let mut trumps = 0;
                        for c in deal[relative].cards() {
                            hcp += (c.rank as usize).saturating_sub(Rank::Ten as usize);
                            trumps += usize::from(c.suit == g.auction.turned.suit);
                        }
                        [hcp as f64, trumps as f64]
                    };
                    let values: Vec<_> = first
                        .proposals
                        .iter()
                        .chain(&second.proposals)
                        .map(describe)
                        .collect();
                    let logs: Vec<_> = [&first, &second]
                        .into_iter()
                        .flat_map(|b| b.prior.iter().zip(&b.current))
                        .map(|(&a, &b)| [0., a, 0.5 * (a + b), b])
                        .collect();
                    let mut estimates = vec![];
                    for n in [64, 128] {
                        for arm in 0..4 {
                            let p = probabilities(logs[..n].iter().map(|row| row[arm]));
                            for j in 0..2 {
                                estimates.push(
                                    p.iter().zip(&values).map(|(w, x)| w * x[j]).sum::<f64>(),
                                );
                            }
                        }
                    }
                    let [hcp, trumps] = describe(&first.truth);
                    write!(out, "{board} {style} {} {hcp} {trumps}", kind(&g))?;
                    for prediction in estimates {
                        write!(out, " {prediction}")?;
                    }
                    writeln!(out)?;
                }
            }
            g.step(id.parse()?)?;
        }
        assert!(g.phase != Phase::Auction);
        if row % 24 == 23 {
            println!("progress {} {} {}", row + 1, kept.len(), ledger.used);
        }
    }
    assert_eq!(ledger.used, budget::last_tree_visits());
    writeln!(out, "complete {} {}", kept.len(), ledger.used)?;
    Ok(())
}
