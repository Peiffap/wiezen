//! Adapt a benchmark position to the same Rust A entry points used at the table.
use super::game::{self, Game, Phase};
use crate::{Bid, BidAction, Card, ContractKind, ContractSpec, Hand, ObservedBid, Suit};
use pyo3::prelude::*;

fn cards(hand: Hand) -> Vec<String> {
    hand.cards().map(Card::text).collect()
}

fn suit(trump: Option<Suit>) -> Option<String> {
    trump.map(|s| s.symbol().to_string())
}

fn declarers(spec: &ContractSpec) -> Vec<u8> {
    let first = spec.declarer.0;
    let mut seats = vec![first];
    seats.extend((0..4).filter(|&p| p != first && spec.independent[p as usize]));
    seats
}

// Match the four-player tournament. Retry once with identical inputs only
// when the deadline interrupted the first comparison, never to improve a result.
fn timed<T>(py: Python<'_>, mut search: impl FnMut() -> PyResult<T>) -> Result<T, String> {
    match search() {
        Err(e)
            if matches!(
                e.value(py).to_string().as_str(),
                "card budget expired before a complete comparison"
                    | "bid budget expired before a complete comparison"
            ) =>
        {
            search().map_err(|e| e.to_string())
        }
        result => result.map_err(|e| e.to_string()),
    }
}

fn auction(
    py: Python<'_>,
    g: &Game,
    actor: u8,
    millis: u64,
    seed: u64,
    work: &mut super::race::Work,
) -> Result<usize, String> {
    // The live auction API always advises seat zero. Rotate every public
    // seat, including the original asker and any anonymous declaration.
    let rotate = |p: u8| (p + 4 - actor) % 4;
    let asker = g
        .bids
        .iter()
        .find(|(_, b)| b.action == BidAction::Vraag)
        .map(|&(p, _)| rotate(p));
    let alone = matches!(g.phase, Phase::Alone);
    let rows = timed(py, || {
        crate::auction::assess(
            py,
            cards(g.hands[actor as usize]),
            rotate(g.auction.dealer),
            Some(&g.auction.turned.text()),
            g.bids
                .iter()
                .map(|&(seat, bid)| {
                    let joins = if bid.action == BidAction::Meegaan {
                        asker
                    } else {
                        None
                    };
                    (
                        rotate(seat),
                        bid.action.label().to_owned(),
                        joins,
                        suit(bid.trump),
                    )
                })
                .collect(),
            if alone { "ask_alone" } else { "auction" },
            Vec::new(), // Default clockwise order from the rotated dealer.
            millis,
            seed,
            g.declaration.is_some(),
            g.declaration.map(|d| d.0),
            g.declaration.map(|d| rotate(d.1)),
            None,
            work.contract_ranks,
            &mut work.auction,
        )
    })?;
    let best = &rows.first().ok_or("Rust A returned no bid")?.0;
    work.estimate = Some(if alone { best.2.max(0.0) } else { best.2 });
    if alone {
        // strategy.auction_tree_advice puts the zero-point redeal first on ties.
        return Ok(if best.2 > 0.0 {
            game::ACCEPT
        } else {
            game::DECLINE
        });
    }
    Ok(game::bid_id(Bid {
        action: BidAction::parse(&best.0)?,
        trump: crate::parse_trump(best.1.as_deref())?,
    }))
}

fn play(
    py: Python<'_>,
    g: &Game,
    actor: u8,
    millis: u64,
    seed: u64,
    work: &mut super::race::Work,
) -> Result<usize, String> {
    let spec = g.spec.as_ref().ok_or("play requires a resolved contract")?;
    let players = declarers(spec);
    let rows = timed(py, || {
        let visible = (spec.kind == ContractKind::MiserieOnTable).then(|| {
            players
                .iter()
                .map(|&p| (p, cards(g.public[p as usize])))
                .collect()
        });
        crate::recommend_fast(
            py,
            cards(g.hands[actor as usize]),
            g.records.iter().map(|(_, c)| c.text()).collect(),
            g.records.iter().map(|&(p, c)| (p, c.text())).collect(),
            g.trick
                .plays
                .iter()
                .map(|p| (p.player.0, p.card.text()))
                .collect(),
            g.won.to_vec(),
            actor,
            Some(g.auction.dealer),
            Some(&g.auction.turned.text()),
            g.leader,
            suit(spec.trump).as_deref(),
            Default::default(), // play_history infers voids from all records.
            spec.kind.label(),
            spec.target,
            spec.declarer.0,
            spec.partner.map(|p| p.0),
            g.bids
                .iter()
                .map(|&(p, bid)| {
                    ObservedBid::Suited((p, bid.action.label().to_owned(), suit(bid.trump)))
                })
                .collect(),
            1,
            seed,
            millis,
            g.declaration.map(|(name, d, p)| (name.to_owned(), d, p)),
            None,
            (players.len() > 1).then(|| players.clone()),
            visible,
            g.exchange
                .map(|x| (x.turned.text(), x.requested.text(), x.owner.0)),
            Some(g.refused.iter().map(|&(c, p)| (c.text(), p)).collect()),
            false,
            work.contract_ranks,
        )
    })?;
    let best = rows.first().ok_or("Rust A returned no card")?;
    // The bridge reports contract units for a lone declarer.
    let lone = players.len() == 1 && spec.partner.is_none() && actor == spec.declarer.0;
    work.estimate = Some(if lone { best.1 * 3.0 } else { best.1 });
    count_cards(work, &rows);
    Ok(Card::parse(&best.0)?.index() as usize)
}

fn count_cards(work: &mut super::race::Work, rows: &[crate::CardRow]) {
    let mut draws = 0;
    for row in rows {
        // The UI expands the estimate to each equivalent legal card.
        if row.8.is_some() {
            work.grouped_cards += 1;
            continue;
        }
        draws = draws.max(row.3 as u64);
        work.full += row.3 as u64;
        work.eliminated += u64::from(row.7);
    }
    work.draws += draws;
}

#[test]
fn expanded_cards_do_not_duplicate_rollouts_or_eliminations() {
    let mut work = super::race::Work::default();
    let rows = [
        ("H2".into(), 0., 0., 40, 0., 0., 0, true, None),
        ("H3".into(), 0., 0., 40, 0., 0., 0, true, Some("H2".into())),
        ("H5".into(), 0., 0., 80, 0., 0., 0, false, None),
    ];
    count_cards(&mut work, &rows);
    assert_eq!((work.draws, work.full), (80, 120));
    assert_eq!((work.eliminated, work.grouped_cards), (1, 1));
}

pub(super) fn choose(
    game: &Game,
    millis: u64,
    seed: u64,
    work: &mut super::race::Work,
) -> Result<usize, String> {
    let actor = game.actor().ok_or("cannot advise a finished deal")?;
    let legal = game.legal();
    if let [only] = legal.as_slice() {
        return Ok(*only);
    }
    let choice = Python::with_gil(|py| match game.phase {
        Phase::Auction | Phase::Alone => auction(py, game, actor, millis, seed, work),
        Phase::Exchange => {
            let spec = game.spec.as_ref().ok_or("exchange requires a contract")?;
            let request = crate::search::exchange_request_fast(
                cards(game.hands[actor as usize]),
                game.auction.dealer,
                &game.auction.turned.text(),
                declarers(spec),
                seed,
                work.contract_ranks,
            )
            .map_err(|e| e.to_string())?;
            match request {
                Some(card) => Ok(Card::parse(&card)?.index() as usize),
                None => Ok(game::KEEP),
            }
        }
        Phase::Play => play(py, game, actor, millis, seed, work),
        Phase::Done => Err("cannot advise a finished deal".into()),
    })?;
    if !legal.contains(&choice) {
        return Err(format!(
            "Rust A chose illegal action {choice} for seat {actor}"
        ));
    }
    Ok(choice)
}

#[test]
#[ignore = "one real 15-second auction, run separately with one Rayon thread"]
fn incumbent_auction_smoke() {
    pyo3::prepare_freethreaded_python();
    let g = (0..)
        .map(Game::deal)
        .find(|g| g.declaration.is_none())
        .unwrap();
    let mut work = super::race::Work::default();
    work.auction.prune = true;
    let action = choose(&g, 15_000, 8331, &mut work).unwrap();
    assert!(g.legal().contains(&action));
    let a = work.auction;
    eprintln!(
        "Initial {}, confirmation {}, eliminated {}, skipped {}, private skips {}",
        a.draws, a.confirmations, a.eliminated, a.skipped, a.private_skips
    );
    assert!(a.draws >= 8 && a.confirmations > 0);
    assert!(a.eliminated > 0 && a.skipped > 0);
}
