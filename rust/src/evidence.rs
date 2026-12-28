//! Validate public ownership and separately supplied postgame hands at ingress.
use crate::{sampling, Card, ContractKind, Hand, PlayerId};
use std::collections::{HashMap, HashSet};

pub(super) fn parse_seat_map(raw: HashMap<u8, Vec<String>>) -> Result<[Hand; 4], String> {
    let mut hands = [Hand::default(); 4];
    for (seat, cards) in raw {
        let p = PlayerId::try_from(seat)?;
        for text in cards {
            hands[p.0 as usize].insert(Card::parse(&text)?)?;
        }
    }
    Ok(hands)
}

/// Hindsight replaces only the outer sampler's known cards. Check the
/// decision-time evidence before replacing it. DealSampler then checks
/// exclusivity, voids, declarations and pre-exchange ownership as usual.
pub(super) fn review_hands(
    raw: HashMap<u8, Vec<String>>,
    known: [Hand; 4],
    played: [Hand; 4],
) -> Result<[Hand; 4], String> {
    if raw.len() != 4 {
        return Err("fixed_hands must contain all four seats, including empty hands".into());
    }
    let hands = parse_seat_map(raw)?;
    for p in 0..4 {
        if hands[p].len() + played[p].len() != 13 {
            return Err(format!(
                "wrong remaining hand size in fixed_hands for seat {p}"
            ));
        }
        if known[p].0 & !hands[p].0 != 0 {
            return Err(format!("fixed_hands contradict known cards for seat {p}"));
        }
    }
    Ok(hands)
}

/// Public cards constrain the deal used for play, even when already played.
/// The exchange is reversed only for auction evidence and ace-count checks.
pub(super) fn record_owner(
    known: &mut [Hand; 4],
    records: &[(u8, Card)],
    owner: PlayerId,
    card: Card,
) -> Result<(), String> {
    if let Some((seat, _)) = records.iter().find(|(_, played)| *played == card) {
        if *seat != owner.0 {
            return Err("wrong player of a public card".into());
        }
    } else {
        let hand = &mut known[owner.0 as usize];
        if !hand.contains(card) {
            hand.insert(card)?;
        }
    }
    Ok(())
}

#[allow(clippy::too_many_arguments)]
pub(super) fn play_evidence(
    known: &mut [Hand; 4],
    records: &[(u8, Card)],
    seat: PlayerId,
    kind: ContractKind,
    players: [bool; 4],
    dealer: Option<PlayerId>,
    turned: Option<Card>,
    visible: HashMap<u8, Vec<String>>,
    exchange: Option<(String, String, u8)>,
    refused: Vec<(String, u8)>,
) -> Result<Option<sampling::Exchange>, String> {
    let shown: [bool; 4] = std::array::from_fn(|i| visible.contains_key(&(i as u8)));
    let mut exposed = parse_seat_map(visible)?;
    for (p, hand) in exposed.iter_mut().enumerate() {
        let shown = shown[p];
        if kind == ContractKind::MiserieOnTable && players[p] {
            if !shown && p == seat.0 as usize {
                *hand = known[p];
            }
            if (!shown && p != seat.0 as usize)
                || (p == seat.0 as usize && *hand != known[p])
                || hand.len() as usize + records.iter().filter(|(s, _)| *s as usize == p).count()
                    != 13
            {
                return Err("every open declarer must expose their complete remaining hand".into());
            }
            known[p] = *hand;
        } else if shown {
            return Err("only open Miserie declarers expose their hands".into());
        }
    }

    let Some(turned) = turned else {
        if exchange.is_some() || !refused.is_empty() {
            return Err("exchange evidence requires a turned card".into());
        }
        return Ok(None);
    };
    let dealer = dealer.ok_or("turned card requires dealer")?;
    let mut public = HashSet::from([turned]);
    let swap = if let Some((given, wanted, holder)) = exchange {
        let owner = PlayerId::try_from(holder)?;
        let requested = Card::parse(&wanted)?;
        if kind != ContractKind::Miserie
            || !players[dealer.0 as usize]
            || owner == dealer
            || Card::parse(&given)? != turned
            || !public.insert(requested)
        {
            return Err("invalid closed Miserie dealer exchange".into());
        }
        record_owner(known, records, owner, turned)?;
        record_owner(known, records, dealer, requested)?;
        Some(sampling::Exchange {
            dealer,
            owner,
            turned,
            requested,
        })
    } else {
        record_owner(known, records, dealer, turned)?;
        None
    };
    // A dealer who withdrew after a refusal need not be a declarer anymore.
    for (text, holder) in refused {
        let owner = PlayerId::try_from(holder)?;
        let card = Card::parse(&text)?;
        if kind != ContractKind::Miserie
            || !players[owner.0 as usize]
            || owner == dealer
            || !public.insert(card)
        {
            return Err("invalid refused exchange request".into());
        }
        record_owner(known, records, owner, card)?;
    }
    Ok(swap)
}

#[cfg(test)]
fn original_hands(
    deal: &[Hand; 4],
    records: &[(u8, Card)],
    swap: Option<sampling::Exchange>,
) -> Result<[Hand; 4], String> {
    let mut original = *deal;
    for &(seat, card) in records {
        original[seat as usize].insert(card)?;
    }
    if let Some(swap) = swap {
        swap.restore(&mut original)?;
    }
    Ok(original)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{declarer_mask, DealSampler, SeedableRng, StdRng};

    #[test]
    fn hindsight_requires_exact_remaining_sizes_and_all_known_owners() {
        let hands = std::array::from_fn(|p| Hand(0x1fff << (13 * p)));
        let raw: HashMap<u8, Vec<String>> = (0..4)
            .map(|p| (p, hands[p as usize].cards().map(Card::text).collect()))
            .collect();
        let mut known = [Hand::default(); 4];
        known[0] = hands[0];
        known[3] = Hand(1 << 39);
        let mut played = [Hand::default(); 4];
        assert_eq!(review_hands(raw.clone(), known, played).unwrap(), hands);

        let mut wrong_owner = raw.clone();
        wrong_owner.insert(3, raw[&2].clone());
        wrong_owner.insert(2, raw[&3].clone());
        assert!(review_hands(wrong_owner, known, played).is_err());
        let mut remaining = raw;
        remaining.insert(1, vec![]);
        assert!(review_hands(remaining.clone(), known, played).is_err());
        played[1] = hands[1];
        assert!(review_hands(remaining.clone(), known, played).is_ok());
        remaining.remove(&1);
        assert!(review_hands(remaining, known, played).is_err());
    }

    #[test]
    fn declarer_lists_reject_wrong_primary_duplicate_or_fourth_player() {
        for players in [&[1, 0][..], &[0, 0], &[0, 1, 2, 3], &[0, 4]] {
            assert!(declarer_mask(ContractKind::Miserie, PlayerId(0), Some(players)).is_err());
        }
        assert!(declarer_mask(ContractKind::Solo, PlayerId(0), Some(&[0, 2])).is_err());
    }

    #[test]
    fn all_open_declarers_are_required_before_play() {
        let mut known = [Hand::default(); 4];
        let mut visible = HashMap::from([(
            1,
            (13..26)
                .map(|i| Card::from_index(i).text())
                .collect::<Vec<_>>(),
        )]);
        let validate = |hands: &mut [Hand; 4], shown| {
            play_evidence(
                hands,
                &[],
                PlayerId(0),
                ContractKind::MiserieOnTable,
                [false, true, true, false],
                None,
                None,
                shown,
                None,
                vec![],
            )
        };
        assert!(validate(&mut known, visible.clone()).is_err());
        visible.insert(2, (26..39).map(|i| Card::from_index(i).text()).collect());
        assert!(validate(&mut known, visible).is_ok());
        assert!(known[1].contains(Card::parse("CA").unwrap()));
        assert!(known[2].contains(Card::parse("DA").unwrap()));
    }

    #[test]
    fn played_exchange_and_refusal_constrain_sampling_and_bidding() {
        let mut known = [Hand::default(); 4];
        let turned = Card::parse("HA").unwrap();
        let requested = Card::parse("H2").unwrap();
        let refused = Card::parse("H3").unwrap();
        let records = [(0, requested), (1, turned), (2, refused)];
        let evidence = |hands: &mut [Hand; 4], owner| {
            play_evidence(
                hands,
                &records,
                PlayerId(3),
                ContractKind::Miserie,
                [true, false, true, false],
                Some(PlayerId(0)),
                Some(turned),
                HashMap::new(),
                Some((turned.text(), requested.text(), 1)),
                vec![(refused.text(), owner)],
            )
        };
        assert!(evidence(&mut known, 1).is_err());
        let swap = evidence(&mut known, 2).unwrap();
        let sampler =
            DealSampler::with_exchange(known, &records, [0; 4], None, None, true, swap).unwrap();
        let deal = sampler.draw(&mut StdRng::seed_from_u64(1)).unwrap();
        let original = original_hands(&deal, &records, swap).unwrap();
        assert!(original[0].contains(turned) && original[1].contains(requested));
        assert!(original[2].contains(refused));
        assert!(original.iter().all(|h| h.len() == 13));
    }

    #[test]
    fn unplayed_refusal_is_known_even_if_the_dealer_withdrew() {
        let mut known = [Hand::default(); 4];
        let turned = Card::parse("HA").unwrap();
        let refused = Card::parse("S2").unwrap();
        play_evidence(
            &mut known,
            &[],
            PlayerId(0),
            ContractKind::Miserie,
            [false, true, false, false],
            Some(PlayerId(0)),
            Some(turned),
            HashMap::new(),
            None,
            vec![(refused.text(), 1)],
        )
        .unwrap();
        assert!(known[0].contains(turned) && known[1].contains(refused));
    }
}
