//! Offline, width-one comparison. Learn from opportunities, including non-asks.
//! The caller supplies only the private feature and earlier public choices.
use std::cell::Cell;

#[derive(Clone, Copy)]
pub(crate) struct Model {
    rates: [f64; 2],
    // Potential is a sum of 12 integer trick counts divided by 12.
    ratio: [f64; 157],
}

impl Model {
    // Sensitivity control only. Keep the prior fixed at one when using
    // this curve. No updates from observations and no trick threshold.
    #[cfg(feature = "ending-clock")]
    pub(crate) fn slope(beta: f64) -> Self {
        Self {
            rates: [0.5; 2],
            ratio: std::array::from_fn(|i| (beta * (i as f64 / 12. - 13. / 4.)).exp2()),
        }
    }

    // Likelihood relative to a one-third chance at average potential.
    // Same local log slope as the reference, with diminishing returns.
    #[cfg(feature = "ending-clock")]
    pub(crate) fn bounded_signal() -> Self {
        Self {
            rates: [0.5; 2],
            ratio: std::array::from_fn(|i| {
                let t = i as f64 / 12. - 13. / 4.;
                3. / (1. + 2. * (-1.5 * t).exp2())
            }),
        }
    }

    pub(crate) fn fit(rows: &[(f64, [bool; 2])]) -> Self {
        assert!(!rows.is_empty());
        let rates = [0, 1].map(|i| {
            (1 + rows.iter().filter(|(_, asks)| asks[i]).count()) as f64 / (rows.len() + 2) as f64
        });
        let ratio = std::array::from_fn(|j| {
            // Smooth across nearby hands instead of drawing a trick boundary.
            let mut positive = rates;
            for &(t, asks) in rows {
                let w = (-0.5 * (t - j as f64 / 12.).powi(2)).exp();
                for i in 0..2 {
                    if asks[i] {
                        positive[i] += w;
                    }
                }
            }
            // Same hands in both groups, so the common denominator cancels.
            positive[1] / positive[0]
        });
        Self { rates, ratio }
    }

    pub(crate) fn factor(&self, potential: f64, prior: f64) -> f64 {
        // The usual bid evidence is already present. Apply only the change
        // in likelihood from ordinary to the predicted mixture of styles.
        let index = (potential * 12.).round() as usize;
        1. - prior + prior * self.ratio[index]
    }

    pub(crate) fn observe(&self, prior: f64, asked: bool) -> f64 {
        let [a, b] = self.rates.map(|p| if asked { p } else { 1. - p });
        prior * b / ((1. - prior) * a + prior * b)
    }
}

// Fixed search runs on this thread. Never pass the table's actual type or
// deal into a reply. Clear the override even after an error or panic.
thread_local! {
    static ACTIVE: Cell<Option<(Model, f64)>> = const { Cell::new(None) };
}
pub(crate) fn with<T>(model: &Model, prior: f64, f: impl FnOnce() -> T) -> T {
    struct Reset;
    impl Drop for Reset {
        fn drop(&mut self) {
            ACTIVE.set(None);
        }
    }
    assert!(ACTIVE.replace(Some((*model, prior))).is_none());
    let _reset = Reset;
    f()
}
pub(super) fn factor(t: f64) -> Option<f64> {
    ACTIVE.get().map(|(m, p)| m.factor(t, p))
}

#[test]
fn selective_asks_change_both_hand_and_table_beliefs() {
    let m = Model::fit(&[
        (1., [true, false]),
        (7., [true, true]),
        (2., [false, false]),
    ]);
    let low = m.observe(0.5, true);
    let high = m.observe(0.5, false);
    assert!(low < 0.5 && high > 0.5);
    assert_eq!(m.factor(1., 0.), 1.);
    assert!(m.factor(1., high) < m.factor(1., low));
    assert!(m.factor(1., high) < m.factor(7., high));
    assert!(m.factor(0., 1.) > 0.);
    let same = Model::fit(&[(1., [true, true]), (7., [false, false])]);
    assert_eq!(same.factor(3., high), 1.);
    assert_eq!(same.observe(0.5, false), 0.5);
    let failure: Result<(), ()> = with(&m, high, || {
        assert_eq!(factor(7.), Some(m.factor(7., high)));
        Err(())
    });
    assert!(failure.is_err() && factor(7.).is_none());
}

#[cfg(feature = "ending-clock")]
#[test]
fn bounded_signal_is_smooth_and_has_positive_support() {
    with(&Model::bounded_signal(), 1., || {
        assert_eq!(factor(3.25), Some(1.));
        let mut last = 0.;
        for i in 0..=156 {
            let w = factor(f64::from(i) / 12.).unwrap();
            assert!(last < w && w < 3.);
            last = w;
        }
    });
    assert!(factor(3.25).is_none());
}

// Test-only reader of accepted responder proposals, before any results
// or ground truth are available. No game state goes back into the search.
#[cfg(feature = "ending-clock")]
pub(crate) mod samples {
    use crate::Hand;
    use std::cell::RefCell;

    type Bank = Vec<([Hand; 4], f64)>;
    thread_local! {
        static BANK: RefCell<Option<Bank>> = const { RefCell::new(None) };
    }
    pub(crate) fn record(deal: [Hand; 4], weight: f64) {
        BANK.with_borrow_mut(|b| {
            if let Some(rows) = b {
                rows.push((deal, weight));
            }
        });
    }
    pub(crate) fn capture<T>(choose: impl FnOnce() -> T) -> (T, Bank) {
        struct Reset;
        impl Drop for Reset {
            fn drop(&mut self) {
                BANK.take();
            }
        }
        assert!(BANK.replace(Some(Vec::new())).is_none());
        let _guard = Reset;
        (choose(), BANK.take().unwrap())
    }
}
