//! Test-only Assist picker comparison, 2b6cd0a vs 8cb2302.
//! Seat zero is the observer, even when entering another player's card.
use super::game::{Game, Phase};
use crate::{evidence, manual, Card, Hand, PlayerId};
use rand::rngs::StdRng;

pub(super) const MODES: &[&str] = &["validate"];

// Only the fact that a lead is compulsory is visible before it happens.
// Never read the resolved deal's hidden opening card.
fn play_input(g: &Game) -> ([Hand; 4], Option<Card>, bool) {
    let mut known = g.public;
    known[0] = g.hands[0];
    let forced = g.spec.is_some_and(|s| s.forced_opening.is_some());
    let opening = g.records.first().filter(|_| forced).map(|p| p.1);
    (known, opening, forced && g.records.is_empty())
}

pub(super) fn observer_digest(g: &Game) -> u64 {
    use std::hash::{DefaultHasher, Hash, Hasher};
    let mut hash = DefaultHasher::new();
    match g.phase {
        Phase::Exchange => {
            (
                0u8,
                g.hands[0].0,
                g.auction.dealer,
                g.auction.turned,
                &g.refused,
            )
                .hash(&mut hash);
        }
        Phase::Play => {
            let (known, opening, forced) = play_input(g);
            let swap = g
                .exchange
                .map(|x| (x.dealer, x.owner, x.turned, x.requested));
            (
                1u8,
                known.map(|h| h.0),
                &g.records,
                g.declaration,
                opening,
                swap,
                g.actor(),
                forced,
            )
                .hash(&mut hash);
        }
        _ => panic!("expected an exchange request or play"),
    }
    hash.finish()
}

fn menus(g: &Game) -> Result<[Hand; 4], String> {
    let mut masks = [Hand::default(); 4];
    match g.phase {
        Phase::Exchange => {
            let dealer = g.auction.dealer;
            for owner in (0..4).filter(|&p| p != dealer) {
                masks[owner as usize] = manual::request(
                    g.hands[0],
                    PlayerId(dealer),
                    g.auction.turned,
                    PlayerId(owner),
                    g.refused
                        .iter()
                        .map(|&(card, p)| (PlayerId(p), card))
                        .collect(),
                    None,
                    None,
                )?;
            }
        }
        Phase::Play => {
            let actor = g.actor().ok_or("missing player")?;
            if actor == 0 {
                return Err("Assist already knows its own cards".into());
            }
            let (known, opening, forced) = play_input(g);
            masks[0] = evidence::possible_cards(
                known,
                g.records.clone(),
                g.declaration,
                opening,
                g.exchange,
                PlayerId(actor),
                forced,
            );
        }
        _ => return Err("expected an exchange request or play".into()),
    }
    Ok(masks)
}

pub(super) fn micro(
    g: &Game,
    mode: &str,
    _rng: &mut StdRng,
    iterations: usize,
    draws: usize,
    emit: &mut impl FnMut([Hand; 4]),
) -> Result<(), String> {
    if mode != "validate" || draws != 0 {
        return Err("picker is validation only".into());
    }
    for _ in 0..iterations {
        let masks = std::hint::black_box(menus(g)?);
        #[cfg(sampler_counted)]
        check_masks(g, masks);
        emit(masks);
    }
    Ok(())
}

#[cfg(sampler_counted)]
include!("counted.rs");

#[cfg(sampler_counted)]
pub(super) const COUNTERS: &[&str] = &["plans", "splits", "capacity"];

#[cfg(sampler_counted)]
pub(crate) fn validation() {
    record(|c| c.plans += 1);
}

// Only after producing the masks, check against the actual legal hand.
// An unknown player can have additional feasible cards in Assist.
#[cfg(sampler_counted)]
fn check_masks(g: &Game, masks: [Hand; 4]) {
    if g.phase == Phase::Play {
        let legal = g.legal();
        assert!(!legal.is_empty());
        for id in legal {
            assert!(masks[0].contains(crate::Card::from_index(id as u8)));
        }
    } else {
        for (seat, mask) in masks.into_iter().enumerate() {
            if seat == g.auction.dealer as usize {
                assert_eq!(mask, Hand::default());
                continue;
            }
            let mut actual = g.hands[seat];
            for &(card, _) in &g.refused {
                actual.remove(card);
                assert!(!mask.contains(card));
            }
            assert_eq!(mask.0 & actual.0, actual.0);
            assert!(!mask.contains(g.auction.turned));
        }
    }
}

#[cfg(sampler_counted)]
#[test]
fn fixtures_picker_masks() {
    for (swaps, lead) in [(THREE, "SA"), (FOUR, "HK")] {
        let g = fixture(swaps, &[52; 4]);
        let expected = crate::Card::parse(lead).unwrap();
        assert_eq!(menus(&g).unwrap()[0], Hand(1 << expected.index()));
    }
    let open = fixture(&[], &[52, 73, 73, 52, 52, 0]);
    assert_eq!(menus(&open).unwrap()[0], open.hands[1]);

    let mut g = fixture(&[], &[52, 72, 52, 72, 52]);
    let other = Hand(((1 << 52) - 1) & !g.hands[0].0 & !(1 << g.auction.turned.index()));
    assert_eq!(menus(&g).unwrap(), [g.hands[0], other, other, Hand(0)]);
    g.step(13).unwrap(); // Co-declarer refuses C2. Assist can ask again.
    g.phase = Phase::Exchange;
    let mut left = other;
    assert!(left.remove(crate::Card::parse("C2").unwrap()));
    assert_eq!(menus(&g).unwrap(), [g.hands[0], left, left, Hand(0)]);
    g.step(26).unwrap(); // D2 accepted, S2 moves to the owner.
    g.step(0).unwrap();
    let after = menus(&g).unwrap();
    assert!(after[0].contains(crate::Card::parse("C2").unwrap()));
    assert!(!after[0].contains(crate::Card::parse("D2").unwrap()));
    assert!(!after[0].contains(crate::Card::parse("S2").unwrap()));
    // Neither hidden ownership nor actual ability to follow is visible yet.
    let mut other = g.clone();
    let clubs = crate::Card::parse("C3").unwrap();
    let diamonds = crate::Card::parse("D3").unwrap();
    assert!(other.hands[1].remove(clubs) && other.hands[2].remove(diamonds));
    other.hands[1].insert(diamonds).unwrap();
    other.hands[2].insert(clubs).unwrap();
    assert_eq!(observer_digest(&other), observer_digest(&g));
    assert_eq!(menus(&other).unwrap(), after);
    // Off-suit plays show two voids. The next actor is the dealer.
    g.step(13).unwrap();
    g.step(27).unwrap();
    assert_ne!(observer_digest(&other), observer_digest(&g));
    assert!(g.voids[1] != 0 && g.voids[2] != 0);
    let counts = count(|| {
        let masks = menus(&g)?;
        check_masks(&g, masks);
        Ok(())
    })
    .unwrap();
    assert!(counts.plans > 0);
}

#[cfg(sampler_counted)]
#[test]
fn fixtures_hidden_troela_lead() {
    // Same observer, declarer and partner. The actual highest outside
    // heart is still private until the opening card hits the table.
    let mut hands = fixture(FOUR, &[]).hands;
    hands.swap(0, 1);
    let opening = |hands| {
        let mut g = Game::start(hands, 3, Card::parse("S2").unwrap());
        for _ in 0..4 {
            g.step(52).unwrap();
        }
        g
    };
    let king = opening(hands);
    let k = Card::parse("HK").unwrap();
    let q = Card::parse("HQ").unwrap();
    assert!(hands[3].remove(k) && hands[1].remove(q));
    hands[3].insert(q).unwrap();
    hands[1].insert(k).unwrap();
    let queen = opening(hands);
    assert_ne!(king.legal(), queen.legal());
    assert_eq!(observer_digest(&king), observer_digest(&queen));
    assert_eq!(menus(&king).unwrap(), menus(&queen).unwrap());
}
