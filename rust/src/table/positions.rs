//! Reproducible benchmark decisions. Only the harness sees the seed and
//! replay path. The sampled position is always from the original deal.
use super::{
    baseline::{self, evidence},
    game::{bid_id, Game, Phase, ACCEPT, DECLINE, KEEP},
    player::Policy,
};
use crate::seeded;
use crate::{auction::Bidder, search::Tree};
use pyo3::{exceptions::PyValueError, prelude::*};
use rand::{rngs::StdRng, RngExt, SeedableRng};

type View = (Vec<usize>, u8, Vec<usize>, String, String, usize, String);

pub(super) fn replay(seed: u64, prefix: &[usize]) -> Result<Game, String> {
    replay_from(Game::deal(seed), prefix)
}

pub(super) fn replay_from(mut g: Game, prefix: &[usize]) -> Result<Game, String> {
    for (i, &id) in prefix.iter().enumerate() {
        g.step(id)
            .map_err(|why| format!("illegal replay action {i} ({id}): {why}"))?;
    }
    g.actor().ok_or("finished replay")?;
    Ok(g)
}

// Offline rechecks follow the same policy as live Rust A.
const RECHECK: Policy = Policy::RustA;

/// Rebuild a decision from public play and the original deal seed. The
/// search receives the same private view it would at the live table.
#[pyfunction]
pub(super) fn rl_recheck(
    py: Python<'_>,
    seed: u64,
    prefix: Vec<usize>,
    millis: u64,
    search_seed: u64,
) -> PyResult<(u8, usize, Option<f64>)> {
    let game = replay(seed, &prefix).map_err(PyValueError::new_err)?;
    let actor = game.actor().unwrap();
    if !(1..=120000).contains(&millis) {
        return Err(PyValueError::new_err("invalid replay clock"));
    }
    let mut work = RECHECK.work();
    let action = py
        .detach(|| baseline::choose(&game, millis, search_seed, &mut work))
        .map_err(PyValueError::new_err)?;
    Ok((actor, action, work.estimate))
}

/// Stable FNV-1a checksum, independent of platform word size. Supplement the
/// feature vector with the absolute seat and complete ordered public record:
/// older tricks and repeated passes are compressed in the neural features.
pub(super) fn fingerprint(g: &Game) -> String {
    let mut hash = 0xcbf29ce484222325u64;
    let mut add = |value: usize| {
        for byte in (value as u64).to_le_bytes() {
            hash = (hash ^ u64::from(byte)).wrapping_mul(0x100000001b3);
        }
    };
    add(g.actor().unwrap_or(4) as usize);
    let features = g.features();
    add(features.len());
    for id in features {
        add(id);
    }
    add(g.bids.len());
    for &(seat, bid) in &g.bids {
        add(seat as usize);
        add(bid_id(bid));
    }
    add(g.records.len());
    for &(seat, card) in &g.records {
        add(seat as usize);
        add(card.index() as usize);
    }
    add(g.exchange.map_or(52, |x| x.requested.index() as usize));
    for &(card, seat) in &g.refused {
        add(seat as usize);
        add(card.index() as usize);
    }
    format!("{hash:016x}")
}

fn view(seed: u64, prefix: Vec<usize>) -> Result<View, String> {
    let g = replay(seed, &prefix)?;
    let phase = match g.phase {
        Phase::Auction => "bid",
        Phase::Alone => "alone",
        Phase::Exchange => "exchange",
        Phase::Play => "play",
        Phase::Done => return Err("no decision at settlement".into()),
    };
    Ok((
        prefix,
        g.actor().unwrap(),
        g.legal(),
        phase.into(),
        g.contract().into(),
        g.records.len(),
        fingerprint(&g),
    ))
}

#[pyfunction]
pub(super) fn position_view(seed: u64, prefix: Vec<usize>) -> PyResult<View> {
    view(seed, prefix).map_err(PyValueError::new_err)
}

// Ordinary histories use the native private reply bidder and card player.
// Alternate bounded search effort and consecutive-rank grouping across deals.
fn choose(g: &Game, grouped: bool, rng: &mut StdRng) -> Result<usize, String> {
    let actor = g.actor().ok_or("no actor")?;
    let hand = g.hands[actor as usize];
    let mut state = g.auction;
    // Frozen fixture generator. Keep the two original masks and streams
    // so regenerating an archived prefix does not follow today's policy.
    let fixture =
        |visible| crate::search::Ranks::new(true, if grouped { visible } else { u64::MAX }, false);
    state.ranks = fixture(1 << state.turned.index());
    match g.phase {
        Phase::Auction | Phase::Alone => {
            let count = if grouped { 12 } else { 8 };
            let mut bidder =
                Bidder::sample(actor, hand, state, g.declaration, rng.random(), count)?;
            if g.phase == Phase::Alone {
                Ok(
                    if crate::auction::accepts_alone(bidder.standing_value(state)?) {
                        ACCEPT
                    } else {
                        DECLINE
                    },
                )
            } else {
                bidder.choose(state).map(bid_id)
            }
        }
        Phase::Exchange => Ok(crate::search::request(
            hand,
            actor,
            state.turned,
            g.spec.ok_or("missing contract")?,
            state.ranks,
            rng,
        )?
        .map_or(KEEP, |c| c.index() as usize)),
        Phase::Play => {
            let visible = g.public.iter().fold(0, |mask, h| mask | h.0);
            let mut tree = Tree::new(fixture(visible));
            let card = evidence(g).choose(
                g.position(),
                hand,
                &mut tree,
                &mut Default::default(),
                || rng,
            )?;
            Ok(card.index() as usize)
        }
        Phase::Done => Err("cannot play a settled deal".into()),
    }
}

const PASS: usize = 52;
const ASK: usize = 53;
const JOIN: usize = 54;
const PICCOLO: usize = 55;
const CLOSED: usize = 72;
const OPEN: usize = 73;

// Script only the required auction and preparatory actions. A compulsory
// declaration cannot be added to or deleted from the generated shuffle.
fn script(g: &Game, scenario: &str, rng: &mut StdRng) -> Result<Option<Vec<usize>>, String> {
    let declaration = g.declaration.map(|d| d.0);
    let turned = g.auction.turned.suit as usize;
    let independent = *seeded::pick(&[PICCOLO, CLOSED, OPEN], rng).unwrap();
    let mut path = vec![PASS; seeded::length(rng, 0..4)];
    match scenario {
        "ordinary_bid" | "ordinary_play" => return Ok(Some(vec![])),
        "declaration" => return Ok(declaration.map(|_| path)),
        "troel" | "troela" | "forced_open" => {
            let matches = declaration.is_some_and(|name| {
                scenario == "forced_open" || name.eq_ignore_ascii_case(scenario)
            });
            return Ok(matches.then(|| vec![PASS; 4]));
        }
        "opening" => path.clear(),
        "join" => {
            path.clear();
            path.push(ASK);
            path.extend(vec![PASS; seeded::length(rng, 0..3)]);
        }
        "reopened" => {
            // The current actor passed before the Vraag, so it must have
            // crossed the dealer since the start of this auction.
            let passes = seeded::length(rng, 1..4);
            path = vec![PASS; passes];
            path.push(ASK);
            path.extend(vec![PASS; seeded::length(rng, (3 - passes)..3)]);
        }
        "overcall" => {
            path.extend([ASK, JOIN, independent, PASS]);
            if rng.random() {
                path.push(PASS);
            }
        }
        "suit_raise" => {
            let other = (turned + seeded::length(rng, 1..4)) % 4;
            path.push(56 + 4 * seeded::length(rng, 0..4) + other);
            path.extend(vec![PASS; seeded::length(rng, 0..3)]);
        }
        "simultaneous" => path.extend(vec![independent; seeded::length(rng, 1..3)]),
        "alone" => path.extend([ASK, PASS, PASS, PASS]),
        "exchange" | "swapped" | "refused" => {
            let reply = if scenario == "refused" { CLOSED } else { PASS };
            path = vec![PASS, PASS, PASS, CLOSED, reply, PASS, PASS];
        }
        "early" | "middle" | "late" | "defend" | "void" | "forced" => {
            if declaration.is_some() {
                return Ok(Some(vec![PASS; 4]));
            }
            if rng.random_ratio(1, 3) {
                path.extend([ASK, PASS, PASS, PASS, ACCEPT]);
            } else {
                let mut responses = [JOIN, PASS, PASS];
                seeded::shuffle(&mut responses, rng);
                path.push(ASK);
                path.extend(responses);
            }
        }
        "piccolo" | "closed" | "open" | "multi" | "abondance" | "solo" => {
            let bidder = (g.auction.dealer as usize + 1 + path.len()) % 4;
            let mut length = [0; 4];
            for c in g.hands[bidder].cards() {
                length[c.suit as usize] += 1;
            }
            let suit = (0..4).max_by_key(|&s| length[s]).unwrap();
            let bid = match scenario {
                "piccolo" => PICCOLO,
                "closed" => CLOSED,
                "open" => OPEN,
                "multi" => independent,
                "abondance" => 56 + 4 * seeded::length(rng, 0..4) + suit,
                _ => *seeded::pick(&[74 + suit, 78, 79], rng).unwrap(),
            };
            path.push(bid);
            if bid != 79 {
                let mut replies = [PASS; 3];
                if scenario == "multi" {
                    replies[..seeded::length(rng, 1..3)].fill(bid);
                    seeded::shuffle(&mut replies, rng);
                }
                path.extend(replies);
            }
        }
        _ => return Err(format!("unknown position scenario {scenario}")),
    }
    Ok(declaration.is_none().then_some(path))
}

fn eligible(g: &Game, scenario: &str, actor: u8, choices: usize) -> bool {
    if scenario == "ordinary_bid" {
        return g.bidding() && choices > 1;
    }
    if g.phase != Phase::Play {
        return false;
    }
    let n = g.records.len();
    if scenario == "forced" {
        return choices == 1 && (1..48).contains(&n);
    }
    if choices < 2 {
        return false;
    }
    match scenario {
        "early" => n < 16,
        "middle" => (16..32).contains(&n),
        "late" => n >= 32,
        "defend" => {
            let spec = g.spec.unwrap();
            actor != spec.declarer.0 && spec.partner.map(|s| s.0) != Some(actor)
        }
        "void" => {
            g.voids.iter().any(|&v| v != 0)
                && g.trick
                    .lead_suit()
                    .is_some_and(|suit| g.hands[actor as usize].cards().all(|c| c.suit != suit))
        }
        _ => true,
    }
}

pub(super) fn generate(seed: u64, scenario: &str) -> Result<Option<View>, String> {
    let mut g = Game::deal(seed);
    let mut rng = StdRng::seed_from_u64(seed ^ 0xf0f0_0282_450d_47be);
    let Some(mut prefix) = script(&g, scenario, &mut rng)? else {
        return Ok(None);
    };
    for &id in &prefix {
        g.step(id)?;
    }
    let ordinary = matches!(scenario, "ordinary_bid" | "ordinary_play");
    if (!ordinary && g.bidding()) || matches!(scenario, "forced_open" | "exchange") {
        return view(seed, prefix).map(Some);
    }
    if matches!(scenario, "swapped" | "refused") {
        // Request a low missing card without consulting its holder. Keep
        // refusal examples only when a co-declarer actually refused.
        let mut options = g.legal();
        options.retain(|&id| id != KEEP && id % 13 < 4);
        let Some(&request) = seeded::pick(&options, &mut rng) else {
            return Ok(None);
        };
        g.step(request)?;
        prefix.push(request);
        if scenario == "refused" && g.refused.is_empty() {
            return Ok(None);
        }
    }

    // Sample one decision uniformly within this deal. Finish the game
    // without consulting the sampled index or any future settlement.
    let grouped = rng.random();
    let mut candidates = Vec::new();
    while let Some(actor) = g.actor() {
        let legal = g.legal();
        if eligible(&g, scenario, actor, legal.len()) {
            candidates.push(prefix.len());
        }
        let action = if let [only] = legal.as_slice() {
            *only
        } else {
            choose(&g, grouped, &mut rng)?
        };
        g.step(action)?;
        prefix.push(action);
    }
    let Some(&end) = seeded::pick(&candidates, &mut rng) else {
        return Ok(None);
    };
    prefix.truncate(end);
    view(seed, prefix).map(Some)
}

#[pyfunction]
pub(super) fn position_case(seed: u64, scenario: &str) -> PyResult<Option<View>> {
    generate(seed, scenario).map_err(PyValueError::new_err)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn overnight_rechecks_use_the_paired_reference() {
        let work = RECHECK.work();
        assert!(work.auction.adaptive);
        assert!(work.inference.is_none() && !work.contract_ranks && !work.uniform);
    }

    #[test]
    fn replay_checks_every_action_and_requires_an_unsettled_decision() {
        assert!(replay(1, &[usize::MAX]).is_err());
        let seed = (0..100)
            .find(|&s| Game::deal(s).declaration.is_none())
            .unwrap();
        assert!(replay(seed, &[PASS; 4]).is_err());
        assert!(replay(seed, &[ASK, PASS, PASS, PASS, ACCEPT, PASS]).is_err());
        assert!(generate(seed, "unknown").is_err());
    }

    #[test]
    fn cases_replay_and_survive_redrawing_private_opponents() {
        let mut rng = StdRng::seed_from_u64(42);
        for scenario in [
            "opening",
            "join",
            "reopened",
            "overcall",
            "suit_raise",
            "simultaneous",
            "declaration",
            "alone",
            "exchange",
            "ordinary_bid",
            "ordinary_play",
            "early",
            "middle",
            "late",
            "defend",
            "void",
            "piccolo",
            "closed",
            "open",
            "multi",
            "swapped",
            "refused",
            "troel",
            "troela",
            "forced",
            "forced_open",
            "abondance",
            "solo",
        ] {
            let (seed, row) = (0..4096)
                .find_map(|s| generate(s, scenario).unwrap().map(|r| (s, r)))
                .unwrap_or_else(|| panic!("no case for {scenario}"));
            assert_eq!(view(seed, row.0.clone()).unwrap(), row);
            assert_eq!(
                row.2.len() == 1,
                matches!(scenario, "forced" | "forced_open")
            );
            let g = replay(seed, &row.0).unwrap();
            let other = g.sample(&mut rng).unwrap();
            assert_eq!(fingerprint(&other), row.6);
            assert_eq!(other.legal(), row.2);
            let decide = |game| choose(game, false, &mut StdRng::seed_from_u64(7)).unwrap();
            assert_eq!(decide(&other), decide(&g));
            if g.phase == Phase::Play {
                let initial = replay(seed, &row.0[..row.0.len() - g.records.len()]).unwrap();
                let mut cursor = crate::search::Cursor {
                    observer: crate::PlayerId(row.1),
                    position: initial.position(),
                    hand: initial.hands[row.1 as usize],
                    evidence: evidence(&initial),
                };
                for &(actor, card) in &g.records {
                    cursor.advance(crate::PlayerId(actor), card).unwrap();
                }
                let (legal, choices, _) = cursor.choices().unwrap();
                assert_eq!(cursor.hand, other.hands[row.1 as usize]);
                assert_eq!(cursor.evidence.public, other.public);
                assert_eq!(cursor.position.won, other.won);
                assert_eq!(
                    legal
                        .cards()
                        .map(|c| c.index() as usize)
                        .collect::<Vec<_>>(),
                    row.2
                );
                assert_eq!(
                    choices.representatives(),
                    baseline::card_choices(&other, false).representatives()
                );
            }
            match scenario {
                "opening" => assert_ne!(other.hands, g.hands),
                "reopened" => {
                    assert!(g.bids.iter().any(|&(p, b)| p == row.1 && bid_id(b) == PASS));
                    assert!(row.2.contains(&JOIN));
                }
                "refused" => assert_eq!(g.refused.len(), 1),
                "swapped" => assert!(g.exchange.is_some()),
                "forced_open" => assert_eq!(row.5, 0),
                "late" => assert!(row.5 >= 32),
                "ordinary_play" => assert_eq!(generate(seed, scenario).unwrap().unwrap(), row),
                _ => {}
            }
        }
    }
}

/// Offline teacher for experiments.fit_beliefs, on a dedicated seed range.
#[test]
#[ignore = "generates a fresh offline choice log for the inference experiment"]
fn collect_choices() -> Result<(), String> {
    use std::{fs::File, io::Write};
    let mut out =
        std::io::BufWriter::new(File::create_new(std::env::var("CHOICES").unwrap()).unwrap());
    for i in 0..8192u64 {
        let seed = (57u64 << 56) + i;
        let mut game = Game::deal(seed);
        let mut rng = StdRng::seed_from_u64(seed ^ 0xfde720d229b58fa1);
        while let Some(p) = game.actor() {
            let legal = game.legal();
            let id = if legal.len() == 1 {
                legal[0]
            } else {
                choose(&game, false, &mut rng)?
            };
            if legal.len() > 1 && game.phase != Phase::Exchange {
                let auction = game.auction;
                let trump = game
                    .spec
                    .map_or(Some(auction.turned.suit), |s| s.trump)
                    .map_or(4, |s| s as usize);
                let mut role = 0;
                let hand = if game.phase == Phase::Play {
                    let s = game.spec.unwrap();
                    let declarer = if s.kind.independent() {
                        s.independent[p as usize]
                    } else {
                        s.declarer.0 == p || s.partner.map(|v| v.0) == Some(p)
                    };
                    role = 1
                        + usize::from(s.kind.independent()) * 4
                        + usize::from(declarer) * 2
                        + usize::from(game.trick.lead_suit().is_some());
                    game.position().legal(game.hands[p as usize])
                } else {
                    game.hands[p as usize]
                };
                writeln!(
                    out,
                    "{i} {role} {trump} {id} {} {}",
                    hand.0,
                    legal.iter().fold(0u128, |m, &a| m | (1u128 << a))
                )
                .unwrap();
            }
            game.step(id)?;
        }
        if i % 256 == 255 {
            out.flush().unwrap();
            println!("{} teacher deals", i + 1);
        }
    }
    Ok(())
}

#[cfg(any(test, feature = "ending-clock"))]
#[path = "double_dummy.rs"]
pub(super) mod double_dummy;
