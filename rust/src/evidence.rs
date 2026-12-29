//! Validate public ownership and separately supplied postgame hands at ingress.
use crate::{sampling, Card, ContractKind, Hand, PlayerId};
use std::collections::HashMap;

pub(super) fn seat_map(raw: HashMap<PlayerId, Hand>) -> [Hand; 4] {
    let mut hands = [Hand::default(); 4];
    for (p, cards) in raw {
        hands[p.0 as usize] = cards;
    }
    hands
}

/// Hindsight replaces only the outer sampler's known cards. Check the
/// decision-time evidence before replacing it. DealSampler then checks
/// exclusivity, voids, declarations and pre-exchange ownership as usual.
pub(super) fn review_hands(
    raw: HashMap<PlayerId, Hand>,
    known: [Hand; 4],
    played: [Hand; 4],
) -> Result<[Hand; 4], String> {
    if raw.len() != 4 {
        return Err("fixed_hands must contain all four seats, including empty hands".into());
    }
    let hands = seat_map(raw);
    for p in 0..4 {
        if !hands[p].complete_after(played[p].len() as usize) {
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

/// A partially observed player's menu contains every feasible next card.
/// Known owners and the ordered prefix are decoded once. Unknown cards
/// stay unknown, even when only one completion remains.
pub(super) fn possible_cards(
    known: [Hand; 4],
    mut records: Vec<(u8, Card)>,
    declared: Option<(&str, u8, Option<u8>)>,
    opening: Option<Card>,
    exchange: Option<sampling::Exchange>,
    actor: PlayerId,
    forced: bool,
) -> Hand {
    let seat = actor.0 as usize;
    let mut candidates = Hand((1 << 52) - 1);
    let mut played = 0;
    for (player, card) in &records {
        candidates.remove(*card);
        played += usize::from(*player == actor.0);
    }
    // At capacity an unknown card would be a fourteenth card. Intersect
    // with the existing mask to keep recorded cards excluded.
    if known[seat].complete_after(played) {
        candidates.0 &= known[seat].0;
    }
    for (i, h) in known.iter().enumerate() {
        if i != seat {
            candidates.0 &= !h.0;
        }
    }
    let mut possible = Hand::default();
    for card in candidates.cards() {
        let mut after = known;
        after[seat].remove(card);
        records.push((actor.0, card));
        let lead = if forced { Some(card) } else { opening };
        #[cfg(test)]
        tests::PICKER_CHECKS.set(tests::PICKER_CHECKS.get() + 1);
        if sampling::DealSampler::validate(after, &records, declared, lead, exchange).is_ok() {
            possible.0 |= 1 << card.index();
        }
        records.pop();
    }
    possible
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
    visible: HashMap<PlayerId, Hand>,
    exchange: Option<(Card, Card, u8)>,
    refused: Vec<(Card, u8)>,
) -> Result<Option<sampling::Exchange>, String> {
    let shown: [bool; 4] = std::array::from_fn(|i| visible.contains_key(&PlayerId(i as u8)));
    let mut exposed = seat_map(visible);
    for (p, hand) in exposed.iter_mut().enumerate() {
        let shown = shown[p];
        if kind == ContractKind::MiserieOnTable && players[p] {
            if !shown && p == seat.0 as usize {
                *hand = known[p];
            }
            if (!shown && p != seat.0 as usize)
                || (p == seat.0 as usize && *hand != known[p])
                || !hand.complete_after(records.iter().filter(|(s, _)| *s as usize == p).count())
            {
                return Err("every open declarer must expose their complete remaining hand".into());
            }
            known[p] = *hand;
        } else if shown {
            return Err("only open Miserie declarers expose their hands".into());
        }
    }

    public_cards(
        known, records, kind, players, dealer, turned, exchange, refused,
    )
}

/// Read the same public transfers for sparse replay or a full search.
/// Search additionally requires complete exposed hands above.
#[allow(clippy::too_many_arguments)]
pub(super) fn public_cards(
    known: &mut [Hand; 4],
    records: &[(u8, Card)],
    kind: ContractKind,
    players: [bool; 4],
    dealer: Option<PlayerId>,
    turned: Option<Card>,
    exchange: Option<(Card, Card, u8)>,
    refused: Vec<(Card, u8)>,
) -> Result<Option<sampling::Exchange>, String> {
    let Some(turned) = turned else {
        if exchange.is_some() || !refused.is_empty() {
            return Err("exchange evidence requires a turned card".into());
        }
        return Ok(None);
    };
    let dealer = dealer.ok_or("turned card requires dealer")?;
    let mut public = Hand::default();
    public.insert(turned)?;
    let swap = if let Some((given, requested, holder)) = exchange {
        let owner = PlayerId::try_from(holder)?;
        if kind != ContractKind::Miserie
            || !players[dealer.0 as usize]
            || owner == dealer
            || given != turned
            || public.insert(requested).is_err()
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
    for (card, holder) in refused {
        let owner = PlayerId::try_from(holder)?;
        if kind != ContractKind::Miserie
            || !players[owner.0 as usize]
            || owner == dealer
            || public.insert(card).is_err()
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

    thread_local! {
        pub(super) static PICKER_CHECKS: std::cell::Cell<usize> = const { std::cell::Cell::new(0) };
    }

    #[test]
    fn picker_restricts_validation_only_at_full_capacity() {
        let pick = |known, records| {
            PICKER_CHECKS.set(0);
            let mask = possible_cards(known, records, None, None, None, PlayerId(1), false);
            (mask, PICKER_CHECKS.get())
        };
        let card = |s| Card::parse(s).unwrap();
        let mut known = [Hand(0x1fff), Hand(0x1fff << 13), Hand(0), Hand(1 << 39)];
        assert_eq!(pick(known, vec![]), (known[1], 13));
        assert!(known[1].remove(card("C2")));
        let (partial, checks) = pick(known, vec![]);
        assert_eq!(checks, 38);
        assert!(partial.contains(card("C2")));

        // This time C2 was played by the actor. Two of seat zero's cards
        // have also been played, including the current lead.
        let records = vec![
            (0, card("H2")),
            (1, card("C2")),
            (2, card("D2")),
            (3, card("S3")),
            (0, card("H3")),
        ];
        assert!(known[0].remove(card("H2")) && known[0].remove(card("H3")));
        assert_eq!(pick(known, records.clone()), (known[1], 12));
        assert!(known[1].remove(card("C3")));
        let (partial, checks) = pick(known, records.clone());
        assert_eq!(checks, 35);
        assert!(partial.contains(card("C3")));

        // Even a full-size mask cannot reintroduce a recorded card or
        // one owned by another seat. Contradictions invalidate every choice.
        for conflict in ["C2", "S2"] {
            let mut bad = known;
            bad[1].insert(card(conflict)).unwrap();
            assert_eq!(pick(bad, records.clone()), (Hand(0), 11));
        }
    }

    #[test]
    fn hindsight_requires_exact_remaining_sizes_and_all_known_owners() {
        let hands = std::array::from_fn(|p| Hand(0x1fff << (13 * p)));
        let raw: HashMap<PlayerId, Hand> =
            (0..4).map(|p| (PlayerId(p), hands[p as usize])).collect();
        let mut known = [Hand::default(); 4];
        known[0] = hands[0];
        known[3] = Hand(1 << 39);
        let mut played = [Hand::default(); 4];
        assert_eq!(review_hands(raw.clone(), known, played).unwrap(), hands);

        let mut wrong_owner = raw.clone();
        wrong_owner.insert(PlayerId(3), raw[&PlayerId(2)]);
        wrong_owner.insert(PlayerId(2), raw[&PlayerId(3)]);
        assert!(review_hands(wrong_owner, known, played).is_err());
        let mut remaining = raw;
        remaining.insert(PlayerId(1), Hand::default());
        assert!(review_hands(remaining.clone(), known, played).is_err());
        played[1] = hands[1];
        assert!(review_hands(remaining.clone(), known, played).is_ok());
        remaining.remove(&PlayerId(1));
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
        let mut visible = HashMap::from([(PlayerId(1), Hand(0x1fff << 13))]);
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
        visible.insert(PlayerId(2), Hand(0x1fff << 26));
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
                Some((turned, requested, 1)),
                vec![(refused, owner)],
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
            vec![(refused, 1)],
        )
        .unwrap();
        assert!(known[0].contains(turned) && known[1].contains(refused));
    }
}
