//! Optional single-worker profiling. A partial sweep still costs time, but
//! only a complete sweep can update the decision's EV and sample counts.
use crate::{budget, OnlineStats};
use pyo3::prelude::*;
use std::sync::Mutex;
use std::time::{Duration, Instant};

// Samples, effective samples, personal EV, standard error, cumulative ms, visits.
type OptionStats = (u64, f64, f64, Option<f64>, f64, u64);
type Frame = (f64, bool, Vec<OptionStats>);

#[derive(Default)]
struct Trace {
    labels: Vec<String>,
    costs: Vec<(Duration, u64)>,
    frames: Vec<Frame>,
    next: Duration,
}

#[pyclass]
#[derive(Default)]
pub(super) struct SearchProfile(Mutex<Trace>);

#[pymethods]
impl SearchProfile {
    #[new]
    fn new() -> Self {
        Self::default()
    }
    fn read(&self) -> (Vec<String>, Vec<Frame>) {
        let t = self.0.lock().unwrap();
        (t.labels.clone(), t.frames.clone())
    }
}

impl SearchProfile {
    pub fn begin(&self, labels: impl Iterator<Item = String>) -> Result<(), String> {
        let mut t = self.0.lock().unwrap();
        if !t.labels.is_empty() {
            return Err("use a new profile for each decision".into());
        }
        t.labels.extend(labels);
        t.costs = vec![(Duration::ZERO, 0); t.labels.len()];
        Ok(())
    }

    pub fn time(&self, index: usize) -> Timer<'_> {
        Timer {
            profile: self,
            index,
            start: Instant::now(),
            visits: budget::last_tree_visits(),
        }
    }

    // Sample at most once per 5% of the clock plus stage boundaries.
    pub fn record(
        &self,
        plan: budget::Plan,
        stats: &[OnlineStats],
        scale: f64,
        recheck: bool,
        boundary: bool,
    ) {
        let elapsed = plan.started.elapsed();
        let mut t = self.0.lock().unwrap();
        if !boundary && elapsed < t.next {
            return;
        }
        t.next = elapsed + Duration::from_millis(plan.millis) / 20;
        let values = stats
            .iter()
            .zip(&t.costs)
            .map(|(s, &(time, visits))| {
                (
                    s.n,
                    s.effective_n(),
                    s.mean() * scale,
                    (s.n > 1).then(|| s.standard_error() * scale),
                    time.as_secs_f64() * 1000.,
                    visits,
                )
            })
            .collect();
        t.frames
            .push((elapsed.as_secs_f64() * 1000., recheck, values));
    }
}

pub(super) struct Timer<'a> {
    profile: &'a SearchProfile,
    index: usize,
    start: Instant,
    visits: u64,
}

impl Drop for Timer<'_> {
    fn drop(&mut self) {
        let elapsed = self.start.elapsed();
        let visits = budget::last_tree_visits() - self.visits;
        let mut trace = self.profile.0.lock().unwrap();
        trace.costs[self.index].0 += elapsed;
        trace.costs[self.index].1 += visits;
    }
}
