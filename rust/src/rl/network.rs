//! CPU inference for the PyTorch Linear-ReLU-Linear model. Sum only active
//! columns of the binary input and evaluate only legal policy logits.
pub(super) type Weights = (Vec<f32>, Vec<f32>, Vec<f32>, Vec<f32>);
pub(super) const ACTIONS: usize = 83;
pub(super) const SCALE: f32 = 30.0;
pub(super) struct Net(Weights);

impl Net {
    pub(super) fn new(w: Weights) -> Result<Self, String> {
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

    pub(super) fn greedy(&self, x: &[usize], legal: &[usize]) -> usize {
        let (policy, _) = self.predict(x, legal);
        let mut best = 0;
        for i in 1..legal.len() {
            if policy[i] > policy[best] {
                best = i;
            }
        }
        legal[best]
    }

    pub(super) fn predict(&self, x: &[usize], legal: &[usize]) -> (Vec<f32>, f32) {
        let (input, bias, output, offset) = &self.0;
        let width = bias.len();
        let mut hidden = bias.clone();
        for &i in x {
            for (v, w) in hidden.iter_mut().zip(&input[i * width..(i + 1) * width]) {
                *v += w;
            }
        }
        for h in &mut hidden {
            *h = h.max(0.);
        }
        let logit = |i: usize| {
            let weights = &output[i * width..(i + 1) * width];
            offset[i] + weights.iter().zip(&hidden).map(|(w, h)| w * h).sum::<f32>()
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
    fn direct_policy_ignores_illegal_actions_and_keeps_first_tie() {
        let mut logits = vec![0.; ACTIONS + 1];
        logits[79] = 9.;
        logits[54] = 2.;
        let model = Net::new((vec![0.; 1024], vec![0.], vec![0.; ACTIONS + 1], logits)).unwrap();
        assert_eq!(model.greedy(&[11], &[52, 54]), 54);
        assert_eq!(model.greedy(&[11], &[2, 1]), 2);
    }
}
