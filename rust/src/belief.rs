//! Optional opponent inference. Each entry is evidence that a seat still
//! holds a particular card. Only public actions update the table. Known
//! cards have the same owner across all samples, so their factors cancel.
use super::{likelihoods::LOG_RATIOS, *};

#[derive(Clone, Debug)]
pub(super) struct Belief([[i16; 52]; 4]);

impl Default for Belief {
    fn default() -> Self {
        Self([[0; 52]; 4])
    }
}

fn feature(card: Card, trump: Option<Suit>) -> usize {
    card.rank as usize + 13 * usize::from(Some(card.suit) == trump)
}

impl Belief {
    fn add(&mut self, seat: u8, row: usize, trump: Option<Suit>) {
        for (i, score) in self.0[seat as usize].iter_mut().enumerate() {
            *score += LOG_RATIOS[row][feature(Card::from_index(i as u8), trump)];
        }
    }

    pub fn bid(&mut self, prefix: AuctionState, seat: u8, bid: Bid) {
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

    pub fn accepted(&mut self, seat: u8, turned: Card) {
        self.add(seat, 14, Some(turned.suit));
    }

    // Pairwise approximation to ranked choice. If another card would
    // have been legal and routinely preferred, seeing this card instead
    // makes that holding less plausible. Do not penalize off-suit cards
    // for staying in hand while following suit, or learn from a forced lead.
    #[cfg(feature = "rl")]
    pub fn plays(&mut self, spec: ContractSpec, records: &[(u8, Card)]) {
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
            for (j, score) in self.0[seat as usize].iter_mut().enumerate() {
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
                sum += i32::from(self.0[p][mask.trailing_zeros() as usize]);
                mask &= mask - 1;
            }
        }
        // Correlated ranks and repeated bids make independence optimistic.
        // Half-strength evidence keeps improbable but legal deals in play.
        (f64::from(sum) / 200.).exp()
    }
}

#[cfg(all(test, feature = "rl"))]
mod tests {
    use super::*;
    fn hand(card: &str) -> Hand {
        let mut h = Hand::default();
        h.insert(Card::parse(card).unwrap()).unwrap();
        h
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
        assert_eq!(b.0[1][0..13], [0; 13]);
        assert!(b.0[1][13..26].iter().any(|&v| v != 0));
    }
}
