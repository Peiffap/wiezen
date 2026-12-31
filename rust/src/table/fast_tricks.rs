//! Offline two-sided trump search. Each cache belongs to one fixed deal.
//! Inspired by Haglund and Hein's DDS algorithm description.
use super::*;

#[path = "two_tricks.rs"]
mod endings;
#[cfg(test)]
#[path = "opening_bounds.rs"]
pub(super) mod opening;
use crate::ContractKind;
use pyo3::prelude::*;

#[derive(Clone, Copy, Default)]
struct Entry {
    key: [u64; 2],
    low: u8,
    high: u8,
    first: u8,
    live: u64,
    deps: u64,
}
struct Search {
    table: Vec<Entry>,
    // Either one word per subset or 64 tagged slots per suit, local to this layout.
    relative: Vec<u32>,
    trumps: u64,
    team: u8,
    nodes: u64,
    hits: u64,
    mode: u8,
    groups: u64,
    endings: Option<&'static endings::Table>,
    skips: u64,
    #[cfg(test)]
    trial: opening::Trial,
}
fn mask(s: usize) -> u64 {
    8191 << (s * 13)
}
impl Search {
    fn new(pos: Position) -> Self {
        Self::sized(pos, 17)
    }
    fn sized(pos: Position, bits: usize) -> Self {
        Self::allocate(pos, bits, false)
    }
    fn allocate(pos: Position, bits: usize, compact: bool) -> Self {
        assert!(matches!(
            pos.spec.kind,
            ContractKind::VraagWithPartner | ContractKind::VraagAlone
        ));
        Self {
            table: vec![
                Entry::default();
                1 << if pos.left <= 16 {
                    8
                } else if pos.left <= 24 {
                    12
                } else {
                    bits
                }
            ],
            relative: vec![0; if compact { 4 * 64 * 2 } else { 4 * 8192 }],
            trumps: mask(pos.spec.trump.unwrap() as usize),
            team: (1 << pos.spec.declarer.0) | pos.spec.partner.map_or(0, |p| 1 << p.0),
            nodes: 0,
            hits: 0,
            mode: 2,
            groups: 0,
            endings: None,
            skips: 0,
            #[cfg(test)]
            trial: opening::Trial::default(),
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
    fn cash(&self, h: [Hand; 4], live: u64, p: u8, goal: u8) -> Option<u64> {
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
                return Some(suit & (u64::MAX << top.trailing_zeros()));
            }
        }
        None
    }

    fn wins(&mut self, pos: Position, h: [Hand; 4], need: u8) -> Result<bool, String> {
        Ok(self.prove(pos, h, need)?.0)
    }

    // Only ranks needed by a proof must keep their relative order.
    // The returned mask includes every rank above each critical winner.
    fn prove(&mut self, pos: Position, h: [Hand; 4], need: u8) -> Result<(bool, u64), String> {
        #[cfg(test)]
        if self.trial.limit == Some(self.nodes) {
            return Err(opening::STOP.into());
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
            let key = self.key(live, h, pos.next);
            let mix =
                key[0].wrapping_mul(0x9e3779b97f4a7c15) ^ key[1].wrapping_mul(0xd6e8feb86659fd93);
            slot = (mix >> (64 - self.table.len().trailing_zeros())) as usize;
            entry = self.table[slot];
            if entry.key == key {
                self.hits += 1;
                // A relative-order hit on different physical ranks proves
                // the value, but its original dependency bits are unsafe.
                if entry.live != live {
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
            #[cfg(test)]
            if self.trial.cash && self.can_run(h, live, pos.next, goal) {
                // Be conservative about all dependencies, including discards.
                return Ok((ours, u64::MAX));
            }
            // Whichever hand has the highest trump can always win one.
            let trump = live & self.trumps;
            if trump != 0 && (need == 1 || need == left) {
                let top = 1u64 << (63 - trump.leading_zeros());
                let winner = (0..4).find(|&p| h[p].0 & top != 0).unwrap();
                if self.ours(winner as u8) && need == 1 {
                    return Ok((true, self.trumps & (u64::MAX << top.trailing_zeros())));
                }
                if !self.ours(winner as u8) && need == left {
                    return Ok((false, self.trumps & (u64::MAX << top.trailing_zeros())));
                }
            }
            // Existing cache hits and quick winners can carry a much
            // narrower rank dependency than the general table bound.
            if pos.left == 8 && pos.spec.partner.is_some() {
                if let Some(db) = self.endings {
                    let n = db.total(key, pos, self.team);
                    return Ok((n >= need, endings::dependencies(live)));
                }
            }
        }
        let hand = h[pos.next as usize];
        let legal = pos.legal(hand);
        let choices = if self.mode == 0 {
            legal
        } else {
            Ranks::default().choices(legal, pos.spent)
        };
        self.groups += u64::from((legal.0 ^ choices.0).count_ones());
        #[cfg(test)]
        let slot_hint = self
            .trial
            .hints
            .as_ref()
            .map(|_| opening::slot(pos, legal, need));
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
            #[cfg(test)]
            let score = if slot_hint.is_some_and(|k| self.trial.hints.as_ref().unwrap()[k] == i) {
                score + 512
            } else {
                score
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
                self.skips += 1;
                continue;
            }
            let (next, hands) = after(pos, h, Card::from_index(i));
            let got = next.left.is_multiple_of(4) && self.ours(next.next);
            let (answer, mut proof) = self.prove(next, hands, need - u8::from(got))?;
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
                #[cfg(test)]
                if let Some(k) = slot_hint {
                    self.trial.hints.as_mut().unwrap()[k] = i;
                }
                entry.first = i;
                break;
            }
            // Swapping this low card with another below every contested
            // winner leaves every trick winner in this proof unchanged.
            if self.mode >= 2 && proof & (1 << i) == 0 {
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
// Keep a single table across the root actions on this layout. A partial
// trick is still in play, including when the candidate completes it.
pub(super) fn values(pos: Position, h: [Hand; 4], cards: &[Card]) -> Result<[i32; 6], String> {
    // Only the four-trick solver benchmark showed a reliable gain. Never
    // build the table inside a decision or alter longer bidding searches.
    action_values(pos, h, cards, root_table(pos), false)
}

pub(super) fn prepare_endings() {
    endings::DB.get_or_init(endings::Table::build);
}

fn root_table(pos: Position) -> Option<&'static endings::Table> {
    if pos.left.div_ceil(4) == 4 {
        endings::DB.get()
    } else {
        None
    }
}

#[cfg(test)]
fn values_with(
    pos: Position,
    h: [Hand; 4],
    cards: &[Card],
    db: Option<&'static endings::Table>,
) -> Result<[i32; 6], String> {
    action_values(pos, h, cards, db, false)
}

pub(super) fn clock_values<const N: usize>(
    pos: Position,
    h: [Hand; 4],
    cards: &[Card],
    compact: bool,
) -> Result<[i32; N], String> {
    let db = root_table(pos);
    action_values(pos, h, cards, db, compact)
}

fn action_values<const N: usize>(
    pos: Position,
    h: [Hand; 4],
    cards: &[Card],
    db: Option<&'static endings::Table>,
    compact: bool,
) -> Result<[i32; N], String> {
    assert!(cards.len() <= N);
    let mut solver = Search::allocate(pos, 17, compact);
    solver.endings = db;
    let mut scores = [0; N];
    for (v, &c) in scores.iter_mut().zip(cards) {
        let (next, hands) = after(pos, h, c);
        let won: u8 = (0..4)
            .filter(|&p| solver.ours(p))
            .map(|p| next.won[p as usize])
            .sum();
        let goal = 8u8.saturating_sub(won).clamp(1, next.left.div_ceil(4));
        let can = solver.wins(next, hands, goal)?;
        let tricks = solver.count(next, hands, goal, can)?;
        let points = crate::contract_utility_value(pos.spec.kind, 8, won + tricks, 0)?;
        *v = if solver.ours(pos.next) {
            points
        } else {
            -points
        };
    }
    Ok(scores)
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
        if k == 5 {
            for mode in 0..=1 {
                let t = Instant::now();
                let mut control = Search::new(pos);
                control.mode = mode;
                let yes = control.wins(pos, g.hands, goal)?;
                assert_eq!(control.count(pos, g.hands, goal, yes)?, exact);
                println!(
                    "control {n} {mode} {} {} {}",
                    t.elapsed().as_micros(),
                    control.nodes,
                    control.groups
                );
            }
        }
        println!("saved {n} {k} {} {}", table.groups, table.skips);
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

#[test]
fn contraction_preserves_the_physical_result() {
    let mut skipped = 0;
    let mut contracted = 0;
    let mut n = 0;
    for seed in 0xebd4_0000_0000_0000..=u64::MAX {
        let mut g = Game::deal(seed);
        if !g.legal().contains(&53) {
            continue;
        }
        g.step(53).unwrap();
        for p in 0..3 {
            g.step(if p == n % 3 { 54 } else { 52 }).unwrap();
        }
        let mut rng = StdRng::seed_from_u64(seed ^ 0xb271_3421);
        let depth = 3 + n % 4;
        while g.records.len() < 52 - 4 * depth {
            let card = *crate::seeded::pick(&g.legal(), &mut rng).unwrap();
            g.step(card).unwrap();
        }
        let pos = g.position();
        let mut plain = Search::new(pos);
        plain.mode = 0;
        let mut grouped = Search::new(pos);
        // Probe every threshold, including both sides of the actual result.
        for target in 1..=depth as u8 {
            assert_eq!(
                plain.wins(pos, g.hands, target).unwrap(),
                grouped.wins(pos, g.hands, target).unwrap(),
                "deal {n}, target {target}"
            );
        }
        skipped += grouped.skips;
        contracted += grouped.groups;
        n += 1;
        if n == 1024 {
            break;
        }
    }
    assert!(contracted > 0 && skipped > 0);
}
