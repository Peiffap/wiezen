//! Opening Vraag. Use only a hypothetical asker's hand and public information.
use super::*;

#[derive(Clone, Copy, Default)]
pub(crate) struct Profile {
    pub anticipate: bool,
    pub listen: bool,
}

impl Profile {
    pub(crate) const REFERENCE: Self = Self {
        anticipate: true,
        listen: true,
    };

    // Vraag is legal only before any bid, once per opening position.
    // Meegaan closes the offer. An earlier Pass cannot reopen it for the opener.
    pub(super) fn at(self, state: AuctionState, roots: &[Bid], use_history: bool) -> Self {
        let first = AuctionState::after(state.dealer);
        Self {
            anticipate: self.anticipate
                && first == 0
                && state.primary.is_none()
                && roots.iter().any(|b| b.action == BidAction::Vraag),
            // Hindsight fixes the outer deal and omits history weighting.
            // Private replies to a simulated opening still use the convention.
            listen: self.listen
                && use_history
                && state.primary == Some(first)
                && roots.iter().any(|b| b.action == BidAction::Meegaan),
        }
    }
}

// An inexpensive private hand feature, not a forecast of the actual partner.
// Common random numbers make it the same function of a hand for both policies.
pub(crate) fn potential(state: AuctionState, seat: u8, hand: Hand) -> Result<f64, String> {
    let local = state.relative_to(seat);
    let sample = Bidder::sample(0, hand, local, None, 0x5161_736b_7472_6963, 12)?;
    let mut total = 0;
    for (i, worlds) in sample.worlds.as_chunks::<4>().0.iter().enumerate() {
        let spec = ContractSpec::from_bid(
            0,
            Some(i as u8 + 1),
            BidAction::Meegaan.contract().unwrap(),
            Some(local.turned.suit),
            AuctionState::after(local.dealer),
        )?;
        let mut tree = search::Tree::new(local.ranks);
        for world in worlds {
            let tricks = tree.contract(world.hands, spec)?;
            debug_assert_eq!(tricks.iter().sum::<u8>(), 13);
            total += u32::from(tricks[0]);
        }
    }
    Ok(f64::from(total) / sample.worlds.len() as f64)
}

// A relative likelihood tilt on top of the existing prior. No threshold,
// impossible hands, or absolute trick requirement is introduced.
pub(super) fn signal(
    observer: u8,
    state: AuctionState,
    proposal: &[Hand; 4],
) -> Result<f64, String> {
    let asker = state.primary.ok_or("missing asker")?;
    if state.bid.action != BidAction::Vraag
        || observer == asker
        || state.next_bidder() != Some(observer)
    {
        return Err("not an invitation".into());
    }
    Ok((potential(state, asker, proposal[asker as usize])? - 3.25).exp2())
}

pub(super) fn response(
    replies: &Replies<'_>,
    seat: u8,
    hand: Hand,
    state: AuctionState,
) -> Result<Bid, String> {
    // Redraw exactly as the ordinary reply, then discard these prices.
    // The shared cache must remain clean for overcalls and other roots.
    let mut bidder = Bidder::new(
        seat,
        hand,
        state,
        replies.declaration,
        replies.seeds[seat as usize],
    )?;
    bidder.bounded = replies.bounded;
    let mut sum = 0.;
    for w in &mut bidder.worlds {
        w.weight = signal(seat, state, &w.hands)?;
        sum += w.weight;
    }
    bidder.normalize(sum);
    bidder.choose(state)
}
