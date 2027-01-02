//! Perfect-information continuations, one search cache per public decision. Adapted from
//! ce6e648 fast_tricks, retaining rank contraction and partition proofs.
use crate::{
    budget,
    search::{Position, Ranks},
    Card, ContractKind, Hand,
};
pub(crate) mod auction_price;
mod endings;
mod independent;
pub(in super::super) mod opening_values;
mod packed;
pub(super) const NODE_CAP: &str = "solver node ceiling";
fn table_slot(key: [u64; 2], n: usize) -> usize {
    let mix = key[0].wrapping_mul(0x9e3779b97f4a7c15) ^ key[1].wrapping_mul(0xd6e8feb86659fd93);
    (mix >> (64 - n.trailing_zeros())) as usize
}

#[cfg(test)]
fn side(pos: Position, seat: u8) -> bool {
    pos.spec.declarer.0 == seat || pos.spec.partner.is_some_and(|p| p.0 == seat)
}

fn after(mut pos: Position, mut hands: [Hand; 4], card: Card) -> (Position, [Hand; 4]) {
    assert!(hands[pos.next as usize].remove(card));
    pos.play(card);
    (pos, hands)
}

#[derive(Clone, Copy, Default)]
struct Entry {
    key: [u64; 2],
    low: u8,
    high: u8,
    first: u8,
    live: u64,
    deps: u64,
}
pub(super) struct Search {
    table: Vec<Entry>,
    // Either one word per subset or 64 tagged slots per suit, local to this layout.
    relative: Vec<u32>,
    packed: Option<packed::Owners>,
    cash_across_suits: bool,
    opening_bounds: bool,
    trumps: u64,
    team: u8,
    nodes: u64,
    node_cap: u64,
    hits: u64,
    lookups: u64,
    sorted_to: u8,
    single: bool,
    exact: Vec<independent::Outcome>,
    endings: Option<&'static endings::Table>,
}
fn mask(s: usize) -> u64 {
    8191 << (s * 13)
}
impl Search {
    fn allocate(pos: Position, bits: usize, compact: bool) -> Self {
        let independent = pos.spec.kind.independent();
        let size = 1
            << if pos.left <= 16 {
                8
            } else if pos.left <= 24 {
                12
            } else {
                bits
            };
        Self {
            table: vec![Entry::default(); if independent { 0 } else { size }],
            exact: vec![independent::Outcome::default(); if independent { size } else { 0 }],
            single: pos.spec.independent.iter().filter(|&&b| b).count() == 1,
            lookups: 0,
            sorted_to: 0,
            relative: vec![0; if compact { 4 * 64 * 2 } else { 4 * 8192 }],
            packed: None,
            cash_across_suits: false,
            opening_bounds: false,
            trumps: pos.spec.trump.map_or(0, |t| mask(t as usize)),
            team: (1 << pos.spec.declarer.0) | pos.spec.partner.map_or(0, |p| 1 << p.0),
            nodes: 0,
            node_cap: u64::MAX,
            hits: 0,
            endings: None,
        }
    }
    fn ours(&self, p: u8) -> bool {
        self.team & (1 << p) != 0
    }

    // Two bits per remaining owner and a sentinel for suit length. Holes
    // left by played cards have no bearing on the future ordering.
    fn key(&mut self, live: u64, h: [Hand; 4], p: u8) -> [u64; 2] {
        let mut k = [u64::from(p) << 60, 0];
        for s in 0..4 {
            let mut cards = live & mask(s);
            let bits = (cards >> (s * 13)) as usize;
            let (slot, mut rel) = if self.relative.len() == 4 * 8192 {
                let i = s * 8192 + bits;
                (i, self.relative[i])
            } else {
                // A collision evicts an entry. Always verify all 13 bits.
                // Empty masks are valid, so offset the tag by one.
                let i = 2 * (s * 64 + ((bits ^ (bits >> 6) ^ (bits >> 12)) & 63));
                let tag = bits as u32 + 1;
                let hit = self.relative[i] == tag;
                self.relative[i] = tag;
                (i + 1, if hit { self.relative[i + 1] } else { 0 })
            };
            if rel == 0 {
                if let Some(owners) = &self.packed {
                    rel = owners.relative(s, bits);
                } else {
                    rel = 1;
                    while cards != 0 {
                        let bit = cards.isolate_lowest_one();
                        cards ^= bit;
                        let owner = if h[0].0 & bit != 0 {
                            0
                        } else if h[1].0 & bit != 0 {
                            1
                        } else if h[2].0 & bit != 0 {
                            2
                        } else {
                            3
                        };
                        rel = (rel << 2) | owner;
                    }
                }
                self.relative[slot] = rel;
            }
            k[s / 2] |= u64::from(rel) << ((s % 2) * 28);
        }
        k
    }
    // Sort only complete tricks. Keep trump distinct and retain every
    // suit's full relative owner sequence, including equal-length suits.
    fn sorted(&self, k: [u64; 2], p: Position) -> [u64; 2] {
        if p.left > self.sorted_to * 4 || p.left <= 8 {
            return k;
        }
        let [a, b, c, d] = endings::canonical(k, p).map(u64::from);
        [a | (b << 28) | (u64::from(p.next) << 60), c | (d << 28)]
    }

    // A leader can cash consecutive top cards of a single suit. Stop
    // before any other hand could ruff, even the leader's partner.
    // When the leader holds all live trumps, winners can also be
    // cashed across suits without giving the lead away.
    fn cash(&self, h: [Hand; 4], live: u64, p: u8, goal: u8) -> Option<u64> {
        let hand = h[p as usize].0;
        let combine = self.cash_across_suits && live & self.trumps & !hand == 0;
        let mut combined = 0;
        for s in 0..4 {
            let suit = mask(s);
            let lead = hand & suit;
            let other = (live & suit) & !lead;
            let top = lead & !((1u64 << (64 - other.leading_zeros())) - 1);
            let winners = top.count_ones();
            combined += winners;
            if winners < u32::from(goal) {
                continue;
            }
            if suit == self.trumps
                || h.iter()
                    .all(|x| x.0 & self.trumps == 0 || (x.0 & suit).count_ones() >= u32::from(goal))
            {
                return Some(suit & (u64::MAX << top.trailing_zeros()));
            }
        }
        (combine && combined >= u32::from(goal)).then_some(u64::MAX)
    }

    fn winners(&self, pos: Position, ours: bool) -> u64 {
        match pos.current_winner() {
            None => 0,
            Some(w) if self.ours(w.player.0) == ours => u64::MAX,
            Some(w) => {
                let suit = mask(w.card.suit as usize);
                (suit & (!1u64 << w.card.index())) | (self.trumps & !suit)
            }
        }
    }

    fn wins(&mut self, pos: Position, h: [Hand; 4], need: u8) -> Result<bool, String> {
        Ok(self.prove(pos, h, need)?.0)
    }

    // Only ranks needed by a proof must keep their relative order.
    // The returned mask includes every rank above each critical winner.
    fn prove(&mut self, pos: Position, h: [Hand; 4], need: u8) -> Result<(bool, u64), String> {
        if self.nodes == self.node_cap {
            return Err(NODE_CAP.into());
        }
        self.nodes += 1;
        if self.nodes.is_multiple_of(512) {
            budget::check_time()?;
        }
        if need == 0 {
            return Ok((true, 0));
        }
        let left = pos.left.div_ceil(4);
        if need > left {
            return Ok((false, 0));
        }
        let ours = self.ours(pos.next);
        let boundary = pos.left.is_multiple_of(4);
        let live = ((1u64 << 52) - 1) & !pos.spent;
        let mut slot = 0;
        let mut entry = Entry::default();
        if boundary {
            if left == 1 {
                // All four plays are forced. Only the winning suit can
                // depend on relative ranks, even when someone must ruff.
                let trump = live & self.trumps;
                let suit = if trump == 0 {
                    mask(h[pos.next as usize].0.trailing_zeros() as usize / 13)
                } else {
                    self.trumps
                };
                let contest = live & suit;
                let top = contest.isolate_highest_one();
                let winner = h.iter().position(|hand| hand.0 & top != 0).unwrap();
                let deps = if contest == top {
                    0
                } else {
                    suit & top.wrapping_neg()
                };
                return Ok((self.ours(winner as u8), deps));
            }
            let raw = self.key(live, h, pos.next);
            let key = self.sorted(raw, pos);
            slot = table_slot(key, self.table.len());
            entry = self.table[slot];
            if entry.key == key {
                self.hits += 1;
                // A relative-order hit on different physical ranks proves
                // the value, but its original dependency bits are unsafe.
                if entry.live != live || (pos.left > 8 && pos.left <= 4 * self.sorted_to) {
                    entry.deps = u64::MAX;
                }
                if entry.low >= need {
                    return Ok((true, entry.deps));
                }
                if entry.high < need {
                    return Ok((false, entry.deps));
                }
            } else {
                entry = Entry {
                    key,
                    low: 0,
                    high: left,
                    first: 99,
                    live,
                    deps: 0,
                };
            }
            let goal = if ours { need } else { left + 1 - need };
            if let Some(mask) = self.cash(h, live, pos.next, goal) {
                return Ok((ours, mask));
            }
            // Whichever hand has the highest trump can always win one.
            let trump = live & self.trumps;
            if trump != 0 && (self.opening_bounds || need == 1 || need == left) {
                let top = 1u64 << (63 - trump.leading_zeros());
                let winner = (0..4).find(|&p| h[p].0 & top != 0).unwrap();
                if self.opening_bounds {
                    // These top trumps have to be played on separate
                    // tricks by their owner and cannot ever be beaten.
                    let outside = trump & !h[winner].0;
                    let sequence = if outside == 0 {
                        trump
                    } else {
                        trump & (u64::MAX << (64 - outside.leading_zeros()))
                    };
                    let guaranteed = sequence.count_ones() as u8;
                    let own = self.ours(winner as u8);
                    if (own && guaranteed >= need) || (!own && guaranteed > left - need) {
                        let deps = self.trumps & (u64::MAX << sequence.trailing_zeros());
                        return Ok((own, deps));
                    }
                }
                if self.ours(winner as u8) && need == 1 {
                    return Ok((true, self.trumps & (u64::MAX << top.trailing_zeros())));
                }
                if !self.ours(winner as u8) && need == left {
                    return Ok((false, self.trumps & (u64::MAX << top.trailing_zeros())));
                }
            }
            // Existing cache hits and quick winners can carry a much
            // narrower rank dependency than the general table bound.
            if pos.left == 8 {
                if let Some(db) = self.endings {
                    self.lookups += 1;
                    let n = db.total(key, pos, self.team);
                    return Ok((n >= need, endings::dependencies(live)));
                }
            }
        }
        let hand = h[pos.next as usize];
        let legal = pos.legal(hand);
        let choices = Ranks::default().choices(legal, pos.spent);
        // Order every reply using the same current winner. No need to
        // advance and discard a full Position for every legal card.
        let winning = self.winners(pos, ours);
        let mut ordered = [(0i16, 0u8); 13];
        let mut n = 0;
        for card in choices.cards() {
            let i = card.index();
            let rank = (i % 13) as i16;
            let cost = rank + if self.trumps & (1 << i) != 0 { 14 } else { 0 };
            let score = if boundary {
                let suit = mask(card.suit as usize);
                let top = ((live & suit) >> (i + 1)) == 0;
                i16::from(entry.first == i) * 256 + i16::from(top) * 64 + rank
            } else {
                i16::from(winning & (1u64 << i) != 0) * 48 - cost
            };
            let mut j = n;
            while j > 0 && ordered[j - 1].0 < score {
                ordered[j] = ordered[j - 1];
                j -= 1;
            }
            ordered[j] = (score, i);
            n += 1;
        }
        let mut result = !ours;
        let mut deps = 0;
        let mut skip = 0u64;
        for &(_, i) in &ordered[..n] {
            if skip & (1 << i) != 0 {
                continue;
            }
            let (next, hands) = after(pos, h, Card::from_index(i));
            let got = next.left.is_multiple_of(4) && self.ours(next.next);
            let remaining = need - u8::from(got);
            let (answer, mut proof) = if remaining == 0 || remaining > next.left.div_ceil(4) {
                (remaining == 0, 0)
            } else {
                self.prove(next, hands, remaining)?
            };
            if next.left.is_multiple_of(4) {
                proof |= pos.contest(Card::from_index(i), next.next, next.spent);
            }
            let suit = mask((i / 13) as usize);
            let above = suit & (u64::MAX << i);
            // The chosen card is the bottom of its run. A higher member
            // used later in the proof pins the whole contracted run.
            let outside = live & above & !hand.0;
            let run = above & hand.0 & (outside.isolate_lowest_one().wrapping_sub(1));
            if proof & run != 0 {
                proof |= above;
            }
            if answer == ours {
                deps = proof;
                result = ours;
                entry.first = i;
                break;
            }
            // Swapping this low card with another below every contested
            // winner leaves every trick winner in this proof unchanged.
            if proof & (1 << i) == 0 {
                skip |= suit & !proof;
            }
            deps |= proof;
        }
        if boundary {
            if result {
                entry.low = entry.low.max(need)
            } else {
                entry.high = entry.high.min(need - 1)
            }
            entry.deps |= deps;
            self.table[slot] = entry;
        }
        Ok((result, deps))
    }
}

impl Search {
    fn count(&mut self, pos: Position, h: [Hand; 4], goal: u8, can: bool) -> Result<u8, String> {
        let mut n = goal;
        if can {
            while n < pos.left.div_ceil(4) && self.wins(pos, h, n + 1)? {
                n += 1;
            }
        } else {
            n -= 1;
            while n > 0 && !self.wins(pos, h, n)? {
                n -= 1;
            }
        }
        Ok(n)
    }
}

pub(super) fn prepare() {
    endings::DB.get_or_init(endings::Table::build);
}
impl Search {
    pub(super) fn new(p: Position) -> Self {
        Self::configured(p, if p.left.div_ceil(4) == 4 { 2 } else { 0 })
    }
    pub(super) fn configured(p: Position, depth: u8) -> Self {
        let mut s = Self::allocate(p, if depth == 2 { 12 } else { 17 }, p.left <= 20);
        assert!(matches!(depth, 0 | 2 | 3));
        s.sorted_to = depth;
        if depth >= 2 {
            s.endings = endings::DB.get();
        }
        s
    }
    // A cached result is a bound on remaining tricks keyed by complete
    // relative owners and leader. Trump/team never change within a decision.
    // The rank encoding scratchpad, unlike the table, depends on the draw.
    fn reset_layout(&mut self, hands: [Hand; 4]) {
        self.relative.fill(0);
        if self.packed.is_some() {
            self.packed = packed::Owners::new(hands);
        }
    }

    pub(super) fn values(
        &mut self,
        p: Position,
        h: [Hand; 4],
        cards: &[Card],
    ) -> Result<[i32; 13], String> {
        self.reset_layout(h);
        let mut out = [0; 13];
        for (i, &c) in cards.iter().enumerate() {
            let (q, hands) = after(p, h, c);
            out[i] = self.solve(q, hands)?[p.next as usize];
        }
        Ok(out)
    }

    pub(super) fn at_opening(p: Position, optimized: bool) -> Self {
        let mut s = Self::configured(p, 2);
        s.opening_bounds = optimized;
        s
    }

    pub(super) fn tried_nodes(&self) -> u64 {
        self.nodes
    }

    pub(super) fn limit_next(&mut self, nodes: u64) {
        self.node_cap = self.nodes.saturating_add(nodes);
    }

    pub(super) fn continuation(&mut self, p: Position, h: [Hand; 4]) -> Result<[i32; 4], String> {
        self.reset_layout(h);
        self.solve(p, h)
    }
    fn solve(&mut self, q: Position, hands: [Hand; 4]) -> Result<[i32; 4], String> {
        if q.settled() {
            return q.spec.scores(q.won);
        }
        if q.spec.kind.independent() {
            return self.independent(q, hands);
        }
        let won: u8 = (0..4)
            .filter(|&j| self.ours(j))
            .map(|j| q.won[j as usize])
            .sum();
        let goal = q
            .spec
            .target
            .saturating_sub(won)
            .clamp(1, q.left.div_ceil(4));
        let can = self.wins(q, hands, goal)?;
        let n = if matches!(
            q.spec.kind,
            ContractKind::Solo | ContractKind::SoloSlim | ContractKind::Abondance
        ) {
            if can {
                goal
            } else {
                goal - 1
            }
        } else {
            self.count(q, hands, goal, can)?
        };
        // For a monotone contract only the combined count matters.
        // Allocate any remaining defensive tricks to one opponent.
        let mut total = q.won;
        total[q.spec.declarer.0 as usize] += n;
        let defender = (!self.team).trailing_zeros() as usize;
        total[defender] += q.left.div_ceil(4) - n;
        q.spec.scores(total)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::table::positions::replay;
    use rand::{rngs::StdRng, SeedableRng};

    // No contraction, table, rank masks, cutoffs or reuse.
    fn brute(p: Position, h: [Hand; 4], actor: u8) -> i32 {
        if p.left == 0 {
            return p.spec.scores(p.won).unwrap()[actor as usize];
        }
        let vals = p.legal(h[p.next as usize]).cards().map(|c| {
            let (q, x) = after(p, h, c);
            brute(q, x, actor)
        });
        if side(p, p.next) == side(p, actor) {
            vals.max().unwrap()
        } else {
            vals.min().unwrap()
        }
    }

    #[test]
    fn repeated_layouts_and_partial_tricks() {
        prepare();
        let mut rng = StdRng::seed_from_u64(72);
        for seed in 0..10 {
            let Ok(mut g) = replay(seed, &[53, 54, 52, 52]) else {
                continue;
            };
            while g.records.len() < 36 {
                g.step(g.legal()[0]).unwrap();
            }
            for i in 0..12 {
                let p = g.position();
                let mut s = Search::new(p);
                s.packed = packed::Owners::new(g.hands);
                let mut choices = vec![];
                let bank = g.private_draws().unwrap();
                for _ in 0..8 {
                    let h = bank.draw(&mut rng).unwrap();
                    let cards: Vec<_> = p.legal(h[p.next as usize]).cards().collect();
                    if !p.left.is_multiple_of(4) {
                        let ours = s.ours(p.next);
                        let wins = s.winners(p, ours);
                        for &card in &cards {
                            let (q, _) = after(p, h, card);
                            let winner = q.current_winner().map_or(q.next, |w| w.player.0);
                            assert_eq!(wins & (1u64 << card.index()) != 0, s.ours(winner) == ours);
                        }
                    }
                    let values = s.values(p, h, &cards).unwrap();
                    let mut fresh = Search::new(p);
                    fresh.endings = None;
                    assert_eq!(values, fresh.values(p, h, &cards).unwrap());
                    if i >= 4 {
                        for (&c, &v) in cards.iter().zip(values.iter()) {
                            let (q, x) = after(p, h, c);
                            assert_eq!(v, brute(q, x, p.next));
                        }
                    }
                    choices.push((h, cards, values));
                }
                for (h, cards, values) in choices.into_iter().rev() {
                    assert_eq!(s.values(p, h, &cards).unwrap(), values);
                }
                g.step(g.legal()[0]).unwrap();
            }
        }
    }
}

mod verify;

#[cfg(test)]
mod terminal_speed;

#[cfg(test)]
mod terminal_ranking;
