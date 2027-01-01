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

// These probabilities describe the *next* bidder on a hypothetical deal.
// Our own action is an intervention: its value is the average seat payout.
// Weight 1 of experiments/partnership_fit.rs. Both rows are one checkpoint.
const JOINT: partnership::Model = [
    [
        -3.4916721163270306,
        5.165931975791697,
        -0.08881623053850868,
        0.0,
        1.5732218675367167,
    ],
    [
        -0.2746601238670632,
        5.030469921161494,
        1.0980993924321691,
        0.47671578793955866,
        2.003807109602964,
    ],
];

fn probability(t: f64, state: AuctionState, seat: u8, joining: bool, raise: bool) -> f64 {
    let opener = if joining {
        state.primary.expect("standing invitation")
    } else {
        seat
    };
    let before = ((opener + 3 - state.dealer) % 4) as usize;
    let reply = ((seat + 4 - opener) % 4) as usize;
    debug_assert_eq!(joining, reply != 0);
    partnership::probability(&JOINT, t, before, reply, raise)
}

fn draw(joining: bool, probability: f64, seed: u64) -> bool {
    let salt = if joining {
        0x7d45_d794_e92a_03c1
    } else {
        0xb61c_5fd2_429e_a307
    };
    StdRng::seed_from_u64(seed ^ salt).random::<f64>() < probability
}

#[test]
fn stronger_private_hands_raise_both_rates_at_the_same_menu() {
    for before in 0..4 {
        for reply in 0..4 {
            for raise in [false, true] {
                let p = |t| partnership::probability(&JOINT, t, before, reply, raise);
                assert!(
                    0. < p(0.) && p(0.) < p(3.) && p(3.) < p(5.) && p(5.) < p(13.) && p(13.) < 1.
                );
            }
        }
    }
}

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

fn listen(bidder: &mut Bidder, state: AuctionState) -> Result<(), String> {
    let mut sum = 0.;
    for w in &mut bidder.worlds {
        w.weight = signal(bidder.seat, state, &w.hands)?;
        sum += w.weight;
    }
    bidder.normalize(sum);
    Ok(())
}

// The actual auction still advances only one legal action at a time.
// The fitted player sees only its own hand, never the outer partner.
pub(super) fn response(
    replies: &Replies<'_>,
    seat: u8,
    hand: Hand,
    state: AuctionState,
) -> Result<Bid, String> {
    let seed = replies.seeds[seat as usize];
    let mut bidder = Bidder::sample(
        seat,
        hand,
        state,
        replies.declaration,
        seed,
        search::effort(),
    )?;
    bidder.bounded = replies.bounded;
    if !replies.fitted {
        listen(&mut bidder, state)?;
        return bidder.choose(state);
    }
    let prediction = predict(&mut bidder, hand, state, None)?;
    Ok(prediction.sample(seed))
}

pub(super) struct Prediction {
    pub offer: Bid,
    pub probability: f64,
    pub other: Bid,
    pub other_regret: Option<f64>,
}

impl Prediction {
    fn sample(&self, seed: u64) -> Bid {
        if draw(
            self.offer.action == BidAction::Meegaan,
            self.probability,
            seed,
        ) {
            self.offer
        } else {
            self.other
        }
    }

    pub fn likelihood(&self, observed: Bid, state: AuctionState, seat: u8, hand: Hand) -> f64 {
        if observed == self.offer {
            return self.probability;
        }
        let conditional =
            if self.offer.action == BidAction::Vraag && observed.action == BidAction::Pass {
                opening::conditional_pass(state, seat, hand)
            } else {
                // As for other overcalls, allow noisy alternatives to the best reply.
                (-0.5 * self.other_regret.expect("priced alternative")).exp()
            };
        (1. - self.probability) * conditional
    }
}

// Use the same hand and menu model to interpret a past action and to
// forecast a future one. The observer never supplies a partner's real cards.
pub(super) fn predict(
    bidder: &mut Bidder,
    hand: Hand,
    state: AuctionState,
    observed: Option<Bid>,
) -> Result<Prediction, String> {
    let mut menu = state.legal_bids();
    let i = menu
        .iter()
        .position(|b| matches!(b.action, BidAction::Vraag | BidAction::Meegaan))
        .ok_or("no invitation decision")?;
    let offer = menu.remove(i);
    let joining = offer.action == BidAction::Meegaan;
    if joining {
        listen(bidder, state)?;
    }
    // The full outside menu determines whether the alternative is a
    // raise. The trained model needs no second valuation of the offer.
    bidder.model_invites = true;
    let (other, _, other_regret) =
        bidder.rank_menu(state, menu, observed.filter(|&o| o != offer))?;
    let tricks = potential(state, bidder.seat, hand)?;
    let probability = probability(
        tricks,
        state,
        bidder.seat,
        joining,
        other.action != BidAction::Pass,
    );
    Ok(Prediction {
        offer,
        probability,
        other,
        other_regret,
    })
}

// One level deeper, pricing a private Vraag or a Pass can itself involve
// later invitations. Keep this layer binary to bound recursion.
pub(super) fn nested_join(
    seat: u8,
    state: AuctionState,
    hand: Hand,
    seed: u64,
) -> Result<bool, String> {
    Ok(draw(
        true,
        probability(potential(state, seat, hand)?, state, seat, true, false),
        seed,
    ))
}
