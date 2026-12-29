//! Test-only adapter for 73afc04 and d1ddc86. The caller owns the RNG.
use super::game::{Game, Phase};
use crate::{DealSampler, Hand};
use rand::{rngs::StdRng, RngExt};

pub(super) const MODES: &[&str] = &["regular", "stratified"];

pub(super) fn micro(
    g: &Game,
    mode: &str,
    rng: &mut StdRng,
    iterations: usize,
    draws: usize,
    emit: &mut impl FnMut([Hand; 4]),
) -> Result<(), String> {
    if !MODES.contains(&mode) || draws > 256 || matches!(g.phase, Phase::Exchange | Phase::Done) {
        return Err("unsupported outer workload".into());
    }
    let actor = g.actor().ok_or("missing observer")?;
    let ev = super::baseline::evidence(g);
    let mut known = ev.public;
    known[actor as usize] = g.hands[actor as usize];
    // Match baseline::auction's relative seats. No card has been played
    // and no partner has been revealed at an auction or unjoined choice.
    let mut declaration = ev.declaration;
    if g.bidding() {
        known.rotate_left(actor as usize);
        declaration = declaration.map(|(kind, p, _)| (kind, (p + 4 - actor) % 4, None));
    }
    for _ in 0..iterations {
        let sampler = DealSampler::with_exchange(
            known,
            &g.records,
            ev.voids,
            declaration,
            ev.opening,
            ev.complete,
            ev.swap,
        )?;
        super::sampler_bench::retained();
        std::hint::black_box(&sampler);
        let shift = if mode == "stratified" && draws != 0 {
            Some(rng.random::<u8>())
        } else {
            None
        };
        for i in 0..draws {
            let mut hands = match shift {
                Some(shift) => sampler.stratified(i as u8, shift, rng)?,
                None => sampler.draw(rng)?,
            };
            // Restore table coordinates for the shared observer checks.
            if g.bidding() {
                hands.rotate_right(actor as usize);
            }
            emit(hands);
        }
    }
    Ok(())
}

#[cfg(sampler_counted)]
include!("counted.rs");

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
    "capacity",
];

#[cfg(sampler_counted)]
mod trace {
    use super::{record, Hand};
    use std::hash::{DefaultHasher, Hash, Hasher};

    // Compare ordered events within the same pinned compiler. Both halves
    // of every u128 are significant, even for the first branch or a zero rank.
    fn append(hash: &mut u64, event: impl Hash) {
        let mut state = DefaultHasher::new();
        (*hash, event).hash(&mut state);
        *hash = state.finish();
    }

    pub(crate) fn plan(total: u128, branches: impl Iterator<Item = (u128, [Hand; 4])>) {
        record(|c| {
            c.plans += 1;
            c.steps += 1;
            append(&mut c.path_hash, (0u8, total));
            let mut sum = 0u128;
            for (mass, fixed) in branches {
                assert!(mass > 0);
                sum = sum.checked_add(mass).unwrap();
                c.steps += 1;
                append(&mut c.path_hash, (1u8, mass, fixed.map(|h| h.0)));
            }
            assert_eq!(sum, total);
        });
    }

    pub(crate) fn ticket(bound: u128, low: u128, value: u128, accepted: bool) {
        record(|c| {
            c.attempts += 1;
            c.tickets += u64::from(accepted);
            append(&mut c.ticket_hash, (bound, low, value, accepted));
        });
    }

    pub(crate) fn draw(rank: u128, indexed: bool, hands: [Hand; 4]) {
        record(|c| {
            c.draws += 1;
            c.steps += 1;
            append(&mut c.path_hash, (2u8, rank, indexed));
            c.deals += 1;
            append(&mut c.deal_hash, hands.map(|h| h.0));
        });
    }
}
#[cfg(sampler_counted)]
pub(crate) use trace::{draw, plan, ticket};

#[cfg(sampler_counted)]
#[test]
fn fixtures_exact_mass_and_indexed_tickets() {
    // Three missing twos, one open slot per opponent. Six allocations.
    // Forbid D at left, S across, C at right. Only two permutations survive.
    let full = fixture(&[], &[]).hands;
    let mut known = full;
    let lows = ["C2", "D2", "S2"].map(|s| crate::Card::parse(s).unwrap());
    for (hand, card) in known[1..].iter_mut().zip(lows) {
        assert!(hand.remove(card));
    }
    let free = DealSampler::new(known, &[], [0; 4], None, None, true).unwrap();
    assert!(free.enumerate(5).is_none());
    assert_eq!(free.enumerate(6).unwrap().map(Result::unwrap).count(), 6);

    let plan = DealSampler::new(known, &[], [0, 4, 8, 2], None, None, true).unwrap();
    let mut first = known;
    for (seat, card) in [2, 3, 1].into_iter().zip(lows) {
        first[seat].insert(card).unwrap();
    }
    assert!(plan.enumerate(1).is_none());
    let deals = plan
        .enumerate(2)
        .unwrap()
        .collect::<Result<Vec<_>, _>>()
        .unwrap();
    assert_eq!(deals, [first, full]);
}

#[cfg(sampler_counted)]
#[test]
fn fixtures_outer_streams() {
    use rand::SeedableRng;

    for swaps in [THREE, FOUR] {
        let mut hidden = fixture(swaps, &[]);
        let mut other = hidden.clone();
        let card = if swaps == THREE { "SA" } else { "HK" };
        let identifying = crate::Card::parse(card).unwrap();
        let low = crate::Card::parse("D2").unwrap();
        assert!(other.hands[3].remove(identifying) && other.hands[2].remove(low));
        other.hands[3].insert(low).unwrap();
        other.hands[2].insert(identifying).unwrap();
        let mut known = fixture(swaps, &[52; 4]);
        let displaced = fixture(swaps, &[52, 79]);
        let mut games = vec![hidden.clone(), other.clone(), known.clone(), displaced];
        known.step(identifying.index() as usize).unwrap();
        games.push(known);
        // Both views at the same nonzero bidder still hide the partner.
        hidden.step(52).unwrap();
        other.step(52).unwrap();
        games.extend([hidden, other]);
        for &mode in MODES {
            let mut rows = Vec::new();
            for g in &games {
                let actor = g.actor().unwrap() as usize;
                let mut rng = StdRng::seed_from_u64(0xdc4c_0000_0000_0001);
                let mut results = Vec::new();
                let c = count(|| {
                    micro(g, mode, &mut rng, 1, 4, &mut |h| {
                        assert_eq!(h[actor], g.hands[actor]);
                        results.push(h);
                    })
                })
                .unwrap();
                assert_eq!((c.plans, c.draws, c.deals), (1, 4, 4));
                assert_eq!(c.tickets, 4);
                assert!(c.attempts >= c.tickets);
                rows.push((
                    results,
                    c.ticket_hash,
                    c.path_hash,
                    c.deal_hash,
                    rng.random::<u64>(),
                ));
            }
            assert_eq!(rows[0], rows[1]);
            assert_eq!(rows[5], rows[6]);
        }
    }
}
