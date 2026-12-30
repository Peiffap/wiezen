//! Release-only paired benchmark. No test tracing or access to a user's deals.
use super::*;
use pyo3::prelude::*;
use std::collections::HashSet;

struct ResultRow {
    pick: Option<usize>,
    draws: usize,
    common: usize,
    micros: u128,
}

fn private(g: &Game, seed: u64, ms: u64) -> Result<ResultRow, String> {
    let mut work = Policy::RustA.work();
    work.capture = baseline::Capture::Requested;
    let start = Instant::now();
    let mut plan = Plan::timed(start, ms.max(1), seed);
    if ms == 0 {
        plan.fixed = 8;
    }
    let pick = match baseline::select(g, plan, &mut work, None) {
        Ok(id) => Some(id),
        Err(e) if e == "card budget expired before a complete comparison" => None,
        Err(e) => return Err(e),
    };
    let micros = start.elapsed().as_micros();
    let common = match work.capture {
        baseline::Capture::Cards(_, rows) => rows
            .iter()
            .filter(|r| r.alias.is_none() && r.samples > 0)
            .map(|r| r.samples)
            .min()
            .unwrap_or(0),
        _ => 0,
    };
    Ok(ResultRow {
        pick,
        draws: work.draws as usize,
        common,
        micros,
    })
}

fn perfect(g: &Game, seed: u64, ms: u64) -> Result<ResultRow, String> {
    let start = Instant::now();
    let mut plan = Plan::timed(start, ms.max(1), seed);
    if ms == 0 {
        plan.fixed = 8;
    }
    let mut clock = plan.budget();
    let pos = g.position();
    let bank = sampler(g)?;
    let choices = baseline::card_choices(g, false);
    let cards: Vec<_> = choices.kept.cards().collect();
    let mut solver = Solver::new(pos)?;
    let mut totals = [0i64; 13];
    let mut count = 0usize;
    let mut rng = StdRng::seed_from_u64(seed);
    let mut swaps = HashMap::new();
    let mut left = bank.layouts();
    while clock.available() && if ms == 0 { count < 8 } else { left > 0 } {
        let tick = Instant::now();
        let result = clock.run(|| {
            let hands = if ms == 0 {
                // Same draws with replacement as Rust for fixed-cost comparisons.
                draw(&bank, seed, count as u64)?.0
            } else {
                // Lazy Fisher-Yates: no repeated layouts, no biased partial prefix.
                let i = crate::seeded::ticket128(&mut rng, left);
                let idx = swaps.remove(&i).unwrap_or(i);
                left -= 1;
                if i != left {
                    let last = swaps.remove(&left).unwrap_or(left);
                    swaps.insert(i, last);
                }
                bank.indexed(idx, &mut rng)?
            };
            let mut delta = [0i32; 13];
            for (slot, &card) in delta.iter_mut().zip(&cards) {
                let (next, rest) = after(pos, hands, card);
                *slot = solver.value(next, rest, i32::MIN, i32::MAX)?;
            }
            budget::check_time()?;
            Ok(delta)
        })?;
        let Some(delta) = result else { break };
        for (total, add) in totals.iter_mut().zip(delta) {
            *total += i64::from(add)
        }
        count += 1;
        if ms != 0 {
            clock.observe(tick.elapsed());
        }
    }
    let pick = (count > 0).then(|| {
        let i = (0..cards.len()).min_by_key(|&i| -totals[i]).unwrap();
        cards[i].index() as usize
    });
    drop(solver);
    drop(swaps);
    drop(bank);
    Ok(ResultRow {
        pick,
        draws: count,
        common: count,
        micros: start.elapsed().as_micros(),
    })
}

// Independent, paired private completions. No solver values enter the grade.
fn grade(g: &Game, bank: &DealSampler, seed: u64, ids: [usize; 2]) -> Result<i32, String> {
    if ids[0] == ids[1] {
        return Ok(0);
    }
    let pos = g.position();
    let ev = baseline::evidence(g);
    let mut total = 0;
    for i in 0..128 {
        let (hands, key) = draw(bank, seed, i)?;
        for (j, id) in ids.into_iter().enumerate() {
            let won = ev.play(
                pos,
                hands,
                Some(Card::from_index(id as u8)),
                &mut StdRng::seed_from_u64(key),
                true,
            )?;
            let value = pos.spec.scores(won)?[pos.next as usize];
            total += if j == 0 { -value } else { value };
        }
    }
    Ok(total)
}

fn paired(g: &Game, seed: u64, ms: u64, reverse: bool) -> Result<(), String> {
    let (a, b) = if reverse {
        let b = perfect(g, seed, ms)?;
        (private(g, seed, ms)?, b)
    } else {
        (private(g, seed, ms)?, perfect(g, seed, ms)?)
    };
    let bank = sampler(g)?;
    // Reconstruct the unstratified Rust sample stream after stopping the clock.
    let mut distinct = HashSet::new();
    let mut common = 0;
    for j in 0..a.draws {
        distinct.insert(draw(&bank, seed, j as u64)?.0.map(|h| h.0));
        if j + 1 == a.common {
            common = distinct.len()
        }
    }
    let gap = match (a.pick, b.pick) {
        (Some(x), Some(y)) if ms > 0 => {
            grade(g, &bank, seed ^ 0xeecf_9837_0a33_3191, [x, y])?.to_string()
        }
        _ => "-".to_owned(),
    };
    let pos = g.position();
    println!(
        "clock {seed} {ms} {} {:?} {reverse} {} {} {} {} {} {} {} {} {} {gap}",
        pos.left,
        pos.spec.kind,
        bank.layouts(),
        a.micros,
        b.micros,
        a.draws,
        distinct.len(),
        common,
        b.draws,
        a.pick.unwrap_or(99),
        b.pick.unwrap_or(99)
    );
    Ok(())
}

fn run() -> Result<(), String> {
    assert_eq!(rayon::current_num_threads(), 1);
    for tricks in 3..=6 {
        let mut n = 0;
        for i in 0..2048u64 {
            let seed = 0xebd2_0000_0000_0000 + (tricks as u64) * 4096 + i;
            let scenario = ["late", "late", "abondance", "piccolo", "closed"][i as usize % 5];
            let Some(g) = fixture(seed, 4 * tricks - (i % 4) as usize, scenario)? else {
                continue;
            };
            if baseline::card_choices(&g, false).kept.len() < 2 {
                continue;
            }
            let key = seed ^ 0x2218_4fee_c9dc_2ac5;
            if n == 0 {
                private(&g, key, 10)?;
                perfect(&g, key, 10)?;
            }
            if tricks <= 4 {
                paired(&g, key, 0, n % 2 == 0)?;
            }
            paired(&g, key, 20, n % 2 == 1)?;
            if n < 64 {
                paired(&g, key, 250, n % 2 == 0)?;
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

#[pyfunction]
pub(in crate::table) fn ending_clocks() -> PyResult<()> {
    run().map_err(pyo3::exceptions::PyValueError::new_err)
}
