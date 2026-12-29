//! Single-observer PUCT. Stop at the next new decision for this observer,
//! so every backed-up value is in the same seat's units, even mid-auction.
use super::{
    network::{Net, SCALE},
    Game,
};
use crate::{
    decision::CardChoices,
    table::{baseline, game::Phase},
    Card,
};
use rand::{rngs::StdRng, RngExt};
use std::collections::HashMap;
use std::time::Instant;

#[derive(Clone, Copy)]
pub(super) enum Exploration {
    Off,
    Standard,
    ActiveBids,
}

/// The network still scores its full legal vocabulary. Search visits one
/// edge per class, summing the original probabilities after softmax.
#[derive(Default)]
struct Menu {
    cards: Option<CardChoices>,
    // Start indices in the original menu. Empty means the identity mapping.
    starts: Vec<usize>,
}

pub(super) trait Predictor {
    fn policy_value(&self, x: &[usize], legal: &[usize]) -> Result<(Vec<f32>, f32), String>;
}
impl Predictor for Net {
    fn policy_value(&self, x: &[usize], legal: &[usize]) -> Result<(Vec<f32>, f32), String> {
        Ok(self.predict(x, legal))
    }
}

impl Menu {
    fn new(game: &Game, legal: &[usize]) -> Self {
        if game.phase == Phase::Play && legal.len() > 1 {
            let cards = baseline::card_choices(game, false);
            if cards.kept.len() as usize != legal.len() {
                let starts = legal
                    .iter()
                    .enumerate()
                    .filter_map(|(i, &id)| {
                        cards.kept.contains(Card::from_index(id as u8)).then_some(i)
                    })
                    .collect();
                return Self {
                    cards: Some(cards),
                    starts,
                };
            }
        }
        Self::default()
    }

    fn index(&self, class: usize) -> usize {
        self.starts.get(class).copied().unwrap_or(class)
    }

    fn ranges(&self, n: usize) -> impl Iterator<Item = std::ops::Range<usize>> + '_ {
        self.starts
            .iter()
            .enumerate()
            .map(move |(i, &start)| start..self.starts.get(i + 1).copied().unwrap_or(n))
    }

    fn predict(
        &self,
        model: &impl Predictor,
        x: &[usize],
        legal: &[usize],
    ) -> Result<(Vec<f32>, f32), String> {
        let (mut prior, value) = model.policy_value(x, legal)?;
        if self.cards.is_some() {
            for (i, range) in self.ranges(legal.len()).enumerate() {
                prior[i] = prior[range].iter().sum();
            }
            prior.truncate(self.starts.len());
        }
        Ok((prior, value))
    }

    fn execute(&self, legal: &[usize], class: usize, seed: u64) -> usize {
        let action = legal[self.index(class)];
        self.cards.map_or(action, |cards| {
            cards.execute(Card::from_index(action as u8), seed).index() as usize
        })
    }
}

struct Node {
    prior: Vec<f32>,
    value: f32,
    stats: Vec<(u32, f32)>,
    visits: u32,
}

impl Node {
    fn new((prior, value): (Vec<f32>, f32)) -> Self {
        Self {
            stats: vec![(0, 0.); prior.len()],
            prior,
            value,
            visits: 0,
        }
    }

    fn explore(&mut self, rng: &mut StdRng, pass: Option<usize>) {
        // Independent exponential samples normalized to Dirichlet(1,...,1).
        let noise: Vec<_> = (0..self.prior.len())
            .map(|_| -rng.sample::<f32, _>(rand::distr::Open01).ln())
            .collect();
        let sum: f32 = noise.iter().sum();
        // In auctions, split exploration between random noise and the
        // learned relative preference for legal bids besides Pass. Cap
        // amplification when the network wants to pass almost certainly.
        let active = pass.map_or(0., |i| 1. - self.prior[i]);
        let boost = 0.125 / active.max(0.125);
        let random = if pass.is_some() { 0.125 } else { 0.25 };
        let base = 1. - random - boost * active;
        for (i, (p, x)) in self.prior.iter_mut().zip(noise).enumerate() {
            let extra = if pass.is_some_and(|j| i != j) {
                boost
            } else {
                0.
            };
            *p = (base + extra) * *p + random * x / sum;
        }
    }

    fn select(&self) -> usize {
        let scale = 1.5 * ((self.visits + 1) as f32).sqrt();
        let score = |i: usize| {
            let (n, total) = self.stats[i];
            let q = if n == 0 { self.value } else { total / n as f32 };
            q + scale * self.prior[i] / (1 + n) as f32
        };
        (0..self.prior.len())
            .max_by(|&a, &b| score(a).total_cmp(&score(b)))
            .unwrap()
    }
}

pub(super) fn draw(policy: &[f32], rng: &mut StdRng) -> usize {
    let mut remaining = rng.random::<f32>();
    for (i, p) in policy.iter().enumerate() {
        remaining -= p;
        if remaining < 0. {
            return i;
        }
    }
    policy.len() - 1
}

/// Temperature 0.5 gives each action weight proportional to visits².
pub(super) fn draw_squared(policy: &[f32], rng: &mut StdRng) -> usize {
    let weights = || policy.iter().map(|&p| f64::from(p).powi(2));
    let mut remaining = f64::from(rng.random::<f32>()) * weights().sum::<f64>();
    for (i, weight) in weights().enumerate() {
        remaining -= weight;
        if remaining < 0. {
            return i;
        }
    }
    unreachable!("search policies have positive mass")
}

pub(super) struct Decision {
    menu: Menu,
    pub policy: Vec<f32>,
    pub best: usize,
    /// Mean backed-up return of the most visited action, in the actor's points.
    pub expected_points: f64,
    pub visits: u32,
    #[cfg(test)]
    leaves: u32,
    #[cfg(test)]
    reward_sum: f32,
}

impl Decision {
    pub fn canonical(&self, legal: &[usize]) -> usize {
        legal[self.menu.index(self.best)]
    }

    pub fn execute(&self, legal: &[usize], class: usize, seed: u64) -> usize {
        self.menu.execute(legal, class, seed)
    }

    pub fn target(self, n: usize) -> Vec<f32> {
        if self.menu.cards.is_none() {
            return self.policy;
        }
        let mut target = vec![0.; n];
        for (range, mass) in self.menu.ranges(n).zip(self.policy) {
            let share = mass / range.len() as f32;
            target[range].fill(share);
        }
        target
    }
}

pub(super) fn search(
    game: &Game,
    legal: &[usize],
    model: &impl Predictor,
    (rng, seed): (&mut StdRng, u64),
    trials: u32,
    deadline: Option<Instant>,
    exploration: Exploration,
) -> Result<Decision, String> {
    let seat = game.actor().ok_or("search after settlement")?;
    let menu = Menu::new(game, legal);
    let mut root = Node::new(menu.predict(model, &game.features(), legal)?);
    match exploration {
        Exploration::Off => {}
        Exploration::Standard => root.explore(rng, None),
        Exploration::ActiveBids => root.explore(rng, legal.iter().position(|&a| a == 52)),
    }
    let mut nodes = vec![root];
    let mut index: HashMap<(Vec<usize>, u64), usize> = HashMap::new();
    let mut path = Vec::new();
    let expired = || deadline.is_some_and(|end| Instant::now() >= end);
    #[cfg(test)]
    let mut leaves = 0;
    let draws = game.private_draws()?;
    'trial: while (trials == 0 || nodes[0].visits < trials) && !expired() {
        let mut world = Game {
            hands: draws.draw(rng)?,
            ..game.clone()
        };
        let first = nodes[0].select();
        path.clear();
        path.push((0, first));
        world.step(legal[menu.index(first)])?;
        let reward = loop {
            if expired() {
                break 'trial;
            }
            let Some(actor) = world.actor() else {
                break world.scores()?[seat as usize] / SCALE;
            };
            let actions = world.legal();
            let replies = Menu::new(&world, &actions);
            let forced = actions.len() == 1 || replies.starts.len() == 1;
            let action = if actor != seat {
                // A policy reply only sees this actor's hand and public facts.
                let class = if forced {
                    0
                } else {
                    let (policy, _) = replies.predict(model, &world.features(), &actions)?;
                    draw(&policy, rng)
                };
                let reply_seed = seed
                    ^ 0x7265_706c_7900_0000
                    ^ (u64::from(nodes[0].visits) << 6)
                    ^ world.records.len() as u64;
                replies.execute(&actions, class, reply_seed)
            } else if forced {
                actions[0]
            } else {
                // Features can compress earlier tricks. Never reuse statistics
                // for a different set of representative actions.
                let key = (world.features(), replies.cards.map_or(0, |c| c.kept.0));
                if let Some(&id) = index.get(&key) {
                    let j = nodes[id].select();
                    path.push((id, j));
                    actions[replies.index(j)]
                } else {
                    let leaf = Node::new(replies.predict(model, &key.0, &actions)?);
                    let value = leaf.value;
                    if nodes.len() < 16384 {
                        index.insert(key, nodes.len());
                        nodes.push(leaf);
                    }
                    #[cfg(test)]
                    {
                        leaves += 1;
                    }
                    break value;
                }
            };
            world.step(action)?;
        };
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
    let best = (0..root.stats.len())
        .max_by(|&a, &b| {
            let (n, q) = root.stats[a];
            let (m, r) = root.stats[b];
            n.cmp(&m).then_with(|| q.total_cmp(&r))
        })
        .unwrap();
    let policy = root
        .stats
        .iter()
        .map(|(n, _)| *n as f32 / root.visits as f32)
        .collect();
    let (count, total) = root.stats[best];
    Ok(Decision {
        policy,
        best,
        menu,
        expected_points: f64::from(total) * f64::from(SCALE) / f64::from(count),
        visits: root.visits,
        #[cfg(test)]
        leaves,
        #[cfg(test)]
        reward_sum: root.stats.iter().map(|v| v.1).sum(),
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::table::game::ACTIONS;
    use rand::SeedableRng;

    #[test]
    fn half_temperature_preserves_zero_visits_and_squares_odds() {
        let mut rng = StdRng::seed_from_u64(42);
        let mut counts = [0; 4];
        for _ in 0..10_000 {
            counts[draw_squared(&[0., 0.25, 0.75, 0.], &mut rng)] += 1;
        }
        assert_eq!(counts[0] + counts[3], 0);
        assert!((900..1100).contains(&counts[1]));
        assert!((8900..9100).contains(&counts[2]));
    }

    fn model(value: f32) -> Net {
        let mut bias = vec![0.; ACTIONS + 1];
        bias[ACTIONS] = value;
        Net::new((vec![0.; 1024], vec![0.], vec![0.; ACTIONS + 1], bias)).unwrap()
    }

    #[test]
    fn neural_priors_and_targets_conserve_class_mass() {
        let g = crate::table::positions::replay(0, &[53, 54, 52, 52]).unwrap();
        let legal = g.legal();
        let net = model(0.);
        let menu = Menu::new(&g, &legal);
        let (prior, _) = menu.predict(&net, &g.features(), &legal).unwrap();
        // Flat per-card logits give the three-card spade group 3/13.
        assert_eq!(prior.len(), 10);
        assert!((prior[9] - 3. / 13.).abs() < 1e-6);
        assert!((prior.iter().sum::<f32>() - 1.).abs() < 1e-6);
        let d = search(
            &g,
            &legal,
            &net,
            (&mut StdRng::seed_from_u64(75), 75),
            1,
            None,
            Exploration::Off,
        )
        .unwrap();
        assert_eq!(d.canonical(&legal), 46);
        assert_eq!(d.policy.len(), 10);
        assert_eq!(d.visits, 1);
        let mut seen = [false; 3];
        for seed in 0..64 {
            let action = d.execute(&legal, d.best, seed);
            seen[action - 46] = true;
        }
        assert_eq!(seen, [true; 3]);
        let target = d.target(legal.len());
        assert_eq!(target.len(), legal.len());
        assert_eq!(&target[..10], &[0.; 10]);
        assert_eq!(&target[10..], &[1. / 3.; 3]);
    }

    #[test]
    fn new_leaf_backs_up_the_network_value_without_a_rollout() {
        let mut g = (0..100)
            .map(Game::deal)
            .find(|g| g.declaration.is_none())
            .unwrap();
        for a in [53, 52, 52, 52, 80] {
            g.step(a).unwrap();
        }
        let mut rng = StdRng::seed_from_u64(75);
        let d = search(
            &g,
            &g.legal(),
            &model(0.123),
            (&mut rng, 75),
            1,
            None,
            Exploration::Off,
        )
        .unwrap();
        assert_eq!(d.leaves, 1);
        assert_eq!(d.reward_sum, 0.123);
        assert_eq!(d.policy[d.best], 1.);
        assert!((d.expected_points - 3.69).abs() < 1e-6);
    }

    #[test]
    fn bid_estimate_uses_only_the_chosen_branch() {
        let mut g = (0..100)
            .map(Game::deal)
            .find(|g| g.declaration.is_none())
            .unwrap();
        for action in [53, 52, 52, 52] {
            g.step(action).unwrap();
        }
        let legal = g.legal();
        let mut rng = StdRng::seed_from_u64(42);
        let d = search(
            &g,
            &legal,
            &model(0.125),
            (&mut rng, 42),
            2,
            None,
            Exploration::Off,
        )
        .unwrap();
        // One redeal worth zero and one play-alone estimate worth 3.75.
        assert_eq!(d.policy, [0.5, 0.5]);
        assert_eq!(legal[d.best], crate::table::game::ACCEPT);
        assert_eq!(d.expected_points, 3.75);
    }

    #[test]
    fn terminal_action_backs_up_actual_zero_instead_of_value() {
        let mut g = (0..100)
            .map(Game::deal)
            .find(|g| g.declaration.is_none())
            .unwrap();
        for a in [52; 3] {
            g.step(a).unwrap();
        }
        let mut rng = StdRng::seed_from_u64(35);
        let d = search(
            &g,
            &[52],
            &model(0.4),
            (&mut rng, 35),
            1,
            None,
            Exploration::Off,
        )
        .unwrap();
        assert_eq!(d.leaves, 0);
        assert_eq!(d.reward_sum, 0.);
        assert_eq!(d.expected_points, 0.);
    }

    #[test]
    fn auction_exploration_splits_mass_and_bounds_the_boost() {
        for pass in [0.0, 0.55, 0.99, 1.0] {
            let other = 1. - pass;
            let prior = vec![other * 0.8, pass, other * 0.2];
            let mut active = Node::new((prior.clone(), 0.));
            let mut flat = Node::new((prior.clone(), 0.));
            active.explore(&mut StdRng::seed_from_u64(42), Some(1));
            flat.explore(&mut StdRng::seed_from_u64(42), None);
            assert!((active.prior.iter().sum::<f32>() - 1.).abs() < 1e-6);
            assert!(active.prior.iter().all(|p| *p > 0.));
            let share = other.min(0.125);
            for (i, p) in prior.iter().enumerate() {
                let half_noise = (flat.prior[i] - 0.75 * p) / 2.;
                let expected = (0.875 - share) * p + half_noise + [0.8, 0., 0.2][i] * share;
                assert!((expected - active.prior[i]).abs() < 1e-6);
            }
        }
    }

    #[test]
    fn training_noise_preserves_probability_mass_and_is_reproducible() {
        let mut a = Node::new((vec![1., 0., 0.], 0.));
        let mut b = Node::new((a.prior.clone(), 0.));
        for node in [&mut a, &mut b] {
            node.explore(&mut StdRng::seed_from_u64(402), None);
        }
        assert_eq!(a.prior, b.prior);
        assert!(a.prior.iter().all(|p| *p > 0.));
        assert!((a.prior.iter().sum::<f32>() - 1.).abs() < 1e-6);
    }
}
