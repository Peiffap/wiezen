//! Development comparison on fresh, unforced partnership auctions.
use super::*;
use crate::table::{
    game::bid_id,
    positions::{fingerprint, replay},
};
use rayon::prelude::*;

const BASE: u64 = 0xec17_0000_0000_0000;
const LIMIT: usize = 4096;
const PER_DEPTH: usize = 192;
const TIMES: [u64; 3] = [100, 1000, 10000];

fn collect(i: usize) -> Result<Vec<String>, String> {
    let seed = BASE + i as u64;
    let (mut g, _, status) = prefix_until(seed, i, false, 24)?;
    let mut found = vec![];
    if status != "joined" {
        return Ok(found);
    }
    let mut rng = StdRng::seed_from_u64(seed ^ 0xa936_e5aa_320d_b51b);
    let mut prev = 0;
    while g.phase == Phase::Play && g.records.len() < 44 {
        let p = g.position();
        let depth = p.left.div_ceil(4);
        // Preassign a turn before seeing the cards. Never choose by score.
        if depth != prev
            && g.records.len() % 4 >= (i + usize::from(depth)) % 4
            && baseline::card_choices(&g, false).kept.len() > 1
        {
            let path = g
                .bids
                .iter()
                .map(|(_, b)| bid_id(*b))
                .chain(g.records.iter().map(|(_, c)| c.index() as usize))
                .collect::<Vec<_>>();
            assert_eq!(fingerprint(&replay(seed, &path)?), fingerprint(&g));
            let steps = path
                .iter()
                .map(usize::to_string)
                .collect::<Vec<_>>()
                .join(" ");
            found.push(format!("case {i} {depth} {} {steps}", fingerprint(&g)));
            prev = depth;
        }
        forward(&mut g, &Policy::RustA, 4, &mut rng)?;
    }
    Ok(found)
}

#[test]
#[ignore = "fixed-work development prefixes, no timed choices"]
fn positions() -> Result<(), String> {
    for start in (0..LIMIT).step_by(32) {
        let rows = (start..start + 32)
            .into_par_iter()
            .map(collect)
            .collect::<Vec<_>>();
        for (i, row) in rows.into_iter().enumerate() {
            for case in row? {
                println!("{case}");
            }
            println!("done {}", start + i);
        }
    }
    Ok(())
}

fn read_cases(text: &str) -> Result<[Vec<(usize, Game)>; 5], String> {
    let mut cases: [Vec<_>; 5] = Default::default();
    let mut next = 0;
    for line in text.lines() {
        let mut f = line.split_whitespace();
        match f.next() {
            Some("done") => {
                assert_eq!(f.next().unwrap().parse::<usize>().unwrap(), next);
                next += 1;
            }
            Some("case") => {
                let i = f.next().unwrap().parse::<usize>().unwrap();
                assert_eq!(i, next);
                let d = f.next().unwrap().parse::<usize>().unwrap();
                let expected = f.next().unwrap();
                let path = f.map(|x| x.parse::<usize>().unwrap()).collect::<Vec<_>>();
                let g = replay(BASE + i as u64, &path)?;
                assert_eq!(fingerprint(&g), expected);
                assert_eq!(
                    g.position().spec.kind,
                    crate::ContractKind::VraagWithPartner
                );
                assert_eq!(usize::from(g.position().left.div_ceil(4)), d);
                assert!(baseline::card_choices(&g, false).kept.len() > 1);
                let group = &mut cases[d - 3];
                assert!(group.last().is_none_or(|(last, _)| *last < i));
                if group.len() < PER_DEPTH {
                    group.push((i, g));
                }
            }
            _ => panic!("invalid prefix record"),
        }
    }
    assert_eq!(next, LIMIT);
    for group in &mut cases {
        group.truncate(group.len() / 6 * 6);
        assert!(group.len() >= 24);
    }
    Ok(cases)
}

const ORDERS: [[usize; 3]; 6] = [
    [0, 1, 2],
    [1, 2, 0],
    [2, 0, 1],
    [0, 2, 1],
    [2, 1, 0],
    [1, 0, 2],
];

fn compare(g: &Game, i: usize, order: usize, ms: u64, compact: bool) -> Result<String, String> {
    let p = g.position();
    let depth = p.left.div_ceil(4);
    let seed = BASE + i as u64;
    let (key, settle_key) = budget::sweep_seeds(seed ^ 0xcb2a_8435_fae2_1225, depth as u64);
    let mut rows = [const { None }; 3];
    for k in ORDERS[order] {
        rows[k] = Some(match k {
            0 => private(g, key, ms)?,
            1 => estimate_with_cache(g, key, ms, Mode::Fast, Some(compact))?,
            _ => estimate_with_cache(g, key, ms, Mode::Corrected, Some(compact))?,
        });
    }
    // Only now inspect the original synthetic layout to settle locked choices.
    let rows = rows.map(Option::unwrap);
    let bank = sampler(g)?;
    let options = baseline::card_choices(g, false).kept;
    let role = seats(p).iter().position(|&x| x == p.next).unwrap();
    let mut line = format!(
        "result {i} {depth} {} {role} {ms} {order} {} {}",
        g.records.len() % 4,
        bank.layouts(),
        options.len()
    );
    let mut scores = HashMap::new();
    let mut seen = HashSet::new();
    for (k, r) in rows.into_iter().enumerate() {
        let id = r
            .pick
            .unwrap_or(options.cards().next().unwrap().index() as usize);
        assert!(options.cards().any(|c| c.index() as usize == id));
        if let std::collections::hash_map::Entry::Vacant(slot) = scores.entry(id) {
            slot.insert(settle(g.clone(), id, settle_key)?);
        }
        let distinct = if k == 0 {
            for j in 0..r.draws {
                seen.insert(draw(&bank, key, j as u64)?.0.map(|x| x.0));
            }
            seen.len()
        } else {
            r.draws
        };
        assert!(distinct as u128 <= bank.layouts());
        if k == 2 {
            assert!(r.common >= r.draws.div_ceil(4));
            if (r.draws as u128) < bank.layouts() {
                assert_eq!(r.common, r.draws.div_ceil(4));
            }
        }
        line += &format!(
            " {} {} {distinct} {} {} {id} {}",
            r.micros,
            r.draws,
            r.common,
            u8::from(r.pick.is_none()),
            scores[&id]
        );
    }
    Ok(line)
}

#[test]
#[ignore = "equal clocks on a verified list of natural decisions"]
fn clocks() -> Result<(), Box<dyn std::error::Error>> {
    assert_eq!(rayon::current_num_threads(), 1);
    let groups = read_cases(&std::fs::read_to_string(std::env::var("WIEZEN_CASES")?)?)?;
    let policy = std::env::var("WIEZEN_CACHE")?;
    assert_eq!(policy.len(), 5);
    assert!(policy.bytes().all(|b| matches!(b, b'0' | b'1')));
    fast::prepare_endings();
    println!("ready {policy}");
    for n in 0..PER_DEPTH {
        for j in 0..5 {
            let d = (j + n) % 5;
            let Some((i, g)) = groups[d].get(n) else {
                continue;
            };
            let count = if n < 24 { 3 } else { 2 };
            for t in 0..count {
                let tier = ORDERS[n % 6]
                    .into_iter()
                    .filter(|&k| k < count)
                    .nth(t)
                    .unwrap();
                println!(
                    "{}",
                    compare(
                        g,
                        *i,
                        (n + 2 * tier + d) % 6,
                        TIMES[tier],
                        policy.as_bytes()[d] == b'1'
                    )?
                );
            }
        }
    }
    Ok(())
}

#[test]
fn full_draws_are_distinct_and_not_limited_to_thirty_two() {
    let g = (0..128)
        .find_map(|i| {
            joined(i, i as usize % 3, 14).unwrap().filter(|g| {
                baseline::card_choices(g, false).kept.len() > 1
                    && (33..=500).contains(&sampler(g).unwrap().layouts())
            })
        })
        .unwrap();
    let total = sampler(&g).unwrap().layouts() as usize;
    for compact in [true, false] {
        let r = estimate_with_cache(&g, 17, 2000, Mode::Fast, Some(compact)).unwrap();
        assert_eq!(r.draws, total);
        assert!(r.pick.is_some());
    }
}

// Hold each method's selected card fixed. A second draw of the unknown
// hands is a different estimand from a repeat on the original deal.
fn review(g: &Game, i: usize, ids: [usize; 3]) -> Result<String, String> {
    let depth = g.position().left.div_ceil(4);
    let stream = (BASE + i as u64) ^ 0x5ca7_0f15_32e9_b19e ^ (u64::from(depth) << 40);
    let mut rng = StdRng::seed_from_u64(stream);
    let bank = sampler(g)?;
    let mut left = bank.layouts();
    let mut swaps = HashMap::new();
    let mut result = String::new();
    for (alt, n) in [(false, 8), (true, left.min(32) as usize)] {
        let mut totals = [0; 2];
        let mut wins = [0; 2];
        let mut losses = [0; 2];
        if ids[0] != ids[1] || ids[0] != ids[2] {
            for j in 0..n {
                let mut deal = g.clone();
                if alt {
                    deal.hands = unique(&bank, &mut rng, &mut swaps, &mut left)?;
                    assert_eq!(fingerprint(&deal), fingerprint(g));
                }
                let (_, seed) = budget::sweep_seeds(stream, (j + usize::from(alt) * 8) as u64);
                let mut scores = HashMap::new();
                for id in ids {
                    if let std::collections::hash_map::Entry::Vacant(slot) = scores.entry(id) {
                        slot.insert(settle(deal.clone(), id, seed)?);
                    }
                }
                for k in 0..2 {
                    let delta = scores[&ids[k + 1]] - scores[&ids[0]];
                    totals[k] += delta;
                    wins[k] += i32::from(delta > 0);
                    losses[k] += i32::from(delta < 0);
                }
            }
        }
        result += &format!(" {n}");
        for k in 0..2 {
            result += &format!(" {} {} {}", totals[k], wins[k], losses[k]);
        }
    }
    Ok(result)
}

#[test]
#[ignore = "independent paired private continuations after all timed choices"]
fn rescore() -> Result<(), Box<dyn std::error::Error>> {
    let groups = read_cases(&std::fs::read_to_string(std::env::var("WIEZEN_CASES")?)?)?;
    let text = std::fs::read_to_string(std::env::var("WIEZEN_LOCKED")?)?;
    let lines: Vec<_> = text.lines().filter(|l| l.starts_with("result ")).collect();
    for chunk in lines.chunks(24) {
        let rows = chunk
            .par_iter()
            .map(|line| -> Result<String, String> {
                let v: Vec<_> = line.split_whitespace().skip(1).collect();
                assert_eq!(v.len(), 29);
                let [i, d, ms, a, b, c] =
                    [0usize, 1, 4, 13, 20, 27].map(|idx| v[idx].parse::<usize>().unwrap());
                let (_, g) = groups[d - 3].iter().find(|(j, _)| i == *j).unwrap();
                let ids = [a, b, c];
                assert!(ids.iter().all(|id| g.legal().contains(id)));
                Ok(format!("judged {i} {d} {ms}{}", review(g, i, ids)?))
            })
            .collect::<Vec<_>>();
        for row in rows {
            println!("{}", row?);
        }
    }
    Ok(())
}

#[test]
fn agreement_is_zero_and_repeated_choices_share_one_score() {
    let g = (0..128)
        .find_map(|i| {
            joined(i, i as usize % 3, 14)
                .unwrap()
                .filter(|g| baseline::card_choices(g, false).kept.len() > 1)
        })
        .unwrap();
    let options = g.legal();
    let (a, b) = (options[0], options[1]);
    let row = review(&g, 0, [a, b, b]).unwrap();
    let values = row.split_whitespace().collect::<Vec<_>>();
    for block in values.as_chunks::<7>().0 {
        assert_eq!(block[1..4], block[4..7]);
    }
    let empty = review(&g, 0, [a; 3]).unwrap();
    assert!(empty
        .split_whitespace()
        .enumerate()
        .all(|(i, x)| i % 7 == 0 || x == "0"));
}
