// Fixed-work Plan::width() is one at both outer pins. Keep unrelated
// fixture tests out of the measured stream even in a parallel test runner.
use super::sampler_bench::Counts;
use std::cell::RefCell;

thread_local! {
    static ACTIVE: RefCell<Option<Counts>> = const { RefCell::new(None) };
}

pub(super) fn count(f: impl FnOnce() -> Result<(), String>) -> Result<Counts, String> {
    assert!(ACTIVE.replace(Some(Counts::default())).is_none());
    let result = f();
    let counts = ACTIVE.take().unwrap();
    result.map(|()| counts)
}

fn record(f: impl FnOnce(&mut Counts)) {
    ACTIVE.with_borrow_mut(|current| {
        if let Some(counts) = current {
            f(counts);
        }
    });
}

pub(crate) fn split(retained: usize) {
    record(|c| {
        c.splits += 1;
        c.capacity += retained as u64;
    });
}

// Synthetic controls built through the historical Game, independent of
// the seeded discovery panel. Each seat starts with a single suit.
fn fixture(swaps: &[(usize, &str, &str)], prefix: &[usize]) -> Game {
    use crate::Card;
    let mut hands = std::array::from_fn(|seat| Hand(0x1fff << (13 * seat)));
    for &(seat, give, take) in swaps {
        let give = Card::parse(give).unwrap();
        let take = Card::parse(take).unwrap();
        assert!(hands[0].remove(give) && hands[seat].remove(take));
        hands[0].insert(take).unwrap();
        hands[seat].insert(give).unwrap();
    }
    let mut g = Game::start(hands, 3, Card::parse("S2").unwrap());
    for &id in prefix {
        g.step(id).unwrap();
    }
    g
}

const THREE: &[(usize, &str, &str)] = &[(1, "H2", "CA"), (2, "H3", "DA")];
const FOUR: &[(usize, &str, &str)] = &[(1, "H2", "CA"), (2, "H3", "DA"), (3, "HK", "SA")];
