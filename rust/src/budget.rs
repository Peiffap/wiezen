//! One wall clock shared by the root and all nested decisions. No actor
//! starts a fresh clock. Only complete, matched candidate sweeps are kept.
use super::{DealSampler, Hand, SeedableRng, StdRng};
use rayon::prelude::*;
use std::cell::Cell;
use std::time::{Duration, Instant};

#[derive(Clone, Copy)]
struct Limit {
    end: Option<Instant>,
    effort: usize,
}
thread_local! {
    static LIMIT: Cell<Limit> = const {Cell::new(Limit {end:None,effort:8})};
}

pub(super) fn effort() -> usize {
    LIMIT.with(|v| v.get().effort)
}
pub(super) fn check_time() -> Result<(), String> {
    if LIMIT.with(|v| v.get().end.is_some_and(|end| Instant::now() >= end)) {
        return Err(EXPIRED.into());
    }
    Ok(())
}
const MIN_EFFORT: usize = 4;
const EXPIRED: &str = "search budget consumed";

pub(super) struct Budget {
    end: Instant,
    target: Duration,
    cost: Duration,
    effort: usize,
}

impl Budget {
    pub(super) fn new(start: Instant, millis: u64) -> Self {
        let span = Duration::from_millis(millis);
        // Include scheduling jitter and the return to Python in the margin.
        let reserve = (span / 10).min(Duration::from_millis(15));
        let active = span - reserve;
        // Longer decisions grow both the number of hidden deals and the work
        // per simulated actor. Measure the actual cost on this position.
        let rounds = (2. * (millis as f64).sqrt()).max(8.) as u32;
        Self {
            end: start + active,
            target: active / rounds,
            cost: Duration::ZERO,
            effort: MIN_EFFORT,
        }
    }
    pub(super) fn available(&self) -> bool {
        self.end.saturating_duration_since(Instant::now()) > self.cost / 2
    }
    pub(super) fn observe(&mut self, elapsed: Duration) {
        self.cost = if self.cost.is_zero() {
            elapsed
        } else {
            (self.cost * 3 + elapsed) / 4
        };
        if self.cost * 2 < self.target && self.effort < 32 {
            self.effort *= 2;
            self.cost *= 2;
        } else if self.cost > self.target * 2 && self.effort > MIN_EFFORT {
            self.effort /= 2;
            self.cost /= 2;
        }
    }

    pub(super) fn run<T>(
        &self,
        work: impl FnOnce() -> Result<T, String>,
    ) -> Result<Option<T>, String> {
        // Rayon workers can serve several independent Python calls. Restore
        // their previous context even when a nested operation returns early.
        struct Guard(Limit);
        impl Drop for Guard {
            fn drop(&mut self) {
                LIMIT.with(|v| v.set(self.0));
            }
        }
        let _restore = Guard(LIMIT.with(|v| {
            v.replace(Limit {
                end: Some(self.end),
                effort: self.effort,
            })
        }));
        match check_time().and_then(|_| work()) {
            Err(message) if message == EXPIRED => Ok(None),
            other => other.map(Some),
        }
    }

    /// Each worker owns a complete comparison on one hidden deal. A partial
    /// result would give earlier actions more opportunities than later ones.
    pub(super) fn batch<T: Send>(
        &mut self,
        sampler: &DealSampler,
        seed: u64,
        offset: u64,
        width: usize,
        evaluate: impl Fn(&[Hand; 4], u64) -> Result<T, String> + Sync,
    ) -> Result<Vec<T>, String> {
        let tick = Instant::now();
        let worker = |j: usize| {
            self.run(|| {
                let index = offset + j as u64;
                let mut rng = StdRng::seed_from_u64(
                    seed.wrapping_add(index.wrapping_mul(0x9E3779B97F4A7C15)),
                );
                let deal = sampler.draw(&mut rng)?;
                let stream = seed ^ (index + 1).wrapping_mul(0xD6E8FEB86659FD93);
                evaluate(&deal, stream)
            })
        };
        let rows: Vec<Option<T>> = if width == 1 {
            vec![worker(0)?]
        } else {
            (0..width)
                .into_par_iter()
                .map(worker)
                .collect::<Result<_, _>>()?
        };
        self.observe(tick.elapsed());
        Ok(rows.into_iter().flatten().collect())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn expired_work_is_discarded_and_the_worker_is_reusable() {
        let expired = Budget::new(Instant::now() - Duration::from_secs(1), 5);
        assert_eq!(
            expired.run(|| -> Result<(), String> { panic!("expired worker ran") }),
            Ok(None)
        );
        let active = Budget::new(Instant::now(), 1000);
        assert_eq!(active.run(|| Ok(effort())), Ok(Some(active.effort)));
        assert_eq!(effort(), 8);
        assert_eq!(
            active.run::<()>(|| Err("invalid".into())),
            Err("invalid".into())
        );
    }
    #[test]
    fn faster_batches_buy_deeper_private_searches() {
        let mut budget = Budget::new(Instant::now(), 250);
        let initial = budget.effort;
        budget.observe(Duration::from_micros(1));
        assert!(budget.effort > initial);
        budget.observe(Duration::from_millis(100));
        assert_eq!(budget.effort, initial);
    }
}
