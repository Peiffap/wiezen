//! Offline joint policy search at a voluntary invitation and the next
//! player's reply. Cache terminal payoffs, never a choice per hidden deal.
use super::*;
use crate::{
    auction::{convention::potential, BidLikelihood},
    table::ordered_fixtures::ranges::choice,
};
use rayon::prelude::*;

#[derive(Clone, Copy, Debug, PartialEq)]
struct Rule {
    center: f64,
    per_pass: f64,
    price: f64,
}

fn sigmoid(z: f64) -> f64 {
    1. / (1. + (-z).exp())
}
fn invite(t: f64) -> f64 {
    sigmoid((t - 5.) / 0.6)
}

#[derive(Debug, PartialEq)]
struct View {
    t: f64,
    gap: f64,
    alternative: usize,
    reference: usize,
}

const TRAINED: Rule = Rule {
    center: 5.5,
    per_pass: 0.125,
    price: 0.25,
};

impl Rule {
    fn rate(self, t: f64, gap: f64, passes: usize) -> f64 {
        sigmoid((t - self.center - self.per_pass * passes as f64) / 0.6 + self.price * gap)
    }
}

fn price(
    g: &Game,
    mut plan: Plan<'_>,
    target: usize,
    prior: &BidLikelihood,
) -> Result<(f64, f64, usize, u64), String> {
    let seat = g.actor().unwrap();
    let t = potential(g.auction, seat, g.hands[seat as usize])?;
    let mut work = Policy::RustA.work();
    assert!(!work.fixed_outer);
    work.auction.likelihood = Some(prior.clone());
    // Avoid reintroducing the live exponential tilt in simulated responses.
    work.auction.convention = Default::default();
    plan.review = true;
    let mut review = baseline::Review::default();
    baseline::select(g, plan, &mut work, Some(&mut review))?;
    assert_eq!(review.actions.len(), g.legal().len());
    let alt_count = review.actions[0].2;
    assert!(alt_count > 0 && (plan.fixed == 0 || alt_count == plan.fixed));
    assert!(review.actions.iter().all(|r| r.2 == alt_count));
    let alt = review.actions.iter().find(|r| r.0 != target).unwrap();
    let gap = review.actions.iter().find(|r| r.0 == target).unwrap().1 - alt.1;
    Ok((t, gap, alt.0, alt_count as u64))
}

fn view(g: &Game, key: u64, target: usize, prior: &BidLikelihood) -> Result<View, String> {
    let mut plan = Plan::timed(Instant::now(), 1, key);
    plan.review = true;
    plan.fixed = 16;
    let (t, gap, alternative, _) = price(g, plan, target, prior)?;
    let reference = baseline::select(g, plan, &mut Policy::RustA.work(), None)?;
    Ok(View {
        t,
        gap,
        alternative,
        reference,
    })
}

#[derive(Clone, Copy, Debug)]
struct End {
    value: [f64; 2],
    paired: bool,
    made: bool,
}

struct Case {
    passes: usize,
    views: [View; 2],
    // Three common subtrees: other opening, join, other reply. Keep
    // different non-target actions when the reference menu ranks differ.
    outside: [End; 2],
    joined: End,
    declined: [End; 2],
}

fn collect(i: usize, prior: &BidLikelihood) -> Result<Case, String> {
    let (seed, g) = prefix(i, 53)?;
    let a = g.actor().unwrap() as usize;
    let mut offer = g.clone();
    offer.step(53)?;
    let r = offer.actor().unwrap() as usize;
    assert_eq!(r, (a + 1) % 4);
    let av = view(&g, seed ^ 0xad40_b315_41cd_81d5, 53, prior)?;
    let rv = view(&offer, seed ^ 0x16ab_4730_801b_dd83, 54, prior)?;
    let play = |state: &Game, id: usize| -> Result<End, String> {
        let (end, kind) = finish(state.clone(), id, seed, step)?;
        let points = end.scores()?;
        assert_eq!(points.iter().sum::<f32>(), 0.);
        let paired = kind == 1 && state.bids.len() == offer.bids.len() && id == 54;
        if paired {
            assert_eq!(points[a], points[r]);
        }
        Ok(End {
            value: [points[a].into(), points[r].into()],
            paired,
            made: paired && points[a] > 0.,
        })
    };
    let other = |state: &Game, v: &View, target| -> Result<[End; 2], String> {
        let x = play(state, v.alternative)?;
        let y = if v.reference == v.alternative || v.reference == target {
            x
        } else {
            play(state, v.reference)?
        };
        Ok([x, y])
    };
    let outside = other(&g, &av, 53)?;
    let declined = other(&offer, &rv, 54)?;
    let joined = play(&offer, 54)?;
    Ok(Case {
        passes: g.bids.len(),
        views: [av, rv],
        outside,
        joined,
        declined,
    })
}

type Pair = [Option<Rule>; 2];
const fn start(center: f64) -> Option<Rule> {
    Some(Rule {
        center,
        per_pass: 0.,
        price: 0.25,
    })
}
const INITIAL: Pair = [start(5.), start(3.)];
const REF: Pair = [None, None];

impl Case {
    fn prob(&self, role: usize, rule: Option<Rule>) -> f64 {
        let v = &self.views[role];
        rule.map_or_else(
            || f64::from(v.reference == 53 + role),
            |p| p.rate(v.t, v.gap, self.passes),
        )
    }

    // Integrate over the actors' random choices. One public action, with
    // the same probability for every hidden completion of that actor's view.
    fn evaluate(&self, p: Pair) -> [f64; 6] {
        let q = self.prob(0, p[0]);
        let r = self.prob(1, p[1]);
        let outside = self.outside[usize::from(p[0].is_none())];
        let declined = self.declined[usize::from(p[1].is_none())];
        let mut v = [
            q,
            q * r,
            q * r * f64::from(self.joined.paired),
            q * r * f64::from(self.joined.made),
            0.,
            0.,
        ];
        for i in 0..2 {
            v[4 + i] = (1. - q) * outside.value[i]
                + q * (r * self.joined.value[i] + (1. - r) * declined.value[i]);
        }
        v
    }
}

// One rollout per distinct branch. Search complete policy pairs over
// training boards; an upstream change alters which hands reach a reply.
fn utility(cases: &[Case], p: Pair) -> [f64; 2] {
    let mut u = [0.; 2];
    for c in cases {
        let both = c.evaluate(p);
        for i in 0..2 {
            let mut mixed = p;
            let mut cross = 0.;
            for d in [-0.5, 0., 0.5] {
                mixed[1 - i] = start(if i == 0 { 3. + d } else { 5. + d });
                cross += c.evaluate(mixed)[4 + i] / 3.;
            }
            u[i] += (both[4 + i] + cross) * 0.5;
        }
    }
    u.map(|v| v / cases.len() as f64)
}

fn candidates(center: f64) -> Vec<Option<Rule>> {
    let mut grid = vec![start(center)];
    for shift in [-0.5, 0., 0.5] {
        for per_pass in [-0.125, 0., 0.125] {
            for price in [0.125, 0.25, 0.5] {
                let rule = Some(Rule {
                    center: center + shift,
                    per_pass,
                    price,
                });
                if rule != grid[0] {
                    grid.push(rule);
                }
            }
        }
    }
    grid
}

fn learn(train: &[Case]) -> (Pair, Pair) {
    let base = utility(train, INITIAL);
    let mut best = (0., INITIAL);
    let mut single = [(0., INITIAL[0]), (0., INITIAL[1])];
    for a in candidates(5.) {
        for r in candidates(3.) {
            let p = [a, r];
            let u = utility(train, p);
            let d = [u[0] - base[0], u[1] - base[1]];
            for i in 0..2 {
                if p[1 - i] == INITIAL[1 - i] && d[i] > single[i].0 {
                    single[i] = (d[i], p[i]);
                }
            }
            if d[0] >= 0. && d[1] >= 0. && d[0] + d[1] > best.0 {
                best = (d[0] + d[1], p);
            }
        }
    }
    (best.1, single.map(|x| x.1))
}

#[test]
#[ignore = "fresh synthetic joint policy development screen"]
fn joint_policy() -> Result<(), Box<dyn std::error::Error>> {
    let input = std::fs::read_to_string(std::env::var("WIEZEN_RANGE_INPUT")?)?;
    let prior = choice::conditional_pass(&input, invite)?;
    // Change all unobserved cards, including the actual asker's hand
    // when the listener is about to respond. Keep policies and keys fixed.
    check_private(&prior);
    // Replication never visits training boards or searches the rule grid.
    let (mut frozen, panels) = match std::env::var("WIEZEN_JOINT_REPLICATE") {
        Err(std::env::VarError::NotPresent) => (None, vec![(8192, 192), (12288, 192)]),
        Ok(flag) if flag == "1" => {
            let a = Some(TRAINED);
            let b = Some(Rule {
                center: 5.5,
                per_pass: 0.125,
                price: 0.125,
            });
            let r = Some(Rule {
                center: 2.5,
                per_pass: -0.125,
                price: 0.125,
            });
            let pair = ([a, r], [b, r]);
            println!("frozen {pair:?}");
            (Some(pair), vec![(16384, 768)])
        }
        _ => return Err("invalid replication flag".into()),
    };
    for (start_id, count) in panels {
        let mut cases = Vec::new();
        for first in (start_id..start_id + count).step_by(8) {
            let block: Vec<_> = (first..first + 8)
                .into_par_iter()
                .map(|i| collect(i, &prior).unwrap())
                .collect();
            for c in block {
                println!("work {}", start_id + cases.len());
                cases.push(c);
            }
        }
        let Some((joint, independent)) = frozen else {
            let models = learn(&cases);
            println!(
                "frozen {models:?} {:?} {:?}",
                utility(&cases, INITIAL),
                utility(&cases, models.0)
            );
            frozen = Some(models);
            continue;
        };
        let arms = [
            REF,
            INITIAL,
            independent,
            joint,
            [joint[0], None],
            [None, joint[1]],
            [INITIAL[0], None],
            [None, INITIAL[1]],
            [joint[0], INITIAL[1]],
            [INITIAL[0], joint[1]],
        ];
        for (i, c) in cases.iter().enumerate() {
            let mut line = format!(
                "held {} {} {} {}",
                start_id + i,
                c.passes,
                c.views[0].t,
                c.views[1].t
            );
            for p in arms {
                for v in c.evaluate(p) {
                    line += &format!(" {v}");
                }
            }
            for p in [INITIAL, independent, joint] {
                for v in utility(std::slice::from_ref(c), p) {
                    line += &format!(" {v}");
                }
            }
            println!("{line}");
        }
        println!(
            "utility {:?} {:?} {:?}",
            utility(&cases, INITIAL),
            utility(&cases, independent),
            utility(&cases, joint)
        );
    }
    Ok(())
}

fn check_private(prior: &BidLikelihood) {
    let mut g = prefix(8191, 53).unwrap().1;
    for id in [53, 54] {
        let other = g.sample(&mut StdRng::seed_from_u64(921)).unwrap();
        assert_ne!(g.hands, other.hands);
        assert_eq!(view(&g, 97, id, prior), view(&other, 97, id, prior));
        g.step(id).unwrap();
    }
}

#[test]
fn view_is_private_and_reach_is_joint() {
    let prior: BidLikelihood = std::sync::Arc::new(|_, _| 1.);
    check_private(&prior);
    let v = |id| View {
        t: 0.,
        gap: 0.,
        alternative: 52,
        reference: id,
    };
    let end = |x| End {
        value: [x, x],
        paired: x > 0.,
        made: x > 0.,
    };
    let mut c = Case {
        passes: 0,
        views: [v(52), v(54)],
        outside: [end(0.); 2],
        declined: [end(0.); 2],
        joined: end(10.),
    };
    assert_eq!(c.evaluate(REF), [0.; 6]);
    c.views[0].reference = 53;
    assert_eq!(c.evaluate(REF), [1., 1., 1., 1., 10., 10.]);
    c.views[0].t = 5.;
    c.views[1].t = 3.;
    assert_eq!(c.evaluate(INITIAL), [0.5, 0.25, 0.25, 0.25, 2.5, 2.5]);
    assert_eq!(candidates(3.).len(), 27);
}

// Charge the hand feature, all competing bids and the choice probability
// inside one clock. Integrate both outcomes afterwards, never pick by score.
#[test]
#[ignore = "timed first invitation with ordinary private responders"]
fn selective_clock() -> Result<(), Box<dyn std::error::Error>> {
    let input = std::fs::read_to_string(std::env::var("WIEZEN_RANGE_INPUT")?)?;
    let prior = choice::conditional_pass(&input, invite)?;
    let rows = (20480..20608usize)
        .into_par_iter()
        .map(|i| prefix(i, 53))
        .collect::<Result<Vec<_>, _>>()?;
    let mut locked = Vec::new();
    for (i, (seed, g)) in rows.into_iter().enumerate() {
        let mut us = [0; 2];
        let mut draws = [0; 2];
        let key = seed ^ 0xad40_b315_41cd_81d5;
        let mut reference = 52;
        let mut alternate = 52;
        let mut t = 0.;
        let mut q = [0.; 2];
        for j in 0..2 {
            if let Some(path) = std::env::var_os("WIEZEN_BID_COOL") {
                while std::path::Path::new(&path).try_exists()? {
                    std::thread::sleep(std::time::Duration::from_millis(250));
                }
            }
            let k = (i / 4 + j) % 2;
            let now = Instant::now();
            let plan = Plan::timed(now, 250, key);
            let result = if k == 0 {
                let mut work = Policy::RustA.work();
                baseline::select(&g, plan, &mut work, None).map(|id| {
                    reference = id;
                    draws[0] = work.auction.draws + work.auction.confirmations;
                })
            } else {
                price(&g, plan, 53, &prior).map(|(strength, gap, alt, n)| {
                    q = [TRAINED, INITIAL[0].unwrap()].map(|p| p.rate(strength, gap, g.bids.len()));
                    t = strength;
                    alternate = alt;
                    draws[1] = n;
                })
            };
            us[k] = now.elapsed().as_micros();
            if let Err(e) = result {
                if e != "bid budget expired before a complete comparison" {
                    return Err(e.into());
                }
            } else {
                assert!(draws[k] > 0);
            }
        }
        println!(
            "locked {i} {seed} {reference} {alternate} {t} {} {} {} {} {} {}",
            q[0], q[1], us[0], us[1], draws[0], draws[1]
        );
        locked.push((g, seed, reference, alternate));
    }
    for (b, group) in locked.chunks(8).enumerate() {
        let scored = group
            .par_iter()
            .map(|(g, seed, a, b)| {
                let mut memo = HashMap::new();
                let mut s = String::new();
                for id in [*a, *b, 53] {
                    if let std::collections::hash_map::Entry::Vacant(slot) = memo.entry(id) {
                        slot.insert(settle(g.clone(), id, *seed)?);
                    }
                    let (score, kind) = memo[&id];
                    s += &format!(" {score} {kind}");
                }
                Ok::<_, String>(s)
            })
            .collect::<Result<Vec<_>, _>>()?;
        for (i, s) in scored.iter().enumerate() {
            println!("earned {}{s}", 8 * b + i);
        }
    }
    Ok(())
}
