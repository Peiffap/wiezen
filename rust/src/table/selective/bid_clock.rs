//! Equal-time auction choices followed by independent, deeper private replays.
use super::{
    solver::{self, auction_price, auction_price::Opening},
    terminal_fast, Game, Phase, Policy, BASE,
};
use crate::{
    budget::Plan,
    ordered,
    table::{baseline, game::bid_id, positions},
    Bid,
};
use rayon::prelude::*;
use std::{collections::HashSet, io::Write, time::Instant};

const ASK: usize = 53;
const JOIN: usize = 54;
const MILLIS: u64 = 1_000;
const JUDGE_DRAWS: usize = 32;
const SEARCH_SALT: u64 = 0xed7c_261b_cbf0_abd1;
const JUDGE_SALTS: [u64; 2] = [0xed7d_08a7_cf02_6470, 0xed7e_f9b0_9705_b6b2];

struct Case {
    seed: u64,
    target: usize,
    slot: usize,
    game: Game,
}

enum Panel<'a> {
    Original,
    OpeningProofs,
    Expanded(&'a HashSet<u64>),
}

fn panel(path: &str, registration: &mut impl Write, panel: Panel<'_>) -> Result<Vec<Case>, String> {
    let data = std::fs::read_to_string(path).map_err(|e| e.to_string())?;
    let rows: Vec<_> = data.lines().collect();
    if rows.len() != 4096 {
        return Err("wrong synthetic deal bank size".into());
    }
    let mut ask = [0; 4];
    let mut join = [0; 3];
    let mut cases = Vec::new();
    // The first comparison took its last case at 3471. This one starts
    // beyond its panel, then can use the unused start of the holdout.
    let (start, remaining, asks, joins) = match panel {
        Panel::Original => (3072, 0..0, 6, 8),
        Panel::OpeningProofs => (3500, 2048..3072, 6, 8),
        Panel::Expanded(_) => (2048, 0..0, 12, 16),
    };
    for index in (start..rows.len()).chain(remaining) {
        let row = rows[index];
        let mut words = row.split_whitespace();
        if words.next().and_then(|i| i.parse().ok()) != Some(index) {
            return Err("out of order or missing synthetic deal".into());
        }
        let seed = BASE + index as u64;
        if matches!(panel, Panel::Expanded(prior) if prior.contains(&seed)) {
            continue;
        }
        let mut game = Game::deal(seed);
        let target = if index % 2 == 0 { ASK } else { JOIN };
        let mut prefix = Vec::new();
        for word in words {
            if game.phase != Phase::Auction {
                break;
            }
            let legal = game.legal();
            if legal.contains(&target) {
                let seat = game.actor().unwrap();
                let count = if target == ASK {
                    let slot = (seat + 3 - game.auction.dealer) % 4;
                    (&mut ask[slot as usize], slot as usize, asks)
                } else {
                    let asker = game.auction.primary.ok_or("missing standing asker")?;
                    let slot = (seat + 3 - asker) % 4;
                    (&mut join[slot as usize], slot as usize, joins)
                };
                let (n, slot, cap) = count;
                if *n < cap {
                    *n += 1;
                    write!(
                        registration,
                        "{seed} {target} {slot} {} {}",
                        seat,
                        positions::fingerprint(&game)
                    )
                    .map_err(|e| e.to_string())?;
                    for id in &prefix {
                        write!(registration, " {id}").map_err(|e| e.to_string())?;
                    }
                    writeln!(registration).map_err(|e| e.to_string())?;
                    cases.push(Case {
                        seed,
                        target,
                        slot,
                        game,
                    });
                    break;
                }
            }
            let id = word.parse().map_err(|_| "invalid synthetic action")?;
            game.step(id)?;
            prefix.push(id);
        }
        if ask == [asks; 4] && join == [joins; 3] {
            return Ok(cases);
        }
    }
    Err(format!("incomplete position coverage {ask:?} {join:?}"))
}

struct Choice {
    bid: Bid,
    forecasts: Vec<(Bid, f64)>,
    draws: u64,
    ess: f64,
    us: u128,
    solver: auction_price::Counts,
    terminal: terminal_fast::Counts,
    visits: u64,
    inner_effort: u64,
}

impl Choice {
    fn forecast(&self, bid: Bid) -> f64 {
        self.forecasts.iter().find(|r| r.0 == bid).unwrap().1
    }
}

fn choose(case: &Case, opening: Option<Opening>, salt: u64) -> Result<Choice, String> {
    run_choice(case, opening, salt, false, false, 0)
}

fn run_choice(
    case: &Case,
    opening: Option<Opening>,
    salt: u64,
    optimized: bool,
    lock_effort: bool,
    fixed: usize,
) -> Result<Choice, String> {
    let mut work = Policy::RustA.work();
    work.capture = baseline::Capture::Requested;
    work.auction.solver_prices = opening;
    work.auction.bounded = optimized;
    work.auction.terminal_bounds = optimized;
    work.auction.lock_inner_effort = lock_effort;
    auction_price::take();
    terminal_fast::take();
    let start = Instant::now();
    let key = case.seed ^ salt;
    let mut plan = Plan::timed(start, MILLIS, key);
    plan.fixed = fixed;
    let action = baseline::select(&case.game, plan, &mut work, None)?;
    let us = start.elapsed().as_micros();
    let baseline::Capture::Bids(_, rows) = work.capture else {
        return Err("expected priced bids".into());
    };
    let picked = rows
        .iter()
        .find(|r| bid_id(r.bid) == action)
        .ok_or("missing choice")?;
    Ok(Choice {
        bid: picked.bid,
        ess: picked.stats.effective_n(),
        forecasts: rows.iter().map(|r| (r.bid, r.stats.mean())).collect(),
        draws: work.auction.draws + work.auction.confirmations,
        us,
        solver: auction_price::take(),
        terminal: terminal_fast::take(),
        visits: crate::budget::last_tree_visits(),
        inner_effort: work.auction.inner_effort_sum,
    })
}

fn grade<const N: usize>(
    case: &Case,
    bids: [Bid; N],
    salt: u64,
    draws: usize,
) -> Result<[(f64, f64); N], String> {
    let mut work = Policy::RustA.work();
    work.capture = baseline::Capture::Requested;
    work.auction.grade_bids = bids.to_vec();
    let mut plan = Plan::timed(Instant::now(), 1, case.seed ^ salt);
    plan.fixed = draws;
    plan.review = true;
    // New outer layouts and private RNG. Twice the initial live inner
    // effort, with no solver prices and no need to evaluate other roots.
    let (pick, _) = ordered::collect(8, || baseline::select(&case.game, plan, &mut work, None));
    pick?;
    let baseline::Capture::Bids(_, rows) = work.capture else {
        return Err("private judge did not price bids".into());
    };
    assert_eq!(work.auction.draws, draws as u64);
    Ok(bids.map(|bid| {
        let stats = rows.iter().find(|r| r.bid == bid).unwrap().stats;
        assert_eq!(stats.n, draws as u64);
        (stats.mean(), stats.effective_n())
    }))
}

#[test]
#[ignore = "one worker for equal-time decisions, four for independent private judging"]
fn compare() -> Result<(), Box<dyn std::error::Error>> {
    if rayon::current_num_threads() != 1 {
        return Err("auction clocks require one worker".into());
    }
    let mut input = std::fs::File::create_new(std::env::var("WIEZEN_BID_PREFIXES")?)?;
    let cases = panel(
        &std::env::var("SELECTIVE_DEALS")?,
        &mut input,
        Panel::Original,
    )?;
    input.sync_all()?;
    solver::prepare();
    let mut choices = Vec::with_capacity(cases.len());
    for (i, case) in cases.iter().enumerate() {
        let candidate_first = (case.slot + usize::from(case.target == JOIN) + i / 2) % 2 == 0;
        let left = choose(
            case,
            candidate_first.then_some(Opening::Always),
            SEARCH_SALT,
        )?;
        let right = choose(
            case,
            (!candidate_first).then_some(Opening::Always),
            SEARCH_SALT,
        )?;
        let [a, b] = if candidate_first {
            [right, left]
        } else {
            [left, right]
        };
        let work = b.solver;
        println!(
            "choose {} {} {} {} {} {} {} {} {:.9} {:.9} {:.9} {:.9} {:.9} {:.9} {} {} {} {} {} {} {}",
            case.seed, case.target, case.slot, i32::from(candidate_first),
            bid_id(a.bid), bid_id(b.bid), a.draws, b.draws, a.ess, b.ess,
            a.forecast(a.bid), a.forecast(b.bid), b.forecast(a.bid), b.forecast(b.bid),
            a.us, b.us, work.calls, work.open_tightened, work.open_exact, work.tail_exact, work.tail_capped
        );
        println!("nodes {} {}", case.seed, work.nodes);
        choices.push([a.bid, b.bid]);
    }
    println!("choices_complete {}", choices.len());
    std::io::stdout().flush()?;
    let workers = rayon::ThreadPoolBuilder::new().num_threads(4).build()?;
    for (i, salt) in JUDGE_SALTS.into_iter().enumerate() {
        let results = workers.install(|| {
            cases
                .par_iter()
                .zip(&choices)
                .map(|(case, bids)| {
                    let [a, b] = grade(case, *bids, salt, JUDGE_DRAWS)?;
                    println!(
                        "judge {} {} {:.9} {:.9} {:.9} {:.9}",
                        i, case.seed, a.0, b.0, a.1, b.1
                    );
                    Ok::<_, String>(())
                })
                .collect::<Result<Vec<_>, _>>()
        })?;
        assert_eq!(results.len(), cases.len());
    }
    println!("compare_complete {}", cases.len());
    Ok(())
}

#[test]
#[ignore = "matched one-second opening-proof ablation on fresh auction positions"]
fn order_opening_proofs() -> Result<(), Box<dyn std::error::Error>> {
    compare_three(Comparison::OpeningProofs)
}

#[test]
#[ignore = "matched one-second fast continuation benchmark on larger held-out auctions"]
fn optimize_private_work() -> Result<(), Box<dyn std::error::Error>> {
    compare_three(Comparison::PrivateWork)
}

#[test]
#[ignore = "matched one-second budget allocation benchmark with independent private judging"]
fn prioritize_layouts() -> Result<(), Box<dyn std::error::Error>> {
    compare_three(Comparison::LayoutBudget)
}

fn earlier_prefixes(expected: usize) -> Result<HashSet<u64>, Box<dyn std::error::Error>> {
    let mut prior = HashSet::new();
    let paths = std::env::var("WIEZEN_PRIOR_PREFIXES")?;
    for path in std::env::split_paths(&paths) {
        for line in std::fs::read_to_string(path)?.lines() {
            let id = line
                .split_whitespace()
                .next()
                .ok_or("missing prior deal ID")?;
            prior.insert(id.parse()?);
        }
    }
    assert_eq!(prior.len(), expected);
    Ok(prior)
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Comparison {
    OpeningProofs,
    PrivateWork,
    LayoutBudget,
}

fn compare_three(comparison: Comparison) -> Result<(), Box<dyn std::error::Error>> {
    const ORDERS: [[usize; 3]; 6] = [
        [0, 1, 2],
        [2, 1, 0],
        [1, 0, 2],
        [2, 0, 1],
        [1, 2, 0],
        [0, 2, 1],
    ];
    const SEARCH: u64 = 0xed90_1419_47e4_ebc2;
    const JUDGE: [u64; 2] = [0xed91_582d_d276_0f15, 0xed92_b67f_a9b3_6010];
    if rayon::current_num_threads() != 1 {
        return Err("auction clocks require one worker".into());
    }
    let mut input = std::fs::File::create_new(std::env::var("WIEZEN_BID_PREFIXES")?)?;
    let prior = match comparison {
        Comparison::OpeningProofs => HashSet::new(),
        Comparison::PrivateWork => earlier_prefixes(96)?,
        Comparison::LayoutBudget => earlier_prefixes(192)?,
    };
    let scope = if prior.is_empty() {
        Panel::OpeningProofs
    } else {
        Panel::Expanded(&prior)
    };
    let cases = panel(&std::env::var("SELECTIVE_DEALS")?, &mut input, scope)?;
    input.sync_all()?;
    solver::prepare();
    if comparison == Comparison::PrivateWork {
        for case in &cases {
            let a = run_choice(
                case,
                Some(Opening::NearTarget),
                SEARCH ^ 0x3000_0000,
                false,
                false,
                8,
            )?;
            let b = run_choice(
                case,
                Some(Opening::NearTarget),
                SEARCH ^ 0x3000_0000,
                true,
                false,
                8,
            )?;
            assert_eq!(a.bid, b.bid, "fixed decision {}", case.seed);
            assert_eq!(a.forecasts, b.forecasts, "fixed prices {}", case.seed);
            assert_eq!(a.ess.to_bits(), b.ess.to_bits());
            assert_eq!(a.draws, b.draws);
            println!(
                "parity {} {} {} {} {} {}",
                case.seed,
                a.visits,
                b.visits,
                b.terminal.paths,
                b.terminal.stopped,
                b.terminal.unplayed
            );
        }
        println!("parity_complete {}", cases.len());
        std::io::stdout().flush()?;
    }
    let second = if comparison == Comparison::OpeningProofs {
        Opening::Always
    } else {
        Opening::NearTarget
    };
    let arms = [None, Some(second), Some(Opening::NearTarget)];
    let search = match comparison {
        Comparison::OpeningProofs => SEARCH,
        Comparison::PrivateWork => 0xede3_6ce9_acc1_746d,
        Comparison::LayoutBudget => 0xedf2_7cc9_148c_507d,
    };
    let mut choices = Vec::with_capacity(cases.len());
    for (index, case) in cases.iter().enumerate() {
        let order = ORDERS[index % ORDERS.len()];
        let mut results = [None, None, None];
        for arm in order {
            let optimized = match comparison {
                Comparison::OpeningProofs => false,
                Comparison::PrivateWork => arm == 2,
                Comparison::LayoutBudget => arm != 0,
            };
            results[arm] = Some(run_choice(
                case,
                arms[arm],
                search,
                optimized,
                comparison == Comparison::LayoutBudget && arm == 2,
                0,
            )?);
        }
        let results = results.map(Option::unwrap);
        let bids = results.each_ref().map(|r| r.bid);
        for (arm, result) in results.iter().enumerate() {
            let [reference, always, gated] = bids.map(|b| result.forecast(b));
            let w = result.solver;
            println!(
                "price {} {arm} {} {} {:.9} {} {:.9} {:.9} {:.9} {} {} {} {} {} {} {} {}",
                case.seed,
                bid_id(result.bid),
                result.draws,
                result.ess,
                result.us,
                reference,
                always,
                gated,
                w.calls,
                w.open_probed,
                w.open_tightened,
                w.open_changed,
                w.open_exact,
                w.tail_exact,
                w.tail_capped,
                w.nodes
            );
            if comparison != Comparison::OpeningProofs {
                let f = result.terminal;
                println!(
                    "work {} {arm} {} {} {} {}",
                    case.seed, result.visits, f.paths, f.stopped, f.unplayed
                );
            }
            if comparison == Comparison::LayoutBudget {
                println!("allocation {} {arm} {}", case.seed, result.inner_effort);
            }
        }
        choices.push(bids);
    }
    println!("prices_complete {}", choices.len());
    std::io::stdout().flush()?;
    let workers = rayon::ThreadPoolBuilder::new().num_threads(4).build()?;
    let (judge, draws) = match comparison {
        Comparison::OpeningProofs => (JUDGE, JUDGE_DRAWS),
        Comparison::PrivateWork => ([0xede4_b228_7f09_ad65, 0xede5_41f0_052a_9d0a], JUDGE_DRAWS),
        Comparison::LayoutBudget => (
            [0xedf3_f695_9103_e639, 0xedf4_031e_f5bc_2a99],
            2 * JUDGE_DRAWS,
        ),
    };
    for (i, salt) in judge.into_iter().enumerate() {
        let results = workers.install(|| {
            cases
                .par_iter()
                .zip(&choices)
                .map(|(case, bids)| {
                    let [a, b, c] = grade(case, *bids, salt, draws)?;
                    println!(
                        "audit {i} {} {:.9} {:.9} {:.9} {:.9}",
                        case.seed, a.0, b.0, c.0, a.1
                    );
                    Ok::<_, String>(())
                })
                .collect::<Result<Vec<_>, _>>()
        })?;
        assert_eq!(results.len(), cases.len());
    }
    println!("ablation_complete {}", cases.len());
    Ok(())
}

#[test]
#[ignore = "diagnose allocation of the time saved by exact auction bounds"]
fn reply_effort() -> Result<(), Box<dyn std::error::Error>> {
    assert_eq!(rayon::current_num_threads(), 1);
    let prior = earlier_prefixes(96)?;
    let data = std::env::var("SELECTIVE_DEALS")?;
    let cases = panel(&data, &mut std::io::sink(), Panel::Expanded(&prior))?;
    let mut counts = [[0usize; 4]; 2];
    let mut tested = 0;
    solver::prepare();
    for case in &cases {
        let role = usize::from(case.target == JOIN);
        let count = &mut counts[role][case.slot];
        let take = count.is_multiple_of(4);
        *count += 1;
        if !take {
            continue;
        }
        for arm in [0, 1, 3, 2].map(|a| a ^ (tested % 4)) {
            let optimized = arm & 1 != 0;
            let lock_effort = arm & 2 != 0;
            let c = run_choice(
                case,
                Some(Opening::NearTarget),
                0xede6_62a4_89b0_c9ed,
                optimized,
                lock_effort,
                0,
            )?;
            println!(
                "effort {} {} {arm} {} {:.9} {} {} {}",
                case.seed, case.target, c.draws, c.ess, c.inner_effort, c.visits, c.us
            );
        }
        tested += 1;
    }
    assert_eq!(tested, 24);
    println!("effort_complete {tested}");
    Ok(())
}
