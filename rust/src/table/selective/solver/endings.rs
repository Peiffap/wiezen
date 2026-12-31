//! Two full tricks, sorted side suits and relative ranks. Each row packs
//! all 16 binary choices of the first trick. The second trick is forced.
use super::*;
use crate::{ContractSpec, Suit, Trick};
use std::sync::OnceLock;

const WORDS: usize = 2520; // 8! / (2!)^4
const SHAPES: usize = 41 + 15; // trump distinguished, or all four suits sorted
pub(super) struct Table {
    word: Vec<u16>,
    shape: [[u8; 729]; 2],
    totals: Vec<u16>,
    winners: Vec<[u8; 81]>,
}
pub(super) static DB: OnceLock<Table> = OnceLock::new();

// A nibble gives the two winners, clockwise from the first leader.
// Duplicate the only child if following suit forces a play. This preserves
// the four levels of the decision tree regardless of the suit led.
fn pack(p: Position, h: [Hand; 4]) -> u64 {
    if p.left == 4 {
        let first = p.next;
        let mut q = p;
        for _ in 0..4 {
            q.play(h[q.next as usize].cards().next().unwrap());
        }
        return u64::from(first | (q.next << 2));
    }
    let mut children = p.legal(h[p.next as usize]).cards().map(|c| {
        let (q, x) = after(p, h, c);
        pack(q, x)
    });
    let a = children.next().unwrap();
    let b = children.next().unwrap_or(a);
    a | (b << (4 << (p.left - 5)))
}

// Store all three possible partnerships with the leader and all four
// lone declarers. Each needs two bits for the future trick count.
fn count(tree: u64, team: u8, seat: u8) -> u16 {
    if seat == 4 {
        return u16::from((team >> (tree & 3)) & 1) + u16::from((team >> ((tree >> 2) & 3)) & 1);
    }
    let a = count(tree, team, seat + 1);
    let b = count(tree >> (32 >> seat), team, seat + 1);
    if team & (1 << seat) != 0 {
        a.max(b)
    } else {
        a.min(b)
    }
}

// Every contested winner needs a lower live rank in the same suit.
// Cover all possible winners, even those off the optimal line. Include
// higher physical ranks that were removed on the path into the lookup.
pub(super) fn dependencies(live: u64) -> u64 {
    let mut deps = 0;
    for s in 0..4 {
        let suit = mask(s);
        let cards = live & suit;
        let above = cards & cards.wrapping_sub(1);
        deps |= suit & !above.isolate_lowest_one().wrapping_sub(1);
    }
    deps
}

#[test]
fn keep_ranks_above_possible_contests() {
    // A gap below the second live card can be skipped, a gap above cannot.
    assert_eq!(dependencies(0b1010001 | (1 << 14)), mask(0) & !15);
    assert_eq!(dependencies((1 << 51) | (1 << 50)), 1 << 51);
    assert_eq!(dependencies(0), 0);
}

impl Table {
    pub(super) fn build() -> Self {
        let mut word = vec![u16::MAX; 65536];
        let mut words = Vec::new();
        for (i, id) in word.iter_mut().enumerate() {
            let mut n = [0; 4];
            for j in 0..8 {
                n[(i >> (2 * j)) & 3] += 1;
            }
            if n == [2; 4] {
                *id = words.len() as u16;
                words.push(i);
            }
        }
        assert_eq!(words.len(), WORDS);
        let mut shape = [[u8::MAX; 729]; 2];
        let mut totals = Vec::with_capacity(SHAPES * WORDS);
        let mut winners = Vec::with_capacity(15 * WORDS);
        let order = std::array::from_fn::<_, 81, _>(independent::order);
        for (nt, by_len) in shape.iter_mut().enumerate() {
            let spec = ContractSpec::from_bid(
                0,
                None,
                (ContractKind::Solo, 13),
                (nt == 0).then_some(Suit::Hearts),
                0,
            )
            .unwrap();
            let start = Position::new(spec, [11, 0, 0, 0], &Trick::default());
            for a in 0..=8 {
                for b in a..=8 {
                    for c in b..=8 {
                        if a + b + c > 8 {
                            break;
                        }
                        if nt == 1 && 8 - a - b - c > a {
                            continue;
                        }
                        by_len[81 * a + 9 * b + c] = (totals.len() / WORDS) as u8;
                        let len = [8 - a - b - c, a, b, c];
                        for &w in &words {
                            let mut h = [Hand(0); 4];
                            let mut code = w;
                            for s in (0..4).rev() {
                                for i in (0..len[s]).rev() {
                                    h[code & 3].0 |= 1 << (13 * s + i);
                                    code >>= 2;
                                }
                            }
                            let mut pos = start;
                            pos.spent = ((1 << 52) - 1) ^ h.iter().fold(0, |m, h| m | h.0);
                            let tree = pack(pos, h);
                            if nt == 1 {
                                winners.push(std::array::from_fn(|j| {
                                    independent::select(tree, &order[j], 0) as u8
                                }));
                            }
                            let mut row = 0;
                            for (i, t) in [3, 5, 9, 1, 2, 4, 8].into_iter().enumerate() {
                                row |= count(tree, t, 0) << (2 * i);
                            }
                            totals.push(row);
                        }
                    }
                }
            }
        }
        assert_eq!(totals.len(), SHAPES * WORDS);
        Self {
            word,
            shape,
            totals,
            winners,
        }
    }

    fn index(&self, k: [u64; 2], p: Position) -> usize {
        let suits = canonical(k, p);
        let mut code = suits[0];
        let mut shape = 0;
        for &s in &suits[1..] {
            let bits = s.ilog2();
            shape = 9 * shape + bits as usize / 2;
            code = (code << bits) | (s ^ (1 << bits));
        }
        // Subtract the leader modulo four, independently in each 2-bit lane.
        let mut word = code as u16 ^ (u16::from(p.next) * 0x5555);
        if p.next & 1 != 0 {
            word ^= (word & 0x5555) << 1;
        }
        self.shape[usize::from(p.spec.trump.is_none())][shape] as usize * WORDS
            + self.word[word as usize] as usize
    }

    pub(super) fn winners(&self, k: [u64; 2], p: Position, code: usize) -> u8 {
        self.winners[self.index(k, p) - 41 * WORDS][code]
    }

    pub(super) fn total(&self, k: [u64; 2], p: Position, team: u8) -> u8 {
        let row = self.totals[self.index(k, p)];
        if p.spec.partner.is_none() {
            let slot = 3 + ((p.spec.declarer.0 + 4 - p.next) & 3);
            return ((row >> (2 * slot)) & 3) as u8;
        }
        let on_lead = team & (1 << p.next) != 0;
        let allies = if on_lead { team } else { 15 ^ team };
        let other = (allies ^ (1 << p.next)).trailing_zeros();
        let slot = (other + 3 - u32::from(p.next)) & 3;
        let n = ((row >> (2 * slot)) & 3) as u8;
        if on_lead {
            n
        } else {
            2 - n
        }
    }
}

pub(super) fn canonical(k: [u64; 2], p: Position) -> [u32; 4] {
    let mut suits = [k[0], k[0] >> 28, k[1], k[1] >> 28].map(|x| (x & 0x0fff_ffff) as u32);
    if let Some(t) = p.spec.trump {
        suits.swap(0, t as usize);
        suits[1..].sort_unstable();
    } else {
        suits.sort_unstable();
    }
    suits
}
