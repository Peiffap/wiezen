//! Experimental Rust challenger. Compare matched seat payouts to the
//! current leader. Never use a partial or predicted score in the ranking.
use super::{
    race::{evidence, Work},
    Game,
};
use crate::{budget::Budget, score_for_seat, search::Position, Card, DealSampler};
use rand::{rngs::StdRng, SeedableRng};
use std::time::Instant;

#[derive(Clone, Copy, Default)]
struct Gap {
    sum: f64,
    squares: f64,
    unequal: usize,
}
impl Gap {
    fn add(mut self, d: f64) -> Self {
        self.sum += d;
        self.squares += d * d;
        self.unequal += usize::from(d != 0.);
        self
    }

    // One-sided paired margin in seat points. Repeated looks and leader
    // selection make this an allocation heuristic, not a confidence guarantee.
    fn clear(self, draws: usize) -> bool {
        if draws < 8 || self.unequal < 6 || self.sum <= 0. {
            return false;
        }
        let n = draws as f64;
        let width_sq = 2.75_f64.powi(2) + (n / 8.).ln();
        (n - 1.) * self.sum * self.sum > width_sq * (n * self.squares - self.sum * self.sum)
    }

    fn cut(self, pos: Position, actor: u8, leader: f64, draws: usize) -> Result<bool, String> {
        if draws < 8 || self.unequal < 6 || pos.spec.kind.independent() {
            return Ok(false);
        }
        // Non-independent payoffs are monotone in declaring tricks. Bound
        // both ends, including the sweep bonus. The squared margin minus
        // its threshold is concave in the last gap, and its sum is linear.
        // If both endpoints pass, every possible final score would pass.
        let mut sweep = pos.won;
        sweep[pos.spec.declarer.0 as usize] += pos.left / 4;
        for won in [pos.won, sweep] {
            let gap = leader - score_for_seat(won, pos.spec, actor)?;
            if !self.add(gap).clear(draws) {
                return Ok(false);
            }
        }
        Ok(true)
    }
}

pub(super) fn choose(
    g: &Game,
    legal: &[usize],
    millis: u64,
    seed: u64,
    work: &mut Work,
) -> Result<usize, String> {
    let mut budget = Budget::new(Instant::now(), millis);

    let mut active: Vec<_> = (0..legal.len()).collect();
    let mut gaps = [[Gap::default(); 13]; 13];
    let mut totals = [0.; 13];
    let mut draws = 0;
    let pos = g.position();
    let actor = pos.next;
    let ev = evidence(g);
    let mut known = g.public;
    known[actor as usize] = g.hands[actor as usize];
    let sampler = DealSampler::with_exchange(
        known,
        &g.records,
        g.voids,
        g.declaration,
        ev.opening,
        true,
        g.exchange,
    )?;
    work.decisions += 1;
    while active.len() > 1 && budget.available() {
        let best = active[0];
        let rows = budget.batch(&sampler, seed, draws as u64, 1, |hands, stream| {
            let mut row = [None; 13];
            for &i in &active {
                let won = ev.play_until(
                    pos,
                    *hands,
                    Some(Card::from_index(legal[i] as u8)),
                    &mut StdRng::seed_from_u64(stream),
                    true,
                    |state| {
                        if i == best {
                            return Ok(false);
                        }
                        gaps[best][i].cut(state, actor, row[best].unwrap(), draws + 1)
                    },
                )?;
                if let Some(won) = won {
                    row[i] = Some(score_for_seat(won, pos.spec, actor)?);
                }
            }
            Ok(row)
        })?;
        let Some(row) = rows.first() else { break };
        draws += 1;
        work.skipped += (legal.len() - active.len()) as u64;
        // An expired sweep cannot affect the earlier leader or eliminate a card.
        let before = active.len();
        active.retain(|&i| row[i].is_some());
        work.capped += (before - active.len()) as u64;
        work.full += active.len() as u64;
        for &i in &active {
            let points = row[i].unwrap();
            totals[i] += points;
            for &j in &active {
                gaps[i][j] = gaps[i][j].add(points - row[j].unwrap());
            }
        }
        active.sort_unstable_by(|&a, &b| totals[b].total_cmp(&totals[a]).then(a.cmp(&b)));
        let leader = active[0];
        // Also compare to the leader that opened this sweep. This makes
        // a mid-game cutoff equivalent to finishing and applying the test.
        active.retain(|&i| !gaps[best][i].clear(draws) && !gaps[leader][i].clear(draws));
        work.eliminated += (before - active.len()) as u64;
    }
    if draws == 0 {
        return Err("card budget expired before a complete comparison".into());
    }
    work.draws += draws as u64;
    Ok(legal[active[0]])
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn protects_sparse_or_tied_scores_and_uses_signed_margins() {
        let gap = |values: &[f64]| values.iter().fold(Gap::default(), |g, &d| g.add(d));
        assert!(!gap(&[1.; 7]).clear(7));
        assert!(!gap(&[0., 0., 0., 3., 3., 3., 3., 3.]).clear(8));
        assert!(!gap(&[3., -3., 3., -3., 3., -3., 3., -3.]).clear(8));
        assert!(!gap(&[-3.; 8]).clear(8));
        assert!(gap(&[3.; 8]).clear(8));
    }
    #[test]
    fn partial_cut_implies_full_elimination_for_either_side() {
        let mut g = (0..)
            .map(Game::deal)
            .find(|g| g.declaration.is_none())
            .unwrap();
        for a in [53, 54, 52, 52] {
            g.step(a).unwrap()
        }
        let mut pos = g.position();
        let mut cuts = 0;
        let mut kept = 0;
        for left in 1..13 {
            pos.left = 4 * left;
            pos.won = [0; 4];
            pos.won[pos.spec.declarer.0 as usize] = 13 - left;
            for seat in 0..4 {
                for n in 7..24 {
                    let gap = (0..n).fold(Gap::default(), |g, i| {
                        g.add(if i % 3 == 0 { -1. } else { 4. })
                    });
                    if !gap.cut(pos, seat, 2., n + 1).unwrap() {
                        kept += 1;
                        continue;
                    }
                    cuts += 1;
                    for k in 0..=left {
                        let mut won = pos.won;
                        won[pos.spec.declarer.0 as usize] += k;
                        assert!(gap
                            .add(2. - score_for_seat(won, pos.spec, seat).unwrap())
                            .clear(n + 1));
                    }
                }
            }
        }
        assert!(cuts > 0 && kept > 0);
    }
}
