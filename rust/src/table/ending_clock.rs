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
    private_from(g, seed, ms, Instant::now())
}

fn private_from(g: &Game, seed: u64, ms: u64, start: Instant) -> Result<ResultRow, String> {
    let mut work = Policy::RustA.work();
    work.capture = baseline::Capture::Requested;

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

fn unique(
    bank: &DealSampler,
    rng: &mut StdRng,
    swaps: &mut HashMap<u128, u128>,
    left: &mut u128,
) -> Result<[Hand; 4], String> {
    // Lazy Fisher-Yates. Every prefix is sampled without replacement.
    let i = crate::seeded::ticket128(rng, *left);
    let idx = swaps.remove(&i).unwrap_or(i);
    *left -= 1;
    if i != *left {
        let last = swaps.remove(left).unwrap_or(*left);
        swaps.insert(i, last);
    }
    bank.indexed(idx, rng)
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
                unique(&bank, &mut rng, &mut swaps, &mut left)?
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

// A certificate is about the choice only. It never gives a made-up payoff
// or equates the lower cards of two different suit runs in public play.
struct Proof {
    pick: usize,
    universal: bool,
    exact: bool,
    low: [i64; 4],
    high: [i64; 4],
}

fn winners(ranges: &[(i64, i64)]) -> u8 {
    let mut mask = 0;
    for (i, &(l, _)) in ranges.iter().enumerate() {
        if ranges
            .iter()
            .enumerate()
            .all(|(j, &(_, h))| i == j || l >= h)
        {
            mask |= 1 << i;
        }
    }
    mask
}

fn certify(g: &Game, bank: &DealSampler, limit: &mut usize) -> Result<Option<Proof>, String> {
    let pos = g.position();
    if pos.left > 12 {
        return Ok(None);
    }
    let Some(deals) = bank.enumerate(90) else {
        return Ok(None);
    };
    let legal = pos.legal(g.hands[pos.next as usize]);
    let n = legal.len() as usize;
    let mut sure = u8::MAX;
    let mut sums = [(0, 0); 4];
    for deal in deals {
        let hands = deal?;
        let mut ranges = [(0, 0); 4];
        for (i, card) in legal.cards().enumerate() {
            let (next, rest) = after(pos, hands, card);
            let Some((l, h)) = bounds(next, rest, pos.next, limit)? else {
                return Ok(None);
            };
            ranges[i] = (i64::from(l), i64::from(h));
            sums[i].0 += i64::from(l);
            sums[i].1 += i64::from(h);
        }
        sure &= winners(&ranges[..n]);
    }
    let uniform = winners(&sums[..n]);
    // Only the ordinary, unweighted Rust A card root uses the second test.
    let groups = baseline::card_choices(g, false);
    for set in [sure, uniform] {
        for rep in groups.kept.cards() {
            let mut members = 0;
            for (i, card) in legal.cards().enumerate() {
                if groups.members(rep).contains(card) {
                    members |= 1 << i
                }
            }
            if (set & members) == members {
                return Ok(Some(Proof {
                    pick: rep.index() as usize,
                    universal: set == sure,
                    exact: sums.iter().all(|&(l, h)| l == h),
                    low: sums.map(|x| x.0),
                    high: sums.map(|x| x.1),
                }));
            }
        }
    }
    Ok(None)
}

fn trial(g: &Game, key: u64, ms: u64) -> Result<(ResultRow, Option<Proof>, u128), String> {
    let start = Instant::now();
    let mut remaining = 16384;
    let budget = Plan::timed(start, 1, key).budget();
    let proof = budget
        .run(|| certify(g, &sampler(g)?, &mut remaining))?
        .flatten();
    let cost = start.elapsed().as_micros();
    let row = if let Some(p) = &proof {
        ResultRow {
            pick: Some(p.pick),
            draws: 0,
            common: 0,
            micros: cost,
        }
    } else {
        private_from(g, key, ms, start)?
    };
    Ok((row, proof, cost))
}

fn measure_bounds() -> Result<(), String> {
    assert_eq!(rayon::current_num_threads(), 1);
    for tricks in 2..=3 {
        let mut n = 0;
        for i in 0..4096u64 {
            let seed = 0xebd7_0000_0000_0000 + tricks * 4096 + i;
            let name = ["late", "late", "abondance", "piccolo", "closed", "multi"][i as usize % 6];
            let Some(g) = fixture(seed, (tricks * 4 - i / 6 % 4) as usize, name)? else {
                continue;
            };
            if baseline::card_choices(&g, false).kept.len() < 2 {
                continue;
            }
            let key = seed ^ 0xad1f_3814_4bbb_1ec8;
            let pos = g.position();
            let bank = sampler(&g)?;
            for ms in [20, 250] {
                if ms == 250 && n >= 16 {
                    continue;
                }
                let (a, (b, proof, cost)) = if (n + usize::from(ms == 250)) % 2 == 0 {
                    (private(&g, key, ms)?, trial(&g, key, ms)?)
                } else {
                    let r = trial(&g, key, ms)?;
                    (private(&g, key, ms)?, r)
                };
                let (mut tag, mut exact, mut gain) = ("search", false, 0.);
                let mut gap = "-".to_owned();
                if let (Some(x), Some(y)) = (a.pick, b.pick) {
                    if let Some(p) = proof {
                        tag = if p.universal { "robust" } else { "uniform" };
                        exact = p.exact;
                        if x != y {
                            let idx = |id| {
                                pos.legal(g.hands[pos.next as usize])
                                    .cards()
                                    .position(|c| c.index() as usize == id)
                                    .unwrap()
                            };
                            gain = (p.low[idx(y)] - p.high[idx(x)]) as f64 / bank.layouts() as f64;
                            assert!(gain >= 0.);
                        }
                    }
                    gap = grade(&g, &bank, key ^ 0xdead_aa98_82bc_2023, [x, y])?.to_string();
                }
                println!("bound {seed} {ms} {} {:?} {} {tag} {exact} {cost} {} {} {} {} {} {} {gain} {gap}",pos.left,pos.spec.kind,bank.layouts(),a.micros,b.micros,a.draws,b.draws,a.pick.unwrap_or(99),b.pick.unwrap_or(99));
            }
            n += 1;
            if n == 256 {
                break;
            }
        }
        assert_eq!(n, 256);
    }
    Ok(())
}

#[pyfunction]
pub(in crate::table) fn private_bounds() -> PyResult<()> {
    measure_bounds().map_err(pyo3::exceptions::PyValueError::new_err)
}

#[test]
fn no_certificate_on_partial_enumeration() {
    // A card can win on average despite losing on the second layout.
    let a = [(2, 2), (-2, -2)];
    let b = [(-1, -1), (1, 1)];
    assert_eq!(winners(&a) & winners(&b), 0);
    assert_eq!(winners(&[(1, 1), (-1, -1)]), 1);
    assert_eq!(winners(&[(0, 1), (0, 1)]), 0);
    assert_eq!(winners(&[(1, 1), (1, 1)]), 3);

    let mut verified = 0;
    for seed in 0xebd6_0000_0000_0000..0xebd6_0000_0000_0100 {
        let Some(g) = fixture(seed, 8, "late").unwrap() else {
            continue;
        };
        if baseline::card_choices(&g, false).kept.len() != 2 {
            continue;
        }
        let bank = sampler(&g).unwrap();
        let mut left = 16_384;
        let Some(proof) = certify(&g, &bank, &mut left).unwrap() else {
            continue;
        };
        let mut short = 16_384 - left - 1;
        assert!(certify(&g, &bank, &mut short).unwrap().is_none());
        let pos = g.position();
        let other = pos
            .legal(g.hands[pos.next as usize])
            .cards()
            .find(|c| c.index() as usize != proof.pick)
            .unwrap();
        let mut total = 0;
        for layout in bank.enumerate(90).unwrap() {
            let hands = layout.unwrap();
            let amount = |card| {
                let (next, h) = after(pos, hands, card);
                exhaustive(next, h, pos.next)
            };
            let gain = amount(Card::from_index(proof.pick as u8)) - amount(other);
            if proof.universal {
                assert!(gain >= 0)
            }
            total += gain;
        }
        assert!(total >= 0);
        verified += 1;
    }
    assert!(verified >= 20);
}

#[path = "solver_play.rs"]
pub(in crate::table) mod panel;
