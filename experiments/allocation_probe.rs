//! Only compiled in a temporary archive by experiments.allocation_audit.
use super::*;
use crate::{budget, Hand};
use std::cell::{Cell, RefCell};
use std::collections::HashSet;
use std::time::Instant;

type World = ([u64; 4], f64);

thread_local! {
    pub(crate) static EFFORT: Cell<usize> = const { Cell::new(4) };
    pub(crate) static SALT: Cell<u64> = const { Cell::new(0) };
    pub(crate) static PRIVATE: Cell<u64> = const { Cell::new(0) };
    pub(crate) static FINALISTS: Cell<u128> = const { Cell::new(0) };
    static WORLDS: RefCell<Vec<World>> = const { RefCell::new(Vec::new()) };
}

// Audit only the sampled root worlds. No observed holdings or estimates
// are read back by the search. Card decisions use unit weights in Rust A.
pub(crate) fn record(deal: &[Hand; 4], weight: f64) {
    WORLDS.with_borrow_mut(|v| v.push((deal.map(|h| h.0), weight)));
}

fn ess(worlds: &[World]) -> f64 {
    let mass: f64 = worlds.iter().map(|w| w.1).sum();
    mass * mass / worlds.iter().map(|w| w.1 * w.1).sum::<f64>()
}

fn search(
    g: &Game,
    seed: u64,
    draws: usize,
    effort: usize,
    salt: u64,
    review: Option<&mut baseline::Review>,
) -> (usize, Work, Vec<World>) {
    let mut plan = budget::Plan::timed(Instant::now(), 1, seed);
    plan.review = review.is_some();
    plan.fixed = draws;
    EFFORT.set(effort);
    SALT.set(salt);
    PRIVATE.set(0);
    FINALISTS.set(0);
    WORLDS.with_borrow_mut(Vec::clear);
    let mut work = Work::default();
    let action = baseline::select(g, plan, &mut work, review).unwrap();
    let worlds = WORLDS.take();
    assert_eq!(worlds.len(), draws);
    assert_eq!(
        work.draws + work.auction.draws + work.auction.confirmations,
        draws as u64
    );
    assert_eq!(work.eliminated, 0);
    assert!(g.legal().contains(&action));
    (action, work, worlds)
}

fn check(g: &Game, tag: u64, n: u64, seed: u64, vary: bool) {
    let bid = g.phase == Phase::Auction;
    let width = g.legal().len();
    let phase = if bid { "bid" } else { "play" };
    let kind = if bid {
        format!("bids_{}", g.bids.len())
    } else {
        g.contract().replace(' ', "_")
    };
    let prefix = if vary { "depth " } else { "" };
    let reviews = [3, 4].map(|j: u64| {
        let review = |effort| {
            let mut r = baseline::Review::default();
            let (choice, work, worlds) =
                search(g, ((tag + j) << 56) + n, 48, effort, 0, Some(&mut r));
            assert_eq!(work.full + work.auction.full, 48 * width as u64);
            assert!(r.actions.iter().all(|x| x.2 == 48));
            if vary {
                let visits = budget::last_tree_visits();
                let private = PRIVATE.get();
                print!("depth review {seed} {j} {effort} {visits} {private} {choice}");
                for (id, value, _, _) in &r.actions {
                    print!(" {id} {value}");
                }
                println!();
            }
            (choice, r, worlds)
        };
        let (choice, r, worlds) = review(12);
        if vary {
            for effort in [4, 20] {
                assert_eq!(review(effort).2, worlds);
            }
        }
        (choice, r)
    });
    if vary && !bid {
        // Label choices after review with the same conservative groups as
        // the app. No grouping or score sharing in the searches themselves.
        let visible = g.public.iter().fold(0, |mask, h| mask | h.0);
        let cards = Hand(g.legal().iter().fold(0, |mask, &i| mask | (1 << i)));
        println!("depth ranks {seed} {}", cards.representatives(!visible).0);
    }
    let best = reviews.each_ref().map(|r| r.0);
    for outer in 0..2 {
        let key = ((tag + 1 + outer) << 56) + n;
        let mut reference = Vec::new();
        for (draws, effort) in [(32, 4), (16, 8)] {
            for inner in 0..2 {
                let (action, work, worlds) = search(g, key, draws, effort, inner << 55, None);
                if reference.is_empty() {
                    reference = worlds.clone();
                }
                // Both schedules start at sample zero. On the deep bid
                // schedule the second eight draws are confirmations.
                assert_eq!(worlds, reference[..draws]);
                let visits = budget::last_tree_visits();
                let private = PRIVATE.get();
                let full = work.full + work.auction.full;
                let confirmation = work.auction.confirmations as usize;
                assert_eq!(confirmation, if bid { draws / 2 } else { 0 });
                let screen = draws - confirmation;
                let finalists = FINALISTS.get();
                assert_eq!(
                    full as usize,
                    screen * width + confirmation * finalists.count_ones() as usize
                );
                assert!(!bid || (finalists >> action) & 1 == 1);
                let covered = best.map(|a| u8::from(!bid || (finalists >> a) & 1 == 1));
                let [a, b] = reviews
                    .each_ref()
                    .map(|(_, r)| r.actions.iter().find(|x| x.0 == action).unwrap().1);
                let distinct = worlds.iter().map(|w| w.0).collect::<HashSet<_>>().len();
                let initial = ess(&worlds[..screen]);
                let final_ess = ess(&worlds[confirmation..]);
                let [first, second] = best;
                let [keep1, keep2] = covered;
                println!("{prefix}allocation {phase} {n} {seed} {kind} {width} {outer} {inner} {draws} {action} {visits} {private} {full} {distinct} {initial} {final_ess} {first} {second} {keep1} {keep2} {a} {b}");
            }
        }
    }
}

#[test]
fn allocation_screen() {
    block(145, false);
}

#[test]
fn review_depth() {
    block(161, true);
}

fn block(start: u64, vary: bool) {
    cases(start, 32, 48, |g, tag, n, seed| {
        check(g, tag, n, seed, vary)
    })
}

fn cases(start: u64, bids: u64, cards: u64, visit: impl Fn(&Game, u64, u64, u64)) {
    for (tag, scenario, count) in [
        (start, "ordinary_bid", bids),
        (start + 6, "ordinary_play", cards),
    ] {
        let mut n = 0;
        for seed in tag << 56.. {
            let Some((path, _, _, _, _, _, obs)) = generate(seed, scenario).unwrap() else {
                continue;
            };
            let g = replay(seed, &path).unwrap();
            if g.phase == Phase::Alone {
                continue;
            }
            assert_eq!(fingerprint(&g), obs);
            assert!(g.legal().len() > 1);
            assert_eq!(g.phase == Phase::Auction, scenario == "ordinary_bid");
            visit(&g, tag, n, seed);
            n += 1;
            if n == count {
                break;
            }
        }
        assert_eq!(n, count);
    }
}
