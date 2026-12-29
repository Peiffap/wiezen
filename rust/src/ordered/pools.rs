//! Matched responder forecasts. Full allocations stay inside this test.
use super::{meter, History, Price, Settings};
use crate::{budget, table::ordered_probe::id, Bid, Hand};
use std::{cell::RefCell, fmt::Write};

#[derive(Clone, PartialEq)]
pub(crate) struct Draw {
    root: usize,
    action: Option<Bid>,
    actor: u8,
    seed: u64,
    ticket: u64,
    pub hands: [Hand; 4],
    pub seeds: [u64; 4],
}

#[derive(Default, PartialEq)]
struct Log {
    action: Option<Bid>,
    draws: Vec<Draw>,
    visits: u64,
    starts: usize,
    invites: u64,
    accepts: u64,
    calls: usize,
}

thread_local! {
    static LOG: RefCell<Option<Log>> = const { RefCell::new(None) };
}

fn record(f: impl FnOnce(&mut Log)) {
    LOG.with_borrow_mut(|slot| {
        if let Some(log) = slot {
            f(log);
        }
    })
}

pub(super) fn nested(invites: u64, accepts: u64) {
    record(|l| {
        l.invites += invites;
        l.accepts += accepts;
    });
}
pub(super) fn action(bid: Bid) {
    record(|l| l.action = Some(bid));
}
pub(crate) fn tree_start() {
    record(|l| l.starts += 1);
}
pub(crate) fn sample() {
    record(|l| l.calls += 1);
}
pub(crate) fn draw(actor: u8, seed: u64, ticket: u64, hands: [Hand; 4], seeds: [u64; 4]) {
    record(|l| {
        // A further invitation or opt-out inherits its parent's absolute
        // world index, including when that parent was itself a reply.
        let root = if l.action.is_some() {
            let mut parents = l.draws.iter().filter(|d| d.seeds[actor as usize] == seed);
            let n = parents.next().expect("unmatched child stream").root;
            assert!(parents.next().is_none(), "ambiguous child stream");
            n
        } else {
            l.draws.len()
        };
        l.draws.push(Draw {
            root,
            action: l.action,
            actor,
            seed,
            ticket,
            hands,
            seeds,
        });
    });
}

struct Run {
    menu: Vec<Price>,
    log: Log,
    calls: usize,
}

impl Run {
    fn measure(
        roots: &[Draw],
        f: impl FnOnce() -> Result<Vec<Price>, String>,
    ) -> Result<Self, String> {
        meter::toggle(0);
        let before = budget::last_tree_visits();
        let worlds = super::worlds();
        assert!(LOG
            .replace(Some(Log {
                draws: roots.to_vec(),
                ..Default::default()
            }))
            .is_none());
        let result = f();
        let mut log = LOG.take().unwrap();
        meter::digest_and_clear();
        let menu = result?;
        log.visits = budget::last_tree_visits() - before;
        assert_eq!(
            super::worlds() - worlds,
            (log.draws.len() - roots.len()) as u64
        );
        assert!(log.invites + log.accepts <= log.visits);
        let calls = std::mem::take(&mut log.calls);
        Ok(Self { menu, log, calls })
    }

    fn verify(&self, control: &Self, reused_bank: bool) {
        assert_eq!(self.calls + usize::from(reused_bank), control.calls);
        assert_eq!(self.menu.len(), control.menu.len());
        for (p, q) in self.menu.iter().zip(&control.menu) {
            assert_eq!(p.action, q.action);
            assert_eq!(p.points.to_bits(), q.points.to_bits());
            assert_eq!(p.probability.to_bits(), q.probability.to_bits());
        }
        // Never print sampled hands on failure.
        assert!(self.log == control.log, "different draws or work on replay");
    }

    fn work(&self, out: &mut String, kind: &str, offset: usize, n: usize) {
        let l = &self.log;
        let nested = l.draws.len() - n;
        let mut hash = 0u64;
        for d in &l.draws {
            for ticket in std::iter::once(d.ticket).chain(d.seeds) {
                hash = meter::mix_ticket(hash, ticket);
            }
        }
        // A cancelled or incomplete price never reaches this point.
        writeln!(
            out,
            "{kind} {offset} {n} {} {nested} {} {hash:016x} {} {} {} 0",
            l.visits, l.starts, l.invites, l.accepts, self.calls
        )
        .unwrap();
    }
}

fn forecast(out: &mut String, name: &str, actor: u8, menu: &[Price]) {
    let mass: f64 = menu.iter().map(|p| p.probability).sum();
    assert!((mass - 1.).abs() < 1e-12);
    for p in menu {
        assert!(p.points.is_finite() && p.probability > 0.);
        writeln!(
            out,
            "forecast {name} {actor} {} {} {}",
            id(p.action),
            p.points,
            p.probability
        )
        .unwrap();
    }
}

pub(crate) fn compare(
    h: &History,
    i: usize,
    hand: Hand,
    settings: Settings,
) -> Result<String, String> {
    if (
        settings.worlds,
        settings.width,
        settings.scale,
        settings.mixture,
        settings.exponent,
    ) != (16, 2, 2., 0.05, 0.5)
        || meter::cut()
        || meter::sharing()
        || meter::active()
        || crate::table::aware::active()
    {
        return Err("expected unmodified 16 by 2 responder prices".into());
    }
    let small = Settings {
        worlds: 4,
        ..settings
    };
    let mut bank = None;
    let continuous = Run::measure(&[], || {
        let (prefix, mut bidder) = h.bidder(i, hand, settings)?;
        let menu = h.menu(i, hand, settings, prefix, &mut bidder)?;
        bank = Some((prefix, bidder));
        Ok(menu)
    })?;
    let (prefix, mut bidder) = bank.unwrap();
    let (roots, replies) = continuous.log.draws.split_at(16);
    assert!(roots.iter().all(|d| d.action.is_none()));
    let mut blocks = Vec::new();
    let (groups, remainder) = roots.as_chunks::<4>();
    assert!(remainder.is_empty());
    for draws in groups {
        let mut block = bidder.take_block(draws);
        blocks.push(Run::measure(draws, || {
            h.menu(i, hand, small, prefix, &mut block)
        })?);
    }

    // Only Pass continues an open invitation on a volunteer menu. Its
    // nested draws are in root order, including further private opt-outs.
    assert!(replies
        .iter()
        .all(|d| d.action.is_some_and(|b| b.action == crate::BidAction::Pass)));
    assert!(
        blocks.iter().flat_map(|b| &b.log.draws[4..]).eq(replies),
        "nested ticket, actor, ordering or allocation mismatch"
    );
    let control4 = Run::measure(&[], || h.prices(i, hand, small))?;
    let control16 = Run::measure(&[], || h.prices(i, hand, settings))?;
    // Only the ordinary call drew the four outer worlds again.
    blocks[0].verify(&control4, true);
    continuous.verify(&control16, false);

    let actor = h.0[i].actor;
    let mut out = String::new();
    continuous.work(&mut out, "block", 0, 16);
    for (j, b) in blocks.iter().enumerate() {
        b.work(&mut out, "block", 4 * j, 4);
    }
    control4.work(&mut out, "control", 0, 4);
    control16.work(&mut out, "control", 0, 16);
    forecast(&mut out, "continuous", actor, &continuous.menu);
    let mut average = continuous
        .menu
        .iter()
        .map(|p| Price::new(p.action, 0.))
        .collect::<Vec<_>>();
    for (j, b) in blocks.iter().enumerate() {
        forecast(&mut out, &format!("block{}", 4 * j), actor, &b.menu);
        assert_eq!(average.len(), b.menu.len());
        for (a, row) in average.iter_mut().zip(&b.menu) {
            assert_eq!(a.action, row.action);
            a.points += row.points / 4.;
            a.probability += row.probability / 4.;
        }
    }
    let mut pooled = average.clone();
    settings.normalize(&mut pooled);
    forecast(&mut out, "points", actor, &pooled);
    forecast(&mut out, "probabilities", actor, &average);
    Ok(out)
}
