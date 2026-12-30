//! Offline intervention on a sampled deal, after ordinary private bidding.
//! Real bidders and unrelated roots never receive a sampled hand.
use super::*;
use crate::{AuctionState, Bid, BidAction, ContractKind, ContractSpec, Trick};
use pyo3::prelude::*;

pub(crate) type Forecast = fn(
    AuctionState,
    Bid,
    [Hand; 4],
    Option<ContractSpec>,
    bool,
) -> Result<Option<(f64, bool)>, String>;

#[cfg(test)]
#[path = "bid_dd.rs"]
mod bid_dd;

// A bounded full-information approximation. Optimize this trick over every
// legal reply, trading off its winner against the controls spent winning it.
// Replan on the next lead. No per-hand contribution target.
type Line = (i32, Position, [Hand; 4]);
fn trick(pos: Position, hands: [Hand; 4], mut lo: i32, mut hi: i32, mut cost: i32) -> Line {
    let own = side(pos, pos.next);
    let mut best = (if own { i32::MIN } else { i32::MAX }, pos, hands);
    let hand = hands[pos.next as usize];
    let legal = Ranks::default().choices(pos.legal(hand), pos.spent);
    for card in legal.cards() {
        let (next, rest) = after(pos, hands, card);
        let suit = card.suit as u8 * 13;
        let above = ((0x1fffu64 << suit) & !pos.spent) >> (1 + card.index());
        let price = match above.count_ones() {
            0 => 7,
            1 => 4,
            2 => 2,
            _ => 0,
        } + if Some(card.suit) == pos.spec.trump {
            5
        } else {
            0
        };
        let signed = if own { -price } else { price };
        cost += signed;
        let line = if next.left.is_multiple_of(4) {
            (
                cost + if side(next, next.next) { 10 } else { -10 },
                next,
                rest,
            )
        } else {
            trick(next, rest, lo, hi, cost)
        };
        cost -= signed;
        if own {
            if line.0 > best.0 {
                best = line;
            }
            lo = lo.max(best.0);
        } else {
            if line.0 < best.0 {
                best = line;
            }
            hi = hi.min(best.0);
        }
        if lo >= hi {
            break;
        }
    }
    best
}

fn forecast(mut hands: [Hand; 4], spec: ContractSpec) -> Result<[i32; 4], String> {
    let mut pos = Position::new(spec, [0; 4], &Trick::default());
    while pos.left > 12 {
        budget::check_time()?;
        (_, pos, hands) = trick(pos, hands, i32::MIN, i32::MAX, 0);
    }
    let mut solver = Solver::new(pos)?;
    let d = spec.declarer.0;
    solver.actor = d;
    let points = solver.value(pos, hands, i32::MIN, i32::MAX)?;
    // Both Vraag variants have one common defensive payoff.
    let defense = if spec.partner.is_some() {
        -points
    } else {
        -points / 3
    };
    Ok(std::array::from_fn(|i| {
        if side(pos, i as u8) {
            points
        } else {
            defense
        }
    }))
}

// Backward induction for the invitation only, conditional on no competing
// contract. A pass has the value of the remaining auction for that seat.
fn invitation(mut state: AuctionState, hands: [Hand; 4]) -> Result<([i32; 4], bool), String> {
    let mut best = forecast(hands, state.standing_contract(&hands)?.unwrap())?;
    if state.bid.action == BidAction::Meegaan {
        return Ok((best, true));
    }
    let asker = state.primary.unwrap() as usize;
    if best[asker] <= 0 {
        best = [0; 4]
    }
    let mut offers = Vec::new();
    while let Some(p) = state.next_bidder() {
        let bids = state.legal_bids();
        let find = |a| *bids.iter().find(|b| b.action == a).unwrap();
        let mut joined = state;
        joined.advance(p, find(BidAction::Meegaan));
        offers.push((p as usize, joined.standing_contract(&hands)?.unwrap()));
        state.advance(p, find(BidAction::Pass));
    }
    for (p, spec) in offers.into_iter().rev() {
        let join = forecast(hands, spec)?;
        if join[p] > best[p] {
            best = join
        }
    }
    Ok((best, best[asker] != 0))
}

fn price<const OPEN: bool>(
    mut state: AuctionState,
    root: Bid,
    hands: [Hand; 4],
    spec: Option<ContractSpec>,
    _stands: bool,
) -> Result<Option<(f64, bool)>, String> {
    use BidAction::*;
    let pass = root.action == Pass && state.bid.action == Vraag;
    if !(pass || matches!(root.action, Vraag | Meegaan))
        || spec.is_some_and(|s| {
            !matches!(
                s.kind,
                ContractKind::VraagAlone | ContractKind::VraagWithPartner
            )
        })
    {
        return Ok(None);
    }
    state.advance(0, root);
    let (points, held) = if OPEN {
        invitation(state, hands)?
    } else if let Some(s) = spec {
        (forecast(hands, s)?, true)
    } else {
        ([0; 4], false)
    };
    Ok(Some((points[0] as f64, held && !pass)))
}

fn exact(g: &Game) -> Result<(), String> {
    let pos = g.position();
    let mut solver = Solver::new(pos)?;
    let start = Instant::now();
    let clock = Plan::timed(start, 250, 0).budget();
    let v = clock.run(|| solver.value(pos, g.hands, i32::MIN, i32::MAX))?;
    let us = start.elapsed().as_micros();
    let t = Instant::now();
    let guess = forecast(g.hands, pos.spec)?[pos.next as usize];
    println!(
        "full {} {} {} {} {}",
        solver.nodes,
        us,
        v.unwrap_or(99),
        t.elapsed().as_micros(),
        guess
    );
    Ok(())
}

fn compare_bids(g: &Game, n: usize, seed: u64) -> Result<(), String> {
    let key = seed ^ 0x79a3_678b_d300_f118;
    let mut picks = [99; 4];
    let mut counts = [0; 4];
    let mut elapsed = [0; 4];
    let mut predicted = [0.; 4];
    for j in 0..4 {
        let i = (j + n) % 4;
        let mut work = if i == 3 {
            Policy::named("ordered")?.work()
        } else {
            Policy::RustA.work()
        };
        work.auction.forecast = match i {
            1 => Some(price::<false>),
            2 => Some(price::<true>),
            _ => None,
        };
        let now = Instant::now();
        match baseline::select(g, Plan::timed(now, 250, key), &mut work, None) {
            Ok(id) => picks[i] = id,
            Err(e) if e == "bid budget expired before a complete comparison" => {}
            Err(e) => return Err(e),
        }
        elapsed[i] = now.elapsed().as_micros();
        counts[i] = work.auction.draws + work.auction.confirmations;
        predicted[i] = work.estimate.unwrap_or(0.);
    }
    let mut review = baseline::Review::default();
    let mut plan = Plan::timed(Instant::now(), 1, key ^ 0xf50c_aaa1_5e4d_6801);
    plan.review = true;
    plan.fixed = 64;
    baseline::select(g, plan, &mut Policy::RustA.work(), Some(&mut review))?;
    assert_eq!(review.actions.len(), g.legal().len());
    assert!(review.actions.iter().all(|a| a.2 == 64));
    let value = |id| review.actions.iter().find(|r| r.0 == id).unwrap().1;
    let target = if g.legal().contains(&53) { 53 } else { 54 };
    print!(
        "bid {seed} {target} {} {} {} {}",
        g.bids.len(),
        review.effective,
        value(target),
        value(52)
    );
    for i in 0..4 {
        let score = if picks[i] == 99 {
            f64::NAN
        } else {
            value(picks[i])
        };
        print!(
            " {} {} {} {} {}",
            picks[i], counts[i], elapsed[i], predicted[i], score
        );
    }
    println!();
    Ok(())
}

fn run(skip: usize) -> Result<(), String> {
    if skip >= 96 {
        return Err("invalid offer offset".into());
    }
    assert_eq!(rayon::current_num_threads(), 1);
    let mut n = 0;
    for seed in 0xebd3_0000_0000_0000..=u64::MAX {
        let g = Game::deal(seed);
        if !g.legal().contains(&53) {
            continue;
        }
        if n < skip {
            n += 1;
            continue;
        }
        if n < 48 {
            let mut probe = g.clone();
            probe.step(53)?;
            for p in 0..3 {
                probe.step(if p == n % 3 { 54 } else { 52 })?;
            }
            exact(&probe)?;
        }
        let mut view = g;
        if n % 3 == 2 {
            view.step(53)?;
            for _ in 0..(n / 3) % 3 {
                view.step(52)?;
            }
        } else {
            for _ in 0..((n / 3) * 2 + n % 3) % 4 {
                view.step(52)?;
            }
        }
        compare_bids(&view, n, seed)?;
        n += 1;
        if n == 96 {
            break;
        }
    }
    Ok(())
}

#[pyfunction(signature = (skip=0))]
pub(in crate::table) fn offer_clocks(skip: usize) -> PyResult<()> {
    run(skip).map_err(pyo3::exceptions::PyValueError::new_err)
}

#[test]
fn observed_offer_does_not_read_the_real_askers_cards() {
    let mut g = (0..100)
        .map(Game::deal)
        .find(|g| g.legal().contains(&53))
        .unwrap();
    let asker = g.actor().unwrap();
    g.step(53).unwrap();
    let other = (asker + 2) % 4;
    let mut alternate = g.clone();
    alternate.hands.swap(asker as usize, other as usize);
    assert_eq!(alternate.legal(), g.legal());
    for model in [price::<false> as Forecast, price::<true>] {
        let run = |game: &Game| {
            let mut work = Policy::RustA.work();
            work.auction.forecast = Some(model);
            let mut plan = Plan::timed(Instant::now(), 1, 108);
            plan.fixed = 4;
            plan.review = true;
            let mut review = baseline::Review::default();
            let id = baseline::select(game, plan, &mut work, Some(&mut review)).unwrap();
            (id, review.actions)
        };
        assert_eq!(run(&g), run(&alternate));
    }
}

#[test]
fn forced_offer_prices_match_native_seat_settlements() {
    for seed in 0..12 {
        let mut g = Game::deal(seed);
        if !g.legal().contains(&53) {
            continue;
        }
        g.step(53).unwrap();
        for partner in 0..4 {
            let mut closed = g.clone();
            for i in 0..3 {
                closed.step(if i == partner { 54 } else { 52 }).unwrap();
            }
            let spec = closed.spec.unwrap();
            let scores = forecast(closed.hands, spec).unwrap();
            assert!((0..=13).any(|n| {
                let mut won = [0; 4];
                won[spec.declarer.0 as usize] = n;
                let defender = (0..4)
                    .find(|&p| p != spec.declarer.0 && spec.partner.is_none_or(|s| p != s.0))
                    .unwrap();
                won[defender as usize] = 13 - n;
                spec.scores(won).unwrap() == scores
            }));
        }
    }
}
