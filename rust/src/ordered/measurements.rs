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

/// One ledger per serial synthetic request file. Charge a complete teacher
/// decision or proposal (both A and B), even when pricing returns an error.
#[derive(Default)]
pub(crate) struct VisitCap {
    pub limit: Option<u64>,
    pub used: u64,
}

impl VisitCap {
    pub fn read() -> Result<Self, Box<dyn std::error::Error>> {
        let limit = std::env::var_os("WIEZEN_VISIT_CAP")
            .map(|s| s.to_string_lossy().parse())
            .transpose()?;
        Ok(Self { limit, used: 0 })
    }

    pub fn call<T>(&mut self, work: impl FnOnce() -> Result<T, String>) -> Result<T, String> {
        let Some(limit) = self.limit else {
            return work();
        };
        if self.used >= limit {
            return Err("visit cap exhausted before next call".into());
        }
        budget::reset_visits();
        let result = work();
        self.used = self
            .used
            .checked_add(budget::last_tree_visits())
            .ok_or("visit overflow")?;
        if self.used > limit {
            return Err(format!("visit cap exceeded by {}", self.used - limit));
        }
        result.map_err(|e| format!("{e} after {} visits", self.used))
    }

    pub fn finish(self) {
        if let Some(limit) = self.limit {
            println!("charged {} {}", self.used, limit - self.used);
        }
    }
}

#[test]
fn inclusive_proposal_cap_debits_failures_and_stops_before_another_call() {
    let mut cap = VisitCap {
        limit: Some(5),
        used: 0,
    };
    cap.call(|| {
        budget::record_visits(2);
        budget::record_visits(3);
        Ok(())
    })
    .unwrap();
    assert_eq!(cap.used, 5);
    assert!(cap.call::<()>(|| panic!("should not start")).is_err());
    cap.limit = Some(6);
    let error = cap.call(|| {
        budget::record_visits(4);
        Ok(())
    });
    assert_eq!(error.unwrap_err(), "visit cap exceeded by 3");
    cap.limit = Some(20);
    let error = cap.call::<()>(|| {
        budget::record_visits(1);
        Err("cancelled".into())
    });
    assert_eq!(error.unwrap_err(), "cancelled after 10 visits");
    assert_eq!(cap.used, 10);
}

#[derive(Default, Debug)]
pub(crate) struct Cost {
    pub calls: u64,
    pub events: u64,
    pub worlds: u64,
    pub visits: u64,
}

#[derive(Default)]
pub(crate) struct Trace {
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
