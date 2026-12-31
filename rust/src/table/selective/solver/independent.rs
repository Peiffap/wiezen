//! Piccolo and both Miséries. Each player maximises their own settlement,
//! including all live contracts. Equal payoffs use a deterministic choice
//! across the remaining seats, independent of suit labels and search order.
use super::*;

pub(super) type Scores = [i32; 4];
#[derive(Clone, Copy, Default)]
pub(super) struct Outcome {
    key: [u64; 2],
    points: Scores,
}

pub(super) fn prefer(mut x: Scores, seat: u8) -> Scores {
    x.rotate_left(seat as usize);
    x
}

// Trinary digits in lead order: out of contention, needs zero, needs one.
// Removing failed declarers changes all outcomes by a constant per seat.
// All three games rank these outcomes identically up to the stake.
pub(super) fn objective(p: Position) -> usize {
    let mut code = 0;
    for i in (0..4).rev() {
        let j = (p.next as usize + i) & 3;
        code *= 3;
        if p.spec.independent[j] && p.won[j] <= p.spec.target {
            code += usize::from(p.spec.target - p.won[j]) + 1;
        }
    }
    code
}

pub(super) type Order = [[u8; 16]; 4];
pub(super) fn order(code: usize) -> Order {
    let active = std::array::from_fn::<_, 4, _>(|i| code / 3usize.pow(i as u32) % 3);
    let Some(first) = active.iter().position(|&a| a != 0) else {
        return [[0; 16]; 4];
    };
    if !active.contains(&0) {
        return [[0; 16]; 4];
    }
    let mut spec =
        crate::ContractSpec::from_bid(first as u8, None, (ContractKind::Piccolo, 1), None, 0)
            .unwrap();
    spec.independent = active.map(|a| a > 0);
    let points = std::array::from_fn::<_, 16, _>(|leaf| {
        let mut won = active.map(|a| u8::from(a == 1));
        won[leaf & 3] += 1;
        won[leaf >> 2] += 1;
        spec.scores(won).unwrap()
    });
    std::array::from_fn(|seat| {
        let keys = points.map(|v| prefer(v, seat as u8));
        keys.map(|x| keys.iter().filter(|&&y| y < x).count() as u8)
    })
}

pub(super) fn select(tree: u64, order: &Order, seat: usize) -> usize {
    if seat == 4 {
        return tree as usize & 15;
    }
    let a = select(tree, order, seat + 1);
    let b = select(tree >> (32 >> seat), order, seat + 1);
    if order[seat][a] >= order[seat][b] {
        a
    } else {
        b
    }
}

impl Search {
    pub(super) fn independent(&mut self, p: Position, h: [Hand; 4]) -> Result<Scores, String> {
        self.nodes += 1;
        if self.nodes.is_multiple_of(512) {
            budget::check_time()?;
        }
        if p.settled() {
            return p.spec.scores(p.won);
        }
        let mut key = [0; 2];
        let mut slot = 0;
        let boundary = p.left.is_multiple_of(4);
        if boundary {
            key = self.key(((1 << 52) - 1) & !p.spent, h, p.next);
            if let Some(db) = self.endings.filter(|_| p.left == 8) {
                self.lookups += 1;
                let winners = db.winners(key, p, objective(p));
                let mut won = p.won;
                for who in [winners & 3, winners >> 2] {
                    won[((p.next + who) & 3) as usize] += 1;
                }
                return p.spec.scores(won);
            }
            key = self.sorted(key, p);
            // The score so far changes the objective. Zero, one and bust
            // suffice, with two spare bits per seat above the owner words.
            for (j, &active) in p.spec.independent.iter().enumerate() {
                if active {
                    key[1] |= u64::from(p.won[j].min(2)) << (56 + 2 * j);
                }
            }
            slot = super::table_slot(key, self.exact.len());
            if self.exact[slot].key == key {
                self.hits += 1;
                return Ok(self.exact[slot].points);
            }
        }
        let legal = p.legal(h[p.next as usize]);
        let mut best = None;
        for c in Ranks::default().choices(legal, p.spent).cards() {
            let (q, x) = after(p, h, c);
            let scores = self.independent(q, x)?;
            if best.is_none_or(|b| prefer(scores, p.next) > prefer(b, p.next)) {
                best = Some(scores);
                if self.single && scores[p.next as usize] > 0 {
                    break;
                }
            }
        }
        let points = best.unwrap();
        if boundary {
            self.exact[slot] = Outcome { key, points };
        }
        Ok(points)
    }
}
