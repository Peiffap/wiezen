//! Offline two-sided trump search. Each cache belongs to one fixed deal.
//! Inspired by Haglund and Hein's DDS algorithm description.
use super::*;
use crate::ContractKind;
use pyo3::prelude::*;

#[derive(Clone, Copy, Default)]
struct Entry {
    key: [u64; 2],
    low: u8,
    high: u8,
    first: u8,
}
struct Search {
    table: Vec<Entry>,
    // At most 8192 rank subsets per suit, computed lazily on this deal.
    relative: Vec<u32>,
    trumps: u64,
    team: u8,
    nodes: u64,
    hits: u64,
}
fn mask(s: usize) -> u64 {
    8191 << (s * 13)
}
impl Search {
    fn new(pos: Position) -> Self {
        assert_eq!(pos.spec.kind, ContractKind::VraagWithPartner);
        Self {
            table: vec![
                Entry::default();
                1 << if pos.left <= 16 {
                    8
                } else if pos.left <= 24 {
                    12
                } else {
                    17
                }
            ],
            relative: vec![0; 4 * 8192],
            trumps: mask(pos.spec.trump.unwrap() as usize),
            team: (1 << pos.spec.declarer.0) | (1 << pos.spec.partner.unwrap().0),
            nodes: 0,
            hits: 0,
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
            let slot = s * 8192 + (cards >> (s * 13)) as usize;
            let mut rel = self.relative[slot];
            if rel == 0 {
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
                self.relative[slot] = rel;
            }
            k[s / 2] |= u64::from(rel) << ((s % 2) * 28);
        }
        k
    }
    // A leader can cash consecutive top cards of a single suit. Stop
    // before ANY other hand could ruff, even the leader's partner.
    fn cash(&self, h: [Hand; 4], live: u64, p: u8, goal: u8) -> bool {
        for s in 0..4 {
            let suit = mask(s);
            let lead = h[p as usize].0 & suit;
            let other = (live & suit) & !lead;
            let top = lead & !((1u64 << (64 - other.leading_zeros())) - 1);
            if top.count_ones() < u32::from(goal) {
                continue;
            }
            if suit == self.trumps
                || h.iter()
                    .all(|x| x.0 & self.trumps == 0 || (x.0 & suit).count_ones() >= u32::from(goal))
            {
                return true;
            }
        }
        false
    }

    fn wins(&mut self, pos: Position, h: [Hand; 4], need: u8) -> Result<bool, String> {
        self.nodes += 1;
        if self.nodes.is_multiple_of(512) {
            budget::check_time()?;
        }
        if need == 0 {
            return Ok(true);
        }
        let left = pos.left.div_ceil(4);
        if need > left {
            return Ok(false);
        }
        let ours = self.ours(pos.next);
        let boundary = pos.left.is_multiple_of(4);
        let live = ((1u64 << 52) - 1) & !pos.spent;
        let mut slot = 0;
        let mut entry = Entry::default();
        if boundary {
            let key = self.key(live, h, pos.next);
            let mix =
                key[0].wrapping_mul(0x9e3779b97f4a7c15) ^ key[1].wrapping_mul(0xd6e8feb86659fd93);
            slot = (mix >> (64 - self.table.len().trailing_zeros())) as usize;
            entry = self.table[slot];
            if entry.key == key {
                self.hits += 1;
                if entry.low >= need {
                    return Ok(true);
                }
                if entry.high < need {
                    return Ok(false);
                }
            } else {
                entry = Entry {
                    key,
                    low: 0,
                    high: left,
                    first: 99,
                };
            }
            let goal = if ours { need } else { left + 1 - need };
            if self.cash(h, live, pos.next, goal) {
                return Ok(ours);
            }
            // Whichever hand has the highest trump can always win one.
            let trump = live & self.trumps;
            if trump != 0 && (need == 1 || need == left) {
                let top = 1u64 << (63 - trump.leading_zeros());
                let winner = (0..4).find(|&p| h[p].0 & top != 0).unwrap();
                if self.ours(winner as u8) && need == 1 {
                    return Ok(true);
                }
                if !self.ours(winner as u8) && need == left {
                    return Ok(false);
                }
            }
        }
        let hand = h[pos.next as usize];
        let choices = Ranks::default().choices(pos.legal(hand), pos.spent);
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
                let mut next = pos;
                next.play(card);
                let winning = self.ours(next.current_winner()) == ours;
                i16::from(winning) * 48 - cost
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
        for &(_, i) in &ordered[..n] {
            let (next, hands) = after(pos, h, Card::from_index(i));
            let got = next.left.is_multiple_of(4) && self.ours(next.next);
            if self.wins(next, hands, need - u8::from(got))? == ours {
                result = ours;
                entry.first = i;
                break;
            }
        }
        if boundary {
            if result {
                entry.low = entry.low.max(need)
            } else {
                entry.high = entry.high.min(need - 1)
            }
            self.table[slot] = entry;
        }
        Ok(result)
    }
}

impl Search {
    fn count(&mut self, pos: Position, h: [Hand; 4], goal: u8, can: bool) -> Result<u8, String> {
        let mut n = goal;
        if can {
            while n < pos.left / 4 && self.wins(pos, h, n + 1)? {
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
fn check(mut g: Game, n: usize) -> Result<(), String> {
    let mut rng = StdRng::seed_from_u64(0xfaf030 + n as u64);
    while g.records.len() < 28 {
        let id = if let [only] = g.legal().as_slice() {
            *only
        } else {
            choose(&g, true, &mut rng)?
        };
        g.step(id)?;
    }
    for k in (3..=6).rev() {
        let pos = g.position();
        let start = Instant::now();
        let mut base = Solver::new(pos)?;
        base.actor = pos.spec.declarer.0;
        let expected = base.value(pos, g.hands, i32::MIN, i32::MAX)?;
        let us = start.elapsed().as_micros();
        let t = Instant::now();
        let mut table = Search::new(pos);
        let goal = k / 2;
        let can = table.wins(pos, g.hands, goal)?;
        let exact = table.count(pos, g.hands, goal, can)?;
        let fast = t.elapsed().as_micros();
        let won: u8 = (0..4)
            .filter(|&p| table.ours(p))
            .map(|p| pos.won[p as usize])
            .sum();
        let score = crate::contract_utility_value(pos.spec.kind, 8, won + exact, 0)?;
        assert_eq!(expected, score, "deal {n} depth {k}");
        println!(
            "parity {n} {k} {us} {fast} {} {} {exact}",
            base.nodes, table.nodes
        );
        for _ in 0..4 {
            g.step(g.legal()[0])?;
        }
    }
    Ok(())
}
fn run() -> Result<(), String> {
    let mut n = 0;
    for seed in 0xebd3_0000_0000_0000..=u64::MAX {
        let mut g = Game::deal(seed);
        if !g.legal().contains(&53) {
            continue;
        }
        g.step(53)?;
        for p in 0..3 {
            g.step(if p == n % 3 { 54 } else { 52 })?;
        }
        check(g.clone(), n)?;
        let pos = g.position();
        let t = Instant::now();
        let clock = Plan::timed(t, 250, 0).budget();
        let mut table = Search::new(pos);
        let can = clock.run(|| table.wins(pos, g.hands, 8))?;
        let first = t.elapsed().as_micros();
        let total = if let Some(ok) = can {
            clock.run(|| table.count(pos, g.hands, 8, ok))?
        } else {
            None
        };
        println!(
            "fast {n} {} {first} {} {} {} {}",
            can.map(u8::from).unwrap_or(99),
            total.unwrap_or(99),
            t.elapsed().as_micros(),
            table.nodes,
            table.hits
        );
        n += 1;
        if n == 48 {
            break;
        }
    }
    Ok(())
}
#[pyfunction]
pub(in crate::table) fn fast_tricks() -> PyResult<()> {
    run().map_err(pyo3::exceptions::PyValueError::new_err)
}
