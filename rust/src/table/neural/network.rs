//! CPU inference for the PyTorch Linear-ReLU-Linear model. Sum only active
//! columns of the binary input and evaluate only legal policy logits.
use crate::table::game::ACTIONS;

pub(in crate::table) type Weights = (Vec<f32>, Vec<f32>, Vec<f32>, Vec<f32>);

pub(super) const SCALE: f32 = 30.0;
pub(in crate::table) struct Net(Weights);

impl Net {
    pub(in crate::table) fn new(w: Weights) -> Result<Self, String> {
        let n = w.1.len();
        if !(1..=512).contains(&n)
            || w.0.len() != 1024 * n
            || w.2.len() != (ACTIONS + 1) * n
            || w.3.len() != ACTIONS + 1
            || [&w.0, &w.1, &w.2, &w.3]
                .into_iter()
                .flatten()
                .any(|v| !v.is_finite() || v.abs() > 1000.)
        {
            return Err("invalid policy/value weights".into());
        }
        Ok(Self(w))
    }

    pub(super) fn predict(&self, x: &[usize], legal: &[usize]) -> (Vec<f32>, f32) {
        // The factory model has 64 hidden units. Keep that scratch space
        // on the stack and expose a constant loop bound to the optimizer.
        let (_, bias, _, _) = &self.0;
        if let Ok(mut hidden) = <[f32; 64]>::try_from(bias.as_slice()) {
            self.evaluate(x, legal, &mut hidden)
        } else {
            self.evaluate(x, legal, &mut bias.clone())
        }
    }

    #[inline(always)]
    fn evaluate(&self, x: &[usize], legal: &[usize], hidden: &mut [f32]) -> (Vec<f32>, f32) {
        let (input, _, output, offset) = &self.0;
        let width = hidden.len();
        for &i in x {
            for (v, w) in hidden.iter_mut().zip(&input[i * width..(i + 1) * width]) {
                *v += w;
            }
        }
        for h in hidden.iter_mut() {
            *h = h.max(0.);
        }
        let logit = |i: usize| {
            let weights = &output[i * width..(i + 1) * width];
            offset[i]
                + weights
                    .iter()
                    .zip(hidden.iter())
                    .map(|(w, h)| w * h)
                    .sum::<f32>()
        };
        let mut policy: Vec<_> = legal.iter().copied().map(logit).collect();
        let max = policy.iter().copied().fold(f32::NEG_INFINITY, f32::max);
        for p in &mut policy {
            *p = (*p - max).exp();
        }
        let sum = policy.iter().sum::<f32>();
        for p in &mut policy {
            *p /= sum;
        }
        (policy, logit(ACTIONS))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn policy_normalizes_only_legal_logits() {
        let mut logits = vec![0.; ACTIONS + 1];
        logits[79] = 9.;
        logits[54] = 2.;
        let model = Net::new((vec![0.; 1024], vec![0.], vec![0.; ACTIONS + 1], logits)).unwrap();
        let (p, _) = model.predict(&[11], &[52, 54]);
        assert!(p[1] > p[0]);
        assert!((p.iter().sum::<f32>() - 1.0).abs() < 1e-6);
        assert_eq!(model.predict(&[11], &[2, 1]).0, [0.5, 0.5]);
    }
}
