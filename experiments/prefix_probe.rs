//! Only compiled in a temporary archive by experiments.prefix_audit.
use super::*;
use crate::{budget, AuctionState, ContractKind, Hand, PlayerId};
use baseline::{Inference, Review};
use std::cell::Cell;
use std::time::Instant;

thread_local! {
    pub(crate) static PREFIX: Cell<bool> = const { Cell::new(false) };
    // Number of nonforced choices, total ESS and number below half effort.
    static PRIVATE: Cell<(u64,f64,u64)> = const { Cell::new((0,0.,0)) };
}

pub(crate) fn record(sum: f64, squares: f64) {
    let effective = sum * sum / squares;
    let limit = budget::effort() as f64;
    assert!((1. - 1e-10..=limit + 1e-10).contains(&effective));
    let (n, total, low) = PRIVATE.get();
    PRIVATE.set((
        n + 1,
        total + effective,
        low + u64::from(effective < limit / 2.),
    ));
}

// Independent diagnostic. Each model sees only the auction and card
// prefix. Only the scoring step below identifies the true completion.
fn reconstruction(g: &Game, seed: u64) -> f64 {
    let actor = g.actor().unwrap();
    let spec = g.spec.unwrap();
    let models = [Inference::Pairwise, Inference::FollowCount].map(|mode| {
        let mut b = mode.prior();
        let declaration = g.declaration.map(|(kind, p, _)| (kind, p, None));
        let mut state = AuctionState::new(
            PlayerId(g.auction.dealer),
            g.auction.turned,
            &[],
            declaration,
        )
        .unwrap();
        for &(seat, bid) in &g.bids {
            b.bid(state, seat, bid);
            state.advance(seat, bid);
        }
        if spec.kind == ContractKind::VraagAlone {
            b.accepted(spec.declarer.0, state.turned);
        }
        b.plays(spec, &g.records);
        b
    });
    let weights = |h: &[Hand; 4]| models.each_ref().map(|b| b.weight(h, actor));
    let actual = weights(&g.hands);
    let mut total = actual;
    let mut rng = StdRng::seed_from_u64(seed);
    for _ in 0..127 {
        let w = weights(&g.sample(&mut rng).unwrap().hands);
        for i in 0..2 {
            total[i] += w[i];
        }
    }
    (actual[1] / total[1]).ln() - (actual[0] / total[0]).ln()
}

fn hindsight(g: &Game, action: usize, seed: u64) -> f64 {
    let p = g.actor().unwrap() as usize;
    let mut total = 0.;
    for k in 0..8 {
        let mut rng = StdRng::seed_from_u64(seed + k);
        let mut h = g.clone();
        h.step(action).unwrap();
        while h.actor().is_some() {
            let legal = h.legal();
            let id = if legal.len() == 1 {
                legal[0]
            } else {
                choose(&h, false, &mut rng).unwrap()
            };
            h.step(id).unwrap();
        }
        total += f64::from(h.scores().unwrap()[p]);
    }
    total / 8.
}

fn search(g: &Game, seed: u64, mode: &str) -> (usize, Review, u64) {
    let inference = match mode {
        "inference" => Some(Inference::Pairwise),
        "prefix" | "online" => Some(Inference::FollowCount),
        "review" => None,
        _ => unreachable!(),
    };
    let mut work = Work {
        inference,
        ..Work::default()
    };
    let mut plan = budget::Plan::timed(Instant::now(), 1, seed);
    plan.fixed = if mode == "review" { 48 } else { 16 };
    plan.review = true;
    let mut review = Review::default();
    PREFIX.set(mode == "prefix");
    PRIVATE.set((0, 0., 0));
    let choice = baseline::select(g, plan, &mut work, Some(&mut review)).unwrap();
    PREFIX.set(false);
    assert_eq!(work.draws, plan.fixed as u64);
    assert_eq!(work.full, work.draws * g.legal().len() as u64);
    assert_eq!(work.eliminated, 0);
    (choice, review, budget::last_tree_visits())
}

#[test]
fn observed_follows() {
    for tag in [131u64, 137] {
        let mut n = 0;
        for seed in tag << 56.. {
            let Some((path, _, _, _, _, _, obs)) = generate(seed, "ordinary_play").unwrap() else {
                continue;
            };
            let g = replay(seed, &path).unwrap();
            assert_eq!(fingerprint(&g), obs);
            assert!(g.phase == Phase::Play && g.legal().len() > 1);
            let (_, reference, _) = search(&g, ((tag + 3) << 56) + n, "review");
            let mut rows = Vec::new();
            for stream in 0..2 {
                let key = ((tag + 1 + stream) << 56) + n;
                let mut counts = None;
                let mut base = None;
                for mode in ["inference", "prefix", "online"] {
                    let (action, review, visits) = search(&g, key, mode);
                    let private = PRIVATE.get();
                    let value = reference.actions.iter().find(|r| r.0 == action).unwrap().1;
                    if mode == "inference" {
                        base = Some((review.actions, visits));
                    } else if mode == "prefix" {
                        counts = Some(review.effective);
                        if g.records.is_empty() {
                            assert_eq!(base, Some((review.actions, visits)));
                        }
                    } else {
                        assert_eq!(counts, Some(review.effective));
                    }
                    rows.push((
                        stream,
                        mode,
                        action,
                        value,
                        review.effective,
                        private,
                        visits,
                    ));
                }
            }
            // Only after selection compare actual completions on common seeds.
            let log_gain = reconstruction(&g, ((tag + 5) << 56) + n);
            let mut scores = [None; 52];
            let stage = g.records.len();
            let label = g.contract().replace(' ', "_");
            let width = g.legal().len();
            for (stream, mode, action, value, root, (calls, ess, low), visits) in rows {
                let actual = scores[action]
                    .get_or_insert_with(|| hindsight(&g, action, ((tag + 4) << 56) + 8 * n));
                println!("audit {tag} {n} {seed} {stage} {label} {width} {log_gain} {stream} {mode} {action} {value} {actual} {root} {calls} {ess} {low} {visits}");
            }
            n += 1;
            if n == 64 {
                break;
            }
        }
        assert_eq!(n, 64);
    }
}
