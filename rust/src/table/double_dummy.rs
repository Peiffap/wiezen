//! Development only. One common action across possible deals, perfect play
//! *inside* each deal. A separate private-information continuation grades it.
use super::{choose, script, Game, Phase, KEEP};
use crate::{
    budget::{self, Plan},
    sampling::DealSampler,
    search::{Position, Ranks},
    table::{baseline, player::Policy},
    Card, Hand,
};
use rand::{rngs::StdRng, SeedableRng};
use std::collections::HashMap;
use std::time::Instant;

type Key = ([u64; 4], [u8; 4], u8);

fn side(pos: Position, seat: u8) -> bool {
    pos.spec.declarer.0 == seat || pos.spec.partner.is_some_and(|p| p.0 == seat)
}

fn after(mut pos: Position, mut hands: [Hand; 4], card: Card) -> (Position, [Hand; 4]) {
    assert!(hands[pos.next as usize].remove(card));
    pos.play(card);
    (pos, hands)
}

struct Solver {
    actor: u8,
    exact: HashMap<Key, i32>,
    nodes: u64,
}

impl Solver {
    fn new(pos: Position) -> Result<Self, String> {
        if pos.spec.independent.iter().filter(|&&b| b).count() > 1 {
            return Err("multiple independent declarers do not share one objective".into());
        }
        Ok(Self {
            actor: pos.next,
            exact: HashMap::new(),
            nodes: 0,
        })
    }

    fn value(
        &mut self,
        pos: Position,
        hands: [Hand; 4],
        mut lo: i32,
        mut hi: i32,
    ) -> Result<i32, String> {
        self.nodes += 1;
        #[cfg(feature = "ending-clock")]
        if self.nodes.is_multiple_of(256) {
            budget::check_time()?;
        }
        if pos.settled() {
            return Ok(pos.spec.scores(pos.won)?[self.actor as usize]);
        }
        // With no partial trick the four hands, trick totals and leader
        // suffice. Each table belongs to exactly one contract and observer.
        let key = pos
            .left
            .is_multiple_of(4)
            .then(|| (hands.map(|h| h.0), pos.won, pos.next));
        if let Some(v) = key.and_then(|k| self.exact.get(&k)) {
            return Ok(*v);
        }
        let (alpha, beta) = (lo, hi);
        let maximize = side(pos, pos.next) == side(pos, self.actor);
        let mut best = if maximize { i32::MIN } else { i32::MAX };
        let legal = pos.legal(hands[pos.next as usize]);
        for card in Ranks::new(false, 0, false)
            .choices(legal, pos.spent)
            .cards()
        {
            let (next, rest) = after(pos, hands, card);
            let v = self.value(next, rest, lo, hi)?;
            if maximize {
                best = best.max(v);
                lo = lo.max(best)
            } else {
                best = best.min(v);
                hi = hi.min(best)
            }
            if lo >= hi {
                break;
            }
        }
        if let Some(k) = key.filter(|_| alpha < best && best < beta) {
            self.exact.insert(k, best);
        }
        Ok(best)
    }
}

// Exhaust every physical action through the last trick, including settled tails.
#[cfg(test)]
fn exhaustive(pos: Position, hands: [Hand; 4], actor: u8) -> i32 {
    if pos.left == 0 {
        return pos.spec.scores(pos.won).unwrap()[actor as usize];
    }
    let values = pos.legal(hands[pos.next as usize]).cards().map(|card| {
        let (next, rest) = after(pos, hands, card);
        exhaustive(next, rest, actor)
    });
    if side(pos, pos.next) == side(pos, actor) {
        values.max().unwrap()
    } else {
        values.min().unwrap()
    }
}

fn fixture(seed: u64, left: usize, scenario: &str) -> Result<Option<Game>, String> {
    let mut g = Game::deal(seed);
    let mut rng = StdRng::seed_from_u64(seed ^ 0x7d36_ee98);
    let Some(prefix) = script(&g, scenario, &mut rng)? else {
        return Ok(None);
    };
    for id in prefix {
        g.step(id)?
    }
    if g.phase == Phase::Exchange {
        g.step(KEEP)?
    }
    while g.phase == Phase::Play && g.records.len() < 52 - left {
        let id = if let [only] = g.legal().as_slice() {
            *only
        } else {
            choose(&g, true, &mut rng)?
        };
        g.step(id)?;
    }
    Ok((g.phase == Phase::Play).then_some(g))
}

#[test]
fn matches_physical_minimax() {
    let mut checked = 0;
    for i in 0..48 {
        let Some(g) = fixture(54000 + i, 12 - (i % 4) as usize, "late").unwrap() else {
            continue;
        };
        let pos = g.position();
        let mut solver = Solver::new(pos).unwrap();
        for card in pos.legal(g.hands[pos.next as usize]).cards() {
            let (next, hands) = after(pos, g.hands, card);
            let want = exhaustive(next, hands, pos.next);
            assert_eq!(solver.value(next, hands, i32::MIN, i32::MAX).unwrap(), want);
            checked += 1;
        }
    }
    assert!(checked >= 24);
}

#[test]
fn rejects_independent_co_declarers() {
    let g = (0..48)
        .find_map(|i| fixture(57000 + i, 52, "multi").unwrap())
        .unwrap();
    assert!(Solver::new(g.position()).is_err());
}

fn draw(sampler: &DealSampler, seed: u64, i: u64) -> Result<([Hand; 4], u64), String> {
    let (a, b) = budget::sweep_seeds(seed, i);
    Ok((sampler.draw(&mut StdRng::seed_from_u64(a))?, b))
}

fn sampler(g: &Game) -> Result<DealSampler, String> {
    let pos = g.position();
    let actor = pos.next as usize;
    let ev = baseline::evidence(g);
    let mut known = g.public;
    known[actor] = g.hands[actor];
    DealSampler::with_exchange(
        known,
        &g.records,
        g.voids,
        g.declaration,
        ev.opening,
        true,
        g.exchange,
    )
}

#[cfg(test)]
fn compare(g: &Game, seed: u64) -> Result<(), String> {
    let pos = g.position();
    let ev = baseline::evidence(g);
    let sampler = sampler(g)?;
    let choices = baseline::card_choices(g, false);
    let cards: Vec<_> = choices.kept.cards().collect();
    if cards.len() < 2 {
        return Ok(());
    }
    let mut plan = Plan::timed(Instant::now(), 1, seed);
    plan.fixed = 8;
    budget::reset_visits();
    let base = baseline::select(g, plan, &mut Policy::RustA.work(), None)?;
    let work = budget::last_tree_visits();
    let first = cards
        .iter()
        .position(|c| c.index() as usize == base)
        .ok_or("unexpected alias")?;
    plan.fixed = 32;
    budget::reset_visits();
    let deeper = baseline::select(g, plan, &mut Policy::RustA.work(), None)?;
    let work32 = budget::last_tree_visits();
    let second = cards
        .iter()
        .position(|c| c.index() as usize == deeper)
        .ok_or("unexpected alias")?;
    let mut solver = Solver::new(pos)?;
    let mut totals = vec![0; cards.len()];
    let mut picks = [first, first, first, second];
    let mut nodes8 = 0;
    for i in 0..32 {
        let (hands, _) = draw(&sampler, seed, i)?;
        for (total, &card) in totals.iter_mut().zip(&cards) {
            let (next, rest) = after(pos, hands, card);
            *total += solver.value(next, rest, i32::MIN, i32::MAX)?;
        }
        // Break exact ties in menu order, never using the actual hidden hands.
        if i == 7 || i == 31 {
            let j = if i == 7 {
                nodes8 = solver.nodes;
                1
            } else {
                2
            };
            picks[j] = totals
                .iter()
                .enumerate()
                .min_by_key(|(_, v)| -**v)
                .unwrap()
                .0;
        }
    }
    // Compare the four locked actions against independent private rollouts.
    // On agreement the paired difference is exactly zero.
    let mut diff = [0i32; 3];
    if picks.iter().any(|&a| a != first) {
        for i in 0..64 {
            let (hands, rng) = draw(&sampler, seed ^ 0x417d_0231_18ee_5000, i)?;
            let mut scored = vec![None; cards.len()];
            let mut values = [0; 4];
            for (slot, j) in picks.into_iter().enumerate() {
                if scored[j].is_none() {
                    let won = ev.play(
                        pos,
                        hands,
                        Some(cards[j]),
                        &mut StdRng::seed_from_u64(rng),
                        true,
                    )?;
                    scored[j] = Some(pos.spec.scores(won)?[pos.next as usize]);
                }
                values[slot] = scored[j].unwrap();
            }
            for k in 0..3 {
                diff[k] += values[k + 1] - values[0];
            }
        }
    }
    let [a, b, c, d] = picks.map(|i| cards[i].index());
    println!(
        "dd {seed} {:?} {} {} {} {a} {b} {c} {} {} {work} {nodes8} {} {d} {} {work32}",
        pos.spec.kind,
        pos.left,
        side(pos, pos.next),
        cards.len(),
        diff[0],
        diff[1],
        solver.nodes,
        diff[2]
    );
    Ok(())
}

#[test]
#[ignore = "bounded synthetic development comparison"]
fn paired_endings() -> Result<(), String> {
    // First 512 are exploratory. Keep the remaining fixtures separate.
    for i in 0..4096u64 {
        let scenario = ["late", "late", "abondance", "piccolo", "closed"][i as usize % 5];
        let seed = 0xebd0_0000_0000_0000 + i;
        let left = 16 - (i % 8) as usize;
        if let Some(g) = fixture(seed, left, scenario)? {
            compare(&g, seed ^ 0x1000_0035_7c9f_ee26)?;
        }
    }
    Ok(())
}

// Include even mistakes by the original player. The caller must discard
// the entire proof on exhaustion. No perfect-information best replies.
fn bounds(
    pos: Position,
    hands: [Hand; 4],
    actor: u8,
    left: &mut usize,
) -> Result<Option<(i32, i32)>, String> {
    if *left == 0 {
        return Ok(None);
    }
    *left -= 1;
    if (*left).is_multiple_of(64) {
        budget::check_time()?;
    }
    if pos.settled() {
        let v = pos.spec.scores(pos.won)?[actor as usize];
        return Ok(Some((v, v)));
    }
    let mut low = i32::MAX;
    let mut high = i32::MIN;
    for card in pos.legal(hands[pos.next as usize]).cards() {
        let (next, rest) = after(pos, hands, card);
        let Some((l, h)) = bounds(next, rest, actor, left)? else {
            return Ok(None);
        };
        low = low.min(l);
        high = high.max(h);
    }
    Ok(Some((low, high)))
}

#[cfg(test)]
fn complete(g: &Game, seed: u64) -> Result<(), String> {
    let pos = g.position();
    let choices = baseline::card_choices(g, false);
    if choices.kept.len() < 2 {
        return Ok(());
    }
    let cards = pos
        .legal(g.hands[pos.next as usize])
        .cards()
        .collect::<Vec<_>>();
    let sampler = sampler(g)?;
    let belief =
        baseline::play_belief(g, pos.spec, seed, Some(baseline::Inference::Pairwise))?.unwrap();
    let mut solver = Solver::new(pos)?;
    let mut certain = vec![true; cards.len()];
    let mut totals = vec![0; cards.len()];
    let mut weighted = vec![0.; cards.len()];
    let mut fixed = vec![true; cards.len()];
    let mut first = vec![None; cards.len()];
    let mut n = 0;
    let mut sum = 0.;
    let mut sum2 = 0.;
    for deal in sampler.enumerate(1680).ok_or("too many layouts")? {
        let hands = deal?;
        n += 1;
        let w = belief.weight(&hands, pos.next);
        assert!(w.is_finite() && w > 0.);
        sum += w;
        sum2 += w * w;
        let mut ranges = vec![];
        for (i, &card) in cards.iter().enumerate() {
            let (next, rest) = after(pos, hands, card);
            let v = solver.value(next, rest, i32::MIN, i32::MAX)?;
            totals[i] += v;
            weighted[i] += w * f64::from(v);
            if pos.left <= 8 {
                let mut limit = usize::MAX;
                let range = bounds(next, rest, pos.next, &mut limit)?.unwrap();
                assert!((range.0..=range.1).contains(&v));
                fixed[i] &= range.0 == range.1 && *first[i].get_or_insert(v) == v;
                ranges.push(range);
            }
        }
        for (i, &(l, _)) in ranges.iter().enumerate() {
            certain[i] &= ranges
                .iter()
                .enumerate()
                .all(|(j, &(_, h))| i == j || l >= h);
        }
    }
    let uniform = totals
        .iter()
        .enumerate()
        .min_by_key(|(_, v)| -**v)
        .unwrap()
        .0;
    let tilted = weighted
        .iter()
        .position(|v| weighted.iter().all(|other| other - v <= 1e-10 * sum))
        .unwrap();
    let proof = pos.left <= 8 && certain.contains(&true);
    if proof {
        for (i, &yes) in certain.iter().enumerate() {
            if yes {
                assert_eq!(totals[i], totals[uniform]);
                assert!((weighted[i] - weighted[tilted]).abs() <= 1e-9 * sum);
            }
        }
    }
    let proven = certain.iter().filter(|&&b| b).count();
    let invariant = pos.left <= 8 && fixed.iter().all(|&b| b);
    println!(
        "all {seed} {:?} {} {n} {} {proof} {proven} {invariant} {uniform} {tilted} {} {} {}",
        pos.spec.kind,
        pos.left,
        sum * sum / sum2,
        totals[uniform] - totals[tilted],
        (weighted[tilted] - weighted[uniform]) / sum,
        solver.nodes
    );
    Ok(())
}

#[test]
#[ignore = "complete enumeration and likelihood sensitivity on synthetic endings"]
fn all_layouts() -> Result<(), String> {
    for i in 0..2048u64 {
        let seed = 0xebd1_0000_0000_0000 + i;
        let left = 12 - (i % 8) as usize;
        if let Some(g) = fixture(seed, left, "late")? {
            complete(&g, seed)?;
        }
    }
    Ok(())
}

#[cfg(feature = "ending-clock")]
#[path = "ending_clock.rs"]
pub(in crate::table) mod clock;

#[cfg(feature = "ending-clock")]
#[path = "offer_clock.rs"]
pub(in crate::table) mod offer;

#[cfg(feature = "ending-clock")]
#[path = "fast_tricks.rs"]
pub(in crate::table) mod fast;
