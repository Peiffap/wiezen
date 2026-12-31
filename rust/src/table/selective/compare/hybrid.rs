//! One decision per synthetic deal. Forced Solo examples are mechanism
//! checks only, separate from the held-out natural card histories.
use super::*;
use crate::{table::game::Phase, Hand};

struct Case {
    id: usize,
    start: Game,
    path: Vec<usize>,
}
impl Case {
    fn replay(&self, ctx: &mut signals::Context) -> Result<Game, String> {
        let mut g = self.start.clone();
        ctx.clear();
        for &id in &self.path {
            ctx.observe(&g, id);
            g.step(id)?;
        }
        Ok(g)
    }
}

fn solo(slim: bool, d: usize) -> Result<Case, String> {
    // Declarer wins the first tricks with top hearts and clubs.
    let id = 3000 + usize::from(slim) * 100 + d;
    let mut rng = StdRng::seed_from_u64(0xef23_0000_0000_0000 + id as u64);
    let mut hands = [Hand(0); 4];
    let turned = Card::from_index(0);
    hands[3].insert(turned)?;
    let mine = [12, 11, 10, 9, 8, 7, 6, 25, 24, 23, 37, 36, 50];
    for c in mine {
        hands[0].insert(Card::from_index(c))?;
    }
    let mut rest: Vec<_> = (1..52).filter(|c| !mine.contains(c)).collect();
    use rand::seq::SliceRandom;
    rest.shuffle(&mut rng);
    for (i, c) in rest.into_iter().enumerate() {
        hands[1 + i / 13].insert(Card::from_index(c))?;
    }
    let start = Game::start(hands, 3, turned);
    let mut g = start.clone();
    let mut path = vec![];
    while g.phase != Phase::Play || g.records.len() < 4 * (13 - d) {
        let action = if g.phase == Phase::Auction {
            if path.is_empty() {
                if slim {
                    79
                } else {
                    74
                }
            } else {
                52
            }
        } else if g.actor() == Some(0) {
            mine[g.records.len() / 4] as usize
        } else {
            g.legal()[0]
        };
        g.step(action)?;
        path.push(action);
    }
    assert!(baseline::card_choices(&g, false).kept.len() > 1);
    Ok(Case { id, start, path })
}

fn cases(paths: &[Vec<usize>]) -> Result<Vec<Case>, String> {
    let mut cases = Vec::new();
    let mut counts = [[0; 3]; 11];
    let depths = [8, 6, 4];
    for (n, path) in paths.iter().enumerate().rev() {
        let start = Game::deal(BASE + 2048 + n as u64);
        let mut g = start.clone();
        for (i, &id) in path.iter().enumerate() {
            if g.phase == Phase::Play {
                let k = g.spec.unwrap().kind as usize;
                if let Some(j) = depths.iter().position(|&d| d == 13 - g.records.len() / 4) {
                    if counts[k][j] < 3 && baseline::card_choices(&g, false).kept.len() > 1 {
                        counts[k][j] += 1;
                        cases.push(Case {
                            id: n,
                            start,
                            path: path[..i].to_vec(),
                        });
                        break;
                    }
                }
            }
            g.step(id)?;
        }
    }
    for slim in [false, true] {
        for d in depths {
            cases.push(solo(slim, d)?);
        }
    }
    Ok(cases)
}

#[test]
#[ignore = "one second per decision on a serial host"]
fn choose() -> Result<(), Box<dyn std::error::Error>> {
    assert_eq!(rayon::current_num_threads(), 1);
    let (model, paths) = load()?;
    let mut ctx = signals::Context::fit()?;
    let cases = cases(&paths)?;
    solver::prepare();
    let mut f = std::fs::File::create_new("choices")?;
    println!("cases {}", cases.len());
    for (i, c) in cases.iter().enumerate() {
        let g = c.replay(&mut ctx)?;
        let key = 0xef24_0000_0000_0000 + c.id as u64;
        let mut out = [Pick::default(); 3];
        for j in ORDERS[i % 6] {
            out[j] = match j {
                0 => private(&g, None, key, 1000)?,
                1 => private(&g, Some((&model, &ctx)), key, 1000)?,
                _ => solve(&g, &model, &ctx, key, 1000, Some(2))?,
            };
        }
        let mut line = format!(
            "{} {:?} {} {} {}",
            c.id,
            g.spec.unwrap().kind,
            13 - g.records.len() / 4,
            g.records.len(),
            positions::fingerprint(&g)
        );
        for x in out {
            assert!(g.legal().contains(&x.id));
            line += &format!(
                " {} {} {} {} {}",
                x.id,
                x.draws,
                x.effective,
                u8::from(x.fallback),
                x.us
            );
        }
        writeln!(f, "{line}")?;
    }
    Ok(())
}

#[test]
#[ignore = "independent hidden hands and realised private continuation"]
fn settle() -> Result<(), Box<dyn std::error::Error>> {
    let (model, paths) = load()?;
    let mut ctx = signals::Context::fit()?;
    let panel = cases(&paths)?;
    let text = std::fs::read_to_string("choices")?;
    assert_eq!(text.lines().count(), panel.len());
    for (c, line) in panel.iter().zip(text.lines()) {
        let g = c.replay(&mut ctx)?;
        let fields: Vec<_> = line.split_whitespace().collect();
        assert_eq!(fields.len(), 20);
        assert_eq!(fields[0], c.id.to_string());
        assert_eq!(fields[4], positions::fingerprint(&g));
        let actions = [5, 10, 15].map(|j| fields[j].parse::<usize>().unwrap());
        assert!(actions.iter().all(|a| g.legal().contains(a)));
        let seed = 0xef25_0000_0000_0000 + ((c.id as u64) << 18);
        let gaps = paired_cards::screen(&g, &actions, seed, &model.posterior(&g, true))?;
        let mut actual = [0; 3];
        if !actions.iter().all(|&x| x == actions[0]) {
            for i in 0..3 {
                actual[i] = if let Some(j) = actions[..i].iter().position(|&x| x == actions[i]) {
                    actual[j]
                } else {
                    paired_cards::finish(g.clone(), actions[i], seed + 1)?.0
                };
            }
        }
        println!(
            "settled {} {} {} {} {} {} {}",
            c.id,
            gaps[0].0,
            gaps[0].1,
            gaps[1].0,
            gaps[1].1,
            actual[1] - actual[0],
            actual[2] - actual[0]
        );
    }
    Ok(())
}

#[test]
fn private_prefix_keeps_original_cards_until_six() {
    solver::prepare();
    for slim in [true, false] {
        for d in [8, 6, 4] {
            let c = solo(slim, d).unwrap();
            let g = c.replay(&mut signals::Context::empty()).unwrap();
            let p = g.position();
            let h = g.hands;
            let mut rng = StdRng::seed_from_u64(16);
            let (q, x) = baseline::evidence(&g)
                .play_to::<24>(p, h, None, &mut rng, true)
                .unwrap();
            assert!(q.left == p.left.min(24) || q.settled());
            for (end, start) in x.iter().zip(h) {
                assert_eq!(end.0 & !start.0, 0);
            }
            let mut solver = solver::Search::configured(p, 2);
            assert_eq!(solver.continuation(q, x).unwrap().iter().sum::<i32>(), 0);
        }
    }
}
