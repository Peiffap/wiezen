//! A private player's search over possible continuations. Edges represent
//! observed plays, so different hidden deals can share the same public path.
//! Only actions legal in the current actor's hand participate in selection.
use super::search::{check_time, Position};
use super::*;
use std::cell::Cell;

// A private tree has at most 13 forced alternatives per draw, each with
// at most 52 edges. A particular branch can occur only once per draw.
// Auction trees evaluate a single contract once per draw.
const _: () = assert!(13 * budget::MAX_EFFORT * 52 <= u16::MAX as usize);
const _: () = assert!(budget::MAX_EFFORT <= u8::MAX as usize);

#[derive(Default, Clone, Copy)]
struct Edge {
    // Index zero is the tree root and the empty link.
    card: u8,
    child: u16,
    sibling: u16,
    visits: u16,
    total: f64,
    available: u8,
}

// A worker can run thousands of short private searches. Recycle the
// largest empty edge buffer on that worker. Concurrent or nested trees
// still own distinct vectors. No grouping mask or observation is shared.
thread_local! {
    static SPARE: Cell<Vec<Edge>> = const { Cell::new(Vec::new()) };
}

pub(super) struct Tree {
    edges: Vec<Edge>,
    // Zero disables grouping. Public cards are never interchangeable.
    mergeable: u64,
}

impl Default for Tree {
    fn default() -> Self {
        Self::new(false, 0)
    }
}

impl Drop for Tree {
    fn drop(&mut self) {
        if self.edges.capacity() == 0 {
            return;
        }
        self.edges.clear();
        let _ = SPARE.try_with(|slot| {
            let mut spare = slot.take();
            if self.edges.capacity() > spare.capacity() {
                std::mem::swap(&mut self.edges, &mut spare);
            }
            slot.set(spare);
        });
    }
}

// A root action is evaluated on at most 32 private draws. Larger
// availability counts (including tests) use the identical formula.
fn exploration(available: usize, visits: usize) -> f64 {
    fn bonus(a: usize, n: usize) -> f64 {
        (2.0 * (a as f64).ln() / n as f64).sqrt()
    }
    const N: usize = 33;
    static TABLE: std::sync::OnceLock<[[f64; N]; N]> = std::sync::OnceLock::new();
    if available >= N {
        return bonus(available, visits);
    }
    TABLE
        .get_or_init(|| std::array::from_fn(|a| std::array::from_fn(|n| bonus(a.max(1), n.max(1)))))
        [available][visits]
}

/// Normalize a single settlement for the four acting seats.
fn utilities(pos: Position) -> Result<[f64; 4], String> {
    let spec = pos.spec;
    if spec.kind.independent() {
        let changes = spec.scores(pos.won)?;
        let unit = contract_utility_value(spec.kind, spec.target, 0, 0)?.abs() as f64;
        let players = spec.independent.iter().filter(|v| **v).count() as f64;
        return Ok(std::array::from_fn(|seat| {
            let scale = unit * (players + if spec.independent[seat] { 2. } else { 0. });
            f64::from(changes[seat]) / scale
        }));
    }
    // Declarer and each opponent have the same normalized magnitude,
    // including the threefold single-declarer stake.
    let d = spec.declarer.0;
    let points = score_for_seat(pos.won, spec, d)?;
    let value = match spec.kind {
        ContractKind::VraagAlone => points / 60.,
        ContractKind::VraagWithPartner => points / 20.,
        ContractKind::Troel => points / 28.,
        ContractKind::Troela => points / 24.,
        _ => points.signum(),
    };
    let mut scores = [-value; 4];
    scores[d as usize] = value;
    if let Some(partner) = spec.partner {
        scores[partner.0 as usize] = value;
    }
    Ok(scores)
}

impl Hand {
    /// Keep the lowest card of each strictly consecutive, private run.
    /// Mask the deuces so the previous suit's ace never crosses a boundary.
    pub(super) fn representatives(self, mergeable: u64) -> Self {
        const DEUCES: u64 = 1 | (1 << 13) | (1 << 26) | (1 << 39);
        let private = self.0 & mergeable;
        Self(self.0 & !(private & (private << 1) & !DEUCES))
    }
}

/// Return the zero-based card index at position `skip` in a nonempty mask.
#[inline]
fn nth_card(mut mask: u64, skip: usize) -> u8 {
    debug_assert!(skip < mask.count_ones() as usize);
    #[cfg(target_arch = "x86_64")]
    if std::is_x86_feature_detected!("bmi2") {
        // SAFETY: the CPU check above guarantees BMI2. Depositing one bit
        // selects exactly the same set bit as clearing the lower ones.
        let bit = unsafe { std::arch::x86_64::_pdep_u64(1 << skip, mask) };
        return bit.trailing_zeros() as u8;
    }
    for _ in 0..skip {
        mask &= mask - 1;
    }
    mask.trailing_zeros() as u8
}

impl Tree {
    pub(super) fn new(contract_ranks: bool, public: u64) -> Self {
        Self {
            edges: SPARE.with(Cell::take),
            mergeable: if contract_ranks { !public } else { 0 },
        }
    }

    pub(super) fn choices(&self, legal: Hand) -> Hand {
        legal.representatives(self.mergeable)
    }

    /// Retain the allocation, never the observations of another player.
    pub(super) fn reset(&mut self) {
        self.edges.clear();
    }

    /// UCT with availability counts. A card absent in a sampled holding
    /// should not earn an exploration bonus on that visit. Expand unvisited
    /// actions in a cyclic order so the first branch isn't always a low card.
    fn select(&mut self, parent: usize, legal: Hand, phase: usize) -> usize {
        let mut i = self.edges[parent].child as usize;
        let mut unseen = legal.0;
        let mut best = 0;
        let mut explored = 0u16;
        let mut high = f64::NEG_INFINITY;
        while i != 0 {
            let edge = &mut self.edges[i];
            let bit = 1u64 << edge.card;
            if legal.0 & bit != 0 {
                explored += 1;
                unseen &= !bit;
                edge.available = edge.available.checked_add(1).expect("private draw bound");
                // The path still needs its visit and score on backup.
                if legal.0 == bit {
                    return i;
                }
                let n = f64::from(edge.visits);
                let ucb =
                    edge.total / n + exploration(edge.available as usize, edge.visits as usize);
                if ucb > high {
                    high = ucb;
                    best = i;
                }
            }
            i = edge.sibling as usize;
        }
        // Widen roughly with the square root of visits. This leaves room
        // to use the backed-up scores even when many cards remain legal.
        if unseen == 0 || explored * explored > self.edges[parent].visits {
            return best;
        }
        let card = if unseen.is_power_of_two() {
            unseen.trailing_zeros() as u8
        } else {
            let skip = (phase
                + legal.0.wrapping_mul(0x9E3779B97F4A7C15).rotate_left(17) as u32 as usize)
                % unseen.count_ones() as usize;
            nth_card(unseen, skip)
        };
        let index = self.edges.len();
        self.edges.push(Edge {
            card,
            sibling: self.edges[parent].child,
            available: 1,
            ..Edge::default()
        });
        self.edges[parent].child = u16::try_from(index).expect("private tree bound");
        index
    }

    pub(super) fn contract(
        &mut self,
        hands: [Hand; 4],
        spec: ContractSpec,
    ) -> Result<[u8; 4], String> {
        self.trial(
            Position::new(spec, [0; 4], &Trick::default()),
            hands,
            None,
            true,
        )
    }

    /// There is no separate rollout policy. Grow the tree to a terminal
    /// settlement on *every* iteration, including the first one. Each edge
    /// receives its acting seat's points, even for simultaneous contracts.
    pub(super) fn trial(
        &mut self,
        mut pos: Position,
        mut hands: [Hand; 4],
        first: Option<Card>,
        scores_only: bool,
    ) -> Result<[u8; 4], String> {
        check_time()?;
        if self.edges.is_empty() {
            self.edges.reserve(64);
            self.edges.push(Edge::default());
        }
        let mut path = [(0u32, 0u8); 52];
        let mut len = 0;
        let mut parent = 0;
        let mut forced = first;
        let mut iteration = self.edges[0].visits as usize;
        while pos.left > 0 && !(scores_only && pos.settled_on_turn(len == 0)) {
            let hand = &mut hands[pos.next as usize];
            let legal = pos.legal(*hand);
            let choices = if let Some(card) = forced.take() {
                debug_assert!(legal.contains(card));
                Hand(1 << card.index())
            } else {
                self.choices(legal)
            };
            let edge = self.select(parent, choices, iteration + len);
            if len == 0 && first.is_some() {
                // Give all forced alternatives the same exploration phase.
                iteration = self.edges[edge].visits as usize;
            }
            path[len] = (edge as u32, pos.next);
            len += 1;
            let card = Card::from_index(self.edges[edge].card);
            hand.remove(card);
            pos.play(card);
            parent = edge;
        }
        let utility = utilities(pos)?;
        budget::record_visits(len as u64);
        self.edges[0].visits += 1;
        for &(edge, seat) in &path[..len] {
            self.edges[edge as usize].visits += 1;
            self.edges[edge as usize].total += utility[seat as usize];
        }
        Ok(pos.won)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn expansion_order_matches_the_sorted_cards() {
        for mask in 1u64..8192 {
            // Check every suit subset, then spread the same bits over all suits.
            for cards in [
                mask << 39,
                (0..13).fold(0, |bits, i| bits | (((mask >> i) & 1) << (i * 4 + 3))),
            ] {
                for (i, card) in Hand(cards).cards().enumerate() {
                    assert_eq!(nth_card(cards, i), card.index());
                }
            }
        }
    }
    #[test]
    fn runs_do_not_cross_suits_gaps_or_public_cards() {
        let bits = |cards: &str| {
            cards
                .split_whitespace()
                .fold(0u64, |m, c| m | (1 << Card::parse(c).unwrap().index()))
        };
        let hand = Hand(bits("H5 H6 H7 H9 HK HA C2 C3 C4 D8 S2"));
        assert_eq!(Tree::default().choices(hand), hand);
        assert_eq!(
            Tree::new(true, 0).choices(hand).0,
            bits("H5 H9 HK C2 D8 S2")
        );
        assert_eq!(
            Tree::new(true, bits("H6 C2")).choices(hand).0,
            bits("H5 H6 H7 H9 HK C2 C3 D8 S2")
        );
        assert_eq!(Tree::new(true, hand.0).choices(hand), hand);
    }

    #[test]
    fn grouped_cards_beat_exactly_the_same_outside_cards() {
        for mask in 1u64..8192 {
            let cards = Hand(mask);
            let kept = cards.representatives(u64::MAX);
            let mut first = 0;
            for c in cards.cards() {
                if kept.contains(c) {
                    first = c.index();
                }
                let rep = Card::from_index(first);
                for other in Hand(0x1fff & !mask).cards() {
                    assert_eq!(
                        beats(c, other, Suit::Hearts, None),
                        beats(rep, other, Suit::Hearts, None)
                    );
                }
            }
        }
    }

    #[test]
    fn cached_exploration_matches_the_formula() {
        for a in 2..=64 {
            for n in 1..a {
                assert_eq!(exploration(a, n), (2.0 * (a as f64).ln() / n as f64).sqrt());
            }
        }
        assert!(std::mem::size_of::<Edge>() <= 16);
    }

    #[test]
    fn resetting_a_tree_keeps_only_the_allocation() {
        let mut tree = Tree::default();
        tree.edges.push(Edge::default());
        let index = tree.select(0, Hand(1 << 12), 1);
        tree.edges[index].visits = 1;
        tree.edges[index].total = 1.;
        assert_eq!(tree.select(0, Hand(1 << 12), 2), index);
        assert_eq!(tree.edges[index].available, 2);
        let capacity = tree.edges.capacity();
        tree.reset();
        assert!(tree.edges.is_empty());
        assert_eq!(tree.edges.capacity(), capacity);
    }

    #[test]
    fn worker_reuses_empty_storage_without_sharing_observations_or_masks() {
        let mut first = Tree::new(true, 0);
        first.edges.push(Edge {
            visits: 9,
            total: -2.,
            ..Edge::default()
        });
        let allocation = first.edges.as_ptr();
        let mut nested = Tree::default();
        nested.edges.push(Edge::default());
        assert_ne!(nested.edges.as_ptr(), allocation);
        drop(first);
        let next = Tree::default();
        assert_eq!(next.edges.as_ptr(), allocation);
        assert!(next.edges.is_empty());
        assert_eq!(next.choices(Hand(3)), Hand(3));
        assert_eq!(nested.edges.len(), 1);
    }

    #[test]
    fn normalized_settlements_match_independent_seat_scoring() {
        for (name, target, partner, scale) in [
            ("Vraag alleen", 5, None, 20.),
            ("Vraag + meegaan", 8, Some(3), 20.),
            ("Troel", 8, Some(3), 28.),
            ("Troela", 9, Some(3), 24.),
            ("Abondance 9", 9, None, 5.),
            ("Solo", 13, None, 25.),
            ("Solo slim", 13, None, 30.),
            ("Piccolo", 1, None, 5.),
            ("Miserie", 0, None, 7.),
            ("Miserie op tafel", 0, None, 14.),
        ] {
            let trump = (!matches!(name, "Piccolo" | "Miserie" | "Miserie op tafel"))
                .then_some(Suit::Hearts);
            let mut spec =
                ContractSpec::new(1, partner, name, target, trump, partner.unwrap_or(1)).unwrap();
            for n in 1..=if spec.kind.independent() { 3 } else { 1 } {
                if spec.kind.independent() {
                    spec.independent[n] = true;
                }
                for tricks in 0..=13 {
                    let won = [13 - tricks, tricks, 0, 0];
                    let scores = utilities(Position::new(spec, won, &Trick::default())).unwrap();
                    for (seat, value) in scores.iter().enumerate() {
                        let factor = if spec.kind.independent() {
                            n + 2 * usize::from(spec.independent[seat])
                        } else if seat == 1 && partner.is_none() {
                            3
                        } else {
                            1
                        };
                        assert_eq!(
                            *value,
                            score_for_seat(won, spec, seat as u8).unwrap()
                                / (scale * factor as f64),
                            "{name} {tricks} {seat}"
                        );
                    }
                }
            }
        }
    }

    #[test]
    fn backup_rewards_the_defenders_duck_on_repeat_visits() {
        let spec = ContractSpec::new(0, None, "Miserie", 0, None, 0).unwrap();
        let mut pos = Position::new(spec, [0, 4, 4, 3], &Trick::default());
        for text in ["CK", "C7", "CQ"] {
            pos.play(Card::parse(text).unwrap());
        }
        let mut hands = [Hand::default(); 4];
        for (seat, text) in ["C2", "CJ", "C10", "CA"].iter().enumerate() {
            hands[seat].insert(Card::parse(text).unwrap()).unwrap();
        }
        let duck = Card::parse("C4").unwrap();
        hands[3].insert(duck).unwrap();
        let mut tree = Tree::default();
        for _ in 0..64 {
            tree.trial(pos, hands, None, true).unwrap();
        }
        let first = tree.edges[0].child as usize;
        let second = tree.edges[first].sibling as usize;
        assert_ne!(second, 0);
        let edges = [tree.edges[first], tree.edges[second]];
        assert_eq!(edges[0].visits + edges[1].visits, 64);
        let best = edges.iter().max_by_key(|e| e.visits).unwrap();
        assert_eq!(best.card, duck.index());
        assert!(best.visits > 50 && best.total > 0.);
        assert!(edges.iter().any(|e| e.total < 0.));
    }
}
