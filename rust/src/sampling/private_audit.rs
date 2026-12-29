//! Test-only deterministic work and stream counters for fixed comparisons.
use super::{Card, Hand};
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
#[derive(Default)]
struct Digest(u64, u64);
impl Digest {
    fn add(&mut self, value: u64) {
        self.0 += 1;
        self.1 = (self.1 ^ value).wrapping_mul(0x100000001b3);
    }
}
#[derive(Default)]
struct Audit {
    by_kind: [Counts; 8],
    current: usize,
    tickets: Digest,
    deals: Digest,
    steps: Digest,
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
pub(crate) fn root_tickets<T>(f: impl FnOnce() -> T) -> (T, u64) {
    assert!(AUDIT.replace(Some(Audit::default())).is_none());
    let result = f();
    let tickets = AUDIT.take().unwrap().tickets;
    (result, tickets.1)
}

pub(crate) fn run<T>(label: &str, f: impl FnOnce() -> T) -> T {
    assert!(AUDIT.replace(Some(Audit::default())).is_none());
    let result = f();
    let a = AUDIT.take().unwrap();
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
