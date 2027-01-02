//! Equal-time auction choices followed by independent, deeper private replays.
use super::{
    solver::{self, auction_price},
    Game, Phase, Policy, BASE,
};
use crate::{
    budget::Plan,
    ordered,
    table::{baseline, game::bid_id, positions},
    Bid,
};
use rayon::prelude::*;
use std::{io::Write, time::Instant};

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

fn panel(path: &str, registration: &mut impl Write) -> Result<Vec<Case>, String> {
    let data = std::fs::read_to_string(path).map_err(|e| e.to_string())?;
    let mut ask = [0; 4];
    let mut join = [0; 3];
    let mut cases = Vec::new();
    // The later quarter of the natural synthetic bank was outside fitting.
    // Never choose a deal using either contender's bid, forecast or result.
    for (index, row) in data.lines().enumerate().skip(3072).take(1024) {
        let mut words = row.split_whitespace();
        if words.next().and_then(|i| i.parse().ok()) != Some(index) {
            return Err("out of order or missing synthetic deal".into());
        }
        let seed = BASE + index as u64;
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
                    (&mut ask[slot as usize], slot as usize, 6)
                } else {
                    let asker = game.auction.primary.ok_or("missing standing asker")?;
                    let slot = (seat + 3 - asker) % 4;
                    (&mut join[slot as usize], slot as usize, 8)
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
        if ask == [6; 4] && join == [8; 3] {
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
}

impl Choice {
    fn forecast(&self, bid: Bid) -> f64 {
        self.forecasts.iter().find(|r| r.0 == bid).unwrap().1
    }
}

fn choose(case: &Case, solver: bool) -> Result<Choice, String> {
    let mut work = Policy::RustA.work();
    work.capture = baseline::Capture::Requested;
    work.auction.solver_prices = solver;
    auction_price::take();
    let start = Instant::now();
    let key = case.seed ^ SEARCH_SALT;
    let action = baseline::select(&case.game, Plan::timed(start, MILLIS, key), &mut work, None)?;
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
    })
}

fn grade(case: &Case, bids: [Bid; 2], salt: u64) -> Result<[(f64, f64); 2], String> {
    let mut work = Policy::RustA.work();
    work.capture = baseline::Capture::Requested;
    work.auction.grade_bids = Some(bids);
    let mut plan = Plan::timed(Instant::now(), 1, case.seed ^ salt);
    plan.fixed = JUDGE_DRAWS;
    plan.review = true;
    // New outer layouts and private RNG. Twice the initial live inner
    // effort, with no solver prices and no need to evaluate other roots.
    let (pick, _) = ordered::collect(8, || baseline::select(&case.game, plan, &mut work, None));
    pick?;
    let baseline::Capture::Bids(_, rows) = work.capture else {
        return Err("private judge did not price bids".into());
    };
    assert_eq!(work.auction.draws, JUDGE_DRAWS as u64);
    Ok(bids.map(|bid| {
        let stats = rows.iter().find(|r| r.bid == bid).unwrap().stats;
        assert_eq!(stats.n, JUDGE_DRAWS as u64);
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
    let cases = panel(&std::env::var("SELECTIVE_DEALS")?, &mut input)?;
    input.sync_all()?;
    solver::prepare();
    let mut choices = Vec::with_capacity(cases.len());
    for (i, case) in cases.iter().enumerate() {
        let candidate_first = (case.slot + usize::from(case.target == JOIN) + i / 2) % 2 == 0;
        let left = choose(case, candidate_first)?;
        let right = choose(case, !candidate_first)?;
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
                    let [a, b] = grade(case, *bids, salt)?;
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
