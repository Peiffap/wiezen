//! Change one seat's invitation probability at a time in the reference table.
//! Run each ordinary trajectory once, then fork only at reached opportunities.
use super::*;
use rayon::prelude::*;

const FIRST: u64 = 0xebf2_0000_0000_0000;
const DEALS: u64 = 16_384;
const BIDS: u64 = 32;

#[derive(Debug, PartialEq)]
struct Offer {
    seat: usize,
    other: usize,
    live: f64,
    candidate: f64,
    gap: f64,
}

fn price(g: &Game, key: u64, w: &mut Work) -> Result<(Offer, usize), String> {
    w.capture = Capture::Requested;
    let chosen = fixed(g, key, BIDS, w)?;
    let Capture::Bids(state, rows) = std::mem::take(&mut w.capture) else {
        return Err("missing menu".into());
    };
    let seat = g.actor().unwrap() as usize;
    let live = rows
        .iter()
        .find_map(|r| r.vraag_probability)
        .ok_or("missing probability")?;
    let ask = rows.iter().find(|r| bid_id(r.bid) == ASK).unwrap();
    let other = rows.iter().find(|r| bid_id(r.bid) != ASK).unwrap();
    assert_eq!(rows.len(), g.legal().len());
    assert!(rows.iter().all(|r| r.stats.n == BIDS));
    let gap = ask.stats.mean() - other.stats.mean();
    let t = potential(state, 0, g.hands[seat])?;
    let candidate = 1. / (1. + (-((t - 5.5) / 0.6 + 0.5 * gap)).exp());
    let other = bid_id(other.bid);
    assert!(chosen == ASK || chosen == other);
    Ok((
        Offer {
            seat,
            other,
            live,
            candidate,
            gap,
        },
        chosen,
    ))
}

struct Outcome {
    scores: [f32; 4],
    standing: bool,
    join: Option<usize>,
}

// Replaying a prefix through play_match consumes the exact same paid keys.
// A fork never changes the bidding model of any subsequent actor.
fn run(
    seed: u64,
    prefix: Option<&[usize]>,
    offers: &mut Vec<(Offer, usize)>,
    ledger: &mut Ledger,
) -> Result<Outcome, String> {
    let player = Player::timed(Policy::RustA, (0, 0));
    let mut trace = Vec::new();
    let ((name, scores, _, _), _) = play_match(
        Game::deal(seed),
        seed,
        [&player; 4],
        Some(&mut trace),
        |p, g, legal, key, w| {
            if let Some(id) = prefix
                .and_then(|a| a.get(g.bids.len()))
                .filter(|_| g.phase == Phase::Auction)
            {
                assert!(legal.contains(id));
                return Ok((*id, 0));
            }
            ledger.measure(|| {
                budget::reset_visits();
                let action =
                    if prefix.is_none() && g.phase == Phase::Auction && legal.contains(&ASK) {
                        price(g, key, w).map(|(offer, id)| {
                            offers.push((offer, id));
                            id
                        })
                    } else {
                        fixed(g, key, if g.bidding() { BIDS } else { 8 }, w)
                    };
                let visits = budget::last_tree_visits();
                (
                    action.map(|id| (p.policy.execute(g, legal, id, key), visits)),
                    visits,
                )
            })
        },
    )?;
    if let Some(a) = prefix {
        assert!(trace
            .iter()
            .take(a.len())
            .map(|r| r.1)
            .eq(a.iter().copied()));
    }
    assert_eq!(scores.iter().sum::<f32>(), 0.);
    let join = trace
        .iter()
        .find(|r| r.6 == "auction" && r.1 == JOIN)
        .map(|r| r.0 as usize);
    let standing = name == crate::ContractKind::VraagWithPartner.display(8);
    assert!(!standing || join.is_some());
    Ok(Outcome {
        scores,
        standing,
        join,
    })
}

fn board(seed: u64) -> Result<String, String> {
    let mut ledger = Ledger::default();
    let mut offers = vec![];
    let actual = run(seed, None, &mut offers, &mut ledger)?;
    let mut text = String::new();
    for (i, (o, chosen)) in offers.iter().enumerate() {
        let mut prefix = vec![52; i];
        let chosen = *chosen;
        assert!(offers[..i].iter().all(|(_, c)| *c == 52));
        prefix.push(if chosen == ASK { o.other } else { ASK });
        let fork = run(seed, Some(&prefix), &mut Vec::new(), &mut ledger)?;
        let (yes, no) = if chosen == ASK {
            (&actual, &fork)
        } else {
            (&fork, &actual)
        };
        let a = o.seat;
        let b = (a + 1) % 4;
        if yes.standing {
            assert_eq!(yes.scores[a], yes.scores[yes.join.unwrap()]);
        }
        // Integrate only the designated seat's independent choice coin.
        let shift = o.candidate - o.live;
        let delta = |seat: usize| shift * f64::from(yes.scores[seat] - no.scores[seat]);
        text += &format!(
            "offer {seed} {i} {a} {chosen} {} {} {} {} {} {} {} {} {} {} {} {}\n",
            o.other,
            o.live,
            o.candidate,
            o.gap,
            yes.scores[a],
            no.scores[a],
            yes.scores[b],
            no.scores[b],
            yes.join.unwrap_or(4),
            u8::from(yes.standing),
            delta(a),
            delta(b)
        );
    }
    text += &format!("board {seed} {} {}", offers.len(), ledger.used);
    Ok(text)
}

#[test]
fn unchanged_private_offer() {
    use rand::{rngs::StdRng, SeedableRng};
    let g = (0..100)
        .map(Game::deal)
        .find(|g| g.legal().contains(&ASK))
        .unwrap();
    let alt = g.sample(&mut StdRng::seed_from_u64(79)).unwrap();
    assert!(g.hands != alt.hands);
    let mut work = Policy::RustA.work();
    let a = price(&g, 111, &mut work).unwrap();
    assert_eq!(a, price(&alt, 111, &mut Policy::RustA.work()).unwrap());
    assert_eq!(
        a.1,
        fixed(&g, 111, BIDS, &mut Policy::RustA.work()).unwrap()
    );
    assert_eq!(board(0).unwrap(), board(0).unwrap());
}

#[test]
#[ignore = "independent one-seat comparison at reference tables"]
fn natural_tables() -> Result<(), String> {
    for start in (FIRST..FIRST + DEALS).step_by(32) {
        let rows = (0..32u64)
            .into_par_iter()
            .map(|j| board(start + j))
            .collect::<Vec<_>>();
        for row in rows {
            println!("{}", row?);
        }
    }
    Ok(())
}
