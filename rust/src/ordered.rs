//! Opt-in ordered auction scorer. The estimator has no access to the
//! table, truth labels, search RNG, future cards or an actual hidden hand.
#[cfg(all(test, feature = "rl"))]
pub(crate) mod meter;
#[cfg(all(test, feature = "rl"))]
pub(crate) mod pools;
use crate::{auction::Bidder, budget, sampling::Exchange, AuctionState, Bid, BidAction, Hand};
#[cfg(all(test, feature = "rl"))]
mod measurements;
#[cfg(all(test, feature = "rl"))]
pub(crate) use measurements::*;

pub(crate) const ID: &str = "ordered_outer_v2";

/// Offline experiments may vary all five controls independently.
#[derive(Clone, Copy, Debug)]
pub(super) struct Settings {
    pub worlds: usize,
    pub width: usize,
    pub scale: f64,
    pub mixture: f64,
    pub exponent: f64,
    pub seed: u64,
}

impl Settings {
    pub fn validate(self) -> Result<(), String> {
        if !(1..=1024).contains(&self.worlds)
            || !(1..=budget::MAX_EFFORT).contains(&self.width)
            || !(1.0..=4.0).contains(&self.scale)
            || !(0.0..=1.0).contains(&self.mixture)
            || !(0.0..=1.0).contains(&self.exponent)
        {
            return Err("unsupported likelihood settings".into());
        }
        Ok(())
    }

    fn normalize(self, menu: &mut [Price]) {
        let best = menu
            .iter()
            .map(|p| p.points)
            .fold(f64::NEG_INFINITY, f64::max);
        let mut sum = 0.;
        for p in &mut *menu {
            p.probability = ((p.points - best) / self.scale).exp();
            sum += p.probability;
        }
        let floor = self.mixture / menu.len() as f64;
        for p in menu {
            p.probability = floor + (1. - self.mixture) * p.probability / sum;
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub(super) enum Action {
    Bid(Bid),
    Accept,
    Decline,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub(super) struct Price {
    pub action: Action,
    pub points: f64,
    pub probability: f64,
}

impl Price {
    fn new(action: Action, points: f64) -> Self {
        Self {
            action,
            points,
            probability: 0.,
        }
    }
}

#[derive(Clone, Copy, Debug)]
pub(super) struct Event {
    pub prefix: AuctionState,
    pub actor: u8,
    pub observed: Action,
}

#[derive(Clone, Debug, Default)]
pub(super) struct History(pub Vec<Event>);

#[derive(Clone, Copy)]
pub(super) struct Proposal<'a> {
    pub hands: &'a [Hand; 4],
    pub played: &'a [Hand; 4],
    pub swap: Option<Exchange>,
    pub observer: u8,
    pub fixed_outer: bool,
}

impl Proposal<'_> {
    pub fn original(self) -> Result<[Hand; 4], String> {
        let mut hands = std::array::from_fn(|i| Hand(self.hands[i].0 | self.played[i].0));
        if let Some(exchange) = self.swap {
            exchange.restore(&mut hands)?;
        }
        Ok(hands)
    }
}

impl History {
    /// A single actor sees its hypothetical auction hand and the prefix
    /// immediately before its move. A later lead cannot identify a partner.
    pub(crate) fn prices(
        &self,
        index: usize,
        hand: Hand,
        settings: Settings,
    ) -> Result<Vec<Price>, String> {
        let (prefix, mut bidder) = self.bidder(index, hand, settings)?;
        self.menu(index, hand, settings, prefix, &mut bidder)
    }

    fn bidder(
        &self,
        index: usize,
        hand: Hand,
        settings: Settings,
    ) -> Result<(AuctionState, Bidder), String> {
        let Event { actor, prefix, .. } = self.0[index];
        // Deal samplers assign random tickets in seat order. Always give
        // the historical bidder seat zero so an equivalent cyclic labeling
        // draws the same hypothetical hands on the same event stream.
        let prefix = prefix.relative_to(actor);
        let first = self.0[0].prefix.relative_to(actor);
        let declaration = match first.bid.action {
            kind @ (BidAction::Troel | BidAction::Troela) => {
                Some((kind.label(), first.primary.ok_or("missing caller")?, None))
            }
            _ => None,
        };
        let seed = settings.seed
            ^ 0xc653_48ef_0125_9b71
            ^ (index as u64).wrapping_mul(0x9e37_79b9_7f4a_7c15);
        let bidder = Bidder::sample(0, hand, prefix, declaration, seed, settings.worlds)?;
        Ok((prefix, bidder))
    }

    fn menu(
        &self,
        index: usize,
        _hand: Hand,
        settings: Settings,
        prefix: AuctionState,
        bidder: &mut Bidder,
    ) -> Result<Vec<Price>, String> {
        let observed = self.0[index].observed;
        let mut menu = Vec::new();
        #[cfg(all(test, feature = "rl"))]
        let mut costs = Vec::new();
        #[cfg(all(test, feature = "rl"))]
        meter::init();
        if matches!(observed, Action::Bid(_)) {
            let legal = prefix.legal_bids();
            #[cfg(all(test, feature = "rl"))]
            let (legal, mut ladder) = {
                let mut bids = legal;
                if meter::sharing() {
                    bids.reverse();
                }
                (bids, meter::Ladder::new())
            };
            for bid in legal {
                #[cfg(all(test, feature = "rl"))]
                pools::action(bid);
                let mut run = || bidder.price(prefix, bid, settings.width);
                #[cfg(all(test, feature = "rl"))]
                let points = {
                    let (value, cost) =
                        ladder.price(_hand, prefix, bid, settings.worlds, &mut run)?;
                    costs.push(cost);
                    value
                };
                #[cfg(not(all(test, feature = "rl")))]
                let points = run()?;
                menu.push(Price::new(Action::Bid(bid), points));
            }
            #[cfg(all(test, feature = "rl"))]
            if meter::sharing() {
                menu.reverse();
                costs.reverse();
            }
        } else {
            if prefix.next_bidder().is_some()
                || prefix.primary != Some(0)
                || prefix.bid.action != BidAction::Vraag
            {
                return Err("expected unjoined Vraag".into());
            }
            #[cfg(all(test, feature = "rl"))]
            let start = meter::tick();
            menu.push(Price::new(Action::Accept, bidder.standing_value(prefix)?));
            #[cfg(all(test, feature = "rl"))]
            costs.push(meter::capture(start));
            #[cfg(all(test, feature = "rl"))]
            costs.push(meter::Tally::default());
            menu.push(Price::new(Action::Decline, 0.));
        }
        settings.normalize(&mut menu);
        #[cfg(all(test, feature = "rl"))]
        crate::table::aware::transform(settings, &mut menu);
        #[cfg(all(test, feature = "rl"))]
        for (&r, t) in menu.iter().zip(costs) {
            meter::emit(index, self.0[index], settings.worlds, Some(r), t);
        }
        Ok(menu)
    }

    /// Keep the public state transition for every action. Only other
    /// actors' choices supply likelihood factors. Never use raw products.
    pub fn log_weight(
        &self,
        proposal: Proposal<'_>,
        settings: Settings,
        mut inspect: impl FnMut(usize, Event, Option<Hand>, &[Price], f64),
    ) -> Result<f64, String> {
        settings.validate()?;
        #[cfg(all(test, feature = "rl"))]
        meter::begin(proposal.observer);
        let original = if proposal.fixed_outer {
            None
        } else {
            Some(proposal.original()?)
        };
        let mut log = 0.;
        let mut count = 0usize;
        for (index, &event) in self.0.iter().enumerate() {
            budget::check_time()?;
            #[cfg(all(test, feature = "rl"))]
            meter::proposal(proposal, index, event);
            if let Some(hands) = original.filter(|_| event.actor != proposal.observer) {
                let hand = hands[event.actor as usize];
                #[cfg(not(all(test, feature = "rl")))]
                let menu = self.prices(index, hand, settings)?;
                #[cfg(all(test, feature = "rl"))]
                let menu = crate::table::aware::reuse::prices(
                    self,
                    index,
                    proposal.observer,
                    hand,
                    settings,
                )?;
                let p = menu
                    .iter()
                    .find(|r| r.action == event.observed)
                    .ok_or("observed bid outside legal menu")?
                    .probability;
                if !p.is_finite() || p <= 0. || p > 1. {
                    return Err("invalid policy mass".into());
                }
                let factor = p.ln();
                inspect(index, event, Some(hand), &menu, factor);
                log += factor;
                count += 1;
            } else {
                inspect(index, event, None, &[], 0.);
            }
        }
        Ok(log / (count.max(1) as f64).powf(settings.exponent))
    }
}

/// Controls for a single decision. The history is
/// cloned at the branch boundary, never shared across candidate actions.
#[derive(Clone, Copy, Debug)]
pub(super) struct Config {
    pub outer: Settings,
    pub inner: Option<Settings>,
    pub fixed_outer: bool,
}

#[derive(Clone, Debug)]
pub(super) struct Model {
    pub config: Config,
    pub history: History,
}

impl Config {
    /// Provisional #38 controls. Price only outer proposals in this candidate.
    /// No fitted ratios or voluntary card evidence, including in continuations.
    pub fn candidate(search_seed: u64, fixed_outer: bool) -> Self {
        Self {
            outer: Settings {
                worlds: 4,
                width: 2,
                scale: 2.,
                mixture: 0.05,
                exponent: 0.5,
                seed: search_seed ^ 0x2fee_8749_d38d_86b4,
            },
            inner: None,
            fixed_outer,
        }
    }
}

impl Model {
    pub fn weight(&self, proposal: Proposal, root: bool) -> Result<f64, String> {
        let settings = if root {
            #[cfg(all(test, feature = "rl"))]
            crate::table::aware::reuse::sweep();
            self.config.outer
        } else if let Some(inner) = self.config.inner {
            inner
        } else {
            return Ok(1.);
        };
        #[cfg(all(test, feature = "rl"))]
        let start = snapshot();
        let mut _events = 0;
        let log = self
            .history
            .log_weight(proposal, settings, |_, _, hand, _, _| {
                _events += u64::from(hand.is_some());
            })?;
        #[cfg(all(test, feature = "rl"))]
        charge(start, root, _events);
        // Relative weights are measured against the first proposal. Reject
        // unsupported dynamic ranges instead of silently flooring rare bids.
        let w = log.exp();
        if !w.is_normal() || !(1. / w).powi(4).is_finite() {
            return Err("unsupported likelihood range for paired moments".into());
        }
        Ok(w)
    }
}
