//! All root actions use one shared complete layout. The fallback stays
//! on that layout and prices every root with the same continuation rule.
use super::{after, auction_price, independent, Position, Ranks, Search, NODE_CAP};
use crate::{budget, Card, Hand};

const OPEN_NODES: u64 = 12_288;
const TAIL_NODES: u64 = 4_096;

pub(in super::super) struct Layout {
    pub points: [i32; 13],
    pub exact: bool,
    pub capped_tails: u64,
}

fn independent_trick(
    pos: Position,
    hands: [Hand; 4],
) -> Result<([i32; 4], Position, [Hand; 4]), String> {
    let legal = Ranks::default().choices(pos.legal(hands[pos.next as usize]), pos.spent);
    let mut best = None;
    for card in legal.cards() {
        let (q, rest) = after(pos, hands, card);
        let line = if q.left.is_multiple_of(4) {
            (q.spec.scores(q.won)?, q, rest)
        } else {
            independent_trick(q, rest)?
        };
        if best.as_ref().is_none_or(|(scores, _, _)| {
            independent::prefer(line.0, pos.next) > independent::prefer(*scores, pos.next)
        }) {
            best = Some(line);
        }
    }
    Ok(best.expect("legal continuation"))
}

fn play_trick(pos: Position, hands: [Hand; 4]) -> Result<(Position, [Hand; 4]), String> {
    budget::check_time()?;
    let (_, next, rest) = if pos.spec.kind.independent() {
        let (_, next, rest) = independent_trick(pos, hands)?;
        (0, next, rest)
    } else {
        auction_price::trick(pos, hands, i32::MIN, i32::MAX, 0)
    };
    Ok((next, rest))
}

pub(in super::super) fn price(
    search: &mut Search,
    pos: Position,
    hands: [Hand; 4],
    cards: &[Card],
) -> Result<Layout, String> {
    search.limit_next(OPEN_NODES);
    match search.values(pos, hands, cards) {
        Ok(points) => {
            return Ok(Layout {
                points,
                exact: true,
                capped_tails: 0,
            })
        }
        Err(e) if e == NODE_CAP => {}
        Err(e) => return Err(e),
    }
    let mut points = [0; 13];
    let mut capped_tails = 0;
    for (i, &card) in cards.iter().enumerate() {
        let (mut q, mut rest) = after(pos, hands, card);
        while q.left > 24 && !q.settled() {
            (q, rest) = play_trick(q, rest)?;
        }
        search.limit_next(TAIL_NODES);
        let value = match search.continuation(q, rest) {
            Ok(value) => value,
            Err(e) if e == NODE_CAP => {
                capped_tails += 1;
                while !q.settled() {
                    (q, rest) = play_trick(q, rest)?;
                }
                q.spec.scores(q.won)?
            }
            Err(e) => return Err(e),
        };
        points[i] = value[pos.next as usize];
    }
    Ok(Layout {
        points,
        exact: false,
        capped_tails,
    })
}
