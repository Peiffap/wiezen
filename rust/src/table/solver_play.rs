//! A single private decision on a joined Vraag, then independent play.
use super::*;
use rand::RngExt;

#[derive(Clone, Copy, PartialEq)]
enum Mode {
    Fast,
    Corrected,
    Shallow,
}

fn estimate(g: &Game, key: u64, ms: u64, mode: Mode) -> Result<ResultRow, String> {
    let start = Instant::now();
    // Keep effort fixed at four on private checks, even on cheap layouts.
    let clock = Plan::timed(start, ms, key).budget();
    let bank = sampler(g)?;
    let pos = g.position();
    let ev = baseline::evidence(g);
    let cards: Vec<_> = baseline::card_choices(g, false).kept.cards().collect();
    assert!((2..=6).contains(&cards.len()));
    let mut rng = StdRng::seed_from_u64(key);
    let mut left = bank.layouts();
    let mut swaps = HashMap::new();
    let mut base = [0i64; 6];
    let mut residual = [0i64; 6];
    let mut n = 0usize;
    let mut checks = 0;
    while left > 0 && clock.available() {
        let check = mode == Mode::Shallow || (mode == Mode::Corrected && n.is_multiple_of(4));
        let Some((dd, diff)) = clock.run(|| {
            let h = unique(&bank, &mut rng, &mut swaps, &mut left)?;
            let dd = if mode == Mode::Shallow {
                [0; 6]
            } else {
                fast::values(pos, h, &cards)?
            };
            let mut diff = [0; 6];
            if check {
                let (_, seed) = budget::sweep_seeds(key, n as u64);
                for (j, &card) in cards.iter().enumerate() {
                    let won =
                        ev.play(pos, h, Some(card), &mut StdRng::seed_from_u64(seed), true)?;
                    diff[j] = pos.spec.scores(won)?[pos.next as usize] - dd[j];
                }
            }
            budget::check_time()?;
            Ok((dd, diff))
        })?
        else {
            break;
        };
        for j in 0..cards.len() {
            base[j] += i64::from(dd[j]);
            residual[j] += i64::from(diff[j]);
        }
        n += 1;
        checks += usize::from(check);
    }
    // mean(DD) + mean(private - DD on the checked subset).
    // Compare exact numerators to avoid roundoff in ties.
    let j = (0..cards.len())
        .min_by_key(|&j| -(base[j] * checks.max(1) as i64 + residual[j] * n as i64))
        .unwrap();
    drop(swaps);
    drop(bank);
    Ok(ResultRow {
        pick: (n > 0).then_some(cards[j].index() as usize),
        draws: n,
        common: checks,
        micros: start.elapsed().as_micros(),
    })
}

fn joined(seed: u64, partner: usize, left: usize) -> Result<Option<Game>, String> {
    let mut g = Game::deal(seed);
    if !g.legal().contains(&53) {
        return Ok(None);
    }
    g.step(53)?;
    for i in 0..3 {
        g.step(if i == partner { 54 } else { 52 })?;
    }
    let mut rng = StdRng::seed_from_u64(seed ^ 0x2bee_bf30);
    while g.phase == Phase::Play && g.records.len() < 52 - left {
        let id = if let [id] = g.legal().as_slice() {
            *id
        } else {
            choose(&g, true, &mut rng)?
        };
        g.step(id)?;
    }
    Ok((g.phase == Phase::Play).then_some(g))
}

// The harness can settle on the actual layout only after locking the root.
// Subsequent decisions always see private information with a fresh search.
fn settle(mut g: Game, root: usize, key: u64) -> Result<i32, String> {
    let actor = g.position().next as usize;
    let mut rng = StdRng::seed_from_u64(key);
    let mut work = Policy::RustA.work();
    let mut first = Some(root);
    while g.phase == Phase::Play {
        let legal = g.legal();
        let id = if let [id] = legal.as_slice() {
            *id
        } else {
            let seed = rng.random();
            let id = if let Some(action) = first.take() {
                action
            } else {
                let mut plan = Plan::timed(Instant::now(), 1, seed);
                plan.fixed = 8;
                baseline::select(&g, plan, &mut work, None)?
            };
            Policy::RustA.execute(&g, &legal, id, seed)
        };
        g.step(id)?;
    }
    Ok(g.scores()?[actor] as i32)
}

fn measure(g: &Game, seed: u64, n: usize, ms: u64) -> Result<(), String> {
    let key = seed ^ 0x4ab5_270b_4b06_a79d;
    let mut rows = [const { None }; 4];
    for i in 0..4 {
        let slot = (i + n + usize::from(ms > 20) * 2) % 4;
        rows[slot] = Some(match slot {
            0 => private(g, key, ms)?,
            1 => estimate(g, key, ms, Mode::Fast)?,
            2 => estimate(g, key, ms, Mode::Corrected)?,
            _ => estimate(g, key, ms, Mode::Shallow)?,
        });
    }
    let rows = rows.map(Option::unwrap);
    let bank = sampler(g)?;
    let mut seen = HashSet::new();
    let mut common = 0;
    for i in 0..rows[0].draws {
        seen.insert(draw(&bank, key, i as u64)?.0.map(|x| x.0));
        if i + 1 == rows[0].common {
            common = seen.len();
        }
    }
    let pos = g.position();
    let fallback = baseline::card_choices(g, false)
        .kept
        .cards()
        .next()
        .unwrap()
        .index() as usize;
    let reference = rows[0].pick.unwrap_or(fallback);
    let mut line = format!(
        "play {seed} {ms} {} {} {} {common} {}",
        pos.left,
        u8::from(side(pos, pos.next)),
        bank.layouts(),
        seen.len()
    );
    let mut grades = HashMap::new();
    for row in rows {
        let id = row.pick.unwrap_or(fallback);
        if let std::collections::hash_map::Entry::Vacant(slot) = grades.entry(id) {
            let score = settle(g.clone(), id, seed ^ 0xfaca_41de_a9ae_d725)?;
            let delta = grade(g, &bank, seed ^ 0xd104_637a_020b_427e, [reference, id])?;
            slot.insert((score, delta));
        }
        let (score, delta) = grades[&id];
        line.push_str(&format!(
            " {} {} {} {} {score} {delta}",
            row.micros,
            row.draws,
            row.common,
            row.pick.unwrap_or(99)
        ));
    }
    println!("{line}");
    Ok(())
}

#[pyfunction]
pub(in crate::table) fn solver_play() -> PyResult<()> {
    run().map_err(pyo3::exceptions::PyValueError::new_err)
}
fn run() -> Result<(), String> {
    assert_eq!(rayon::current_num_threads(), 1);
    for depth in 4..=6 {
        let mut n = 0;
        for i in 0..2048u64 {
            let seed = 0xebd8_0000_0000_0000 + depth * 4096 + i;
            let Some(g) = joined(seed, n % 3, 4 * depth as usize - (n / 3) % 4)? else {
                continue;
            };
            if baseline::card_choices(&g, false).kept.len() < 2 {
                continue;
            }
            measure(&g, seed, n, 20)?;
            if n < 32 {
                measure(&g, seed, n, 100)?;
            }
            n += 1;
            if n == 128 {
                break;
            }
        }
        assert_eq!(n, 128);
    }
    Ok(())
}

#[test]
fn every_root_matches_plain_minimax() {
    let mut covered = [[0; 4]; 2];
    for i in 0..128 {
        let seed = 0xebd9_0000_0000_0000 + i;
        let Some(g) = joined(seed, i as usize % 3, 16 - (i as usize / 3) % 4).unwrap() else {
            continue;
        };
        let pos = g.position();
        let cards: Vec<_> = pos.legal(g.hands[pos.next as usize]).cards().collect();
        let scores = fast::values(pos, g.hands, &cards).unwrap();
        let mut solver = Solver::new(pos).unwrap();
        for (i, c) in cards.into_iter().enumerate() {
            let (next, h) = after(pos, g.hands, c);
            assert_eq!(
                scores[i],
                solver.value(next, h, i32::MIN, i32::MAX).unwrap()
            );
        }
        covered[usize::from(side(pos, pos.next))][g.records.len() % 4] += 1;
    }
    assert!(covered.iter().flatten().all(|&n| n > 0));
}
