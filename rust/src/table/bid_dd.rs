//! Private auctions followed by a sampled full-information contract price.
//! This file is compiled only in the experimental release test executable.
use super::*;
use std::cell::Cell;

thread_local! {
    // Completed forecasts including those in an interrupted outer comparison.
    static WORK:Cell<[u64;3]>=const{Cell::new([0;3])};
}

#[path = "joint.rs"]
mod joint;
#[path = "partnership.rs"]
mod partnership;
#[path = "trust.rs"]
mod trust;

fn tail(mut pos: Position, mut hands: [Hand; 4]) -> Result<u8, String> {
    while pos.left > 24 {
        budget::check_time()?;
        (_, pos, hands) = trick(pos, hands, i32::MIN, i32::MAX, 0);
    }
    Ok(fast::opening::probe(pos, hands, 2, None)?[2] as u8)
}

fn joined<const FULL: bool>(
    _: AuctionState,
    _: Bid,
    hands: [Hand; 4],
    spec: Option<ContractSpec>,
    stands: bool,
) -> Result<Option<(f64, bool)>, String> {
    let Some(s) = spec.filter(|s| s.kind == ContractKind::VraagWithPartner) else {
        return Ok(None);
    };
    let pos = Position::new(s, [0; 4], &Trick::default());
    let [make, _, exact, _] = if FULL {
        fast::opening::probe(pos, hands, 2, Some(16_384))?
    } else {
        [99; 4]
    };
    let n = if exact != 99 {
        exact
    } else {
        // Never select only layouts that happen to be easy to prove. Keep
        // the make/set proof if the exact number of overtricks timed out.
        let tail = u64::from(tail(pos, hands)?);
        match make {
            0 => tail.min(7),
            1 => tail.max(8),
            _ => tail,
        }
    };
    let points = crate::contract_utility_value(s.kind, 8, n as u8, 0)?;
    let v = if side(pos, 0) { points } else { -points };
    let [calls, proved, solved] = WORK.get();
    WORK.set([
        calls + 1,
        proved + u64::from(make != 99),
        solved + u64::from(exact != 99),
    ]);
    Ok(Some((f64::from(v), stands)))
}

fn step(g: &mut Game, seed: u64) -> Result<(), String> {
    step_at(g, seed, 8)
}

fn step_at(g: &mut Game, seed: u64, cards: usize) -> Result<(), String> {
    let legal = g.legal();
    let id = if let [id] = legal.as_slice() {
        *id
    } else {
        let mut plan = Plan::timed(Instant::now(), 1, seed);
        plan.fixed = if g.bidding() { 16 } else { cards };
        let action = baseline::select(g, plan, &mut Policy::RustA.work(), None)?;
        Policy::RustA.execute(g, &legal, action, seed)
    };
    g.step(id)
}

// One reached decision per independent board. The prior passes and offers
// come from actual private bidders, with no filters on hand strength.
fn prefix(index: usize, target: usize) -> Result<(u64, Game), String> {
    let base = if target == 53 {
        0xebed_0000_0000_0000
    } else {
        0xebee_0000_0000_0000
    };
    for k in 0..2048 {
        let seed = base + (index as u64) * 2048 + k;
        let mut g = Game::deal(seed);
        if !g.legal().contains(&53) {
            continue;
        }
        let mut offers = 0;
        while g.phase == Phase::Auction {
            let menu = g.legal();
            if target == 53 {
                if !menu.contains(&53) {
                    break;
                }
                if g.bids.len() == index % 4 {
                    return Ok((seed, g));
                }
            } else if menu.contains(&54) {
                if offers == index % 3 {
                    return Ok((seed, g));
                }
                offers += 1;
            } else if !menu.contains(&53) {
                break;
            }
            let key = seed.rotate_left(31) ^ 0xcae2_9191_0020_0000 ^ g.bids.len() as u64;
            step(&mut g, key)?;
        }
    }
    Err(format!("no reachable prefix {index} {target}"))
}

fn settle(g: Game, root: usize, seed: u64) -> Result<(i32, u8), String> {
    let (points, kind, _) = play_out(g, root, seed, step)?;
    Ok((points, kind))
}

fn play_out(
    g: Game,
    root: usize,
    seed: u64,
    next: impl FnMut(&mut Game, u64) -> Result<(), String>,
) -> Result<(i32, u8, bool), String> {
    let actor = g.actor().unwrap() as usize;
    let (g, kind) = finish(g, root, seed, next)?;
    Ok((
        g.scores()?[actor] as i32,
        kind,
        g.bids.iter().any(|b| b.1.action == BidAction::Meegaan),
    ))
}

fn finish(
    mut g: Game,
    root: usize,
    seed: u64,
    mut next: impl FnMut(&mut Game, u64) -> Result<(), String>,
) -> Result<(Game, u8), String> {
    g.step(root)?;
    while g.phase != Phase::Done {
        let slot = match g.phase {
            Phase::Auction => g.bids.len(),
            Phase::Alone => 128,
            Phase::Exchange => 256,
            Phase::Play => 512 + g.records.len(),
            Phase::Done => unreachable!(),
        };
        let key = seed.rotate_left(29) ^ 0xcf79_917d_1050_0000 ^ slot as u64;
        next(&mut g, key)?;
    }
    let kind = match g.spec.map(|s| s.kind) {
        None => 0,
        Some(ContractKind::VraagWithPartner) => 1,
        Some(ContractKind::VraagAlone) => 2,
        _ => 3,
    };
    Ok((g, kind))
}

fn compare(index: usize, target: usize, ms: u64) -> Result<(), String> {
    let (seed, g) = prefix(index, target)?;
    let key = seed ^ 0x3e95_652c_440e_4719;
    let mut rows = [(99, 0, 0, [0; 3]); 5];
    for j in 0..5 {
        // Never suspend a running clock. Host can cool between decisions.
        if let Some(path) = std::env::var_os("WIEZEN_BID_COOL") {
            while std::path::Path::new(&path)
                .try_exists()
                .map_err(|e| e.to_string())?
            {
                std::thread::sleep(std::time::Duration::from_millis(500));
            }
        }
        let a = (index + j + target) % 5;
        let mut work = Policy::RustA.work();
        work.auction.forecast = match a {
            1 => Some(joined::<false>),
            2 => Some(joined::<true>),
            3 => Some(partnership::price::<false>),
            4 => Some(partnership::price::<true>),
            _ => None,
        };
        WORK.set([0; 3]);
        let now = Instant::now();
        let id = match baseline::select(&g, Plan::timed(now, ms, key), &mut work, None) {
            Ok(id) => id,
            Err(e) if e == "bid budget expired before a complete comparison" => 99,
            Err(e) => return Err(e),
        };
        rows[a] = (
            id,
            work.auction.draws + work.auction.confirmations,
            now.elapsed().as_micros(),
            WORK.get(),
        );
    }
    let mut line = format!(
        "biddd {ms} {target} {index} {seed} {} {}",
        g.bids.len(),
        g.actor().unwrap()
    );
    // Lock all three decisions before scoring. A missed budget is reported
    // and falls back to Pass, so every planned board remains in the panel.
    let mut cache = HashMap::new();
    for (id, draws, us, [calls, proved, solved]) in rows {
        let act = if id == 99 { 52 } else { id };
        if let std::collections::hash_map::Entry::Vacant(e) = cache.entry(act) {
            e.insert(settle(g.clone(), act, seed)?);
        }
        let (points, kind) = cache[&act];
        line += &format!(" {id} {draws} {us} {calls} {proved} {solved} {points} {kind}");
    }
    println!("{line}");
    Ok(())
}

#[test]
#[ignore = "offline matched bidding clocks"]
fn comparison() {
    assert_eq!(rayon::current_num_threads(), 1);
    let ms = std::env::var("WIEZEN_BID_MS")
        .unwrap()
        .parse::<u64>()
        .unwrap();
    let count = match ms {
        250 => 64,
        2000 => 24,
        10000 => 12,
        _ => panic!("unregistered clock"),
    };
    std::thread::scope(|s| {
        for target in [53, 54] {
            s.spawn(move || {
                for i in 240..240 + count {
                    compare(i, target, ms).unwrap();
                }
            });
        }
    });
}

#[test]
fn same_view_and_private_response() {
    for target in [53, 54] {
        let (_, g) = prefix(0, target).unwrap();
        let mut alt = g.clone();
        let a = g.actor().unwrap();
        let seats: Vec<_> = (0..4)
            .filter(|&p| p != a && p != g.auction.dealer)
            .collect();
        alt.hands.swap(seats[0] as usize, seats[1] as usize);
        for f in [
            joined::<true> as Forecast,
            joined::<false>,
            partnership::price::<false>,
            partnership::price::<true>,
        ] {
            let pick = |game: &Game| {
                let mut work = Policy::RustA.work();
                work.auction.forecast = Some(f);
                let mut plan = Plan::timed(Instant::now(), 1, 121);
                plan.fixed = 4;
                plan.review = true;
                let mut review = baseline::Review::default();
                WORK.set([0; 3]);
                let id = baseline::select(game, plan, &mut work, Some(&mut review)).unwrap();
                (id, review.actions, WORK.get())
            };
            assert_eq!(pick(&g), pick(&alt));
        }
    }
}

#[test]
fn tail_matches_unbounded_native_solver() {
    for seed in 0..24 {
        let mut g = Game::deal(seed);
        if !g.legal().contains(&53) {
            continue;
        }
        g.step(53).unwrap();
        let bid = g.bids[0].1;
        for i in 0..3 {
            g.step(if i == seed % 3 { 54 } else { 52 }).unwrap();
        }
        let (v, held) = joined::<false>(g.auction, bid, g.hands, g.spec, false)
            .unwrap()
            .unwrap();
        assert!(!held);
        let mut pos = g.position();
        let mut hands = g.hands;
        while pos.left > 24 {
            (_, pos, hands) = trick(pos, hands, i32::MIN, i32::MAX, 0);
        }
        let mut solver = Solver::new(pos).unwrap();
        solver.actor = 0;
        assert_eq!(
            v,
            f64::from(solver.value(pos, hands, i32::MIN, i32::MAX).unwrap())
        );
    }
}
