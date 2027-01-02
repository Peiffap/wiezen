//! Measure when two frozen bid continuations can be ranked before pricing both exactly.
use super::{
    terminal_speed::{number, opening},
    Search,
};
use crate::{
    budget::Plan,
    table::game::{Game, Phase},
};
use std::{cmp::Ordering, collections::HashMap, time::Instant};

struct BidPrice<'a> {
    game: &'a Game,
    seat: usize,
    search: Option<Search>,
    points: [i32; 14],
    low_tricks: usize,
    high_tricks: usize,
}

impl<'a> BidPrice<'a> {
    fn new(game: &'a Game, seat: usize) -> Result<Option<Self>, String> {
        let mut points = [0; 14];
        if game.phase == Phase::Done {
            points.fill(game.scores()?[seat] as i32);
        } else {
            let spec = game.spec.ok_or("opening needs a contract")?;
            if spec.independent.iter().filter(|&&active| active).count() > 1 {
                return Ok(None);
            }
            if game.won != [0; 4] || !game.records.is_empty() {
                return Err("only openings can be ranked".into());
            }
            let declarer = spec.declarer.0 as usize;
            let defender = (0..4)
                .find(|&p| p != declarer && !spec.partner.is_some_and(|q| p == q.0 as usize))
                .expect("there are defenders");
            for (tricks, price) in points.iter_mut().enumerate() {
                let mut won = [0; 4];
                won[declarer] = tricks as u8;
                won[defender] = 13 - tricks as u8;
                *price = spec.scores(won)?[seat];
            }
            if !spec.kind.independent()
                && !(points.is_sorted() || points.is_sorted_by(|a, b| a >= b))
            {
                return Err("side tricks must order payouts".into());
            }
        }
        Ok(Some(Self {
            game,
            seat,
            search: None,
            points,
            low_tricks: 0,
            high_tricks: 13,
        }))
    }

    fn bounds(&self) -> (i32, i32) {
        let prices = &self.points[self.low_tricks..=self.high_tricks];
        (
            *prices.iter().min().expect("nonempty trick range"),
            *prices.iter().max().expect("nonempty trick range"),
        )
    }

    fn nodes(&self) -> u64 {
        self.search.as_ref().map_or(0, |search| search.nodes)
    }

    fn refine(&mut self, rival: (i32, i32)) -> Result<(), String> {
        let position = self.game.position();
        let search = self.search.get_or_insert_with(|| Search::new(position));
        if position.spec.kind.independent() {
            let exact = search.continuation(position, self.game.hands)?;
            self.points.fill(exact[self.seat]);
            return Ok(());
        }

        let goal = position.spec.target as usize;
        let middle = (self.low_tricks + self.high_tricks).div_ceil(2);
        let target = if self.low_tricks == 0 && self.high_tricks == 13 {
            goal
        } else {
            // A proof on either side of this threshold can exclude a bid
            // without learning all of its overtricks or undertricks.
            (self.low_tricks + 1..=self.high_tricks)
                .filter(|&n| {
                    let a = self.points[n - 1];
                    let b = self.points[n];
                    (a.min(b) <= rival.1 && rival.1 < a.max(b))
                        || (a.min(b) < rival.0 && rival.0 <= a.max(b))
                })
                .min_by_key(|&n| n.abs_diff(middle))
                .unwrap_or(middle)
        };
        if search.wins(position, self.game.hands, target as u8)? {
            self.low_tricks = target;
        } else {
            self.high_tricks = target - 1;
        }
        Ok(())
    }
}

fn rank([offer, other]: [(i32, i32); 2]) -> Option<Ordering> {
    if offer.0 > other.1 {
        Some(Ordering::Greater)
    } else if offer.1 < other.0 {
        Some(Ordering::Less)
    } else if offer.0 == offer.1 && offer == other {
        Some(Ordering::Equal)
    } else {
        None
    }
}

#[test]
fn overlapping_bounds_do_not_prove_a_rank_or_tie() {
    assert_eq!(rank([(2, 5), (-6, -2)]), Some(Ordering::Greater));
    assert_eq!(rank([(-9, -6), (-2, 6)]), Some(Ordering::Less));
    assert_eq!(rank([(2, 2), (2, 2)]), Some(Ordering::Equal));
    assert_eq!(rank([(2, 5), (5, 6)]), None);
    assert_eq!(rank([(2, 5), (2, 5)]), None);
}

#[test]
#[ignore = "paired opening clock benchmark on a frozen auction bank"]
fn matched_rankings() -> Result<(), Box<dyn std::error::Error>> {
    if rayon::current_num_threads() != 1 {
        return Err("benchmark requires one worker".into());
    }
    let ms = number::<u64>(&std::env::var("WIEZEN_RANK_MILLIS")?)?;
    if ms == 0 {
        return Err("clock must be positive".into());
    }
    let requests = std::fs::read_to_string(std::env::var("WIEZEN_TERMINAL_INPUT")?)?;
    let mut openings = HashMap::new();
    for row in requests.lines() {
        let (id, seed, seat, game) = opening(row)?;
        if openings.insert(id, (seed, seat, game)).is_some() {
            return Err("duplicate terminal branch".into());
        }
    }
    let pairs = std::fs::read_to_string(std::env::var("WIEZEN_RANK_PAIRS")?)?;
    let mut total = 0;
    for row in pairs.lines() {
        let [offer, other] = row.split_whitespace().collect::<Vec<_>>()[..] else {
            return Err("expected two branch IDs".into());
        };
        let (seed, seat, a) = openings.get(offer).ok_or("missing offer")?;
        let (other_seed, other_seat, b) = openings.get(other).ok_or("missing alternative")?;
        if (seed, seat) != (other_seed, other_seat) || offer == other {
            return Err("expected the same deal and seat, with distinct bids".into());
        }
        let start = Instant::now();
        let first = total % 2;
        total += 1;
        let [Some(a), Some(b)] = [BidPrice::new(a, *seat)?, BidPrice::new(b, *seat)?] else {
            println!("rank_skip {offer} {other}");
            continue;
        };
        let mut prices = [a, b];
        let mut resolved = None;
        let mut next = first;
        let clock = Plan::timed(start, ms, 0).budget();
        let bounds_at_stop = clock.run(|| loop {
            let bounds = prices.each_ref().map(BidPrice::bounds);
            let nodes = || prices.iter().map(BidPrice::nodes).sum::<u64>();
            if let Some(order) = rank(bounds) {
                resolved
                    .get_or_insert_with(|| (order, start.elapsed().as_micros(), nodes(), bounds));
            }
            if bounds.iter().all(|(low, high)| low == high) {
                return Ok(bounds);
            }
            if bounds[next].0 == bounds[next].1 {
                next ^= 1;
            }
            prices[next].refine(bounds[next ^ 1])?;
            next ^= 1;
        })?;
        let elapsed = start.elapsed().as_micros();
        let nodes: u64 = prices.iter().map(BidPrice::nodes).sum();
        let final_bounds = prices.each_ref().map(BidPrice::bounds);
        let (order, decision_us, decision_nodes, early) = match resolved {
            Some((order, us, nodes, bounds)) => {
                if let Some(exact) = bounds_at_stop {
                    assert_eq!(rank(exact), Some(order));
                }
                (format!("{order:?}"), us, nodes, bounds)
            }
            None => ("Unresolved".into(), elapsed, nodes, final_bounds),
        };
        println!(
            "rank {offer} {other} {order} {decision_us} {decision_nodes} {} {} {} {} {elapsed} {nodes} {} {} {} {}",
            early[0].0, early[0].1, early[1].0, early[1].1,
            final_bounds[0].0, final_bounds[0].1, final_bounds[1].0, final_bounds[1].1,
        );
    }
    println!("rank_complete {total}");
    Ok(())
}
