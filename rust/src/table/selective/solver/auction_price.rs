//! Bounded partnership prices for the offline auction clock comparison.
use super::{after, side, Position, Ranks, Search};
use crate::{budget, contract_utility_value, ContractSpec, Hand, Trick};
use std::cell::Cell;

pub(super) const NODE_CAP: &str = "auction solver node ceiling";
const OPEN_NODES: u64 = 4_096;
const TAIL_NODES: u64 = 16_384;

#[derive(Clone, Copy)]
pub(crate) enum Opening {
    Always,
    NearTarget,
}

#[derive(Clone, Copy, Default)]
pub(in super::super) struct Counts {
    pub calls: u64,
    pub open_probed: u64,
    pub open_tightened: u64,
    pub open_changed: u64,
    pub open_exact: u64,
    pub tail_exact: u64,
    pub tail_capped: u64,
    pub nodes: u64,
}

thread_local! {
    static COUNTS: Cell<Counts> = const { Cell::new(Counts {
        calls: 0, open_probed: 0, open_tightened: 0, open_changed: 0,
        open_exact: 0, tail_exact: 0, tail_capped: 0, nodes: 0,
    }) };
}

pub(in super::super) fn take() -> Counts {
    COUNTS.take()
}

fn taken(pos: Position) -> u8 {
    pos.won[pos.spec.declarer.0 as usize] + pos.spec.partner.map_or(0, |p| pos.won[p.0 as usize])
}

fn prove(
    pos: Position,
    hands: [Hand; 4],
    mut search: Search,
    target_only: bool,
) -> Result<(u8, u8, u64), String> {
    let won = taken(pos);
    let mut low = 0;
    let mut high = pos.left.div_ceil(4);
    let mut threshold = pos.spec.target.saturating_sub(won).clamp(1, high);
    while low < high {
        match search.wins(pos, hands, threshold) {
            Ok(true) => low = threshold,
            Ok(false) => high = threshold - 1,
            Err(error) if error == NODE_CAP => break,
            Err(error) => return Err(error),
        }
        if target_only {
            break;
        }
        threshold = (low + high).div_ceil(2);
    }
    Ok((won + low, won + high, search.nodes))
}

// One trick of the earlier sampled-deal bidder. This uses all four hands
// inside the candidate price only. The auction and the judge stay private.
fn trick(
    pos: Position,
    hands: [Hand; 4],
    mut alpha: i32,
    mut beta: i32,
    cost: i32,
) -> (i32, Position, [Hand; 4]) {
    let ours = side(pos, pos.next);
    let mut best = (if ours { i32::MIN } else { i32::MAX }, pos, hands);
    let legal = Ranks::default().choices(pos.legal(hands[pos.next as usize]), pos.spent);
    for card in legal.cards() {
        let (next, rest) = after(pos, hands, card);
        let live_suit = (0x1fff_u64 << (card.suit as usize * 13)) & !pos.spent;
        let above = (live_suit >> (1 + card.index())).count_ones();
        let price = match above {
            0 => 7,
            1 => 4,
            2 => 2,
            _ => 0,
        } + 5 * i32::from(Some(card.suit) == pos.spec.trump);
        let total = cost + if ours { -price } else { price };
        let line = if next.left.is_multiple_of(4) {
            (
                total + if side(next, next.next) { 10 } else { -10 },
                next,
                rest,
            )
        } else {
            trick(next, rest, alpha, beta, total)
        };
        if (ours && line.0 > best.0) || (!ours && line.0 < best.0) {
            best = line;
        }
        if ours {
            alpha = alpha.max(best.0);
        } else {
            beta = beta.min(best.0);
        }
        if alpha >= beta {
            break;
        }
    }
    best
}

fn opening_bounds(
    pos: Position,
    hands: [Hand; 4],
    counts: &mut Counts,
    target_only: bool,
) -> Result<(u8, u8), String> {
    let mut search = Search::allocate(pos, 12, true);
    search.cash_across_suits = true;
    search.node_cap = OPEN_NODES;
    let (low, high, nodes) = prove(pos, hands, search, target_only)?;
    counts.open_probed += 1;
    counts.open_tightened += u64::from(low != 0 || high != 13);
    counts.open_exact += u64::from(low == high);
    counts.nodes += nodes;
    Ok((low, high))
}

fn tail_price(mut pos: Position, mut hands: [Hand; 4], counts: &mut Counts) -> Result<u8, String> {
    while pos.left > 24 {
        budget::check_time()?;
        (_, pos, hands) = trick(pos, hands, i32::MIN, i32::MAX, 0);
    }
    let mut tail = Search::configured(pos, 2);
    tail.node_cap = TAIL_NODES;
    let (low, high, nodes) = prove(pos, hands, tail, false)?;
    counts.nodes += nodes;
    if low == high {
        counts.tail_exact += 1;
        return Ok(low);
    }
    counts.tail_capped += 1;
    while pos.left > 0 {
        budget::check_time()?;
        (_, pos, hands) = trick(pos, hands, i32::MIN, i32::MAX, 0);
    }
    Ok(taken(pos).clamp(low, high))
}

fn near_target(tricks: u8, target: u8) -> bool {
    tricks == target || tricks + 1 == target
}

pub(crate) fn price(spec: ContractSpec, hands: [Hand; 4], opening: Opening) -> Result<f64, String> {
    let pos = Position::new(spec, [0; 4], &Trick::default());
    let mut counts = COUNTS.get();
    counts.calls += 1;
    let tricks = match opening {
        Opening::Always => {
            let (low, high) = opening_bounds(pos, hands, &mut counts, false)?;
            if low == high {
                low
            } else {
                let estimate = tail_price(pos, hands, &mut counts)?;
                let bounded = estimate.clamp(low, high);
                counts.open_changed += u64::from(bounded != estimate);
                bounded
            }
        }
        Opening::NearTarget => {
            let estimate = tail_price(pos, hands, &mut counts)?;
            if near_target(estimate, spec.target) {
                let (low, high) = opening_bounds(pos, hands, &mut counts, true)?;
                let bounded = estimate.clamp(low, high);
                counts.open_changed += u64::from(bounded != estimate);
                bounded
            } else {
                estimate
            }
        }
    };
    COUNTS.set(counts);
    let unit = contract_utility_value(spec.kind, spec.target, tricks, tricks)?;
    let points = if !side(pos, 0) {
        -unit
    } else if spec.partner.is_none() {
        3 * unit
    } else {
        unit
    };
    Ok(f64::from(points))
}

#[test]
fn opening_probe_covers_both_sides_of_the_contract_line() {
    for (target, adjacent) in [(5, [4, 5]), (8, [7, 8])] {
        assert_eq!(
            (0..=13)
                .filter(|&n| near_target(n, target))
                .collect::<Vec<_>>(),
            adjacent
        );
    }
}
