//! Vraag, including after passes. Use only a hypothetical asker's hand and public information.
use super::*;

#[cfg(all(test, feature = "rl"))]
pub(crate) mod learned;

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
}

// Apply only to the actual bidder's first opportunity, after pricing.
// The frozen joint policy chooses between Vraag and the best alternative. The
// order and paired comparisons still describe the raw search estimates.
fn ask_probability(tricks: f64, passes: usize, margin: f64) -> f64 {
    let log_odds = (tricks - 5.5 - 0.125 * passes as f64) / 0.6 + 0.25 * margin;
    1. / (1. + (-log_odds).exp())
}

pub(crate) fn select(
    state: AuctionState,
    hand: Hand,
    passes: usize,
    seed: u64,
    rows: &mut [BidResult],
) -> Result<usize, String> {
    let Some(ask) = rows
        .iter()
        .position(|r| r.bid.action == BidAction::Vraag && r.redeal.is_none())
    else {
        return Ok(0);
    };
    let other = usize::from(ask == 0);
    let tricks = potential(state, 0, hand)?;
    let probability = ask_probability(
        tricks,
        passes,
        rows[ask].stats.mean() - rows[other].stats.mean(),
    );
    // Separate stream for the bidder's choice, independent of hidden deals.
    let mut coin = StdRng::seed_from_u64(seed ^ 0xb61c_5fd2_429e_a307);
    let index = if coin.random::<f64>() < probability {
        ask
    } else {
        other
    };
    rows[index].vraag_probability = Some(probability);
    Ok(index)
}

#[test]
fn selective_asking_uses_a_soft_margin_after_passes() {
    assert_eq!(ask_probability(5.5, 0, 0.), 0.5);
    assert_eq!(ask_probability(5.875, 3, 0.), 0.5);
    assert!(ask_probability(5., 0, 0.) > 0.);
    assert!(ask_probability(6., 0, 0.) < 1.);
    assert!(ask_probability(5., 2, 1.) < ask_probability(5., 0, 1.));
    assert!(ask_probability(5., 2, 4.) > ask_probability(5., 2, 1.));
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
    let t = potential(state, asker, proposal[asker as usize])?;
    #[cfg(all(test, feature = "rl"))]
    if let Some(weight) = learned::factor(t) {
        return Ok(weight);
    }
    // Centre at the per-seat average to keep weights near one. This
    // common factor cancels on normalization and specifies no target split.
    let average = 13.0 / 4.0;
    Ok((t - average).exp2())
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
