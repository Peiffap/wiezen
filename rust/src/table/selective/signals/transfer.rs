//! Stress the receiver without changing any hand, auction or trick winner.
//! At most one decision per test deal. The three histories stay paired.
use super::*;
use crate::{budget::Plan, decision, table::paired_cards};
use std::time::Instant;

fn decision_ids(
    g: &Game,
    frames: &[Frame],
    model: &Model,
    w: &Weights,
    key: u64,
) -> Result<[usize; 3], String> {
    let pos = g.position();
    let bank = super::super::compare::sampler(g)?;
    let choices = baseline::card_choices(g, false);
    let mut ids = [0; 3];
    for (i, id) in ids.iter_mut().enumerate() {
        let mut plan = Plan::timed(Instant::now(), 1, key);
        plan.fixed = 16;
        let mut ev = baseline::evidence(g);
        let mut prior = model.posterior(g, true);
        if i != 0 {
            // Hold simulated replies fixed and change only root evidence.
            prior.reader = Some(std::sync::Arc::new(Reader {
                auction: model.posterior(g, false),
                frames: if i == 1 { vec![] } else { frames.to_vec() },
                weights: *w,
            }));
            ev.belief = Some(&prior);
        }
        let best = decision::cards(pos, ev, &bank, choices, 1, plan, true)?[0].card;
        *id = choices.representative(best);
    }
    Ok(ids)
}

fn panel(n: usize, path: &[usize], model: &Model, w: &Weights) -> Result<String, String> {
    let initial = Game::deal(BASE + 2048 + n as u64);
    let mut cases = [initial.clone(), initial.clone(), initial];
    let mut maps = [[0usize; 52]; 3];
    for map in &mut maps {
        *map = std::array::from_fn(|i| i);
    }
    let mut history: [Vec<Frame>; 3] = Default::default();
    let mut out = String::new();
    let at = 12 + n % 24;
    for &id in path {
        let g = &cases[0];
        if g.phase != Phase::Play {
            for state in &mut cases {
                state.step(id)?;
            }
            continue;
        }
        if g.records.len() >= at && baseline::card_choices(g, false).kept.len() > 1 {
            let key = 0xed80_0000_0000_0000 + 256 * n as u64;
            for (i, state) in cases.iter().enumerate() {
                let obs = state.actor().unwrap();
                let b = model.posterior(state, false);
                let quality = forecast(state, key + 1, |h, p| {
                    let a = b.weight(h, p);
                    let ll = likelihoods(&history[i], h, p, w);
                    [a, a * ll[1], a * ll[2]]
                })?;
                let ids = decision_ids(state, &history[i], model, w, key)?;
                let mut score = [0; 3];
                // Only now use the original layout for a paired outcome.
                for (j, &action) in ids.iter().enumerate() {
                    if let Some(k) = ids[..j].iter().position(|&a| a == action) {
                        score[j] = score[k];
                    } else if !ids.iter().all(|&a| a == ids[0]) {
                        score[j] = paired_cards::finish(state.clone(), action, key + 2)?.0;
                    }
                }
                out += &format!(
                    "transfer {n} {i} {obs} {quality} {} {} {} {} {}\n",
                    ids[0],
                    ids[1],
                    ids[2],
                    score[1] - score[0],
                    score[2] - score[0]
                );
            }
            break;
        }
        for (i, state) in cases.iter_mut().enumerate() {
            let map = &mut maps[i];
            let card = Card::from_index(map[id] as u8);
            let f = Frame::new(state, card);
            let run = f.menu(state.hands[state.actor().unwrap() as usize]).run;
            let chosen = match i {
                0 => map[id],
                1 => run.0.trailing_zeros() as usize,
                _ => 63 - run.0.leading_zeros() as usize,
            };
            let j = map.iter().position(|&x| x == chosen).unwrap();
            map.swap(id, j);
            history[i].push(Frame::new(state, Card::from_index(chosen as u8)));
            state.step(chosen)?;
        }
        for other in &cases[1..] {
            assert_eq!(other.actor(), cases[0].actor());
            assert_eq!(other.won, cases[0].won);
            assert_eq!(other.voids, cases[0].voids);
        }
    }
    Ok(out)
}

#[test]
#[ignore = "fixed work and realised seat differences on synthetic histories"]
fn styles() -> Result<(), Box<dyn std::error::Error>> {
    let (model, paths) = load()?;
    let text = std::fs::read_to_string(std::env::var("SELECTIVE_DEALS")?)?;
    let w = train(&text)?;
    for (i, chunk) in paths.chunks(16).enumerate() {
        let rows = chunk
            .par_iter()
            .enumerate()
            .map(|(j, path)| panel(i * 16 + j, path, &model, &w))
            .collect::<Result<Vec<_>, _>>()?;
        for row in rows {
            print!("{row}");
        }
        println!("progress {}", (i + 1) * 16);
    }
    Ok(())
}

#[test]
fn transfer_uses_observer_information_only() {
    let mut g = (0..60)
        .find_map(|s| crate::table::positions::replay(s, &[53, 54, 52, 52]).ok())
        .unwrap();
    let mut frames = vec![];
    while g.records.len() < 20 {
        let c = g.legal()[0];
        frames.push(Frame::new(&g, Card::from_index(c as u8)));
        g.step(c).unwrap();
    }
    let mut rng = StdRng::seed_from_u64(53);
    let redraw = g.sample(&mut rng).unwrap();
    let model = Model {
        rates: [[0.; 26]; ROWS],
    };
    let weights = [[0.1; 10]; 12];
    let ids = decision_ids(&g, &frames, &model, &weights, 49).unwrap();
    assert_eq!(
        ids,
        decision_ids(&redraw, &frames, &model, &weights, 49).unwrap()
    );
    assert_eq!(
        ids[0],
        fixed(&g, 49, 16, &mut Policy::RustA.work()).unwrap()
    );
}
