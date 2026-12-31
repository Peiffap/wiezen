//! Predict the voluntary choice among legal groups, then the rank shown.
//! No changes to the game, live policy, or decision clocks.
use super::*;
use crate::{table::baseline, Hand};

type Features = [f64; 10];
type Weights = [Features; 12];

fn context(g: &Game, card: Card) -> usize {
    let spec = g.spec.unwrap();
    let seat = g.actor().unwrap();
    let ours = if spec.kind.independent() {
        spec.independent[seat as usize]
    } else {
        seat == spec.declarer.0 || spec.partner.is_some_and(|p| p.0 == seat)
    };
    let play = match g.trick.lead_suit() {
        None => 0,
        Some(s) if s == card.suit => 1,
        _ => 2,
    };
    6 * usize::from(spec.kind.independent()) + 3 * usize::from(ours) + play
}

// Store no hidden hands in a public frame. Reconstruct the acting hand
// from the receiver's proposed remaining cards plus observed plays.
#[derive(Clone)]
struct Frame {
    g: Game,
    shown: Card,
    row: usize,
}
struct Menu {
    features: Vec<Features>,
    chosen: usize,
    run: Hand,
}
impl Frame {
    fn new(g: &Game, shown: Card) -> Self {
        let mut public = g.clone();
        public.hands = [Hand::default(); 4];
        Self {
            g: public,
            shown,
            row: context(g, shown),
        }
    }
    fn menu(&self, h: Hand) -> Menu {
        let g = &self.g;
        let pos = g.position();
        let legal = pos.legal(h);
        let groups = baseline::evidence(g).choices(pos, legal);
        let rep = groups.representative(self.shown);
        let mut runs = [0u64; 13];
        let mut cards = Vec::new();
        let mut chosen = 0;
        for c in legal.cards() {
            if groups.kept.contains(c) {
                if c.index() as usize == rep {
                    chosen = cards.len();
                }
                cards.push(c);
            }
            runs[cards.len() - 1] |= 1 << c.index();
        }
        let spec = pos.spec;
        let lead = g.trick.lead_suit();
        let winner = g.trick.winner(spec.trump);
        let partner = |s: u8| spec.declarer.0 == s || spec.partner.is_some_and(|p| p.0 == s);
        let helping =
            winner.is_some_and(|s| !spec.kind.independent() && partner(s.0) == partner(pos.next));
        let mut cheapest = true;
        let features = cards
            .iter()
            .enumerate()
            .map(|(i, &c)| {
                let bit = 1u64 << c.index();
                let suit = 8191u64 << (13 * c.suit as u8);
                let live = suit & !pos.spent;
                let held = suit & h.0;
                let wins = lead.is_some_and(|s| {
                    crate::beats(
                        c,
                        g.trick
                            .plays
                            .iter()
                            .find(|p| Some(p.player) == winner)
                            .unwrap()
                            .card,
                        s,
                        spec.trump,
                    )
                });
                let cheap = wins && cheapest;
                cheapest &= !wins;
                [
                    f64::from(c.rank as u8) / 12.,
                    f64::from(Some(c.suit) == spec.trump),
                    f64::from(live.isolate_highest_one() == bit),
                    f64::from(held.count_ones()) / 6.,
                    f64::from(held.isolate_lowest_one() == bit),
                    f64::from(held.isolate_highest_one() == bit),
                    f64::from(wins),
                    f64::from(cheap),
                    f64::from(wins && helping),
                    f64::from(runs[i].count_ones() > 1),
                ]
            })
            .collect();
        Menu {
            features,
            chosen,
            run: Hand(runs[chosen]),
        }
    }
}

fn distribution(m: &Menu, w: &Features) -> Vec<f64> {
    let mut v: Vec<_> = m
        .features
        .iter()
        .map(|x| x.iter().zip(w).map(|(x, b)| x * b).sum::<f64>().exp())
        .collect();
    let total = v.iter().sum::<f64>();
    for p in &mut v {
        *p /= total;
    }
    v
}

fn estimate(menus: &[Menu]) -> Features {
    let mut w = [0.; 10];
    if menus.is_empty() {
        return w;
    }
    for _ in 0..32 {
        let mut grad = [0.; 10];
        for m in menus {
            let probs = distribution(m, &w);
            for (i, (x, p)) in m.features.iter().zip(probs).enumerate() {
                for (a, b) in grad.iter_mut().zip(x) {
                    *a += b * (f64::from(i == m.chosen) - p);
                }
            }
        }
        for (v, g) in w.iter_mut().zip(grad) {
            *v = 0.98 * *v + g / (menus.len() as f64 + 25.);
        }
    }
    w
}

fn train(text: &str) -> Result<Weights, String> {
    let mut cases: [Vec<Menu>; 12] = std::array::from_fn(|_| vec![]);
    for (n, line) in text.lines().take(2048).enumerate() {
        let mut g = Game::deal(BASE + n as u64);
        for id in line
            .split_ascii_whitespace()
            .skip(1)
            .map(|s| s.parse::<usize>().unwrap())
        {
            if g.phase == Phase::Play {
                let f = Frame::new(&g, Card::from_index(id as u8));
                let menu = f.menu(g.hands[g.actor().unwrap() as usize]);
                if menu.features.len() > 1 {
                    cases[f.row].push(menu);
                }
            }
            g.step(id)?;
        }
        assert!(g.phase == Phase::Done);
    }
    Ok(cases.each_ref().map(|v| estimate(v)))
}

// A sampled hand may make an observed response forced, even if a different
// hand allowed multiple choices. Never use the actual menu as evidence.
fn likelihood(history: &[Frame], hands: &[Hand; 4], obs: u8, w: &Weights) -> f64 {
    likelihoods(history, hands, obs, w)[2]
}

fn likelihoods(history: &[Frame], hands: &[Hand; 4], obs: u8, w: &Weights) -> [f64; 3] {
    let mut h = *hands;
    let mut logp = [0.; 3];
    for f in history.iter().rev() {
        let p = f.g.actor().unwrap();
        if p == obs {
            continue;
        }
        let hand = &mut h[p as usize];
        hand.insert(f.shown).unwrap();
        let n = f.g.position().legal(*hand).len();
        if n == 1 {
            continue;
        }
        let m = f.menu(*hand);
        let prob = distribution(&m, &w[f.row])[m.chosen] / f64::from(m.run.len());
        logp[0] -= f64::from(n).ln();
        logp[1] -= (m.features.len() as f64 * f64::from(m.run.len())).ln();
        logp[2] += prob.ln();
    }
    // Same half-strength as auction evidence.
    logp.map(|v| (0.5 * v).exp())
}

fn run(n: usize, path: &[usize], model: &Model, w: &Weights) -> Result<String, String> {
    let mut g = Game::deal(BASE + 2048 + n as u64);
    let mut history = vec![];
    let mut lines = String::new();
    for &id in path {
        if g.phase == Phase::Play {
            if [0, 13, 26, 39].contains(&g.records.len()) {
                let bid = model.posterior(&g, false);
                let old = model.posterior(&g, true);
                let seed = 0xed79_0000_0000_0000 + 64 * n as u64 + g.records.len() as u64;
                let row = forecast(&g, seed, |h, p| {
                    let a = bid.weight(h, p);
                    [a, old.weight(h, p), a * likelihood(&history, h, p, w)]
                })?;
                lines += &format!("signal {n} {row}\n");
                let check = forecast(&g, seed, |h, p| {
                    let a = bid.weight(h, p);
                    likelihoods(&history, h, p, w).map(|q| q * a)
                })?;
                lines += &format!("ablation {n} {check}\n");
            }
            history.push(Frame::new(&g, Card::from_index(id as u8)));
        }
        g.step(id)?;
    }
    Ok(lines)
}

#[test]
#[ignore = "reuse the checked selective trajectories only"]
fn signals() -> Result<(), Box<dyn std::error::Error>> {
    let (model, paths) = load()?;
    let text = std::fs::read_to_string(std::env::var("SELECTIVE_DEALS")?)?;
    let w = train(&text)?;
    println!("fit {w:?}");
    for (block, paths) in paths.chunks(32).enumerate() {
        let rows = paths
            .par_iter()
            .enumerate()
            .map(|(j, path)| run(block * 32 + j, path, &model, &w))
            .collect::<Result<Vec<_>, _>>()?;
        for row in rows {
            print!("{row}");
        }
    }
    Ok(())
}

#[test]
fn legal_choices_only_and_no_hidden_cards() {
    let mut g = (0..100)
        .map(Game::deal)
        .find(|g| g.legal().contains(&53))
        .unwrap();
    for id in [53, 54, 52, 52] {
        g.step(id).unwrap();
    }
    let mut history = vec![];
    while g.phase == Phase::Play {
        let actor = g.actor().unwrap();
        let hand = g.hands[actor as usize];
        let choices = baseline::card_choices(&g, false);
        for id in g.legal() {
            let c = Card::from_index(id as u8);
            let f = Frame::new(&g, c);
            assert!(f.g.hands.iter().all(|h| h.0 == 0));
            let m = f.menu(hand);
            assert!(m.run.contains(c));
            assert_eq!(choices.kept.len() as usize, m.features.len());
            assert!(m
                .run
                .cards()
                .all(|a| choices.representative(a) == choices.representative(c)));
            assert!((distribution(&m, &[1.; 10]).iter().sum::<f64>() - 1.).abs() < 1e-10);
        }
        let id = g.legal()[0];
        let f = Frame::new(&g, Card::from_index(id as u8));
        g.step(id).unwrap();
        history.push(f);
        assert!(likelihood(&history, &g.hands, actor, &[[0.; 10]; 12]) > 0.);
    }
}
mod messages;

pub(crate) struct Reader {
    auction: Belief,
    frames: Vec<Frame>,
    weights: Weights,
}
impl std::fmt::Debug for Reader {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("Reader")
            .field("plays", &self.frames.len())
            .finish_non_exhaustive()
    }
}
impl Reader {
    pub(crate) fn weight(&self, h: &[Hand; 4], obs: u8) -> f64 {
        self.auction.weight(h, obs) * likelihood(&self.frames, h, obs, &self.weights)
    }
}

pub(super) struct Context {
    frames: Vec<Frame>,
    weights: Weights,
}
impl Context {
    pub(super) fn fit() -> Result<Self, Box<dyn std::error::Error>> {
        let text = std::fs::read_to_string(std::env::var("SELECTIVE_DEALS")?)?;
        Ok(Self {
            frames: vec![],
            weights: train(&text)?,
        })
    }
    pub(super) fn len(&self) -> usize {
        self.frames.len()
    }
    pub(super) fn clear(&mut self) {
        self.frames.clear();
    }
    pub(super) fn observe(&mut self, g: &Game, id: usize) {
        if g.phase == Phase::Play {
            self.frames.push(Frame::new(g, Card::from_index(id as u8)));
        }
    }
    pub(super) fn prior(&self, g: &Game, model: &Model) -> Belief {
        assert_eq!(self.frames.len(), g.records.len());
        // Retain the cheaper rank model for simulated actors. Only the
        // actual chooser reconstructs hypothetical menus from public play.
        let mut b = model.posterior(g, true);
        b.reader = Some(std::sync::Arc::new(Reader {
            auction: model.posterior(g, false),
            frames: self.frames.clone(),
            weights: self.weights,
        }));
        b
    }
    #[cfg(test)]
    pub(super) fn empty() -> Self {
        Self {
            frames: vec![],
            weights: [[0.; 10]; 12],
        }
    }
}
mod transfer;
