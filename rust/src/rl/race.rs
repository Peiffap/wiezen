//! Experimental table play. Rank by full seat payouts. A frozen value
//! network can veto discarding a card, never assign its final score.
use super::{Game, Net, SCALE};
use crate::{
    budget::{check_time, Budget},
    score_for_seat,
    search::{Evidence, Tree},
    Card, OnlineStats,
};
use rand::{rngs::StdRng, Rng, SeedableRng};
use std::time::Instant;

#[derive(Default)]
pub(super) struct Work {
    pub inference: bool,
    pub uniform: bool,
    pub contract_ranks: bool,
    pub grouped_cards: u64,
    pub estimate: Option<f64>,
    pub positive: Option<f64>,
    pub auction: crate::auction::AuctionWork,
    pub bids: u64,
    pub bid_us: u64,
    pub bid_visits: u64,
    pub plays: u64,
    pub play_us: u64,
    pub play_visits: u64,
    pub draws: u64,
    pub decisions: u64,
    pub full: u64,
    pub short: u64,
    pub capped: u64,
    pub eliminated: u64,
    pub skipped: u64,
    pub rechecks: u64,
    pub restored: u64,
}

pub(super) fn evidence(g: &Game) -> Evidence<'_> {
    Evidence {
        belief: None,
        contract_ranks: false,
        public: g.public,
        played: g.played,
        voids: g.voids,
        declaration: g.declaration,
        opening: g.spec.and_then(|s| s.forced_opening).map(|p| p.card),
        complete: true,
        swap: g.exchange,
    }
}

// Stop at the observer's next decision after two completed tricks. Continue
// from this exact state and RNG so the opening is paid for only once.
fn prefix(g: &mut Game, first: Card, rng: &mut StdRng, net: &Net) -> Result<f64, String> {
    let actor = g.position().next;
    let end = g.records.len() / 4 + 2;
    g.step(first.index() as usize)?;
    let mut tree = Tree::default();
    while let Some(p) = g.actor() {
        check_time()?;
        if p == actor && g.records.len() / 4 >= end {
            return Ok(f64::from(SCALE * net.predict(&g.features(), &[]).1));
        }
        let card = evidence(g).choose(
            g.position(),
            g.hands[p as usize],
            &mut tree,
            &mut StdRng::seed_from_u64(rng.gen()),
        )?;
        g.step(card.index() as usize)?;
    }
    Ok(f64::from(g.scores()?[actor as usize]))
}

fn finish(g: &Game, first: Option<Card>, rng: &mut StdRng, actor: u8) -> Result<f64, String> {
    let pos = g.position();
    let won = evidence(g).play(pos, g.hands, first, rng, true)?;
    score_for_seat(won, pos.spec, actor)
}

// Compare paired differences, not overlapping error bars of unrelated
// means. This empirical margin is a scheduling heuristic, not a proof.
fn behind(rows: &[Vec<f64>], width: f64) -> Vec<bool> {
    let mut ranked: Vec<_> = (0..rows[0].len()).collect();
    let sums: Vec<f64> = ranked
        .iter()
        .map(|&i| rows.iter().map(|r| r[i]).sum())
        .collect();
    ranked.sort_by(|&a, &b| sums[b].total_cmp(&sums[a]));
    let mut drop = vec![false; ranked.len()];
    for &i in &ranked[ranked.len().div_ceil(2)..] {
        let mut diff = OnlineStats::default();
        for r in rows {
            let gap = r[ranked[0]] - r[i];
            diff.add(gap, gap != 0., 1.);
        }
        let se = (diff.m2 / (diff.sum_w * (diff.sum_w - 1.))).sqrt();
        drop[i] = diff.wins_w >= 4. && diff.mean() > width * se;
    }
    drop
}

// Decide before drawing the next deal. Basing a cap on this deal's
// prediction would censor bad outcomes in the full-settlement average.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Sweep {
    Full,
    Capped,
    Finalists,
}
fn schedule(adaptive: bool, draws: usize, trailing: &[bool]) -> Sweep {
    if draws < (if adaptive { 4 } else { 8 }) || draws % 8 == 7 {
        Sweep::Full
    } else if adaptive && draws % 2 == 0 && trailing.contains(&true) {
        Sweep::Capped
    } else {
        Sweep::Finalists
    }
}

pub(super) fn choose(
    g: &Game,
    net: &Net,
    legal: &[usize],
    millis: u64,
    seed: u64,
    work: &mut Work,
    adaptive: bool,
) -> Result<usize, String> {
    let mut clock = Budget::new(Instant::now(), millis);
    let mut rng = StdRng::seed_from_u64(seed);
    let mut totals = vec![(0., 0u64); legal.len()];
    let mut paused = vec![false; legal.len()];
    let mut trailing = paused.clone();
    let mut short = Vec::new();
    let mut full = Vec::new();
    let actor = g.position().next;
    let mut draws = 0;
    work.decisions += 1;
    while clock.available() {
        let sweep = schedule(adaptive, draws, &trailing);
        let probe = sweep != Sweep::Finalists;
        let capped = |i: usize| sweep == Sweep::Capped && trailing[i];
        let tick = Instant::now();
        let Some((early, points)) = clock.run(|| {
            let world = g.sample(&mut rng)?;
            let stream = rng.gen();
            let mut early = Vec::new();
            let mut points = vec![0.; legal.len()];
            for (i, &id) in legal.iter().enumerate() {
                if paused[i] && !probe {
                    continue;
                }
                check_time()?;
                let mut path = StdRng::seed_from_u64(stream);
                let card = Card::from_index(id as u8);
                points[i] = if probe {
                    let mut state = world.clone();
                    early.push(prefix(&mut state, card, &mut path, net)?);
                    if capped(i) {
                        continue;
                    }
                    finish(&state, None, &mut path, actor)?
                } else {
                    finish(&world, Some(card), &mut path, actor)?
                };
            }
            Ok((early, points))
        })?
        else {
            break;
        };
        clock.observe(tick.elapsed());
        draws += 1;
        for (i, &v) in points.iter().enumerate() {
            if capped(i) {
                work.capped += 1;
            } else if paused[i] && !probe {
                work.skipped += 1;
            } else {
                totals[i].0 += v;
                totals[i].1 += 1;
                work.full += 1;
            }
        }
        if probe {
            work.short += early.len() as u64;
            short.push(early);
            if sweep == Sweep::Full {
                full.push(points);
            }
            if draws >= (if adaptive { 4 } else { 8 }) {
                // Be more cautious with four initial deals and at repeated
                // looks. A capped row contributes no full paired gaps.
                let width = if adaptive {
                    (4. + (short.len() as f64 / 4.).ln() + 8. / full.len() as f64).sqrt()
                } else {
                    2.
                };
                let shallow = behind(&short, width);
                let settled = behind(&full, width);
                trailing.clone_from(&settled);
                for i in 0..legal.len() {
                    let stop = shallow[i] && settled[i];
                    work.rechecks += u64::from(paused[i] && sweep == Sweep::Full);
                    work.restored += u64::from(paused[i] && !stop);
                    paused[i] = stop;
                }
            }
        }
    }
    if draws == 0 {
        return Err("card budget expired before a complete comparison".into());
    }
    let score = |i: usize| totals[i].0 / totals[i].1 as f64;
    let best = (0..legal.len())
        .filter(|&i| !paused[i])
        .min_by(|&a, &b| score(b).total_cmp(&score(a)))
        .unwrap();
    Ok(legal[best])
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn protects_ties_and_can_reinstate_a_card() {
        let mut rows = vec![vec![3., 3., 3., -4.]; 8];
        assert_eq!(behind(&rows, 2.), [false, false, false, true]);
        rows.extend(vec![vec![2., 2., 2., 12.]; 8]);
        assert!(!behind(&rows, 2.)[3]);
    }

    #[test]
    fn adaptive_caps_only_after_prior_evidence_and_forces_rechecks() {
        assert_eq!(schedule(true, 3, &[true]), Sweep::Full);
        assert_eq!(schedule(true, 4, &[false]), Sweep::Finalists);
        assert_eq!(schedule(true, 4, &[true]), Sweep::Capped);
        assert_eq!(schedule(false, 4, &[true]), Sweep::Full);
        for n in 1..10 {
            assert_eq!(schedule(true, n * 8 - 1, &[true]), Sweep::Full);
        }
    }

    #[test]
    fn probing_preserves_every_full_continuation() {
        let model = Net::new((vec![0.; 1024], vec![0.], vec![0.; 84], vec![0.; 84])).unwrap();
        let mut g = (0..)
            .map(Game::deal)
            .find(|g| g.declaration.is_none())
            .unwrap();
        for action in [53, 54, 52, 52] {
            g.step(action).unwrap();
        }
        for i in 0..12 {
            let first = Card::from_index(g.legal()[0] as u8);
            let mut rng = StdRng::seed_from_u64(i);
            let actor = g.actor().unwrap();
            let reference = finish(&g, Some(first), &mut rng.clone(), actor).unwrap();
            let mut state = g.clone();
            prefix(&mut state, first, &mut rng, &model).unwrap();
            assert_eq!(state.actor(), Some(actor));
            assert_eq!(reference, finish(&state, None, &mut rng, actor).unwrap());
            g.step(first.index() as usize).unwrap();
        }
    }
}
