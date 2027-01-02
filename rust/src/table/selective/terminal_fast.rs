//! Payout certificates for sampled private continuations.
use crate::{
    score_for_seat,
    search::{self, Declaration, Position},
    Card, ContractKind, ContractSpec, Hand,
};
use rand::rngs::StdRng;
use std::cell::Cell;

#[derive(Clone, Copy, Default)]
pub(super) struct Counts {
    pub paths: u64,
    pub stopped: u64,
    pub unplayed: u64,
}

thread_local! {
    static COUNTS: Cell<Counts> = const { Cell::new(Counts { paths: 0, stopped: 0, unplayed: 0 }) };
}

pub(super) fn take() -> Counts {
    COUNTS.take()
}

pub(crate) fn supports(spec: ContractSpec) -> bool {
    spec.partner.is_none()
        && spec.trump.is_some()
        && matches!(
            spec.kind,
            ContractKind::Solo | ContractKind::SoloSlim | ContractKind::Abondance
        )
}

// At a trick boundary a single player's consecutive highest trumps must
// win different tricks. The player cannot discard trump under another
// suit or play two of those trumps on the same trick.
fn fixed_tricks(pos: Position, hands: &[Hand; 4]) -> Option<u8> {
    let suit = 0x1fff_u64 << (pos.spec.trump? as u8 * 13);
    let mut live = 0;
    for hand in hands {
        live |= hand.0 & suit;
    }
    if live == 0 {
        return None;
    }
    let top = live.isolate_highest_one();
    let owner = hands.iter().position(|hand| hand.0 & top != 0)?;
    let outside = live & !hands[owner].0;
    let certain = if outside == 0 {
        live.count_ones()
    } else {
        (live >> (u64::BITS - outside.leading_zeros())).count_ones()
    } as u8;
    let declarer = pos.spec.declarer.0 as usize;
    let taken = pos.won[declarer];
    if owner == declarer && taken + certain >= pos.spec.target {
        Some(pos.spec.target)
    } else if owner != declarer && taken + pos.left / 4 - certain < pos.spec.target {
        Some(taken)
    } else {
        None
    }
}

pub(crate) fn price(
    hands: [Hand; 4],
    spec: ContractSpec,
    dealer: u8,
    turned: Card,
    declaration: Declaration<'_>,
    rng: &mut StdRng,
    contract_ranks: bool,
) -> Result<f64, String> {
    debug_assert!(supports(spec));
    let mut proof = None;
    let mut pos = search::play_contract_until(
        hands,
        spec,
        dealer,
        turned,
        declaration,
        rng,
        contract_ranks,
        None,
        |pos, hands| {
            proof = fixed_tricks(pos, hands);
            proof.is_some()
        },
    )?;
    let mut counts = COUNTS.get();
    counts.paths += 1;
    if let Some(tricks) = proof {
        counts.stopped += 1;
        counts.unplayed += u64::from(pos.left);
        // Only the settlement is returned. The certificate does not
        // claim that any particular physical trick was won.
        pos.won[spec.declarer.0 as usize] = tricks;
    }
    COUNTS.set(counts);
    score_for_seat(pos.won, spec, 0)
}

#[test]
fn top_trump_certificates_match_all_legal_suffixes() {
    use crate::{Suit, Trick};
    fn check(pos: Position, hands: [Hand; 4], payout: [i32; 4]) {
        if pos.left == 0 {
            assert_eq!(pos.spec.scores(pos.won).unwrap(), payout);
            return;
        }
        let seat = pos.next as usize;
        for card in pos.legal(hands[seat]).cards() {
            let mut next = pos;
            let mut rest = hands;
            assert!(rest[seat].remove(card));
            next.play(card);
            check(next, rest, payout);
        }
    }
    let trump = Hand(1 << Card::parse("HA").unwrap().index());
    for lead in 0..4 {
        for owner in 0..4 {
            let mut hands = [Hand(0); 4];
            let mut idx = 0;
            for (p, hand) in hands.iter_mut().enumerate() {
                if p == owner {
                    *hand = trump;
                }
                while hand.len() < 2 {
                    hand.0 |= 1 << (13 + idx);
                    idx += 1;
                }
            }
            let spec =
                ContractSpec::new(0, None, "Abondance 10", 10, Some(Suit::Hearts), lead).unwrap();
            let won = if owner == 0 {
                [9, 1, 1, 0]
            } else {
                [8, 1, 1, 1]
            };
            let pos = Position::new(spec, won, &Trick::default());
            let mut final_won = won;
            final_won[0] = fixed_tricks(pos, &hands).unwrap();
            check(pos, hands, spec.scores(final_won).unwrap());
        }
    }
}
