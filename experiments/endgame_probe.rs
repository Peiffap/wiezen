//! Compiled only by experiments.endgame_audit in an archived source tree.
use super::*;
use crate::{budget, score_for_seat, search::Position, DealSampler, Hand};
use std::time::Instant;

fn step(g: &mut Game, rng: &mut StdRng) {
    let moves = g.legal();
    let action = if moves.len() == 1 {
        moves[0]
    } else {
        choose(g, false, rng).unwrap()
    };
    g.step(action).unwrap();
}

// Enumerate even past early settlement to check the private search against
// full terminal payouts. At most three later players can have two choices.
fn bounds(pos: Position, hands: [Hand; 4], actor: u8) -> (f64, f64) {
    if pos.left == 0 {
        let v = score_for_seat(pos.won, pos.spec, actor).unwrap();
        return (v, v);
    }
    let p = pos.next as usize;
    let mut lo = f64::INFINITY;
    let mut hi = f64::NEG_INFINITY;
    for card in pos.legal(hands[p]).cards() {
        let mut rest = hands;
        rest[p].remove(card);
        let mut child = pos;
        child.play(card);
        let (a, b) = bounds(child, rest, actor);
        lo = lo.min(a);
        hi = hi.max(b);
    }
    assert!(lo <= hi);
    (lo, hi)
}

fn ranges(pos: Position, sample: [Hand; 4]) -> [(f64, f64); 2] {
    let actor = pos.next as usize;
    let mut cards = pos.legal(sample[actor]).cards();
    std::array::from_fn(|_| {
        let card = cards.next().unwrap();
        let mut rest = sample;
        rest[actor].remove(card);
        let mut child = pos;
        child.play(card);
        bounds(child, rest, pos.next)
    })
}

// Score the same two choices separately on the development deal. Only
// this diagnostic sees the real remaining hands. No continuation affects
// the measured game or any of the private streams.
fn hindsight(g: &Game, seed: u64) -> f64 {
    let pos = g.position();
    let actions = g.legal();
    let mut values = [0.; 2];
    for (i, (lo, hi)) in ranges(pos, g.hands).into_iter().enumerate() {
        for k in 0..16 {
            let mut h = g.clone();
            h.step(actions[i]).unwrap();
            let mut rng = StdRng::seed_from_u64(seed + k);
            while h.actor().is_some() {
                step(&mut h, &mut rng);
            }
            let v = f64::from(h.scores().unwrap()[pos.next as usize]);
            assert!((lo..=hi).contains(&v));
            values[i] += v / 16.;
        }
    }
    values[1] - values[0]
}

fn probe(g: &Game, n: u64, tag: u64) {
    let pos = g.position();
    let p = pos.next as usize;
    let hand = g.hands[p];
    let legal = pos.legal(hand);
    if legal.len() != 2 {
        return;
    }
    let spot = g.records.len() - 44;
    let view = evidence(g);
    let mut known = view.public;
    known[p] = hand;
    let sampler = DealSampler::with_exchange(
        known,
        &g.records,
        view.voids,
        view.declaration,
        view.opening,
        view.complete,
        view.swap,
    )
    .unwrap();
    let mut worst = [f64::INFINITY; 2];
    let mut best = f64::NEG_INFINITY;
    let mut dominant = [true; 2];
    let mut margin = 0.;
    let mut exact = true;
    let mut count = 0;
    for deal in sampler.enumerate([90, 30, 12, 6][spot]).unwrap() {
        let vals = ranges(pos, deal.unwrap());
        count += 1;
        for (i, (lo, hi)) in vals.into_iter().enumerate() {
            worst[i] = worst[i].min(lo);
            best = best.max(hi);
            dominant[i] &= lo >= vals[1 - i].1;
            exact &= lo == hi;
        }
        margin += vals[1].0 - vals[0].0;
    }
    assert!(count > 0 && (spot != 3 || exact));
    let guaranteed = worst.map(|w| w == best);
    // Signed action preference. Zero means no unique proof.
    let sign = |ok: [bool; 2]| i8::from(ok[1]) - i8::from(ok[0]);
    let guarantee = sign(guaranteed);
    let dominance = sign(dominant);
    assert!(guarantee == 0 || guarantee == dominance);

    let second = legal.cards().nth(1).unwrap();
    let mut picks = [0u8; 4];
    let mut plan = budget::Plan::timed(Instant::now(), 1, 1);
    plan.fixed = 1; // disables the deadline
    for (j, total) in picks.iter_mut().enumerate() {
        for k in 0..8 {
            let mut rng = StdRng::seed_from_u64(((tag + 2) << 56) + n * 32 + spot as u64 * 8 + k);
            let mut work = plan.budget();
            for _ in 0..j {
                work.deepen(0);
            }
            let card = work
                .run(|| {
                    assert_eq!(budget::effort(), 4 << j);
                    view.choose(pos, hand, &mut Tree::default(), &mut rng)
                })
                .unwrap()
                .unwrap();
            assert!(legal.contains(card));
            // With common draws and first-card tie breaking, a dominated
            // second card must never beat the first one.
            assert!(dominance != -1 || card != second);
            *total += u8::from(card == second);
        }
    }

    let actual = if dominance != 0 || exact {
        let diff = hindsight(g, ((tag + 3) << 56) + n * 64 + spot as u64 * 16);
        assert!(diff * f64::from(dominance) >= 0.);
        diff
    } else {
        0.
    };
    let ev = if exact {
        (margin / f64::from(count)).to_string()
    } else {
        "unknown".into()
    };
    let [a, b, c, d] = picks;
    println!(
        "probe {tag} {n} {spot} {count} {guarantee} {dominance} {ev} {actual} {a} {b} {c} {d}"
    );
}

#[test]
fn suffix_screen() {
    assert_eq!(budget::effort(), 8);
    for tag in [119u64, 123] {
        let mut n = 0;
        for seed in (tag << 56).. {
            let mut g = Game::deal(seed);
            let mut rng = StdRng::seed_from_u64(seed ^ ((tag + 1) << 56));
            while g.actor().is_some() && g.records.len() < 44 {
                step(&mut g, &mut rng);
            }
            if g.phase != Phase::Play {
                continue;
            }
            while g.phase == Phase::Play && g.records.len() < 48 {
                probe(&g, n, tag);
                step(&mut g, &mut rng);
            }
            n += 1;
            if n == 1024 {
                break;
            }
        }
        assert_eq!(n, 1024);
    }
}
