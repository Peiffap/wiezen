//! Exact reuse experiment for the frozen generation driver only.
use super::{id, Action, Case, Price, Settings, EXTRA};
use crate::{ordered::History, Hand};
use std::cell::RefCell;
use std::collections::HashMap;

// A sweep has a single initial auction, model, event seed and inner effort.
// A menu precedes its observed action. Earlier actions are part of the key,
// including observations omitted from this observer's likelihood.
#[derive(Hash, Eq, PartialEq)]
struct Key {
    observer: u8,
    actor: u8,
    hand: u64,
    prior: Box<[(u8, u8)]>,
    bidding: bool,
}
impl Key {
    fn new(h: &History, i: usize, observer: u8, hand: Hand) -> Self {
        Self {
            observer,
            actor: h.0[i].actor,
            hand: hand.0,
            prior: h.0[..i]
                .iter()
                .map(|e| (e.actor, u8::try_from(id(e.observed)).unwrap()))
                .collect(),
            bidding: matches!(h.0[i].observed, Action::Bid(_)),
        }
    }
}

struct Entry {
    menu: Box<[Price]>,
    unsupported: bool,
}
#[derive(Default)]
struct Cache {
    menus: HashMap<Key, Entry>,
    verify: bool,
    bytes: usize,
    peak: usize,
    hits: u64,
    misses: u64,
    saved: u64,
}
thread_local! {
    static CACHE: RefCell<Option<Cache>> = const { RefCell::new(None) };
}
pub(crate) fn sweep() {
    CACHE.with_borrow_mut(|cache| {
        if let Some(c) = cache {
            c.menus.clear();
            c.bytes = 0;
        }
    })
}

pub(crate) fn prices(
    h: &History,
    i: usize,
    observer: u8,
    hand: Hand,
    s: Settings,
) -> Result<Vec<Price>, String> {
    let price = || h.prices(i, hand, s);
    // Only the inner policy has this fixed one-world setting. Its prices use
    // the unconditioned standing bidder, so pricing cannot call us recursively.
    if s.worlds != 1 || !super::active() {
        return price();
    }
    CACHE.with_borrow_mut(|slot| {
        let Some(c) = slot else { return price() };
        let key = Key::new(h, i, observer, hand);
        let before = EXTRA.get().unsupported[1];
        if let Some(entry) = c.menus.get(&key) {
            c.hits += 1;
            if c.verify {
                let m = price()?;
                assert_eq!(m.len(), entry.menu.len());
                for (p, q) in m.iter().zip(&entry.menu) {
                    assert_eq!(p.action, q.action);
                    assert_eq!(p.points.to_bits(), q.points.to_bits());
                    assert_eq!(p.probability.to_bits(), q.probability.to_bits());
                }
                assert_eq!(EXTRA.get().unsupported[1] != before, entry.unsupported);
                return Ok(m);
            }
            super::forecast_count(1, entry.unsupported);
            c.saved += entry.menu.len() as u64;
            return Ok(entry.menu.to_vec());
        }
        let menu = price()?;
        c.misses += 1;
        c.bytes += std::mem::size_of::<(Key, Entry)>()
            + std::mem::size_of_val(&*key.prior)
            + std::mem::size_of_val(menu.as_slice());
        c.peak = c.peak.max(c.bytes);
        c.menus.insert(
            key,
            Entry {
                menu: menu.clone().into_boxed_slice(),
                unsupported: EXTRA.get().unsupported[1] != before,
            },
        );
        Ok(menu)
    })
}

fn probe<T>(verify: bool, f: impl FnOnce() -> T) -> (T, Cache) {
    assert!(CACHE
        .replace(Some(Cache {
            verify,
            ..Cache::default()
        }))
        .is_none());
    let result = f();
    (result, CACHE.take().unwrap())
}

pub(super) fn trial<T>(i: usize, f: impl FnOnce() -> T) -> T {
    let verify = match std::env::var("WIEZEN_AWARE_REUSE").as_deref() {
        Ok("verify") => true,
        Ok("on") => false,
        Err(std::env::VarError::NotPresent) => return f(),
        _ => panic!("expected on or verify"),
    };
    let (result, c) = probe(verify, f);
    eprintln!(
        "reuse {i} {verify} {} {} {} {}",
        c.hits, c.misses, c.saved, c.peak
    );
    result
}

#[test]
fn frozen_reuse_is_local_and_exact() {
    // Give opening menus a supported fit row and retain raw backoff on
    // narrower menus. This synthetic prior tests bookkeeping only.
    let g = super::Game::deal(0);
    let menu = Case::proxy(&g, 1, 77);
    let model = super::Frozen(vec![super::fit_from(&menu, 1, id(menu[0].action))]);
    let mut savings = 0;
    for ids in [
        vec![],
        vec![53],
        vec![52, 53, 52, 52],
        vec![72],
        vec![53, 52, 52, 52],
    ] {
        let case = Case {
            deal: 0,
            ids,
            stream: 8878,
            draws: 2,
            effort: 2,
        };
        let g = case.game();
        let run = || super::measure(&g, case.settings(), Some(&model), 4, 50_000_000).unwrap();
        let control = run();
        let (checked, c) = probe(true, run);
        let (cached, m) = probe(false, run);
        assert_eq!(control.visits, checked.visits);
        assert_eq!((c.hits, c.misses, c.peak), (m.hits, m.misses, m.peak));
        assert_eq!(m.hits + m.misses, control.trace.inner.events);
        for r in [&checked, &cached] {
            assert_eq!(r.choice, control.choice);
            assert_eq!(
                r.review.effective.to_bits(),
                control.review.effective.to_bits()
            );
            assert_eq!(r.review.actions, control.review.actions);
            assert_eq!(r.review.gaps, control.review.gaps);
            assert_eq!(r.trace.vraag, control.trace.vraag);
            assert_eq!(r.extra.calls, control.extra.calls);
            assert_eq!(r.extra.unsupported, control.extra.unsupported);
            assert_eq!(
                r.visits - r.trace.inner.visits,
                control.visits - control.trace.inner.visits
            );
        }
        assert_eq!(control.trace.samples.len(), cached.trace.samples.len());
        for (a, b) in control.trace.samples.iter().zip(&cached.trace.samples) {
            assert_eq!(
                (a.confirm, a.index, a.stands),
                (b.confirm, b.index, b.stands)
            );
            assert_eq!(a.points.to_bits(), b.points.to_bits());
            assert_eq!(a.weight.to_bits(), b.weight.to_bits());
        }
        savings += control.visits - cached.visits;
        assert!(CACHE.with_borrow(Option::is_none));
    }
    assert!(savings > 0);
}
