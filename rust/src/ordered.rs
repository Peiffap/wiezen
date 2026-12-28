//! Optional auction-only likelihood. No private hands, later public cards
//! or realized outcomes are stored in the observation sequence.
use crate::{auction::Bidder, budget, sampling::Exchange, AuctionState, Bid, BidAction, Hand};

#[derive(Clone, Debug)]
pub(super) struct Ordered {
    seed: u64,
    fixed: bool,
    // None denotes accepting unjoined Vraag, against declining for zero.
    actions: Vec<(AuctionState, u8, Option<Bid>)>,
}

// Keep the existing two-point scale. A small uniform component protects
// legal actions from overconfident estimates on sparse private samples.
pub(super) fn normalize<T>(menu: &mut [(T, f64)]) {
    let best = menu.iter().map(|r| r.1).fold(f64::NEG_INFINITY, f64::max);
    let mut total = 0.;
    for (_, value) in &mut *menu {
        *value = ((*value - best) / 2.).exp();
        total += *value;
    }
    let floor = 0.05 / menu.len() as f64;
    for (_, value) in menu {
        *value = floor + 0.95 * *value / total;
    }
}

impl Ordered {
    pub(super) fn new(seed: u64, fixed: bool) -> Self {
        Self {
            seed,
            fixed,
            actions: Vec::new(),
        }
    }

    pub(super) fn record(&mut self, prefix: AuctionState, seat: u8, bid: Option<Bid>) {
        self.actions.push((prefix, seat, bid));
    }

    pub(super) fn weight(
        &self,
        remaining: &[Hand; 4],
        played: &[Hand; 4],
        swap: Option<Exchange>,
        observer: u8,
        root: bool,
    ) -> Result<f64, String> {
        if (root && self.fixed) || self.actions.is_empty() {
            return Ok(1.);
        }
        let mut original = std::array::from_fn(|i| Hand(remaining[i].0 | played[i].0));
        if let Some(exchange) = swap {
            exchange.restore(&mut original)?;
        }
        // Only the declaration was public at the auction. Never feed an
        // identified partner or their eventual compulsory lead backwards.
        let initial = self.actions[0].0;
        let declaration = match initial.bid.action {
            kind @ (BidAction::Troel | BidAction::Troela) => {
                Some((kind.label(), initial.primary.unwrap(), None))
            }
            _ => None,
        };
        let mut log = 0.;
        let mut count = 0usize;
        for (index, &(prefix, seat, bid)) in self.actions.iter().enumerate() {
            if seat == observer {
                continue;
            }
            budget::check_time()?;
            // Common random numbers across hypothetical worlds. A change
            // of hand, coverage or observer never selects a different seed.
            let seed = self.seed
                ^ 0xc653_48ef_0125_9b71
                ^ (index as u64).wrapping_mul(0x9e37_79b9_7f4a_7c15);
            let mut bidder = Bidder::sample(
                seat,
                original[seat as usize],
                prefix,
                declaration,
                seed,
                if root { 4 } else { 1 },
            )?;
            let probability = if let Some(observed) = bid {
                bidder
                    .probabilities(prefix)?
                    .into_iter()
                    .find(|&(action, _)| action == observed)
                    .ok_or("observed bid outside legal menu")?
                    .1
            } else {
                let mut menu = [(false, 0.), (true, bidder.standing_value(prefix)?)];
                normalize(&mut menu);
                menu[1].1
            };
            log += probability.ln();
            count += 1;
        }
        // Repeated choices are correlated. Temper the joint likelihood,
        // retaining an exact unit weight when no other seat acted.
        Ok((log / (count.max(1) as f64).sqrt()).exp())
    }
}
