//! Research-only. Change one designated opening seat against the promoted table.
use super::*;
use crate::table::baseline;

// Verbatim retired comparison control from fe13311. Never linked in the app.
fn ask_probability(tricks: f64, passes: usize, margin: f64) -> f64 {
    let log_odds = (tricks - 5.5 - 0.125 * passes as f64) / 0.6 + 0.25 * margin;
    1. / (1. + (-log_odds).exp())
}

const BASE: u64 = 0xec27_0000_0000_0000;
const DEALS: usize = 96;
const CLOCKS: [u64; 3] = [1000, 10000, 30000];

// Both alternatives consume the same tournament keys up to the fork.
// Later play is ordinary private play for every seat, including the focal one.
fn settle(seed: u64, passes: usize, root: usize) -> Result<([f32; 4], bool, u64), String> {
    let p = Player::timed(Policy::RustA, (0, 0));
    let ((name, scores, work, _), _) = play_match(
        Game::deal(seed),
        seed,
        [&p; 4],
        None,
        |p, g, legal, key, w| {
            if g.phase == Phase::Auction && g.bids.len() <= passes {
                let id = if g.bids.len() == passes { root } else { 52 };
                assert!(legal.contains(&id));
                return Ok((id, 0));
            }
            budget::reset_visits();
            let a = fixed(g, key, if g.bidding() { 32 } else { 8 }, w)?;
            Ok((
                p.policy.execute(g, legal, a, key),
                budget::last_tree_visits(),
            ))
        },
    )?;
    assert_eq!(scores.iter().sum::<f32>(), 0.);
    Ok((
        scores,
        name == crate::ContractKind::VraagWithPartner.display(8),
        work.into_iter().sum(),
    ))
}

fn trial(i: usize, ms: u64) -> Result<String, String> {
    let seed = BASE + i as u64;
    let passes = i % 4;
    let mut next = paid_keys(seed);
    let mut g = Game::deal(seed);
    let mut work = Policy::RustA.work();
    let mut visits = 0;
    let skip = |cost| format!("skip {i} {ms} {passes} {cost}");
    for _ in 0..passes {
        if !g.legal().contains(&ASK) {
            return Ok(skip(visits));
        }
        budget::reset_visits();
        let action = fixed(&g, next(), 32, &mut work)?;
        visits += budget::last_tree_visits();
        if action != 52 {
            return Ok(skip(visits));
        }
        g.step(action)?;
    }
    if !g.legal().contains(&ASK) {
        return Ok(skip(visits));
    }
    let seat = usize::from(g.actor().unwrap());
    let key = next();
    let mut w = Policy::RustA.work();
    w.capture = Capture::Requested;
    budget::reset_visits();
    let start = Instant::now();
    let chosen = if ms == 0 {
        fixed(&g, key, 32, &mut w)?
    } else {
        baseline::select(&g, budget::Plan::timed(start, ms, key), &mut w, None)?
    };
    let micros = start.elapsed().as_micros();
    visits += budget::last_tree_visits();
    let Capture::Bids(state, rows) = w.capture else {
        return Err("missing prices".into());
    };
    assert_eq!(rows.len(), g.legal().len());
    let current = rows
        .iter()
        .find_map(|r| r.vraag_probability)
        .ok_or("missing recommendation")?;
    let ask = rows.iter().find(|r| bid_id(r.bid) == ASK).unwrap();
    let alt = rows.iter().find(|r| bid_id(r.bid) != ASK).unwrap();
    assert!(rows
        .iter()
        .all(|r| r.stats.n > 0 && r.stats.n == ask.stats.n));
    let other = bid_id(alt.bid);
    assert!(chosen == ASK || chosen == other);
    let gap = ask.stats.mean() - alt.stats.mean();
    let t = potential(state, 0, g.hands[seat])?;
    let previous = ask_probability(t, passes, gap);
    let (yes, stood, y) = settle(seed, passes, ASK)?;
    let (no, _, n) = settle(seed, passes, other)?;
    let delta = |p: usize| (current - previous) * f64::from(yes[p] - no[p]);
    Ok(format!("priced {i} {ms} {passes} {seat} {previous} {current} {other} {chosen} {t} {gap} {} {micros} {} {} {} {} {} {}",ask.stats.n,visits+y+n,u8::from(stood),yes[seat],no[seat],delta(seat),delta((seat+1)%4)))
}

#[test]
fn old_control_and_paired_forks() {
    assert_eq!(ask_probability(5.875, 3, 0.), 0.5);
    let cases = (0..12).map(|i| trial(i, 0).unwrap()).collect::<Vec<_>>();
    assert!(cases.iter().any(|r| r.starts_with("priced ")));
    assert!(cases.iter().any(|r| r.starts_with("skip ")));
    for (i, s) in cases.iter().enumerate() {
        let mut a = s.split_whitespace().collect::<Vec<_>>();
        let b = trial(i, 0).unwrap();
        let mut b = b.split_whitespace().collect::<Vec<_>>();
        if a[0] == "priced" {
            a[12] = "";
            b[12] = "";
        }
        assert_eq!(a, b);
    }
}

#[test]
#[ignore = "one isolated wall-clock campaign"]
fn longer_clocks() -> Result<(), String> {
    for i in 0..DEALS {
        for k in 0..3 {
            println!("{}", trial(i, CLOCKS[(i + k) % 3])?);
        }
    }
    println!("complete {DEALS}");
    Ok(())
}
