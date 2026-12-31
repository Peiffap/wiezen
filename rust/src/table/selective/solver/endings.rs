//! Two tricks, four seats, a fixed trump and two teams. The value is a
//! trick count for the side on lead, independent of the score so far.
use super::*;
use crate::{ContractSpec, Suit, Trick};
use std::sync::OnceLock;

const WORDS: usize = 2520; // 8! / (2!)^4
const SHAPES: usize = 41; // trump length and three sorted side lengths
pub(super) struct Table {
    word: Vec<u16>,
    shape: [u8; 729],
    totals: Vec<u8>,
}
pub(super) static DB: OnceLock<Table> = OnceLock::new();

// Exhaustive legal play, including physical equivalents. No shortcuts
// inherited from the solver under test.
fn enumerate(p: Position, h: [Hand; 4]) -> u8 {
    if p.left == 0 {
        return p.won[0] + p.won[p.spec.partner.unwrap().0 as usize];
    }
    let max = side(p, p.next);
    let mut value = if max { 0 } else { 2 };
    for c in p.legal(h[p.next as usize]).cards() {
        let (q, r) = after(p, h, c);
        let x = enumerate(q, r);
        value = if max { value.max(x) } else { value.min(x) };
    }
    value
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
        let mut shape = [u8::MAX; 729];
        let mut totals = Vec::with_capacity(SHAPES * WORDS * 3);
        let starts = [1, 2, 3].map(|partner| {
            let s = ContractSpec::from_bid(
                0,
                Some(partner),
                (ContractKind::VraagWithPartner, 8),
                Some(Suit::Hearts),
                0,
            )
            .unwrap();
            let mut won = [0; 4];
            won[if partner == 1 { 2 } else { 1 }] = 11;
            Position::new(s, won, &Trick::default())
        });
        for a in 0..=8 {
            for b in a..=8 {
                for c in b..=8 {
                    if a + b + c > 8 {
                        break;
                    }
                    shape[81 * a + 9 * b + c] = (totals.len() / (3 * WORDS)) as u8;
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
                        for mut pos in starts {
                            pos.spent = ((1 << 52) - 1) ^ h.iter().fold(0, |m, h| m | h.0);
                            totals.push(enumerate(pos, h));
                        }
                    }
                }
            }
        }
        assert_eq!(totals.len(), SHAPES * WORDS * 3);
        Self {
            word,
            shape,
            totals,
        }
    }

    pub(super) fn total(&self, k: [u64; 2], p: Position, team: u8) -> u8 {
        // Reuse the solver's relative ranks. Each suit has a high sentinel
        // followed by two bits per owner. The leader sits above the suits.
        let mut suits = [k[0], k[0] >> 28, k[1], k[1] >> 28].map(|x| (x & 0x0fff_ffff) as u32);
        suits.swap(0, p.spec.trump.unwrap() as usize);
        suits[1..].sort_unstable();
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
        let on_lead = team & (1 << p.next) != 0;
        let allies = if on_lead { team } else { 15 ^ team };
        let other = (allies ^ (1 << p.next)).trailing_zeros();
        let partner = (other + 3 - u32::from(p.next)) & 3;
        let i = self.shape[shape] as usize * WORDS + self.word[word as usize] as usize;
        let tricks = self.totals[3 * i + partner as usize];
        if on_lead {
            tricks
        } else {
            2 - tricks
        }
    }
}
