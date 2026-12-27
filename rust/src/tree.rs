//! A private player's search over possible continuations. Edges represent
//! observed plays, so different hidden deals can share the same public path.
//! Only actions legal in the current actor's hand participate in selection.
use super::search::{check_time, Position};
use super::*;

#[derive(Default, Clone, Copy)]
struct Edge {
    card: u8,
    child: usize,
    sibling: usize,
    visits: u32,
    total: f64,
    available: u32,
}

#[derive(Default, Clone)]
pub(super) struct Tree {
    edges: Vec<Edge>,
}

impl Tree {
    /// UCT with availability counts. A card absent in a sampled holding
    /// should not earn an exploration bonus on that visit. Expand unvisited
    /// actions in a cyclic order so the first branch isn't always a low card.
    fn select(&mut self, parent: usize, legal: Hand, phase: usize) -> usize {
        let mut i = self.edges[parent].child;
        let mut unseen = legal.0;
        let mut best = 0;
        let mut explored = 0;
        let mut high = f64::NEG_INFINITY;
        while i != 0 {
            let edge = &mut self.edges[i];
            let bit = 1u64 << edge.card;
            if legal.0 & bit != 0 {
                explored += 1;
                unseen &= !bit;
                edge.available += 1;
                let n = f64::from(edge.visits);
                let ucb = edge.total / n + (2.0 * f64::from(edge.available).ln() / n).sqrt();
                if ucb > high {
                    high = ucb;
                    best = i;
                }
            }
            i = edge.sibling;
        }
        // Widen roughly with the square root of visits. This leaves room
        // to use the backed-up scores even when many cards remain legal.
        if unseen == 0 || explored * explored > self.edges[parent].visits {
            return best;
        }
        let skip = (phase
            + legal.0.wrapping_mul(0x9E3779B97F4A7C15).rotate_left(17) as u32 as usize)
            % unseen.count_ones() as usize;
        for _ in 0..skip {
            unseen &= unseen - 1;
        }
        let index = self.edges.len();
        self.edges.push(Edge {
            card: unseen.trailing_zeros() as u8,
            sibling: self.edges[parent].child,
            available: 1,
            ..Edge::default()
        });
        self.edges[parent].child = index;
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
        let mut path = [(0usize, 0u8); 52];
        let mut len = 0;
        let mut parent = 0;
        let mut forced = first;
        let mut iteration = self.edges[0].visits as usize;
        while pos.left > 0 && !(scores_only && pos.settled()) {
            let hand = &mut hands[pos.next as usize];
            let legal = pos.legal(*hand);
            let choices = if let Some(card) = forced.take() {
                debug_assert!(legal.contains(card));
                Hand(1 << card.index())
            } else {
                legal
            };
            let edge = self.select(parent, choices, iteration + len);
            if len == 0 && first.is_some() {
                // Give all forced alternatives the same exploration phase.
                iteration = self.edges[edge].visits as usize;
            }
            path[len] = (edge, pos.next);
            len += 1;
            let card = Card::from_index(self.edges[edge].card);
            hand.remove(card);
            pos.play(card);
            parent = edge;
        }
        let mut utility = [0.; 4];
        // Normalize to the actual stake so the exploration coefficient
        // has comparable meaning across contracts and player roles.
        for (seat, value) in utility.iter_mut().enumerate() {
            let points = score_for_seat(pos.won, pos.spec, seat as u8)?;
            let scale = match pos.spec.kind {
                ContractKind::VraagAlone => {
                    if seat == pos.spec.declarer.0 as usize {
                        60.
                    } else {
                        20.
                    }
                }
                ContractKind::VraagWithPartner => 20.,
                ContractKind::Troel => 28.,
                ContractKind::Troela | ContractKind::HighHeartVariant => 24.,
                kind if kind.independent() => {
                    let unit = contract_utility_value(kind, pos.spec.target, 0, 0)?.abs() as f64;
                    let players = pos.spec.independent.iter().filter(|v| **v).count() as f64;
                    unit * (players + if pos.spec.independent[seat] { 2. } else { 0. })
                }
                _ => points.abs(),
            };
            *value = points / scale;
        }
        budget::record_visits(len as u64);
        self.edges[0].visits += 1;
        for &(edge, seat) in &path[..len] {
            self.edges[edge].visits += 1;
            self.edges[edge].total += utility[seat as usize];
        }
        Ok(pos.won)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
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
        let first = tree.edges[0].child;
        let second = tree.edges[first].sibling;
        assert_ne!(second, 0);
        let edges = [tree.edges[first], tree.edges[second]];
        assert_eq!(edges[0].visits + edges[1].visits, 64);
        let best = edges.iter().max_by_key(|e| e.visits).unwrap();
        assert_eq!(best.card, duck.index());
        assert!(best.visits > 50 && best.total > 0.);
        assert!(edges.iter().any(|e| e.total < 0.));
    }
}
