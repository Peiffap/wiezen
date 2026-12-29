//! Allocation sites of the standing price cache only. Fixed sweeps stay on one thread.
use super::{Price, Standing};
use std::cell::Cell;

#[derive(Clone, Copy, Default, PartialEq, Debug)]
pub(crate) struct Counts {
    pub hits: usize,
    pub resumes: usize,
    pub bounds: usize,
    pub writes: usize,
    pub allocations: usize,
    pub growths: usize,
    pub boxes: usize,
}

thread_local! {
    static AUDIT: Cell<Option<(bool, [Counts; 2])>> = const { Cell::new(None) };
}

pub(crate) fn track<T>(control: bool, run: impl FnOnce() -> T) -> (T, [Counts; 2]) {
    assert!(AUDIT.replace(Some((control, Default::default()))).is_none());
    let result = run();
    (result, AUDIT.take().unwrap().1)
}

pub(super) fn save(reusable: bool, scores: &Vec<(Standing, Price)>, paused: bool) -> bool {
    let Some((control, mut counts)) = AUDIT.get() else {
        return reusable;
    };
    if reusable || control {
        let c = &mut counts[usize::from(reusable)];
        c.writes += 1;
        c.boxes += usize::from(paused);
        if scores.len() == scores.capacity() {
            if scores.is_empty() {
                c.allocations += 1;
            } else {
                c.growths += 1;
            }
        }
        AUDIT.set(Some((control, counts)));
        return true;
    }
    false
}

pub(super) fn hit(reusable: bool, record: impl FnOnce(&mut Counts)) {
    if let Some((control, mut counts)) = AUDIT.get() {
        record(&mut counts[usize::from(reusable)]);
        AUDIT.set(Some((control, counts)));
    }
}
