//! Single-observer tree. The observer searches again on their next turns.
//! Other seats act from their own masked network, never from this tree.
use super::{
    game::Game,
    network::{Net, SCALE},
};
use rand::{rngs::StdRng, Rng};
use std::collections::HashMap;
use std::time::Instant;

struct Node {
    prior: Vec<f32>,
    stats: Vec<(u32, f32)>,
    visits: u32,
}

impl Node {
    fn new(prior: Vec<f32>) -> Self {
        Self {
            stats: vec![(0, 0.); prior.len()],
            prior,
            visits: 0,
        }
    }

    fn select(&self) -> usize {
        let scale = 1.5 * ((self.visits + 1) as f32).sqrt();
        let score = |i: usize| {
            let (n, total) = self.stats[i];
            let p = self.prior[i];
            if n == 0 {
                return 1e4 + p;
            }
            total / n as f32 + scale * p / (1 + n) as f32
        };
        (0..self.prior.len())
            .max_by(|&a, &b| score(a).total_cmp(&score(b)))
            .unwrap()
    }
}

pub(super) fn draw(policy: &[f32], rng: &mut StdRng) -> usize {
    let mut remaining = rng.gen::<f32>();
    for (i, p) in policy.iter().enumerate() {
        remaining -= p;
        if remaining <= 0. {
            return i;
        }
    }
    policy.len() - 1
}

pub(super) struct Decision {
    pub policy: Vec<f32>,
    pub best: usize,
    pub visits: u32,
}

pub(super) fn search(
    game: &Game,
    legal: &[usize],
    model: &Net,
    rng: &mut StdRng,
    trials: u32,
    deadline: Option<Instant>,
) -> Result<Decision, String> {
    let seat = game.actor().ok_or("search after settlement")?;
    let mut nodes = vec![Node::new(model.predict(&game.features(), legal).0)];
    let mut index: HashMap<Vec<usize>, usize> = HashMap::new();
    let mut path = Vec::new();
    let expired = || deadline.is_some_and(|end| Instant::now() >= end);
    'trial: while (trials == 0 || nodes[0].visits < trials) && !expired() {
        let mut world = game.sample(rng)?;
        let first = nodes[0].select();
        path.clear();
        path.push((0, first));
        world.step(legal[first])?;
        let mut leaf = None;
        while let Some(actor) = world.actor() {
            if expired() {
                break 'trial;
            }
            let actions = world.legal();
            let action = if actions.len() == 1 {
                actions[0]
            } else {
                let x = world.features();
                if actor == seat && leaf.is_none() {
                    // Index by observations rather than the sampled hidden hands.
                    if let Some(&id) = index.get(&x) {
                        let j = nodes[id].select();
                        path.push((id, j));
                        actions[j]
                    } else {
                        let (prior, value) = model.predict(&x, &actions);
                        let j = draw(&prior, rng);
                        if nodes.len() < 16384 {
                            index.insert(x, nodes.len());
                            nodes.push(Node::new(prior));
                        }
                        leaf = Some(value);
                        actions[j]
                    }
                } else {
                    actions[draw(&model.predict(&x, &actions).0, rng)]
                }
            };
            world.step(action)?;
        }
        let outcome = world.scores()?[seat as usize] / SCALE;
        // Full settlements keep the value target grounded during cold start.
        let reward = leaf.map_or(outcome, |value| 0.75 * outcome + 0.25 * value);
        for &(node, j) in &path {
            nodes[node].visits += 1;
            let stat = &mut nodes[node].stats[j];
            stat.0 += 1;
            stat.1 += reward;
        }
    }
    let root = &nodes[0];
    if root.visits == 0 {
        return Err("no complete neural search trial within budget".into());
    }
    let best = (0..legal.len())
        .max_by(|&a, &b| {
            let (n, q) = root.stats[a];
            let (m, r) = root.stats[b];
            n.cmp(&m).then_with(|| q.total_cmp(&r))
        })
        .unwrap();
    // Initial mandatory probes are for coverage, not policy endorsements.
    let mut policy: Vec<_> = root
        .stats
        .iter()
        .map(|(n, _)| n.saturating_sub(1) as f32)
        .collect();
    let sum = policy.iter().sum::<f32>();
    if sum == 0. {
        policy[best] = 1.;
    } else {
        for p in &mut policy {
            *p /= sum;
        }
    }
    Ok(Decision {
        policy,
        best,
        visits: root.visits,
    })
}
