// Test-only child of rl::positions, compiled in an archive of the measured revision.
// No changes to the game, selection policy or Python extension.
use super::*;
use crate::{
    budget::Plan,
    decision,
    rl::{baseline, race},
    score_for_seat, AuctionState, Belief, Card, ContractKind, DealSampler, PlayerId,
};
use std::collections::HashSet;
use std::time::Instant;

fn factors(g: &Game) -> [Belief; 3] {
    let mut bids = Belief::default();
    let mut cards = Belief::default();
    let mut state = AuctionState::new(
        PlayerId(g.auction.dealer),
        g.auction.turned,
        &[],
        g.declaration.map(|(kind, p, _)| (kind, p, None)),
    )
    .unwrap();
    for &(p, bid) in &g.bids {
        bids.bid(state, p, bid);
        state.advance(p, bid);
    }
    if let Some(spec) = g.spec {
        if spec.kind == ContractKind::VraagAlone {
            bids.accepted(spec.declarer.0, state.turned);
        }
        cards.plays(spec, &g.records);
    }
    let mut both = bids.clone();
    if let Some(spec) = g.spec {
        both.plays(spec, &g.records);
    }
    [bids, cards, both]
}

// Compare actual holdings to 127 compatible alternatives, one observation once.
// Exclude the actual deal from effective sample size. No search sees the answer.
fn calibration(g: &Game, seed: u64, ply: usize, rng: &mut StdRng) {
    let p = g.actor().unwrap();
    let models = factors(g);
    let mut sums = [0.; 3];
    let mut squares = [0.; 3];
    for _ in 0..127 {
        let sample = g.sample(rng).unwrap();
        assert_eq!(sample.hands[p as usize], g.hands[p as usize]);
        for (i, b) in models.iter().enumerate() {
            let w = b.weight(&sample.hands, p);
            sums[i] += w;
            squares[i] += w * w;
        }
    }
    for (i, b) in models.iter().enumerate() {
        let actual = b.weight(&g.hands, p);
        let gain = (128. * actual / (actual + sums[i])).ln();
        println!(
            "cal {seed} {ply} {:?} {p} {i} {gain} {}",
            g.phase,
            sums[i] * sums[i] / squares[i]
        );
    }
}

#[test]
fn audit_inference() {
    let mut seen = HashSet::new();
    let mut rng = StdRng::seed_from_u64(80 << 56);
    for line in std::fs::read_to_string(std::env::var("AUDIT_LOG").unwrap())
        .unwrap()
        .lines()
    {
        let mut fields = line.split_whitespace();
        let seed = fields.next().unwrap().parse().unwrap();
        let mut g = Game::deal(seed);
        let mut prefix = vec![];
        for item in fields {
            let row = item
                .split(',')
                .map(|v| v.parse::<usize>().unwrap())
                .collect::<Vec<_>>();
            assert_eq!(g.actor().unwrap() as usize, row[0]);
            assert_eq!(g.legal().len(), row[2]);
            assert!(g.legal().contains(&row[1]));
            if row[2] > 1 && seen.insert((seed, prefix.clone())) && g.phase != Phase::Exchange {
                calibration(&g, seed, prefix.len(), &mut rng);
            }
            prefix.push(row[1]);
            g.step(row[1]).unwrap();
        }
        let [a, b, c, d] = g.scores().unwrap();
        println!("end {seed} {a} {b} {c} {d} {}", g.contract());
    }
    // Same stream initialization as rl_duel. Forced moves consume no seed.
    let g = replay(31040073, &[52, 52]).unwrap();
    let mut streams = StdRng::seed_from_u64(31040073 ^ 0x9d8f8c7c40e);
    let _: u64 = streams.gen();
    let _: u64 = streams.gen();
    let original: u64 = streams.gen();
    assert_eq!(g.legal(), [79, 74, 75, 76, 77, 78, 73, 52]);
    assert_eq!(original, 6050339710272739955);
    for seed in [original, 81 << 56] {
        for mode in ["uniform", "replies", "play", "both"] {
            let inference = mode != "uniform";
            crate::auction::PROBE_MODE.with(|v| v.set(mode));
            let mut work = race::Work {
                inference,
                uniform: !inference,
                ..Default::default()
            };
            let mut plan = Plan::timed(Instant::now(), 15000, seed);
            plan.fixed = 128;
            plan.review = true;
            let mut review = baseline::Review::default();
            let action = baseline::select(&g, plan, &mut work, Some(&mut review)).unwrap();
            let val = |a| review.actions.iter().find(|r| r.0 == a).unwrap().1;
            println!(
                "bid {seed} {mode} {action} {} {} {} {}",
                val(52),
                val(73),
                review.effective,
                crate::budget::last_tree_visits()
            );
        }
    }
    crate::auction::PROBE_MODE.with(|v| v.set("both"));
    development();
    neutral_controls();
}

fn card_choice(g: &Game, seed: u64, belief: Option<&Belief>) -> usize {
    let pos = g.position();
    let mut ev = evidence(g);
    ev.belief = belief;
    let mut known = g.public;
    known[pos.next as usize] = g.hands[pos.next as usize];
    let sampler = DealSampler::with_exchange(
        known,
        &g.records,
        g.voids,
        g.declaration,
        ev.opening,
        true,
        g.exchange,
    )
    .unwrap();
    let mut plan = Plan::timed(Instant::now(), 1000, seed);
    plan.fixed = 12;
    let legal = pos.legal(known[pos.next as usize]).cards().collect();
    decision::cards(pos, ev, &sampler, legal, 1, plan, None).unwrap()[0]
        .card
        .index() as usize
}

fn development() {
    let mut n = 0;
    for seed in (82u64 << 56).. {
        let Some((prefix, actor, ..)) = generate(seed, "ordinary_play").unwrap() else {
            continue;
        };
        let g = replay(seed, &prefix).unwrap();
        let models = factors(&g);
        for stream_id in [83u64, 86] {
            let search_seed = (stream_id << 56) + n;
            let choices = [None, Some(&models[0]), Some(&models[1]), Some(&models[2])]
                .map(|b| card_choice(&g, search_seed, b));
            // Change other hidden holdings but keep the observation and search seed.
            let other = g
                .sample(&mut StdRng::seed_from_u64((84 << 56) + n))
                .unwrap();
            assert_eq!(fingerprint(&g), fingerprint(&other));
            for (i, inference) in [(0, false), (3, true)] {
                let mut work = race::Work {
                    inference,
                    uniform: !inference,
                    ..Default::default()
                };
                let mut plan = Plan::timed(Instant::now(), 1000, search_seed);
                plan.fixed = 12;
                assert_eq!(
                    choices[i],
                    baseline::select(&other, plan, &mut work, None).unwrap()
                );
            }
            // Only after choosing, score each distinct move on the original deal.
            let mut cache = [None; 52];
            for (i, action) in choices.into_iter().enumerate() {
                let value = cache[action].get_or_insert_with(|| {
                    let mut total = 0.;
                    for stream in 0..4 {
                        let mut rng = StdRng::seed_from_u64((85 << 56) + 4 * n + stream);
                        let won = evidence(&g)
                            .play(
                                g.position(),
                                g.hands,
                                Some(Card::from_index(action as u8)),
                                &mut rng,
                                true,
                            )
                            .unwrap();
                        total += score_for_seat(won, g.spec.unwrap(), actor).unwrap();
                    }
                    total / 4.
                });
                println!("dev {seed} {stream_id} {i} {action} {value}");
            }
        }
        n += 1;
        if n == 128 {
            break;
        }
    }
}

// The compulsory lead is skipped by Belief::plays. Each of four passes
// adds the same row to a different seat. The product over the three
// unknown hands is fixed by their union at every private redraw.
fn neutral_controls() {
    let mut n = 0;
    let mut changed = 0;
    for seed in (87u64 << 56).. {
        let Some((mut prefix, _, menu, ..)) = generate(seed, "forced_open").unwrap() else {
            continue;
        };
        assert_eq!(prefix, [52; 4]);
        assert_eq!(menu.len(), 1);
        prefix.push(menu[0]);
        let g = replay(seed, &prefix).unwrap();
        if g.legal().len() < 2 {
            continue;
        }
        let seed = (88 << 56) + n;
        let model = factors(&g);
        let choose = |belief| {
            let action = card_choice(&g, seed, belief);
            (action, crate::budget::last_tree_visits())
        };
        let plain = choose(None);
        let unit = Belief::default();
        assert_eq!(plain, choose(Some(&unit)));
        crate::auction::PROBE_MODE.with(|v| v.set("neutral"));
        let inferred = choose(Some(&model[2]));
        crate::auction::PROBE_MODE.with(|v| v.set("both"));
        changed += usize::from(plain.0 != inferred.0);
        n += 1;
        if n == 64 {
            break;
        }
    }
    println!("neutral {n} {changed}");
}
