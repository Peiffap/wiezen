//! Assist supplies partial hands. Use the same ownership and exchange
//! transitions as complete games without manufacturing any hidden cards.
use crate::{evidence, transitions, Card, DealSampler, Hand, PlayerId};

pub(super) fn turns(hand: Hand, dealer: PlayerId) -> Hand {
    if dealer.0 == 0 {
        hand
    } else {
        Hand(((1 << 52) - 1) & !hand.0)
    }
}

pub(super) fn check_turn(hand: Hand, dealer: PlayerId, card: Card) -> Result<(), String> {
    if !turns(hand, dealer).contains(card) {
        return Err("The turned-up card must belong to the dealer".into());
    }
    Ok(())
}

pub(super) fn declarations(
    hand: Hand,
    answers: Vec<(PlayerId, Option<String>)>,
    dealer: Option<PlayerId>,
    turned: Option<Card>,
) -> Result<Option<(&'static str, u8)>, String> {
    let mut declared = None;
    for (p, answer) in answers {
        let label = match answer.as_deref() {
            None => None,
            Some("Troel") => Some("Troel"),
            Some("Troela") => Some("Troela"),
            _ => return Err("Unknown declaration".into()),
        };
        if p.0 == 0 && label != hand.declaration() {
            return Err(format!(
                "Your hand requires {}",
                hand.declaration().unwrap_or("No Troel")
            ));
        }
        if let Some(name) = label {
            if declared.replace((name, p.0)).is_some() {
                return Err("Only one Troel or Troela declaration is possible".into());
            }
        }
    }
    let mut known = [Hand::default(); 4];
    known[0] = hand;
    if let Some(card) = turned {
        let dealer = dealer.ok_or("A turned card requires its dealer")?;
        check_turn(hand, dealer, card)?;
        evidence::record_owner(&mut known, &[], dealer, card)?;
    }
    if let Some((name, caller)) = declared {
        DealSampler::with_exchange(
            known,
            &[],
            [0; 4],
            Some((name, caller, None)),
            None,
            true,
            None,
        )?;
    }
    Ok(declared)
}

/// A co-declarer may refuse. Validate a typed request and the picker
/// against exactly the same partial pre-exchange evidence.
pub(super) fn request(
    hand: Hand,
    dealer: PlayerId,
    turned: Card,
    owner: PlayerId,
    refused: Vec<(PlayerId, Card)>,
    refusing: Option<Vec<PlayerId>>,
    choice: Option<(Card, Card)>,
) -> Result<Hand, String> {
    check_turn(hand, dealer, turned)?;
    if owner == dealer
        || refusing
            .as_ref()
            .is_some_and(|group| !group.contains(&dealer) || !group.contains(&owner))
    {
        return Err("Only another Miserie declarer can refuse the dealer".into());
    }
    let mut known = transitions::initial(dealer.0, turned);
    known[0] = hand;
    let mut unavailable = Hand::default();
    unavailable.insert(turned)?;
    for (seat, card) in refused {
        unavailable.insert(card)?;
        evidence::record_owner(&mut known, &[], seat, card)?;
    }
    let declarers = std::array::from_fn(|p| {
        refusing
            .as_ref()
            .is_some_and(|group| group.contains(&PlayerId(p as u8)))
    });
    let try_card = |card: Card| -> Result<Hand, String> {
        if unavailable.contains(card) || hand.contains(card) != (owner.0 == 0) {
            return Err(
                "Requested card conflicts with the original hand or previous refusal".into(),
            );
        }
        let mut hands = known;
        evidence::record_owner(&mut hands, &[], owner, card)?;
        let mut public = transitions::initial(dealer.0, turned);
        let (holder, swap) = transitions::request(
            &mut hands,
            &mut public,
            declarers,
            dealer.0,
            turned,
            card,
            refusing.is_some(),
        )?;
        if holder != owner.0 {
            return Err("Requested card belongs to another player".into());
        }
        DealSampler::with_exchange(hands, &[], [0; 4], None, None, true, swap)?;
        Ok(hands[0])
    };
    if let Some((given, card)) = choice {
        if given != turned {
            return Err("Exchange must give away the turned-up card".into());
        }
        return try_card(card);
    }
    let mut menu = Hand::default();
    for card in Hand((1 << 52) - 1).cards() {
        if try_card(card).is_ok() {
            menu.insert(card)?;
        }
    }
    Ok(menu)
}
