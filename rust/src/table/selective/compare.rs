//! Test-only evaluation. Both policies build the same posterior at decision
//! time. An independent bank of private plays grades the selected cards.
use super::*;
use crate::{
    budget::{self, Plan},
    decision,
    sampling::DealSampler,
    table::{baseline, paired_cards, positions},
};
use std::{collections::HashMap, time::Instant};

mod opening;

pub(super) fn sampler(g: &Game) -> Result<DealSampler, String> {
    let actor = g.position().next as usize;
    let mut known = g.public;
    known[actor] = g.hands[actor];
    DealSampler::with_exchange(
        known,
        &g.records,
        g.voids,
        g.declaration,
        baseline::evidence(g).opening,
        true,
        g.exchange,
    )
}

#[derive(Default, Copy, Clone)]
struct Pick {
    id: usize,
    draws: usize,
    effective: f64,
    fallback: bool,
    us: u128,
}

fn private(
    g: &Game,
    model: Option<(&Model, &signals::Context)>,
    key: u64,
    ms: u64,
) -> Result<Pick, String> {
    let start = Instant::now();
    let plan = Plan::timed(start, ms, key);
    let prior = model.map(|(m, c)| c.prior(g, m));
    let mut e = baseline::evidence(g);
    e.belief = prior.as_ref();
    let cards = baseline::card_choices(g, false);
    let first = cards.kept.cards().next().unwrap();
    let mut pick = match decision::cards(g.position(), e, &sampler(g)?, cards, 1, plan, true) {
        Ok(rows) => {
            let best = rows[0];
            Pick {
                id: best.card.index() as usize,
                draws: best.samples,
                effective: best.effective,
                ..Default::default()
            }
        }
        Err(msg) if msg == "card budget expired before a complete comparison" => Pick {
            id: first.index() as usize,
            fallback: true,
            ..Default::default()
        },
        Err(e) => return Err(e),
    };
    pick.us = start.elapsed().as_micros();
    Ok(pick)
}

fn exact(
    g: &Game,
    model: &Model,
    context: &signals::Context,
    key: u64,
    ms: u64,
) -> Result<Pick, String> {
    solve(g, model, context, key, ms, None)
}

// None keeps the original full DD experiment. A table depth selects
// hybrid play, with a separate six-trick cutoff for private replies.
fn solve(
    g: &Game,
    model: &Model,
    context: &signals::Context,
    key: u64,
    ms: u64,
    table: Option<u8>,
) -> Result<Pick, String> {
    let start = Instant::now();
    let backup = private(
        g,
        Some((model, context)),
        key ^ 0x841d_27cc_e344_0000,
        50.min(ms / 20),
    )?;
    let mut clock = Plan::timed(start, ms, key).budget();
    let p = g.position();
    let b = context.prior(g, model);
    let bank = sampler(g)?;
    let cards: Vec<_> = baseline::card_choices(g, false).kept.cards().collect();
    let mut solver = match table {
        Some(depth) => solver::Search::configured(p, depth),
        None => solver::Search::new(p),
    };
    let early = table.is_some() && p.left > 24;
    let mut ev = baseline::evidence(g);
    ev.belief = Some(&b);
    let mut left = bank.layouts();
    let mut swaps = HashMap::new();
    let mut rng = StdRng::seed_from_u64(key);
    let mut values = [0.; 13];
    let (mut draws, mut sw, mut sq) = (0, 0., 0.);
    while left > 0 && clock.available() {
        let tick = Instant::now();
        let Some((w, v)) = clock.run(|| {
            let i = crate::seeded::ticket128(&mut rng, left);
            let idx = swaps.remove(&i).unwrap_or(i);
            left -= 1;
            if i != left {
                let last = swaps.remove(&left).unwrap_or(left);
                swaps.insert(i, last);
            }
            let h = bank.indexed(idx, &mut rng)?;
            let w = b.proposal_weight(&h, p.next, true, &g.played, g.exchange)?;
            let scores = if early {
                let (_, stream) = budget::sweep_seeds(key, draws as u64);
                let mut points = [0; 13];
                for (j, &c) in cards.iter().enumerate() {
                    let (q, x) =
                        ev.play_to::<24>(p, h, Some(c), &mut StdRng::seed_from_u64(stream), true)?;
                    debug_assert!(q.left == 24 || q.settled());
                    points[j] = solver.continuation(q, x)?[p.next as usize];
                }
                points
            } else {
                solver.values(p, h, &cards)?
            };
            budget::check_time()?;
            Ok((w, scores))
        })?
        else {
            break;
        };
        if early {
            clock.observe(tick.elapsed());
        }
        for j in 0..cards.len() {
            values[j] += w * f64::from(v[j] - v[0]);
        }
        draws += 1;
        sw += w;
        sq += w * w;
    }
    let best = (1..cards.len()).fold(0, |i, j| if values[j] > values[i] { j } else { i });
    let fallback = draws == 0;
    drop(solver);
    drop(swaps);
    Ok(Pick {
        id: if fallback {
            backup.id
        } else {
            cards[best].index() as usize
        },
        draws,
        effective: if fallback { 0. } else { sw * sw / sq },
        fallback,
        us: start.elapsed().as_micros(),
    })
}

const DEPTHS: [usize; 7] = [13, 11, 9, 7, 5, 4, 3];
const ORDERS: [[usize; 3]; 6] = [
    [0, 1, 2],
    [1, 2, 0],
    [2, 0, 1],
    [2, 1, 0],
    [0, 2, 1],
    [1, 0, 2],
];
fn positions(paths: &[Vec<usize>]) -> Vec<(usize, usize, Game)> {
    let mut counts = [0; 7];
    let mut cases = Vec::new();
    for (n, path) in paths.iter().enumerate() {
        let mut g = Game::deal(BASE + 2048 + n as u64);
        for &id in path {
            if g.phase == Phase::Play && g.spec.unwrap().kind == ContractKind::VraagWithPartner {
                let d = 13 - g.records.len() / 4;
                if let Some(j) = DEPTHS.iter().position(|&x| x == d) {
                    let offset = if d == 13 { 0 } else { (n + j) % 4 };
                    if counts[j] < 48
                        && g.records.len() % 4 == offset
                        && baseline::card_choices(&g, false).kept.len() > 1
                    {
                        cases.push((n, counts[j], g.clone()));
                        counts[j] += 1;
                    }
                }
            }
            g.step(id).unwrap();
        }
    }
    assert!(counts.iter().all(|&c| c > 0));
    eprintln!("Eligible cases by depth {DEPTHS:?} {counts:?}");
    cases
}

#[test]
#[ignore = "quiet host only, matched selective priors"]
fn clocks() -> Result<(), Box<dyn std::error::Error>> {
    assert_eq!(rayon::current_num_threads(), 1);
    let (model, paths) = load()?;
    solver::prepare();
    let cases = positions(&paths);
    let mut file = std::io::BufWriter::new(std::fs::File::create_new(std::env::var(
        "SELECTIVE_CHOICES",
    )?)?);
    let mut context = signals::Context::fit()?;
    let mut current = None;
    for (n, k, g) in cases {
        if current != Some(n) {
            context.clear();
            current = Some(n);
        }
        // Incremental public record as in a table. No actual private cards
        // enter the history or the reader. Both are given the same frames.
        let mut replay = Game::deal(BASE + 2048 + n as u64);
        for &id in &paths[n] {
            if replay.records.len() == g.records.len() {
                break;
            }
            if replay.records.len() >= context.len() {
                context.observe(&replay, id);
            }
            replay.step(id)?;
        }
        assert_eq!(replay.records, g.records);
        let d = 13 - g.records.len() / 4;
        let key = 0xed7a_0000_0000_0000 + 16 * n as u64 + d as u64;
        let ms = 1000;
        let mut out = [Pick::default(); 3];
        for j in ORDERS[(k + d) % 6] {
            out[j] = match j {
                0 => private(&g, None, key, ms)?,
                1 => private(&g, Some((&model, &context)), key, ms)?,
                _ => exact(&g, &model, &context, key, ms)?,
            };
        }
        write!(file, "{n} {d} {ms} {}", positions::fingerprint(&g))?;
        for x in out {
            assert!(g.legal().contains(&x.id));
            write!(
                file,
                " {} {} {} {} {}",
                x.id,
                x.draws,
                x.effective,
                u8::from(x.fallback),
                x.us
            )?;
        }
        writeln!(file)?;
        file.flush()?;
    }
    Ok(())
}

#[test]
#[ignore = "score complete clocks only"]
fn judge() -> Result<(), Box<dyn std::error::Error>> {
    let (model, paths) = load()?;
    let panel = positions(&paths);
    let text = std::fs::read_to_string(std::env::var("SELECTIVE_CHOICES")?)?;
    let mut seen = std::collections::HashSet::new();
    let mut tasks = vec![];
    for line in text.lines() {
        let row: Vec<_> = line.split_whitespace().collect();
        assert_eq!(row.len(), 19);
        let n = row[0].parse::<usize>()?;
        let d = row[1].parse::<usize>()?;
        let ms = row[2].parse::<u64>()?;
        assert!(seen.insert((n, d, ms)));
        let (_, _, g) = panel
            .iter()
            .find(|(i, _, g)| *i == n && 13 - g.records.len() / 4 == d)
            .unwrap();
        assert_eq!(ms, 1000);
        assert_eq!(positions::fingerprint(g), row[3]);
        let ids = [4, 9, 14].map(|i| row[i].parse::<usize>().unwrap());
        tasks.push((n, d, ms, g, ids));
    }
    assert_eq!(tasks.len(), panel.len());
    for chunk in tasks.chunks(16) {
        let rows = chunk
            .par_iter()
            .map(|(n, d, ms, g, ids)| {
                let seed = 0xed7b_0000_0000_0000 + ((16 * *n as u64 + *d as u64) << 18);
                let result = paired_cards::matched(g, ids, seed, &model.posterior(g, true))?;
                Ok::<_, String>(format!("score {n} {d} {ms} {result}"))
            })
            .collect::<Result<Vec<_>, _>>()?;
        for line in rows {
            println!("{line}");
        }
    }
    Ok(())
}

#[test]
fn same_view_same_posterior_and_exact_winner() {
    solver::prepare();
    let mut g = (0..100)
        .find_map(|seed| positions::replay(seed, &[53, 54, 52, 52]).ok())
        .unwrap();
    let mut context = signals::Context::empty();
    while g.records.len() < 44 {
        let id = g.legal()[0];
        context.observe(&g, id);
        g.step(id).unwrap();
    }
    let mut rng = StdRng::seed_from_u64(151);
    let other = g.sample(&mut rng).unwrap();
    let model = Model {
        rates: std::array::from_fn(|_| std::array::from_fn(|i| i as f64 / 100.)),
    };
    let x = exact(&g, &model, &context, 123, 1000).unwrap();
    let y = exact(&other, &model, &context, 123, 1000).unwrap();
    assert_eq!(x.draws as u128, sampler(&g).unwrap().layouts());
    assert_eq!((x.draws, x.id, x.effective), (y.draws, y.id, y.effective));
    assert!(!x.fallback);
    let ids = [x.id; 3];
    assert_eq!(
        paired_cards::matched(&g, &ids, 23, &model.posterior(&g, true)).unwrap(),
        "0 0 0 0 0 0"
    );
}

mod hybrid;
