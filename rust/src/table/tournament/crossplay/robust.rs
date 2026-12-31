//! One naturally reached invitation opportunity per independent synthetic deal.
//! Keep the acting player's view separate from the outcomes of each branch.
use super::*;
use rayon::prelude::*;

const BIDS: u64 = 16;
const CARDS: u64 = 4;
const BASE: u64 = 0xed73_0000_0000_0000;
const PASS: usize = 52;

fn act(g: &mut Game, seed: u64, visits: &mut u64) -> Result<(), String> {
    let slot = match g.phase {
        Phase::Auction => g.bids.len(),
        Phase::Alone => 128,
        Phase::Exchange => 256,
        Phase::Play => 512 + g.records.len(),
        Phase::Done => unreachable!(),
    };
    let key = seed.rotate_left(29) ^ 0xb781_03e5_e121_0000 ^ slot as u64;
    let legal = g.legal();
    let id = if let [id] = legal.as_slice() {
        *id
    } else {
        let n = if g.bidding() { BIDS } else { CARDS };
        budget::reset_visits();
        let choice = fixed(g, key, n, &mut Policy::RustA.work())?;
        *visits += budget::last_tree_visits();
        Policy::RustA.execute(g, &legal, choice, key)
    };
    g.step(id)
}

fn finish(mut g: Game, seed: u64, asker: usize, visits: &mut u64) -> Result<String, String> {
    while g.phase != Phase::Done {
        act(&mut g, seed, visits)?;
    }
    let mut scores = g.scores()?;
    scores.rotate_left(asker);
    assert_eq!(scores.iter().sum::<f32>(), 0.);
    let partnership = g
        .spec
        .is_some_and(|s| s.kind == crate::ContractKind::VraagWithPartner);
    Ok(format!(
        "{} {} {} {} {}",
        scores[0],
        scores[1],
        scores[2],
        scores[3],
        u8::from(partnership)
    ))
}

// The probability and gap come from the same unmodified live menu. No
// simulator, winner or settlement is available to the policy fitting features.
fn price(g: &Game, key: u64, target: usize, visits: &mut u64) -> Result<(usize, String), String> {
    let seat = g.actor().unwrap();
    let mut work = Policy::RustA.work();
    work.capture = Capture::Requested;
    budget::reset_visits();
    let chosen = fixed(g, key, BIDS, &mut work)?;
    let Capture::Bids(_, rows) = work.capture else {
        return Err("missing bids".into());
    };
    let alt = rows
        .iter()
        .find(|r| bid_id(r.bid) != target)
        .ok_or("missing alternative")?;
    let bid = rows
        .iter()
        .find(|r| bid_id(r.bid) == target)
        .ok_or("missing target")?;
    let gap = bid.stats.mean() - alt.stats.mean();
    let strength = potential(g.auction, seat, g.hands[seat as usize])?;
    *visits += budget::last_tree_visits();
    let rate = if target == ASK {
        rows.iter()
            .find_map(|r| r.vraag_probability)
            .ok_or("missing reference probability")?
    } else {
        f64::from(chosen == JOIN)
    };
    let other = bid_id(alt.bid);
    assert!(chosen == other || chosen == target);
    Ok((other, format!("{strength} {gap} {rate} {other}")))
}

fn collect(i: usize) -> Result<String, String> {
    let passes = i % 4;
    let mut visits = 0;
    for offset in 0..2048 {
        let seed = BASE + 2048 * i as u64 + offset;
        let mut g = Game::deal(seed);
        while g.phase == Phase::Auction && g.bids.len() < passes && g.legal().contains(&ASK) {
            act(&mut g, seed, &mut visits)?;
        }
        if g.phase != Phase::Auction || !g.legal().contains(&ASK) {
            continue;
        }
        let asker = g.actor().unwrap() as usize;
        let key = seed.rotate_left(33) ^ 0x7f31_2ca5_cbb2_0000;
        let (other, opening) = price(&g, key, ASK, &mut visits)?;
        let mut outside = g.clone();
        outside.step(other)?;
        let mut row = format!(
            "{i} {seed} {opening} {}",
            finish(outside, seed, asker, &mut visits)?
        );
        g.step(ASK)?;
        let mut replies = 0;
        while g.phase == Phase::Auction && g.legal().contains(&JOIN) {
            replies += 1;
            assert!(replies <= 3);
            assert_eq!(g.actor().unwrap() as usize, (asker + replies) % 4);
            let (alt, view) = price(&g, key ^ replies as u64, JOIN, &mut visits)?;
            let mut joined = g.clone();
            joined.step(JOIN)?;
            row += &format!(" {view} {}", finish(joined, seed, asker, &mut visits)?);
            g.step(alt)?;
            if alt != PASS {
                break;
            }
        }
        assert!(replies > 0);
        return Ok(format!(
            "{row} {} {}",
            finish(g, seed, asker, &mut visits)?,
            visits
        ));
    }
    Err(format!("no eligible actor for index {i}"))
}

#[test]
#[ignore = "synthetic invitation response trees, no live data"]
fn response_trees() -> Result<(), Box<dyn std::error::Error>> {
    let start = std::env::var("PAIR_START")?.parse::<usize>()?;
    let n = std::env::var("PAIR_COUNT")?.parse::<usize>()?;
    assert!(n > 0 && n <= 16384 && start <= 1_000_000);
    let mut file = std::io::BufWriter::new(std::fs::File::create_new(std::env::var("PAIR_FILE")?)?);
    for first in (start..start + n).step_by(16) {
        let batch = (first..(first + 16).min(start + n))
            .into_par_iter()
            .map(collect)
            .collect::<Result<Vec<_>, _>>()?;
        for line in batch {
            writeln!(file, "{line}")?;
        }
        file.flush()?;
    }
    Ok(())
}

#[test]
fn quote_ignores_opponents_cards() {
    let g = (0..100)
        .map(Game::deal)
        .find(|g| g.legal().contains(&ASK))
        .unwrap();
    let mut offer = g.clone();
    offer.step(ASK).unwrap();
    for (g, target) in [(g, ASK), (offer, JOIN)] {
        let seat = g.actor().unwrap();
        let hidden: Vec<_> = (0..4)
            .filter(|&p| p != seat && p != g.auction.dealer)
            .collect();
        let mut h = g.clone();
        h.hands.swap(hidden[0] as usize, hidden[1] as usize);
        let mut a = 0;
        let mut b = 0;
        assert_eq!(
            price(&g, 42, target, &mut a).unwrap(),
            price(&h, 42, target, &mut b).unwrap()
        );
        assert_eq!(a, b);
        assert!(a > 0);
    }
}
