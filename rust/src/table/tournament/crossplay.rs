//! Development cross-play: the opener's expectation and the table's
//! interpretation of that opening are independent. Shared ordinary Game.
use super::*;
use crate::{
    auction::convention::{potential, Profile},
    budget,
    table::{baseline::Capture, game::bid_id, ledger::Ledger, ordered_fixtures::fixed},
};
use std::io::Write;

mod long_clock;
mod partners;

const ASK: usize = 53;
const JOIN: usize = 54;

fn profile(game: &Game, legal: &[usize], anticipate: bool, listen: bool) -> Profile {
    let first = (game.auction.dealer + 1) % 4;
    Profile {
        anticipate: anticipate
            && game.bids.is_empty()
            && legal.contains(&ASK)
            && game.phase == Phase::Auction,
        listen: listen
            && game.phase == Phase::Auction
            && legal.contains(&JOIN)
            && game.auction.primary == Some(first)
            && game.bids.first().is_some_and(|(_, b)| bid_id(*b) == ASK),
    }
}

fn play(
    seed: u64,
    anticipate: bool,
    listen: bool,
    ledger: &mut Ledger,
    out: &mut impl Write,
) -> Result<(), String> {
    let game = Game::deal(seed);
    let first = (game.auction.dealer + 1) % 4;
    let reference = Player::timed(Policy::RustA, (0, 0));
    let mut trace = Vec::new();
    let mut prices = Vec::new();
    let start = ledger.used;
    let ((contract, scores, visits, _), _) = play_match(
        game,
        seed,
        [&reference; 4],
        Some(&mut trace),
        |player, g, legal, key, work| {
            work.auction.joint_ask = false;
            work.auction.convention = profile(g, legal, anticipate, listen);
            let target = if g.phase == Phase::Auction && g.bids.is_empty() && legal.contains(&ASK) {
                Some(ASK)
            } else if profile(g, legal, false, true).listen {
                Some(JOIN)
            } else {
                None
            };
            work.capture = if target.is_some() {
                Capture::Requested
            } else {
                Capture::Off
            };
            let (action, cost) = ledger.measure(|| {
                budget::reset_visits();
                let result = fixed(g, key, if g.bidding() { 16 } else { 4 }, work);
                let cost = budget::last_tree_visits();
                (result.map(|a| (a, cost)), cost)
            })?;
            if let Some(target) = target {
                let Capture::Bids(_, rows) = &work.capture else {
                    return Err("missing prices".into());
                };
                let row = rows
                    .iter()
                    .find(|r| bid_id(r.bid) == target)
                    .ok_or("missing offer")?;
                prices.push(format!(
                    "{}:{}:{}:{:.6}:{}",
                    g.actor().unwrap(),
                    target,
                    action,
                    row.stats.mean(),
                    row.stats.n
                ));
            }
            Ok((player.policy.execute(g, legal, action, key), cost))
        },
    )?;
    assert_eq!(ledger.used - start, visits.iter().sum::<u64>());
    assert_eq!(scores.iter().sum::<f32>(), 0.);
    let bids = trace
        .iter()
        .filter(|d| d.6 == "auction")
        .map(|d| format!("{}:{}", d.0, d.1))
        .collect::<Vec<_>>()
        .join(",");
    writeln!(
        out,
        "{seed}\t{first}\t{}{}\t{}\t{}\t{}\t{}\t{contract}\t{bids}\t{}\t{}",
        u8::from(anticipate),
        u8::from(listen),
        scores[0],
        scores[1],
        scores[2],
        scores[3],
        prices.join(","),
        ledger.used - start
    )
    .map_err(|e| e.to_string())
}

fn board(seed: u64, ledger: &mut Ledger, out: &mut impl Write) -> Result<(), String> {
    let g = Game::deal(seed);
    let first = (g.auction.dealer + 1) % 4;
    let start = ledger.used;
    let proxy = if g.legal().contains(&ASK) {
        ledger
            .measure(|| {
                budget::reset_visits();
                let t = potential(g.auction, first, g.hands[first as usize]);
                (t, budget::last_tree_visits())
            })?
            .to_string()
    } else {
        "-".to_owned()
    };
    writeln!(out, "deal\t{seed}\t{proxy}\t{}", ledger.used - start).map_err(|e| e.to_string())?;
    for (a, l) in [(false, false), (true, false), (false, true), (true, true)] {
        play(seed, a, l, ledger, out)?;
    }
    out.flush().map_err(|e| e.to_string())
}

#[test]
#[ignore = "development games only, one immutable request list"]
fn opening_table() -> Result<(), Box<dyn std::error::Error>> {
    use std::{env, fs};
    let text = fs::read_to_string(env::var("WIEZEN_OPENINGS")?)?;
    let seeds = text
        .lines()
        .map(str::parse::<u64>)
        .collect::<Result<Vec<_>, _>>()?;
    assert!(!seeds.is_empty() && seeds.windows(2).all(|s| s[0] < s[1]));
    let cap = env::var("WIEZEN_VISIT_CAP")?.parse::<u64>()?;
    assert!(cap > 0);
    let mut ledger = Ledger {
        limit: Some(cap),
        used: 0,
    };
    let mut out = fs::File::create_new(env::var("WIEZEN_CELLS")?)?;
    for seed in seeds {
        if let Err(e) = board(seed, &mut ledger, &mut out) {
            return Err(format!("stopped {seed} {} {e}", ledger.used).into());
        }
    }
    writeln!(out, "complete\t{}\t{}", ledger.used, cap - ledger.used)?;
    out.flush()?;
    Ok(())
}

// Preserve the signal-only reference used to calibrate this frozen panel.
fn signal_only() -> crate::table::baseline::Work {
    let mut work = Policy::RustA.work();
    work.auction.joint_ask = false;
    work
}

fn estimate(g: &Game, anticipate: bool, listen: bool) -> (usize, u64, Vec<(usize, u64)>) {
    let mut w = signal_only();
    w.auction.convention = profile(g, &g.legal(), anticipate, listen);
    estimate_work(g, w)
}

fn estimate_work(g: &Game, mut w: crate::table::baseline::Work) -> (usize, u64, Vec<(usize, u64)>) {
    w.capture = Capture::Requested;
    budget::reset_visits();
    let action = fixed(g, 1234, 16, &mut w).unwrap();
    let Capture::Bids(_, rows) = w.capture else {
        panic!()
    };
    (
        action,
        budget::last_tree_visits(),
        rows.iter()
            .map(|r| (bid_id(r.bid), r.stats.mean().to_bits()))
            .collect(),
    )
}

#[test]
fn private_and_separate() {
    // All nondealer hands other than the observer can be exchanged without
    // changing the turned card, public history or any declaration.
    let mut g = Game::deal(0);
    assert!(g.legal().contains(&ASK));
    for opening in [true, false] {
        let player = g.actor().unwrap();
        let other: Vec<_> = (0..4)
            .filter(|p| *p != g.auction.dealer && *p != player)
            .collect();
        let mut hidden = g.clone();
        hidden.hands.swap(other[0] as usize, other[1] as usize);
        assert_ne!(g.hands, hidden.hands);
        let ordinary = estimate(&g, false, false);
        let changed = estimate(&g, opening, !opening);
        assert_eq!(ordinary, estimate(&g, !opening, opening));
        assert_eq!(changed, estimate(&hidden, true, true));
        assert_eq!(changed, estimate_work(&hidden, signal_only()));
        assert!(changed.1 > ordinary.1 || changed.2 != ordinary.2);
        if opening {
            g.step(ASK).unwrap();
        }
    }
    g.step(JOIN).unwrap();
    let off = profile(&g, &g.legal(), true, true);
    assert!(!off.listen && !off.anticipate);
    assert_eq!(estimate_work(&g, signal_only()), estimate(&g, false, false));
}

#[test]
fn reference_listens_through_passes_only_on_private_proposals() {
    let mut g = Game::deal(0);
    g.step(ASK).unwrap();
    for _ in 0..3 {
        assert!(g.legal().contains(&JOIN));
        let current = estimate_work(&g, signal_only());
        assert_eq!(current, estimate(&g, true, true));
        assert_ne!(current, estimate(&g, false, false));
        let mut fixed = signal_only();
        fixed.fixed_outer = true;
        let mut control = signal_only();
        control.fixed_outer = true;
        control.auction.convention = Profile::default();
        assert_eq!(estimate_work(&g, fixed), estimate_work(&g, control));
        g.step(52).unwrap();
    }
    assert_eq!(g.phase, Phase::Alone);
    assert_eq!(estimate_work(&g, signal_only()), estimate(&g, false, false));
}

#[test]
fn reference_uses_both_the_pass_evidence_and_the_later_invitation() {
    let mut before = Game::deal(0);
    let mut repriced = false;
    for passes in 1..=3 {
        before.step(52).unwrap();
        assert!(before.legal().contains(&ASK));
        // The archived experiment changes first-seat offers only.
        let old = estimate(&before, true, true);
        let reference = estimate_work(&before, signal_only());
        assert!(reference.1 > old.1);

        // Replay the very same Vraag outcomes without the earlier Pass weights.
        // Price every option to avoid changing which bids enter confirmation.
        let mut plan = budget::Plan::timed(std::time::Instant::now(), 1, 1234);
        plan.fixed = 32;
        plan.review = true;
        let mut work = signal_only();
        let mut review = crate::table::baseline::Review::default();
        let (_, trace) = crate::ordered::collect(4, || {
            crate::table::baseline::select(&before, plan, &mut work, Some(&mut review)).unwrap()
        });
        assert_eq!(trace.outer.events, passes * 32);
        let i = before
            .auction
            .legal_bids()
            .iter()
            .position(|b| bid_id(*b) == ASK)
            .unwrap();
        let rows: Vec<_> = trace.samples.iter().filter(|s| s.index == i).collect();
        assert_eq!(rows.len(), 32);
        let neutral = rows.iter().map(|s| s.points).sum::<f64>() / 32.;
        let value = review.actions.iter().find(|a| a.0 == ASK).unwrap().1;
        let weighted = rows.iter().map(|s| s.points * s.weight).sum::<f64>()
            / rows.iter().map(|s| s.weight).sum::<f64>();
        assert!((value - weighted).abs() < 1e-10);
        assert!(rows.iter().any(|s| s.weight < 1.));
        repriced |= (neutral - value).abs() > 1e-10;
        println!("{passes} passes, Vraag without evidence {neutral}, with evidence {value}");

        let mut after = before.clone();
        after.step(ASK).unwrap();
        for _ in 0..3 {
            assert!(after.legal().contains(&JOIN));
            let ordinary = estimate(&after, true, true);
            let current = estimate_work(&after, signal_only());
            assert!(current.1 > ordinary.1);
            assert_ne!(current.2, ordinary.2);
            after.step(52).unwrap();
        }
        assert_eq!(after.phase, Phase::Alone);
        assert_eq!(
            estimate_work(&after, signal_only()),
            estimate(&after, false, false)
        );
    }
    assert!(repriced);
}

#[test]
fn one_short_includes_the_last_call() {
    let mut l = Ledger::default();
    let mut full = Vec::new();
    board(0, &mut l, &mut full).unwrap();
    let exact = l.used;
    let mut second = Vec::new();
    let mut limited = Ledger {
        // Even a zero-visit choice needs a positive balance to start.
        limit: Some(exact + 1),
        used: 0,
    };
    board(0, &mut limited, &mut second).unwrap();
    assert_eq!(full, second);
    assert_eq!(limited.used, exact);
    let mut empty = Ledger {
        limit: Some(exact),
        used: 0,
    };
    assert!(board(0, &mut empty, &mut Vec::new())
        .unwrap_err()
        .ends_with("0 exhausted"));
    assert_eq!(empty.used, exact);
    let mut short = Ledger {
        limit: Some(exact - 1),
        used: 0,
    };
    let mut partial = Vec::new();
    assert!(board(0, &mut short, &mut partial)
        .unwrap_err()
        .ends_with("1 overrun"));
    assert!(partial.len() < full.len() && full.starts_with(&partial));
    assert_eq!(short.used, exact);
}
