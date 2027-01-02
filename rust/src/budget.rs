//! One wall clock shared by the root and all nested decisions. No actor
//! starts a fresh clock. Only complete, matched candidate sweeps are kept.
use super::{DealSampler, Hand, SeedableRng, StdRng};
use rand::RngExt;
use rayon::prelude::*;
use std::cell::{Cell, RefCell};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;
use std::time::{Duration, Instant};

/// One request owns this signal. Workers only need the bit, never Python
/// objects or the GIL. There is no payload to synchronize with the flag.
#[pyo3::pyclass(frozen)]
#[derive(Clone, Default)]
pub(super) struct SearchCancelToken(Arc<AtomicBool>);

#[pyo3::pymethods]
impl SearchCancelToken {
    #[new]
    fn new() -> Self {
        Self::default()
    }

    pub(super) fn cancel(&self) {
        self.0.store(true, Ordering::Relaxed);
    }

    pub(super) fn cancelled(&self) -> bool {
        self.0.load(Ordering::Relaxed)
    }
}

struct Limit {
    cancel: Option<SearchCancelToken>,
    end: Option<Instant>,
    effort: usize,
}
thread_local! {
    // Visits count repeated tree positions, including work in comparisons
    // interrupted by the deadline. Account once per trajectory, not per ply.
    static VISITS: Cell<u64> = const { Cell::new(0) };
    static LIMIT: RefCell<Limit> = const { RefCell::new(Limit {
        end: None, effort: 8, cancel: None,
    }) };
}

pub(super) fn record_visits(count: u64) {
    VISITS.with(|n| n.set(n.get() + count));
}

pub(super) fn reset_visits() {
    VISITS.with(|n| n.set(0));
}

/// Read from the same Python thread immediately after a timed decision.
#[pyo3::pyfunction]
pub(super) fn last_tree_visits() -> u64 {
    VISITS.with(Cell::get)
}

pub(super) fn effort() -> usize {
    LIMIT.with_borrow(|v| v.effort)
}
pub(super) fn check_time() -> Result<(), String> {
    #[cfg(all(test, feature = "rl"))]
    crate::table::aware::check()?;
    LIMIT.with_borrow(|limit| {
        if limit
            .cancel
            .as_ref()
            .is_some_and(SearchCancelToken::cancelled)
        {
            return Err("search cancelled".into());
        }
        if limit.end.is_some_and(|end| Instant::now() >= end) {
            return Err(EXPIRED.into());
        }
        Ok(())
    })
}
const MIN_EFFORT: usize = 4;
pub(super) const MAX_EFFORT: usize = 32;
const EXPIRED: &str = "search budget consumed";

/// A clock for real decisions, or a deterministic number of matched
/// sweeps for implementation comparisons. Review searches price every action.
#[derive(Clone, Copy)]
pub(super) struct Plan<'p> {
    pub started: Instant,
    pub millis: u64,
    pub seed: u64,
    pub fixed: usize,
    pub review: bool,
    /// Index in the original legal menu. Never changes eligibility to win.
    pub focus: Option<usize>,
    pub stratified: bool,
    pub cancel: Option<&'p SearchCancelToken>,
    pub profile: Option<&'p crate::profile::SearchProfile>,
}
impl Plan<'_> {
    pub fn timed(started: Instant, millis: u64, seed: u64) -> Self {
        Self {
            started,
            millis,
            seed,
            fixed: 0,
            review: false,
            focus: None,
            stratified: false,
            profile: None,
            cancel: None,
        }
    }
    pub fn budget(self) -> Budget {
        let mut clock = Budget::new(self.started, self.millis);
        clock.cancel = self.cancel.cloned();
        clock.strata_start = self.stratified.then_some(0);
        if self.fixed > 0 {
            clock.remaining = Some(self.fixed);
            #[cfg(all(test, feature = "rl"))]
            if let Some(effort) = crate::ordered::effort() {
                clock.effort = effort;
            }
        }
        clock
    }
    pub fn width(self) -> usize {
        if self.fixed > 0 || self.profile.is_some() {
            1
        } else {
            rayon::current_num_threads().min(16)
        }
    }
    pub fn halfway(self, completed: u64) -> bool {
        if self.fixed > 0 {
            completed * 2 >= self.fixed as u64
        } else {
            self.started.elapsed().as_millis() * 2 >= u128::from(self.millis)
        }
    }
}

pub(super) struct Budget {
    cancel: Option<SearchCancelToken>,
    remaining: Option<usize>,
    strata_start: Option<u64>,
    end: Instant,
    target: Duration,
    cost: Duration,
    effort: usize,
    #[cfg(all(test, feature = "rl"))]
    lock_effort: bool,
}

/// The same ordinal is used for all actions, including across deepening.
pub(super) fn sweep_seeds(seed: u64, index: u64) -> (u64, u64) {
    let deal = seed.wrapping_add(index.wrapping_mul(0x9E3779B97F4A7C15));
    let rollout = seed ^ (index + 1).wrapping_mul(0xD6E8FEB86659FD93);
    (deal, rollout)
}

impl Budget {
    pub(super) fn new(start: Instant, millis: u64) -> Self {
        reset_visits();
        let span = Duration::from_millis(millis);
        // Include scheduling jitter and the return to Python in the margin.
        let reserve = (span / 10).min(Duration::from_millis(15));
        let active = span - reserve;
        // Longer decisions grow both the number of hidden deals and the work
        // per simulated actor. Measure the actual cost on this position.
        let rounds = (2. * (millis as f64).sqrt()).max(8.) as u32;
        Self {
            cancel: None,
            remaining: None,
            strata_start: None,
            end: start + active,
            target: active / rounds,
            cost: Duration::ZERO,
            effort: MIN_EFFORT,
            #[cfg(all(test, feature = "rl"))]
            lock_effort: false,
        }
    }
    /// Once the field narrows, spend more on each simulated seat.
    pub(super) fn deepen(&mut self, completed: u64) {
        // Fresh randomization for the shortlist, independent of screening.
        if self.strata_start.is_some() {
            self.strata_start = Some(completed);
        }
        self.target *= 2;
        self.effort = (self.effort * 2).min(MAX_EFFORT);
    }

    pub(super) fn available(&self) -> bool {
        if self
            .cancel
            .as_ref()
            .is_some_and(SearchCancelToken::cancelled)
        {
            return false;
        }
        self.remaining.map_or_else(
            || self.end.saturating_duration_since(Instant::now()) > self.cost / 2,
            |n| n > 0,
        )
    }
    pub(super) fn observe(&mut self, elapsed: Duration) {
        self.cost = if self.cost.is_zero() {
            elapsed
        } else {
            (self.cost * 3 + elapsed) / 4
        };
        #[cfg(all(test, feature = "rl"))]
        if self.lock_effort {
            return;
        }
        if self.cost * 2 < self.target && self.effort < MAX_EFFORT {
            self.effort *= 2;
            self.cost *= 2;
        } else if self.cost > self.target * 2 && self.effort > MIN_EFFORT {
            self.effort /= 2;
            self.cost /= 2;
        }
    }

    #[cfg(all(test, feature = "rl"))]
    pub(super) fn lock_effort(&mut self) {
        self.lock_effort = true;
    }

    #[cfg(all(test, feature = "rl"))]
    pub(super) fn inner_effort(&self) -> usize {
        self.effort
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
                LIMIT.with_borrow_mut(|limit| std::mem::swap(limit, &mut self.0));
            }
        }
        let _restore = Guard(LIMIT.replace(Limit {
            cancel: self.cancel.clone(),
            end: self.remaining.is_none().then_some(self.end),
            effort: self.effort,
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
                let (deal_seed, rollout) = sweep_seeds(seed, index);
                let mut rng = StdRng::seed_from_u64(deal_seed);
                let deal = if let Some(start) = self.strata_start {
                    let i = index - start;
                    let stream =
                        seed ^ 0x4a95_d7ae_72f3_a985 ^ (i >> 8) ^ (u64::from(start != 0) << 63);
                    let shift = StdRng::seed_from_u64(stream).random();
                    sampler.stratified(i as u8, shift, &mut rng)?
                } else {
                    sampler.draw(&mut rng)?
                };
                evaluate(&deal, rollout)
            })
        };
        let rows = if width == 1 {
            vec![worker(0)?]
        } else {
            // Rayon tasks can run on any worker. Transfer their visit counts
            // to the calling thread without shared atomics in the search.
            let parts = (0..width)
                .into_par_iter()
                .map(|j| {
                    let before = VISITS.with(|n| n.replace(0));
                    let row = worker(j);
                    let visits = VISITS.with(|n| n.replace(before));
                    row.map(|r| (r, visits))
                })
                .collect::<Result<Vec<_>, _>>()?;
            parts
                .into_iter()
                .map(|(row, n)| {
                    record_visits(n);
                    row
                })
                .collect()
        };
        if let Some(n) = &mut self.remaining {
            *n -= width;
        } else {
            self.observe(tick.elapsed());
        }
        Ok(rows.into_iter().flatten().collect())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn sums_parallel_visits_and_resets_each_decision() {
        let sampler =
            DealSampler::new([Hand::default(); 4], &[], [0; 4], None, None, false).unwrap();
        for width in [4, 1] {
            let mut budget = Budget::new(Instant::now(), 1000);
            assert_eq!(last_tree_visits(), 0);
            let rows = budget
                .batch(&sampler, 4, 0, width, |_, _| {
                    record_visits(52);
                    Ok(())
                })
                .unwrap();
            assert_eq!(rows.len(), width);
            assert_eq!(last_tree_visits(), 52 * width as u64);
        }
    }

    #[test]
    fn cancellation_interrupts_nested_work_and_restores_the_worker() {
        let signal = SearchCancelToken::new();
        let mut plan = Plan::timed(Instant::now(), 30_000, 7);
        plan.cancel = Some(&signal);
        let mut budget = plan.budget();
        let sampler =
            DealSampler::new([Hand::default(); 4], &[], [0; 4], None, None, false).unwrap();
        let pool = rayon::ThreadPoolBuilder::new()
            .num_threads(2)
            .build()
            .unwrap();
        let result = pool.install(|| {
            budget.batch(&sampler, plan.seed, 0, 4, |_, _| {
                // A worker already sampled its deal. Interrupt its nested
                // work before returning to the root or starting a new batch.
                signal.cancel();
                let interrupted = check_time();
                assert!(interrupted.is_err());
                interrupted
            })
        });
        assert_eq!(result.unwrap_err(), "search cancelled");
        assert!(!budget.available());
        assert_eq!(pool.broadcast(|_| check_time()), vec![Ok(()), Ok(())]);
    }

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
