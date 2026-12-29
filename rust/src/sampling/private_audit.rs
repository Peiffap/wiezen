//! Test-only deterministic work and stream counters for fixed comparisons.
use super::{Card, Hand};
use crate::Bid;
use std::cell::RefCell;

#[derive(Default)]
pub(crate) struct Counts {
    plans: u64,
    draws: u64,
    pub considered: u64,
    pub splits: u64,
    pub attempts: u64,
    pub heap: usize,
    pub bytes: usize,
    pub peak: usize,
}
#[derive(Default, Debug, PartialEq, Eq)]
pub(crate) struct Digest(pub u64, pub u64);
impl Digest {
    fn add(&mut self, value: u64) {
        self.0 += 1;
        self.1 = (self.1 ^ value).wrapping_mul(0x100000001b3);
    }
}
#[derive(Default)]
struct Audit {
    probe: Option<Probe>,
    by_kind: [Counts; 8],
    current: usize,
    tickets: Digest,
    deals: Digest,
    steps: Digest,
}
#[derive(Default)]
pub(crate) struct Probe {
    pub first_four: u64,
    pub worlds: Digest,
    pub events: Digest,
    pub prices: Vec<(Bid, f64)>,
    pub path: [Digest; 3],
}

fn inspect(f: impl FnOnce(&mut Probe)) {
    update(|a| {
        if let Some(p) = &mut a.probe {
            f(p);
        }
    });
}

pub(crate) fn world(ticket: u64, hands: [Hand; 4], seats: [u64; 4]) {
    inspect(|p| {
        p.worlds.add(ticket);
        for h in hands {
            p.worlds.add(h.0);
        }
        for seed in seats {
            p.worlds.add(seed);
        }
        if p.worlds.0 == 4 * 9 {
            p.first_four = p.worlds.1;
        }
    });
}

pub(crate) fn event(index: usize, seat: u8, seed: u64) {
    inspect(|p| {
        p.events.add(index as u64);
        p.events.add(seat.into());
        p.events.add(seed);
    });
}

pub(crate) fn price(bid: Bid, value: f64) {
    inspect(|p| p.prices.push((bid, value)));
}

pub(crate) fn capture<T>(f: impl FnOnce() -> T) -> (T, Probe) {
    let (result, a) = measure(Some(Probe::default()), f);
    let mut probe = a.probe.unwrap();
    probe.path = [a.tickets, a.deals, a.steps];
    (result, probe)
}
thread_local! {
    static AUDIT:RefCell<Option<Audit>> = const {RefCell::new(None)};
}
fn update(f: impl FnOnce(&mut Audit)) {
    AUDIT.with_borrow_mut(|a| {
        if let Some(a) = a {
            f(a)
        }
    });
}
pub(crate) fn start(
    declaration: Option<(&str, u8, Option<u8>)>,
    opening: Option<Card>,
    voids: [u8; 4],
) {
    update(|a| {
        let kind = match declaration {
            None => 0,
            Some((_, _, Some(_))) if opening.is_some() => 1,
            Some(("Troel", ..)) => 2,
            Some(_) => 3,
        };
        a.current = kind * 2 + usize::from(voids != [0; 4]);
        a.by_kind[a.current].plans += 1;
    });
}
pub(crate) fn note(f: impl FnOnce(&mut Counts)) {
    update(|a| f(&mut a.by_kind[a.current]));
}
pub(crate) fn record(hands: [Hand; 4]) {
    update(|a| {
        a.by_kind[a.current].draws += 1;
        for hand in hands {
            a.deals.add(hand.0);
        }
    });
}
pub(crate) fn step(actor: u8, index: u8) {
    update(|a| a.steps.add(u64::from(actor) * 64 + u64::from(index)));
}
pub(crate) fn ticket(width: u32, count: u128, word: u128, accepted: bool) {
    update(|a| {
        a.tickets.add(u64::from(width) + u64::from(accepted));
        for n in [count, word] {
            a.tickets.add(n as u64);
            a.tickets.add((n >> 64) as u64);
        }
    });
}
fn measure<T>(probe: Option<Probe>, f: impl FnOnce() -> T) -> (T, Audit) {
    assert!(AUDIT
        .replace(Some(Audit {
            probe,
            ..Audit::default()
        }))
        .is_none());
    let result = f();
    (result, AUDIT.take().unwrap())
}
pub(crate) fn run<T>(label: &str, f: impl FnOnce() -> T) -> T {
    let (result, a) = measure(None, f);
    for (i, c) in a.by_kind.into_iter().enumerate() {
        if c.plans > 0 {
            println!("capacity {label} {i} {} {} {}", c.heap, c.bytes, c.peak);
            println!(
                "plan {label} {i} {} {} {} {} {}",
                c.plans, c.draws, c.considered, c.splits, c.attempts
            );
        }
    }
    for (key, d) in [
        ("tickets", a.tickets),
        ("deals", a.deals),
        ("path", a.steps),
    ] {
        println!("digest {label} {key} {} {:016x}", d.0, d.1);
    }
    result
}
