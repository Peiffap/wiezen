//! Historical private deals. The common harness supplies fixtures, RNG and sinks.
use super::{baseline, game::Game};
use crate::{sampling, Hand};
use rand::rngs::StdRng;
use std::hint::black_box;

pub(super) const MODES: &[&str] = &["private"];

pub(super) fn micro(
    g: &Game,
    mode: &str,
    rng: &mut StdRng,
    iterations: usize,
    draws: usize,
    emit: &mut impl FnMut([Hand; 4]),
) -> Result<(), String> {
    if mode != MODES[0] || iterations == 0 || !matches!(draws, 1 | 32) {
        return Err("private comparison requires one or 32 draws per iteration".into());
    }
    let actor = g.actor().ok_or("cannot sample a settled deal")? as usize;
    let mut facts = baseline::evidence(g);
    facts.public[actor] = g.hands[actor];
    for _ in 0..iterations {
        let ev = black_box(&facts);
        #[cfg(sampler_candidate)]
        let plan = sampling::PrivateDraws::new(
            ev.public,
            ev.played,
            ev.voids,
            ev.declaration,
            ev.opening,
            ev.complete,
            ev.swap,
        )?;
        for _ in 0..draws {
            #[cfg(sampler_candidate)]
            let hands = plan.draw(rng)?;
            #[cfg(not(sampler_candidate))]
            let hands = sampling::private_draw(
                ev.public,
                ev.played,
                ev.voids,
                ev.declaration,
                ev.opening,
                ev.complete,
                ev.swap,
                rng,
            )?;
            emit(hands);
        }
        #[cfg(sampler_candidate)]
        super::sampler_bench::retained();
    }
    Ok(())
}

#[cfg(sampler_counted)]
pub(super) const COUNTERS: &[&str] = &[
    "plans",
    "draws",
    "attempts",
    "splits",
    "tickets",
    "ticket_hash",
    "deals",
    "deal_hash",
    "steps",
    "path_hash",
    #[cfg(sampler_candidate)]
    "capacity",
];

#[cfg(sampler_counted)]
pub(super) fn count(
    f: impl FnOnce() -> Result<(), String>,
) -> Result<super::sampler_bench::Counts, String> {
    let (result, audit) = sampling::private_audit::measure(f);
    result?;
    // The pinned audit folds width + acceptance, then two halves each
    // of bound and word for every ticket. Each deal folds four seat masks.
    let mut counts = super::sampler_bench::Counts {
        tickets: audit.tickets.0 / 5,
        ticket_hash: audit.tickets.1,
        deals: audit.deals.0 / 4,
        deal_hash: audit.deals.1,
        steps: audit.steps.0,
        path_hash: audit.steps.1,
        ..Default::default()
    };
    for c in audit.by_kind {
        counts.plans += c.plans;
        counts.draws += c.draws;
        counts.attempts += c.attempts;
        counts.splits += c.splits;
        #[cfg(sampler_candidate)]
        {
            counts.capacity += c.bytes as u64;
        }
    }
    if counts.tickets * 5 != audit.tickets.0 || counts.draws * 4 != audit.deals.0 {
        return Err("incomplete private audit digest".into());
    }
    Ok(counts)
}

#[cfg(sampler_counted)]
#[test]
fn fixtures_private() -> Result<(), String> {
    use rand::{Rng, SeedableRng};

    fn check(g: &Game, seed: u64) -> Result<(), String> {
        let actor = g.actor().unwrap() as usize;
        let mut redacted = g.clone();
        redacted.hands = [Hand::default(); 4];
        redacted.hands[actor] = g.hands[actor];
        for draws in [1, 32] {
            let mut reference = StdRng::seed_from_u64(seed);
            let mut actual = StdRng::seed_from_u64(seed);
            let mut expected = Vec::new();
            let raw = count(|| {
                for _ in 0..2 * draws {
                    expected.push(g.sample(&mut reference)?.hands);
                }
                Ok(())
            })?;
            let mut rows = expected.into_iter();
            let batch = count(|| {
                micro(&redacted, "private", &mut actual, 2, draws, &mut |hands| {
                    assert!(rows.next() == Some(hands));
                })
            })?;
            assert!(rows.next().is_none());
            assert_eq!(reference.next_u64(), actual.next_u64());
            assert_eq!(batch.draws, 2 * draws as u64);
            assert_eq!(
                batch.plans,
                if cfg!(sampler_candidate) {
                    2
                } else {
                    batch.draws
                }
            );
            assert_eq!(raw.attempts, batch.attempts);
            assert_eq!(raw.tickets, batch.tickets);
            assert_eq!(raw.ticket_hash, batch.ticket_hash);
            assert_eq!(raw.deal_hash, batch.deal_hash);
        }
        Ok(())
    }

    let mut stream = 0xdc4fu64 << 48;
    for kind in [None, Some("Troel"), Some("Troela")] {
        let mut g = (0..16_384)
            .map(|i| Game::deal((0xdc4eu64 << 48) + i))
            .find(|g| g.declaration.map(|d| d.0) == kind)
            .ok_or("missing private sampler fixture")?;
        check(&g, stream)?;
        stream += 1;
        if let Some(name) = kind {
            let (_, caller, None) = g.declaration.unwrap() else {
                return Err("premature partner disclosure".into());
            };
            let pass = super::game::bid_id(crate::Bid {
                action: crate::BidAction::Pass,
                trump: None,
            });
            while g.bidding() {
                g.step(pass)?;
            }
            assert_eq!(g.declaration, Some((name, caller, g.actor())));
            let [lead] = g.legal()[..] else {
                return Err("missing compulsory opening".into());
            };
            check(&g, stream)?;
            g.step(lead)?;
            check(&g, stream + 1)?;
            stream += 2;
        }
    }
    Ok(())
}
