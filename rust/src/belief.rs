//! Optional opponent inference. Each entry is evidence that a seat still
//! holds a particular card. Only public actions update the table. Known
//! cards have the same owner across all samples, so their factors cancel.
use super::{likelihoods::LOG_RATIOS, *};

/// One scale per comparison, shared by every action and every batch.
/// The first likelihood is a common divisor, so equal draws get exactly
/// one even if the common weight is not exactly representable. This keeps
/// integer payout ties exact without rounding away small relative changes.
#[derive(Default)]
pub(super) struct LikelihoodScale(Option<f64>);

impl LikelihoodScale {
    pub fn relative(&mut self, weight: f64) -> f64 {
        debug_assert!(weight.is_finite() && weight > 0.);
        weight / *self.0.get_or_insert(weight)
    }
}

#[derive(Clone, Debug)]
pub(super) struct Belief {
    #[cfg(all(test, feature = "rl"))]
    pub reader: Option<std::sync::Arc<crate::table::Reader>>,
    scores: [[i16; 52]; 4],
    pub follows: Option<FollowCounts>,
    pub ordered: Option<ordered::Model>,
}

/// For each player and suit, bit k marks a follow with k subsequent
/// plays of that suit by that player. At most 13 bits can be needed.
/// No actual hand size by suit is stored here.
#[derive(Clone, Copy, Default, Debug)]
pub(super) struct FollowCounts([[u16; 4]; 4]);

impl FollowCounts {
    pub fn record(&mut self, seat: u8, lead: Option<Suit>, card: Card) {
        let mask = &mut self.0[seat as usize][card.suit as usize];
        // Leads and off-suit discards have a deal-independent legal count,
        // but the card was also available on earlier follows of its suit.
        *mask = (*mask << 1) | u16::from(lead == Some(card.suit));
    }

    fn weight(&self, hands: &[Hand; 4], observer: u8) -> f64 {
        let mut product = 1.;
        for (seat, suits) in self.0.iter().enumerate() {
            if seat == observer as usize {
                continue;
            }
            for (suit, mut mask) in suits.iter().copied().enumerate() {
                if mask == 0 {
                    continue;
                }
                let remaining = (hands[seat].0 & (0x1fff << (13 * suit))).count_ones();
                while mask != 0 {
                    // Undo later plays of this suit and the observed card.
                    product *= f64::from(remaining + mask.trailing_zeros() + 1);
                    mask &= mask - 1;
                }
            }
        }
        // Temper the likelihood as for bids. The product is at most (13!)^3.
        1. / f64::sqrt(product)
    }
}

impl Default for Belief {
    fn default() -> Self {
        Self {
            #[cfg(all(test, feature = "rl"))]
            reader: None,
            scores: [[0; 52]; 4],
            follows: None,
            ordered: None,
        }
    }
}

fn feature(card: Card, trump: Option<Suit>) -> usize {
    card.rank as usize + 13 * usize::from(Some(card.suit) == trump)
}

impl Belief {
    pub fn ordered(config: ordered::Config) -> Self {
        Self {
            ordered: Some(ordered::Model {
                config,
                history: Default::default(),
            }),
            ..Default::default()
        }
    }

    pub fn continuation(&self) -> Option<&Self> {
        if self
            .ordered
            .as_ref()
            .is_some_and(|m| m.config.inner.is_none())
        {
            return None;
        }
        Some(self)
    }

    pub fn proposal_weight(
        &self,
        hands: &[Hand; 4],
        observer: u8,
        root: bool,
        played: &[Hand; 4],
        swap: Option<sampling::Exchange>,
    ) -> Result<f64, String> {
        if let Some(model) = &self.ordered {
            return model.weight(
                ordered::Proposal {
                    hands,
                    played,
                    swap,
                    observer,
                    fixed_outer: root && model.config.fixed_outer,
                },
                root,
            );
        }
        #[cfg(all(test, feature = "rl"))]
        if root {
            if let Some(reader) = &self.reader {
                return Ok(reader.weight(hands, observer));
            }
        }
        Ok(self.weight(hands, observer))
    }

    fn add(&mut self, seat: u8, row: usize, trump: Option<Suit>) {
        for (i, score) in self.scores[seat as usize].iter_mut().enumerate() {
            *score += LOG_RATIOS[row][feature(Card::from_index(i as u8), trump)];
        }
    }

    pub fn bid(&mut self, prefix: AuctionState, seat: u8, bid: Bid) {
        if let Some(m) = &mut self.ordered {
            m.history.0.push(ordered::Event {
                prefix,
                actor: seat,
                observed: ordered::Action::Bid(bid),
            });
            return;
        }
        use BidAction::*;
        let row = match bid.action {
            Pass if prefix.bid.action == Pass => 0,
            Pass if prefix.bid.action == Vraag => 1,
            Pass => 2,
            Vraag => 3,
            Meegaan => 4,
            Piccolo => 5,
            Abondance(n) => 6 + usize::from(n - 9),
            Miserie => 10,
            MiserieOpTafel => 11,
            Solo => 12,
            SoloSlim => 13,
            Troel | Troela => return,
        };
        let suit = match bid.action {
            Abondance(_) | Solo => bid.trump,
            _ => Some(prefix.turned.suit),
        };
        self.add(seat, row, suit);
    }

    pub fn accepted(&mut self, seat: u8, prefix: AuctionState) {
        if let Some(m) = &mut self.ordered {
            m.history.0.push(ordered::Event {
                prefix,
                actor: seat,
                observed: ordered::Action::Accept,
            });
            return;
        }
        self.add(seat, 14, Some(prefix.turned.suit));
    }

    #[cfg(feature = "rl")]
    pub fn plays(&mut self, spec: ContractSpec, records: &[(u8, Card)]) {
        if self.ordered.is_some() {
            return;
        }
        if let Some(counts) = &mut self.follows {
            for trick in records.chunks(4) {
                for (offset, &(seat, card)) in trick.iter().enumerate() {
                    counts.record(seat, (offset != 0).then_some(trick[0].1.suit), card);
                }
            }
            return;
        }
        // Pairwise approximation to ranked choice. If another card would
        // have been legal and routinely preferred, seeing this card instead
        // makes that holding less plausible. Do not penalize off-suit cards
        // for staying in hand while following suit, or learn from a forced lead.
        for (i, &(seat, card)) in records.iter().enumerate() {
            if i == 0 && spec.forced_opening.is_some() {
                continue;
            }
            let declares = if spec.kind.independent() {
                spec.independent[seat as usize]
            } else {
                spec.declarer.0 == seat || spec.partner == Some(PlayerId(seat))
            };
            let follows = i % 4 != 0;
            let lead = records[i - i % 4].1.suit;
            let row = 16
                + 4 * usize::from(spec.kind.independent())
                + 2 * usize::from(declares)
                + usize::from(follows);
            let rates = LOG_RATIOS[row];
            let seen = rates[feature(card, spec.trump)];
            for (j, score) in self.scores[seat as usize].iter_mut().enumerate() {
                let other = Card::from_index(j as u8);
                if follows && card.suit == lead && other.suit != lead {
                    continue;
                }
                let delta = rates[feature(other, spec.trump)] - seen;
                let log_ratio = (2. / (1. + (f64::from(delta) / 100.).exp())).ln();
                // Temper comparisons sharing the same observation.
                *score += (100. * log_ratio / (12 - i / 4).max(1) as f64).round() as i16;
            }
        }
    }

    pub fn weight(&self, hands: &[Hand; 4], observer: u8) -> f64 {
        let mut sum = 0i32;
        for (p, hand) in hands.iter().enumerate() {
            if p == observer as usize {
                continue;
            }
            let mut mask = hand.0;
            while mask != 0 {
                sum += i32::from(self.scores[p][mask.trailing_zeros() as usize]);
                mask &= mask - 1;
            }
        }
        // Correlated ranks and repeated bids make independence optimistic.
        // Half-strength evidence keeps improbable but legal deals in play.
        let weight = (f64::from(sum) / 200.).exp();
        self.follows
            .as_ref()
            .map_or(weight, |counts| weight * counts.weight(hands, observer))
    }
}

#[cfg(all(test, feature = "rl"))]
mod tests {
    use super::*;

    #[test]
    fn constant_weights_are_exact_and_later_evidence_keeps_its_odds() {
        let w = 0.13_f64.exp();
        let mut scale = LikelihoodScale::default();
        for _ in 0..8 {
            assert_eq!(scale.relative(w), 1.);
        }
        assert_eq!(scale.relative(w / 4.), 0.25);
        assert_eq!(scale.relative(w * 2.), 2.);
        assert!(scale.relative(f64::from_bits(w.to_bits() + 1)) > 1.);
    }

    fn hand(card: &str) -> Hand {
        let mut h = Hand::default();
        h.insert(Card::parse(card).unwrap()).unwrap();
        h
    }

    #[test]
    fn follows_use_the_legal_count_at_the_time_of_play() {
        let mut counts = FollowCounts::default();
        let h = Some(Suit::Hearts);
        // Follow, then lead the suit, follow again and discard on a club.
        // Another heart still in hand means five and three ways to follow.
        for (lead, card) in [
            (h, "H2"),
            (None, "H3"),
            (h, "H4"),
            (Some(Suit::Clubs), "H5"),
        ] {
            counts.record(1, lead, Card::parse(card).unwrap());
        }
        let mut hands = [Hand::default(); 4];
        hands[1] = hand("H6");
        hands[2] = hand("D2");
        assert_eq!(counts.weight(&hands, 1), 1.);
        assert_eq!(counts.weight(&hands, 0), 1. / 15f64.sqrt());
        hands.swap(1, 2);
        assert_eq!(counts.weight(&hands, 0), 1. / 8f64.sqrt());
    }

    #[test]
    fn overcalled_piccolo_still_informs_miserie_play() {
        let mut state =
            AuctionState::new(PlayerId(3), Card::parse("H8").unwrap(), &[], None).unwrap();
        let mut all = Belief::default();
        let mut later = Belief::default();
        for (seat, label) in [
            (0, "Piccolo"),
            (1, "Miserie"),
            (2, "Pass"),
            (3, "Pass"),
            (0, "Pass"),
        ] {
            let prefix = state;
            let bid = state.replay(seat, label, None, None).unwrap();
            all.bid(prefix, seat, bid);
            if label != "Piccolo" {
                later.bid(prefix, seat, bid);
            }
        }
        let low = [hand("C2"), hand("S2"), hand("CA"), hand("H8")];
        let high = [low[2], low[1], low[0], low[3]];
        let odds = |b: &Belief| b.weight(&low, 3) / b.weight(&high, 3);
        assert!(odds(&all) > odds(&later));
        assert_eq!(all.weight(&low, 0), later.weight(&low, 0));
        assert_eq!(state.bid.action, BidAction::Miserie);
    }

    #[test]
    fn follow_suit_carries_no_preference_against_an_illegal_discard() {
        let spec = ContractSpec::new(0, None, "Miserie", 0, None, 0).unwrap();
        let mut b = Belief::default();
        b.plays(
            spec,
            &[
                (0, Card::parse("C7").unwrap()),
                (1, Card::parse("CK").unwrap()),
            ],
        );
        assert_eq!(b.scores[1][0..13], [0; 13]);
        assert!(b.scores[1][13..26].iter().any(|&v| v != 0));
    }
}

#[cfg(all(test, feature = "rl"))]
impl Belief {
    pub(crate) fn from_scores(scores: [[i16; 52]; 4]) -> Self {
        Self {
            scores,
            ..Self::default()
        }
    }
}
