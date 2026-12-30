//! Development ablations for the first trick. No policy or live build change.
use super::*;
use rayon::prelude::*;

pub(super) const STOP: &str = "opening node ceiling";
#[derive(Default)]
pub(super) struct Trial {
    pub hints: Option<Box<[u8; 4096]>>,
    pub cash: bool,
    pub limit: Option<u64>,
    pub endings: Option<&'static endings::Table>,
}

// A hint can move a legal candidate to the front, never change a bound.
// Deliberately coarse. Collisions can only change the order of work.
pub(super) fn slot(pos: Position, legal: Hand, need: u8) -> usize {
    let context = (u64::from(pos.next) << 52)
        | (u64::from(pos.current_winner()) << 54)
        | (u64::from(pos.left % 4) << 56)
        | (u64::from(need) << 58);
    ((legal.0 | context).wrapping_mul(0x9e3779b97f4a7c15) >> 52) as usize
}

impl Search {
    // All other hands must run out of trumps, including partner. Then cash
    // only winners already at the top in the same hand. No entry assumed.
    pub(super) fn can_run(&self, h: [Hand; 4], live: u64, p: u8, goal: u8) -> bool {
        let own = h[p as usize].0;
        let tops = |s: u64| {
            let other = live & s & !own;
            (own & s & !((1u64 << (64 - other.leading_zeros())) - 1)).count_ones()
        };
        let mut winners = tops(self.trumps);
        if h.iter()
            .enumerate()
            .any(|(i, x)| i != p as usize && (x.0 & self.trumps).count_ones() > winners)
        {
            return false;
        }
        for s in 0..4 {
            if mask(s) != self.trumps {
                winners += tops(mask(s));
            }
        }
        winners >= u32::from(goal)
    }
}

pub(in super::super) fn probe(
    pos: Position,
    hands: [Hand; 4],
    arm: u8,
    limit: Option<u64>,
) -> Result<[u64; 4], String> {
    // Bound the allocation as well as the nodes on short probes. Collisions
    // evict a proof, never supply a bound without a full key match.
    let mut t = Search::sized(
        pos,
        if limit.is_some_and(|n| n <= 16_384) {
            14
        } else {
            17
        },
    );
    t.trial = Trial {
        hints: (arm & 1 != 0).then(|| Box::new([99; 4096])),
        cash: arm & 2 != 0,
        limit,
        endings: None,
    };
    let won: u8 = (0..4)
        .filter(|&p| t.ours(p))
        .map(|p| pos.won[p as usize])
        .sum();
    let goal = pos.spec.target.saturating_sub(won).clamp(1, pos.left / 4);
    let threshold = match t.wins(pos, hands, goal) {
        Ok(v) => v,
        Err(e) if e == STOP => return Ok([99, t.nodes, 99, t.nodes]),
        Err(e) => return Err(e),
    };
    let first = t.nodes;
    let score = match t.count(pos, hands, goal, threshold) {
        Ok(v) => v + won,
        Err(e) if e == STOP => 99,
        Err(e) => return Err(e),
    };
    Ok([u64::from(threshold), first, u64::from(score), t.nodes])
}

pub(super) fn opening(seed: u64, offset: usize) -> Result<Option<Game>, String> {
    let mut g = Game::deal(seed);
    if !g.legal().contains(&53) {
        return Ok(None);
    }
    g.step(53)?;
    for p in 0..3 {
        g.step(if p == offset { 54 } else { 52 })?;
    }
    Ok(Some(g))
}

#[test]
fn same_thresholds_without_shortcuts() {
    let mut checked = 0;
    for seed in 0xebeb_0000_0000_0000..0xebeb_0000_0000_0200 {
        let Some(mut g) = opening(seed, (seed % 3) as usize).unwrap() else {
            continue;
        };
        let mut rng = StdRng::seed_from_u64(seed ^ 0xacda_9200);
        let depth = 3 + (seed % 4) as u8;
        while g.records.len() < 52 - 4 * usize::from(depth) {
            g.step(*crate::seeded::pick(&g.legal(), &mut rng).unwrap())
                .unwrap();
        }
        let pos = g.position();
        let mut plain = Search::new(pos);
        plain.mode = 0;
        let mut variants = [Search::new(pos), Search::new(pos), Search::new(pos)];
        for (i, t) in variants.iter_mut().enumerate() {
            t.trial.cash = i != 0;
            if i != 1 {
                t.trial.hints = Some(Box::new([99; 4096]));
            }
        }
        for need in 1..=depth {
            let yes = plain.wins(pos, g.hands, need).unwrap();
            for t in &mut variants {
                assert_eq!(t.wins(pos, g.hands, need).unwrap(), yes, "{seed} {need}");
            }
            checked += 1;
        }
    }
    assert!(checked > 1500);
}

#[test]
#[ignore = "full 13-trick joined contracts, no actual player records"]
fn ablation() {
    let mut cases = Vec::new();
    for seed in 0xebec_0000_0000_0000..0xebec_0000_0000_0800 {
        if let Some(g) = opening(seed, cases.len() % 3).unwrap() {
            cases.push((seed, g));
            if cases.len() == 384 {
                break;
            }
        }
    }
    assert_eq!(cases.len(), 384);
    for chunk in cases.chunks(12) {
        let rows: Vec<_> = chunk
            .par_iter()
            .map(|(seed, g)| {
                let mut row = format!("opening {seed}");
                let mut known = [99; 2];
                for arm in 0..4 {
                    let v = probe(g.position(), g.hands, arm, Some(500_000)).unwrap();
                    for (i, &x) in [v[0], v[2]].iter().enumerate() {
                        if x == 99 {
                            continue;
                        }
                        assert!(known[i] == 99 || known[i] == x, "answer changed on {seed}");
                        known[i] = x;
                    }
                    for x in v {
                        row.push_str(&format!(" {x}"));
                    }
                }
                row
            })
            .collect();
        for row in rows {
            println!("{row}");
        }
    }
}
