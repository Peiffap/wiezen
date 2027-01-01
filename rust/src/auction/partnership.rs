//! Shared features for the joint training objective and simulated bidders.
pub type Model = [[f64; 5]; 2];
pub fn features(strength: f64, before: usize, reply: usize, raise: bool) -> [f64; 5] {
    [
        1.,
        (strength - 3.25) / 2.,
        before as f64 / 1.5 - 1.,
        if reply == 0 { 0. } else { reply as f64 - 2. },
        f64::from(raise),
    ]
}
pub fn sigmoid(z: f64) -> f64 {
    1. / (1. + (-z).exp())
}
pub fn probability(p: &Model, strength: f64, before: usize, reply: usize, raise: bool) -> f64 {
    sigmoid(
        features(strength, before, reply, raise)
            .into_iter()
            .zip(p[usize::from(reply != 0)])
            .map(|(x, b)| x * b)
            .sum(),
    )
}
