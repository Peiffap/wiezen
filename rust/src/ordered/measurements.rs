//! Synthetic development diagnostics only.
use crate::budget;
use std::cell::Cell;

thread_local! {
    static WORLDS: Cell<u64> = const { Cell::new(0) };
}

pub(crate) fn count_worlds(n: usize) {
    WORLDS.with(|x| x.set(x.get() + n as u64));
}

pub(crate) fn worlds() -> u64 {
    WORLDS.with(Cell::get)
}

#[derive(Default, Debug)]
pub(crate) struct Cost {
    pub calls: u64,
    pub events: u64,
    pub worlds: u64,
    pub visits: u64,
}

/// Only the fixed, serial outer diagnostic varies the price RNG. Each
/// completed call consumed exactly one accepted outer deal. Ticket retries,
/// pruning and confirmation never advance or restart a separate counter.
#[derive(Clone, Copy, PartialEq, Default)]
pub(crate) enum Streams {
    #[default]
    Shared,
    Proposal,
}
impl Streams {
    pub fn at(self, mut settings: super::Settings, i: u64) -> super::Settings {
        if self == Self::Proposal {
            assert!(u32::try_from(i).is_ok());
            settings.seed ^= (i << 32).wrapping_mul(super::EVENT_STRIDE);
        }
        settings
    }
}
pub(super) fn proposal_settings(settings: super::Settings) -> super::Settings {
    TRACE.with_borrow_mut(|trace| {
        let Some(t) = trace else { return settings };
        let settings = t.streams.at(settings, t.outer.calls);
        if t.streams == Streams::Proposal {
            t.price_seeds.push(settings.seed);
        }
        settings
    })
}
#[derive(Default)]
pub(crate) struct Trace {
    pub streams: Streams,
    pub price_seeds: Vec<u64>,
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

pub(crate) struct Sample {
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
pub(crate) fn collect<T>(effort: usize, f: impl FnOnce() -> T) -> (T, Trace) {
    assert!(TRACE
        .replace(Some(Trace {
            effort,
            ..Default::default()
        }))
        .is_none());
    let result = f();
    (result, TRACE.take().unwrap())
}

pub(crate) fn effort() -> Option<usize> {
    TRACE.with_borrow(|t| t.as_ref().map(|t| t.effort))
}

pub(crate) fn trace(update: impl FnOnce(&mut Trace)) {
    TRACE.with_borrow_mut(|t| {
        if let Some(t) = t {
            update(t);
        }
    });
}

pub(crate) fn snapshot() -> (u64, u64) {
    (worlds(), budget::last_tree_visits())
}

pub(crate) fn charge(start: (u64, u64), outer: bool, events: u64) {
    trace(|t| {
        let cost = if outer { &mut t.outer } else { &mut t.inner };
        cost.calls += 1;
        cost.events += events;
        cost.worlds += worlds() - start.0;
        cost.visits += budget::last_tree_visits() - start.1;
    });
}

#[derive(Clone, Copy)]
pub(crate) struct Joined {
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
