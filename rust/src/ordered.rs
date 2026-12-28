//! Test-only ordered auction scorer. The estimator has no access to the
//! table, truth labels, search RNG, future cards or an actual hidden hand.
use crate::{auction::Bidder, budget, sampling::Exchange, AuctionState, Bid, BidAction, Hand};
use std::cell::Cell;

thread_local! {
    static WORLDS: Cell<u64> = const { Cell::new(0) };
}

pub(super) fn count_worlds(n: usize) {
    WORLDS.with(|x| x.set(x.get() + n as u64));
}

pub(super) fn worlds() -> u64 {
    WORLDS.with(Cell::get)
}

/// All statistical choices are supplied by the offline caller. No defaults
/// are inferred from the old pairwise table or from the outcome of a deal.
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
    fn prices(&self, index: usize, hand: Hand, settings: Settings) -> Result<Vec<Price>, String> {
        let first = self.0[0].prefix;
        let declaration = match first.bid.action {
            kind @ (BidAction::Troel | BidAction::Troela) => {
                Some((kind.label(), first.primary.ok_or("missing caller")?, None))
            }
            _ => None,
        };
        let Event {
            actor,
            prefix,
            observed,
        } = self.0[index];
        let seed = settings.seed
            ^ 0xc653_48ef_0125_9b71
            ^ (index as u64).wrapping_mul(0x9e37_79b9_7f4a_7c15);
        let mut bidder = Bidder::sample(actor, hand, prefix, declaration, seed, settings.worlds)?;
        let mut menu = Vec::new();
        if matches!(observed, Action::Bid(_)) {
            for bid in prefix.legal_bids() {
                let points = bidder.price(prefix, bid, settings.width)?;
                menu.push(Price::new(Action::Bid(bid), points));
            }
        } else {
            if prefix.next_bidder().is_some()
                || prefix.primary != Some(actor)
                || prefix.bid.action != BidAction::Vraag
            {
                return Err("expected unjoined Vraag".into());
            }
            menu.push(Price::new(Action::Accept, bidder.standing_value(prefix)?));
            menu.push(Price::new(Action::Decline, 0.));
        }
        settings.normalize(&mut menu);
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
        let original = if proposal.fixed_outer {
            None
        } else {
            Some(proposal.original()?)
        };
        let mut log = 0.;
        let mut count = 0usize;
        for (index, &event) in self.0.iter().enumerate() {
            budget::check_time()?;
            if let Some(hands) = original.filter(|_| event.actor != proposal.observer) {
                let hand = hands[event.actor as usize];
                let menu = self.prices(index, hand, settings)?;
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

/// Explicit controls for a single synthetic decision. The history is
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

impl Model {
    pub fn weight(&self, proposal: Proposal, root: bool) -> Result<f64, String> {
        let settings = if root {
            self.config.outer
        } else if let Some(inner) = self.config.inner {
            inner
        } else {
            return Ok(1.);
        };
        let start = snapshot();
        let mut events = 0;
        let log = self
            .history
            .log_weight(proposal, settings, |_, _, hand, _, _| {
                events += u64::from(hand.is_some());
            })?;
        charge(start, root, events);
        // Relative weights are measured against the first proposal. Reject
        // unsupported dynamic ranges instead of silently flooring rare bids.
        let w = log.exp();
        if !w.is_normal() || !(1. / w).powi(4).is_finite() {
            return Err("unsupported likelihood range for paired moments".into());
        }
        Ok(w)
    }
}

#[derive(Default, Debug)]
pub(super) struct Cost {
    pub calls: u64,
    pub events: u64,
    pub worlds: u64,
    pub visits: u64,
}

#[derive(Default)]
pub(super) struct Trace {
    pub outer: Cost,
    pub inner: Cost,
    pub effort: usize,
    pub card_draws: u64,
    pub exchange_draws: u64,
    pub vraag: [[u64; 4]; 2],
    pub samples: Vec<Sample>,
    // Width-one auction sweeps finish all trajectories before applying
    // the common relative weight. Consume each pending outcome once.
    pub pending: [Option<Joined>; 28],
}

pub(super) struct Sample {
    pub confirm: bool,
    pub index: usize,
    pub points: f64,
    pub weight: f64,
    pub stands: bool,
    pub joined: Option<Joined>,
}

thread_local! {
    static TRACE: std::cell::RefCell<Option<Trace>> = const { std::cell::RefCell::new(None) };
}

/// Fixed sweeps use batch width one and remain on the caller's thread.
pub(super) fn collect<T>(effort: usize, f: impl FnOnce() -> T) -> (T, Trace) {
    assert!(TRACE
        .replace(Some(Trace {
            effort,
            ..Default::default()
        }))
        .is_none());
    let result = f();
    (result, TRACE.take().unwrap())
}

pub(super) fn effort() -> Option<usize> {
    TRACE.with_borrow(|t| t.as_ref().map(|t| t.effort))
}

pub(super) fn trace(update: impl FnOnce(&mut Trace)) {
    TRACE.with_borrow_mut(|t| {
        if let Some(t) = t {
            update(t);
        }
    });
}

pub(super) fn snapshot() -> (u64, u64) {
    (worlds(), budget::last_tree_visits())
}

pub(super) fn charge(start: (u64, u64), outer: bool, events: u64) {
    trace(|t| {
        let cost = if outer { &mut t.outer } else { &mut t.inner };
        cost.calls += 1;
        cost.events += events;
        cost.worlds += worlds() - start.0;
        cost.visits += budget::last_tree_visits() - start.1;
    });
}

#[derive(Clone, Copy)]
pub(super) struct Joined {
    pub asker: u8,
    pub joiner: u8,
    pub won: [u8; 4],
}

impl Joined {
    pub fn from_play(spec: crate::ContractSpec, won: [u8; 4]) -> Option<Self> {
        if spec.kind != crate::ContractKind::VraagWithPartner {
            return None;
        }
        // This contract is scored per trick and cannot settle early.
        assert_eq!(won.iter().sum::<u8>(), 13);
        Some(Self {
            asker: spec.declarer.0,
            joiner: spec.partner.unwrap().0,
            won,
        })
    }
}
