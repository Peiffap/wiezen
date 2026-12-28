//! Public information shared by the table and simulated continuations.
//! A seat's private hand is never added here just because it is acting.
use crate::{sampling::Exchange, Card, ContractKind, ContractSpec, Hand, PlayerId, Suit};

pub(super) fn initial(dealer: u8, turned: Card) -> [Hand; 4] {
    let mut public = [Hand::default(); 4];
    public[dealer as usize] = Hand(1 << turned.index());
    public
}

/// Expose all open declarers before the first lead. Identify the forced
/// partner only if the declaration survived the auction.
pub(super) fn reveal(
    spec: ContractSpec,
    hands: &[Hand; 4],
    public: &mut [Hand; 4],
) -> Option<(&'static str, u8, Option<u8>)> {
    if spec.kind == ContractKind::MiserieOnTable {
        for p in 0..4 {
            if spec.independent[p] {
                public[p] = hands[p];
            }
        }
    }
    spec.kind
        .declaration()
        .map(|name| (name, spec.declarer.0, spec.partner.map(|p| p.0)))
}

pub(super) fn may_exchange(spec: ContractSpec, dealer: u8) -> bool {
    spec.kind == ContractKind::Miserie && spec.independent[dealer as usize]
}

/// Return the holder and any completed swap. Refusal reveals ownership
/// without changing either hand. A later swap must retain earlier refusals.
pub(super) fn request(
    hands: &mut [Hand; 4],
    public: &mut [Hand; 4],
    spec: ContractSpec,
    dealer: u8,
    turned: Card,
    requested: Card,
    refuse_if_declarer: bool,
) -> Result<(u8, Option<Exchange>), String> {
    let d = dealer as usize;
    let p = hands
        .iter()
        .position(|h| h.contains(requested))
        .ok_or("missing requested card")?;
    if p == d {
        return Err("dealer already holds that card".into());
    }
    if refuse_if_declarer && spec.independent[p] {
        public[p].insert(requested)?;
        return Ok((p as u8, None));
    }
    if !hands[d].contains(turned) || !public[d].contains(turned) {
        return Err("dealer must hold the turned card".into());
    }
    // Both destinations change in the real deal and in the public evidence.
    // All other known cards stay public.
    for cards in [hands, public] {
        cards[d].remove(turned);
        cards[p].remove(requested);
        cards[d].0 |= 1 << requested.index();
        cards[p].0 |= 1 << turned.index();
    }
    let swap = Exchange {
        dealer: PlayerId(dealer),
        owner: PlayerId(p as u8),
        turned,
        requested,
    };
    Ok((p as u8, Some(swap)))
}

/// Record one legal play using the lead before the trick advances.
#[inline]
pub(super) fn record(
    public: &mut [Hand; 4],
    played: &mut [Hand; 4],
    voids: &mut [u8; 4],
    actor: u8,
    lead: Option<Suit>,
    card: Card,
) {
    let p = actor as usize;
    if let Some(suit) = lead {
        if card.suit != suit {
            voids[p] |= 1 << suit as u8;
        }
    }
    public[p].remove(card);
    played[p].0 |= 1 << card.index();
}
