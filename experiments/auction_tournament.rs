//! Offline bridge for comparing two archived engines without porting either policy.
use super::*;
use std::io::{self, BufRead, Write};

fn phase(game: &Game) -> &str {
    match game.phase {
        Phase::Auction => "bid",
        Phase::Alone => "alone",
        Phase::Exchange => "exchange",
        Phase::Play => "play",
        Phase::Done => "done",
    }
}

fn describe(game: &Game, out: &mut impl Write) -> Result<(), Box<dyn std::error::Error>> {
    let seat = |p: Option<u8>| p.map_or(-1, i16::from);
    let primary = game.spec.map(|s| s.declarer.0).or(game.auction.primary);
    let partner = game.spec.and_then(|s| s.partner.map(|p| p.0));
    write!(
        out,
        "state\t{}\t{}\t{}\t{}\t{}\t{}",
        phase(game),
        seat(game.actor()),
        seat(primary),
        seat(partner),
        game.contract(),
        super::super::positions::fingerprint(game),
    )?;
    if game.actor().is_some() {
        for action in game.legal() {
            write!(out, "\t{action}")?;
        }
    } else {
        for score in game.scores()? {
            write!(out, "\t{score}")?;
        }
        for tricks in game.won {
            write!(out, "\t{tricks}")?;
        }
    }
    writeln!(out)?;
    Ok(())
}

#[test]
#[ignore = "archived tournament only"]
fn process() -> Result<(), Box<dyn std::error::Error>> {
    let mut table = None;
    let mut keys = None;
    let mut next_key = 0;
    let mut out = io::stdout().lock();
    writeln!(out, "ready\t{}", crate::AUCTION_POLICY)?;
    out.flush()?;
    for line in io::stdin().lock().lines() {
        let line = line?;
        let words: Vec<_> = line.split_whitespace().collect();
        match words.as_slice() {
            ["new", seed] => {
                let seed = seed.parse()?;
                table = Some(Game::deal(seed));
                let mut cursor = super::super::table_rng(seed);
                next_key = cursor.random::<u64>();
                keys = Some(cursor);
                describe(table.as_ref().unwrap(), &mut out)?;
            }
            ["pick", card, bid] => {
                let game = table.as_ref().ok_or("missing deal")?;
                let key = next_key;
                let menu = game.legal();
                let clock = (card.parse()?, bid.parse()?);
                if menu.len() < 2 || !valid_clock(clock) {
                    return Err("invalid search request".into());
                }
                let player = Player::timed(Policy::RustA, clock);
                let mut work = player.policy.work();
                let begin = Instant::now();
                let (action, visits) = player.choose(game, &menu, key, &mut work)?;
                let optional = |v: Option<f64>| v.map_or_else(|| "-".into(), |x| x.to_string());
                writeln!(
                    out,
                    "pick\t{action}\t{key}\t{visits}\t{}\t{}\t{}",
                    begin.elapsed().as_micros(),
                    optional(work.estimate),
                    optional(work.positive),
                )?;
            }
            ["step", action] => {
                let action = action.parse()?;
                let game = table.as_mut().ok_or("missing deal")?;
                let menu = game.legal();
                if !menu.contains(&action) {
                    return Err("illegal step".into());
                }
                if menu.len() > 1 {
                    next_key = keys.as_mut().ok_or("missing stream")?.random();
                }
                game.step(action)?;
                describe(game, &mut out)?;
            }
            ["quit"] => break,
            _ => return Err("invalid tournament command".into()),
        }
        out.flush()?;
    }
    Ok(())
}
