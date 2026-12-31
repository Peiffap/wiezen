//! Two card searches crossed with two priors. Same natural auctions, no rebidding.
use super::*;
use crate::table::positions::fingerprint;
use rayon::prelude::*;

const DEPTHS: [usize; 5] = [13, 11, 9, 7, 5];
const N: usize = 96;
const ORDERS: [[usize; 4]; 4] = [[0, 1, 3, 2], [1, 2, 0, 3], [2, 3, 1, 0], [3, 0, 2, 1]];

type Groups = [Vec<(usize, Game)>; 5];

fn cases(text: &str) -> Result<Groups, String> {
    let mut groups: [Vec<(usize, Game)>; 5] = Default::default();
    let mut next = 0;
    for line in text.lines() {
        let mut f = line.split_whitespace();
        let label = f.next().ok_or("blank input")?;
        let i: usize = f.next().unwrap().parse().unwrap();
        let seed: u64 = f.next().unwrap().parse().unwrap();
        assert_eq!(i, next);
        next += 1;
        assert_eq!(seed, 0xec18_0000_0000_0000 + ((i as u64) << 16));
        if label == "redeal" {
            continue;
        }
        assert!(matches!(label, "case" | "settled"));
        f.next().unwrap();
        if label == "settled" {
            f.next().unwrap();
        }
        let mut g = Game::deal(seed);
        // Stop before any recorded card or result. Preserve all earlier passes.
        while g.phase != Phase::Play {
            g.step(f.next().ok_or("missing auction")?.parse().unwrap())?;
        }
        if g.position().spec.kind != crate::ContractKind::VraagWithPartner {
            continue;
        }
        let mut rng = StdRng::seed_from_u64(0xec1a_0000_0000_0000 + i as u64);
        for (j, &d) in DEPTHS.iter().enumerate() {
            if groups[j].len() == N {
                continue;
            }
            let start = 4 * (13 - d);
            let turn = if j == 0 { 0 } else { (i + j) % 4 };
            while g.phase == Phase::Play && g.records.len() < start + turn {
                forward(&mut g, &Policy::RustA, 4, &mut rng)?;
            }
            if g.phase != Phase::Play {
                break;
            }
            if baseline::card_choices(&g, false).kept.len() > 1 {
                assert_eq!(usize::from(g.position().left.div_ceil(4)), d);
                groups[j].push((i, g.clone()));
            }
        }
    }
    assert_eq!(next, 4096);
    for group in &groups {
        assert_eq!(group.len(), N);
    }
    Ok(groups)
}

#[derive(Default)]
struct Decision {
    id: usize,
    draws: u64,
    effective: f64,
    fallback: bool,
    miss: bool,
    us: u128,
}

fn private_move(g: &Game, key: u64, ms: u64, weighted: bool) -> Result<Decision, String> {
    let mut w = if weighted {
        Policy::Inference(baseline::Inference::Ordered)
    } else {
        Policy::RustA
    }
    .work();
    w.capture = baseline::Capture::Requested;
    let t = Instant::now();
    let plan = Plan::timed(t, ms, key);
    let action = baseline::select(g, plan, &mut w, None);
    let us = t.elapsed().as_micros();
    let (id, miss) = match action {
        Ok(id) => (id, false),
        Err(msg) if msg == "card budget expired before a complete comparison" => (
            baseline::card_choices(g, false)
                .kept
                .cards()
                .next()
                .unwrap()
                .index() as usize,
            true,
        ),
        Err(e) => return Err(e),
    };
    let effective = match w.capture {
        baseline::Capture::Cards(_, rows) => rows[0].effective,
        _ => 0.,
    };
    Ok(Decision {
        id,
        draws: w.draws,
        effective,
        miss,
        us,
        ..Default::default()
    })
}

fn exact(g: &Game, key: u64, ms: u64, weighted: bool) -> Result<Decision, String> {
    let t = Instant::now();
    // Buy a legal fallback inside this method's budget. A single opening
    // comparison can consume the rest with no complete layout.
    let backup = private_move(g, key ^ 0x99a2_3013_8b40_5107, 50.min(ms / 20), false)?;
    let clock = Plan::timed(t, ms, key).budget();
    let p = g.position();
    let bank = sampler(g)?;
    let cards: Vec<_> = baseline::card_choices(g, false).kept.cards().collect();
    let model = baseline::play_belief(
        g,
        p.spec,
        key,
        weighted.then_some(baseline::Inference::Ordered),
    )?;
    let mut rng = StdRng::seed_from_u64(key);
    let mut swaps = HashMap::new();
    let mut left = bank.layouts();
    let mut sums = [0.; 13];
    let mut draws = 0;
    let (mut sw, mut sw2) = (0., 0.);
    while left > 0 && clock.available() {
        let Some((values, w)) = clock.run(|| {
            let h = unique(&bank, &mut rng, &mut swaps, &mut left)?;
            let w = match &model {
                Some(b) => b.proposal_weight(&h, p.next, true, &g.played, g.exchange)?,
                None => 1.,
            };
            let values = fast::clock_values::<13>(p, h, &cards, p.left.div_ceil(4) == 5)?;
            budget::check_time()?;
            Ok((values, w))
        })?
        else {
            break;
        };
        draws += 1;
        sw += w;
        sw2 += w * w;
        for j in 0..cards.len() {
            sums[j] += w * f64::from(values[j] - values[0]);
        }
    }
    drop(swaps);
    drop(bank);
    let best = (0..cards.len())
        .min_by(|&a, &b| sums[b].total_cmp(&sums[a]))
        .unwrap();
    let fallback = draws == 0;
    let id = if fallback {
        backup.id
    } else {
        cards[best].index() as usize
    };
    Ok(Decision {
        id,
        draws,
        effective: if fallback { 0. } else { sw * sw / sw2 },
        fallback,
        miss: fallback && backup.miss,
        us: t.elapsed().as_micros(),
    })
}

fn compare(g: &Game, key: u64, order: usize, ms: u64) -> Result<String, String> {
    let mut decisions: [Decision; 4] = Default::default();
    for k in ORDERS[order] {
        decisions[k] = if k < 2 {
            private_move(g, key, ms, k == 1)?
        } else {
            exact(g, key, ms, k == 3)?
        };
    }
    let mut out = String::new();
    for c in decisions {
        assert!(g.legal().contains(&c.id));
        out += &format!(
            " {} {} {} {} {} {}",
            c.id,
            c.draws,
            c.effective,
            u8::from(c.fallback),
            u8::from(c.miss),
            c.us
        );
    }
    Ok(out)
}

fn panel() -> Result<Groups, Box<dyn std::error::Error>> {
    Ok(cases(&std::fs::read_to_string(std::env::var(
        "WIEZEN_NATURAL",
    )?)?)?)
}

#[test]
#[ignore = "equal clocks on current reference auctions"]
fn clocks() -> Result<(), Box<dyn std::error::Error>> {
    assert_eq!(rayon::current_num_threads(), 1);
    let groups = panel()?;
    println!("ready");
    for (n, _) in groups[0].iter().enumerate() {
        for offset in 0..5 {
            let j = (offset + n) % 5;
            let (i, g) = &groups[j][n];
            let key = 0xec1b_0000_0000_0000 + ((*i * 16 + j) as u64);
            for t in 0..2 {
                let long = (n / 4 + t) % 2 == 1;
                if long && n >= 24 {
                    continue;
                }
                let order = (n + j + 2 * usize::from(long)) % 4;
                let ms = if long { 10000 } else { 1000 };
                let row = compare(g, key, order, ms)?;
                println!(
                    "choice {n} {i} {} {ms} {order} {} {}{row}",
                    DEPTHS[j],
                    fingerprint(g),
                    g.records.len()
                );
            }
        }
    }
    Ok(())
}

fn judge(g: &Game, i: usize, d: usize, ids: [usize; 4]) -> Result<String, String> {
    assert!(ids.iter().all(|id| g.legal().contains(id)));
    let mut out = String::new();
    for j in 0..8 {
        // Resolve only the chosen actions, once each, never the solver's terminal.
        let key = 0xec1c_0000_0000_0000 + ((i * 16 + d) * 8 + j) as u64;
        let mut scores = HashMap::new();
        for id in ids {
            let score = if ids.iter().all(|&x| x == id) {
                0
            } else {
                if let std::collections::hash_map::Entry::Vacant(slot) = scores.entry(id) {
                    slot.insert(settle(g.clone(), id, key)?);
                }
                scores[&id]
            };
            out += &format!(" {}", score);
        }
    }
    Ok(out)
}

#[test]
#[ignore = "matched private settlement of the frozen choices"]
fn settlement() -> Result<(), Box<dyn std::error::Error>> {
    let groups = panel()?;
    let text = std::fs::read_to_string(std::env::var("WIEZEN_CHOICES")?)?;
    let rows: Vec<_> = text.lines().filter(|l| l.starts_with("choice ")).collect();
    assert_eq!(rows.len(), 600);
    for block in rows.chunks(16) {
        let results = block
            .par_iter()
            .map(|line| -> Result<String, String> {
                let v: Vec<_> = line.split_whitespace().collect();
                assert_eq!(v.len(), 32);
                let [n, i, d, ms] = [1, 2, 3, 4].map(|j| v[j].parse::<usize>().unwrap());
                let (id, g) = &groups[DEPTHS.iter().position(|&x| x == d).unwrap()][n];
                assert_eq!(i, *id);
                assert_eq!(fingerprint(g), v[6]);
                let ids = [8, 14, 20, 26].map(|j| v[j].parse::<usize>().unwrap());
                Ok(format!("paid {n} {i} {d} {ms}{}", judge(g, i, d, ids)?))
            })
            .collect::<Vec<_>>();
        for row in results {
            println!("{}", row?);
        }
    }
    Ok(())
}

#[test]
fn same_view_and_private_settlement() {
    let g = (0..256)
        .find_map(|s| {
            joined(s, 1, 14).unwrap().filter(|g| {
                baseline::card_choices(g, false).kept.len() > 1
                    && (2..=64).contains(&sampler(g).unwrap().layouts())
            })
        })
        .unwrap();
    let mut h = g.clone();
    let bank = sampler(&g).unwrap();
    let mut rng = StdRng::seed_from_u64(77);
    h.hands = (0..128)
        .map(|_| bank.draw(&mut rng).unwrap())
        .find(|x| *x != g.hands)
        .unwrap();
    assert_eq!(fingerprint(&g), fingerprint(&h));
    for w in [false, true] {
        let a = exact(&g, 55, 2000, w).unwrap();
        let b = exact(&h, 55, 2000, w).unwrap();
        assert_eq!(a.draws as u128, sampler(&g).unwrap().layouts());
        assert_eq!((a.id, a.draws, a.effective), (b.id, b.draws, b.effective));
    }
    let ids = g.legal();
    let row = judge(&g, 0, 4, [ids[0], ids[1], ids[0], ids[1]]).unwrap();
    for r in row
        .split_whitespace()
        .collect::<Vec<_>>()
        .as_chunks::<4>()
        .0
    {
        assert_eq!(r[..2], r[2..]);
    }
}
