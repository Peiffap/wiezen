//! Clockwise bidding rules and contract resolution. Search lives in auction.rs.
use crate::{parse_trump, Card, ContractKind, ContractSpec, Hand, PlayerId, Rank, Suit};

/// Closed vocabulary of legal auction actions, including parameterized Abondance.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) enum BidAction {
    Pass,
    Vraag,
    Meegaan,
    Piccolo,
    Abondance(u8),
    Miserie,
    MiserieOpTafel,
    Troel,
    Troela,
    Solo,
    SoloSlim,
}
impl BidAction {
    pub(super) fn parse(label: &str) -> Result<Self, String> {
        Self::ACTIONS
            .iter()
            .find(|(_, s)| *s == label)
            .map(|(a, _)| *a)
            .ok_or_else(|| format!("unsupported auction action: {label}"))
    }
    pub(super) const ACTIONS: [(Self, &'static str); 14] = [
        (Self::SoloSlim, "Solo slim"),
        (Self::Solo, "Solo"),
        (Self::MiserieOpTafel, "Miserie op tafel"),
        (Self::Troela, "Troela"),
        (Self::Troel, "Troel"),
        (Self::Abondance(12), "Abondance 12"),
        (Self::Abondance(11), "Abondance 11"),
        (Self::Miserie, "Miserie"),
        (Self::Abondance(10), "Abondance 10"),
        (Self::Piccolo, "Piccolo"),
        (Self::Abondance(9), "Abondance 9"),
        (Self::Meegaan, "Meegaan"),
        (Self::Vraag, "Vraag"),
        (Self::Pass, "Pass"),
    ];
    pub(super) fn label(self) -> &'static str {
        Self::ACTIONS
            .iter()
            .find(|(a, _)| *a == self)
            .expect("known bid")
            .1
    }
    /// The standing bid fixes the trick target. A joined Vraag stands as Meegaan.
    pub(super) fn contract(self) -> Option<(ContractKind, u8)> {
        use ContractKind as Kind;
        Some(match self {
            Self::Pass => return None,
            Self::Vraag => (Kind::VraagAlone, 5),
            Self::Meegaan => (Kind::VraagWithPartner, 8),
            Self::Troel => (Kind::Troel, 8),
            Self::Troela => (Kind::Troela, 9),
            Self::Piccolo => (Kind::Piccolo, 1),
            Self::Miserie => (Kind::Miserie, 0),
            Self::MiserieOpTafel => (Kind::MiserieOnTable, 0),
            Self::Abondance(level) => (Kind::Abondance, level),
            Self::Solo => (Kind::Solo, 13),
            Self::SoloSlim => (Kind::SoloSlim, 13),
        })
    }

    pub(super) fn priority(self) -> u8 {
        match self {
            Self::Pass => 0,
            Self::Vraag | Self::Meegaan => 1,
            Self::Piccolo => 3,
            Self::Abondance(9) => 2,
            Self::Abondance(10) => 4,
            Self::Miserie => 5,
            Self::Abondance(11) => 6,
            Self::Abondance(12) => 7,
            Self::Troel | Self::Troela => 8,
            Self::MiserieOpTafel => 9,
            Self::Solo => 10,
            Self::SoloSlim => 11,
            _ => 0,
        }
    }
}

/// Check opening ownership against the original full deal.
pub(super) fn troel_forced_card(
    deal: &[Hand; 4],
    contract: &str,
    declarer: u8,
    partner: u8,
) -> Option<Card> {
    if declarer >= 4 || partner >= 4 || declarer == partner {
        return None;
    }
    let declarer_hand = deal[declarer as usize];
    let partner_hand = deal[partner as usize];
    let aces = declarer_hand
        .cards()
        .filter(|c| c.rank == Rank::Ace)
        .count();
    match contract {
        "Troel" => {
            if aces != 3 {
                return None;
            }
            let fourth = partner_hand.cards().find(|c| c.rank == Rank::Ace)?;
            let all_aces = deal
                .iter()
                .flat_map(|h| h.cards())
                .filter(|c| c.rank == Rank::Ace)
                .count();
            if all_aces != 4 {
                return None;
            }
            Some(fourth)
        }
        "Troela" => {
            if aces != 4 {
                return None;
            }
            let highest = (0..13u8)
                .rev()
                .map(|r| Card::new(Suit::Hearts, Rank::from_index(r)))
                .find(|c| !declarer_hand.contains(*c))?;
            if !partner_hand.contains(highest) {
                return None;
            }
            Some(highest)
        }
        _ => None,
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) struct Bid {
    pub(super) action: BidAction,
    pub(super) trump: Option<Suit>,
}

impl Bid {
    fn invitation(self, count: usize) -> Option<BidAction> {
        use BidAction::*;
        match self.action {
            Vraag => Some(Meegaan),
            a if count < 3 && a.contract().is_some_and(|(kind, _)| kind.independent()) => Some(a),
            _ => None,
        }
    }

    /// A matching declaration consumes a turn just like Pass.
    pub(super) fn respond(self, count: usize, action: BidAction, remaining: &mut u8) -> bool {
        if action == BidAction::Pass || self.invitation(count) == Some(action) {
            *remaining = remaining.saturating_sub(1);
            false
        } else {
            *remaining = if action == BidAction::SoloSlim { 0 } else { 3 };
            true
        }
    }

    pub(super) fn choices(self, count: usize, turned: Option<Suit>) -> Vec<Bid> {
        use BidAction::*;
        let current = self.action;
        let invitation = self.invitation(count);
        let level = current.priority();
        let mut bids = Vec::new();
        for (action, _) in BidAction::ACTIONS {
            let same = action == current;
            let legal = match action {
                Pass => true,
                Troel | Troela => false,
                Vraag => level == 0,
                Meegaan => invitation == Some(Meegaan),
                Abondance(_) if same => self.trump != turned,
                _ if same => invitation == Some(action),
                _ => action.priority() > level,
            };
            if !legal {
                continue;
            }
            let mut add = |trump| bids.push(Bid { action, trump });
            match action {
                Vraag | SoloSlim => add(turned),
                Abondance(_) if same => add(turned),
                Abondance(_) | Solo => {
                    for i in 0..4 {
                        add(Some(Suit::from_index(i)));
                    }
                    if action == Solo {
                        add(None);
                    }
                }
                _ => add(None),
            }
        }
        bids
    }

    pub(super) fn ordinary_contract(
        self,
        d: u8,
        standing: [bool; 4],
        dealer: u8,
        turned: Option<Suit>,
    ) -> Result<ContractSpec, String> {
        use BidAction::*;
        let left = (dealer + 1) % 4;
        let contract = self
            .action
            .contract()
            .ok_or("expected an ordinary contract")?;
        let (partner, trump, leader) = match self.action {
            Pass | Troel | Troela => return Err("expected an ordinary contract".into()),
            Vraag => (None, turned, left),
            Meegaan => {
                let partner = (0..4)
                    .find(|&p| p != d && standing[p as usize])
                    .ok_or("missing Vraag partner")?;
                (Some(partner), turned, left)
            }
            Abondance(_) | Solo | SoloSlim => (None, self.trump, d),
            _ => (None, None, left),
        };
        let mut spec = ContractSpec::from_bid(d, partner, contract, trump, leader)?;
        if spec.kind.independent() {
            spec.independent = standing;
        }
        Ok(spec)
    }
}

pub(super) fn withdrawal(action: BidAction, players: &[u8], dealer: u8) -> Result<Vec<u8>, String> {
    if action != BidAction::Miserie || !players.contains(&dealer) {
        return Err("Only a dealer playing closed Miserie may withdraw".into());
    }
    Ok(players.iter().copied().filter(|&p| p != dealer).collect())
}

/// Responses are contiguous clockwise. A pass or match uses one turn.
/// A fresh bid gives all three other seats a new turn, even after a pass.
#[derive(Clone, Copy, Debug)]
pub(super) struct AuctionState {
    pub(super) ranks: crate::tree::Ranks,
    pub(super) dealer: u8,
    pub(super) turned: Card,
    cursor: u8,
    remaining: u8,
    pub(super) standing: [bool; 4],
    pub(super) primary: Option<u8>,
    pub(super) bid: Bid,
}

impl AuctionState {
    /// Relabel only seats. The remaining turns, standing bid, cards and
    /// public rank exceptions stay exactly as they were before the bid.
    pub(super) fn relative_to(mut self, actor: u8) -> Self {
        let local = |p: u8| (p + 4 - actor) % 4;
        self.dealer = local(self.dealer);
        self.cursor = local(self.cursor);
        self.primary = self.primary.map(local);
        self.standing.rotate_left(actor as usize);
        self
    }

    pub(super) fn new(
        dealer: PlayerId,
        turned: Card,
        order: &[u8],
        declaration: Option<(&str, u8, Option<u8>)>,
    ) -> Result<Self, String> {
        let dealer = dealer.0;
        let clockwise = std::array::from_fn::<_, 4, _>(|i| (dealer + i as u8 + 1) % 4);
        if !order.is_empty() && order != clockwise {
            return Err("auction order must proceed clockwise from left of dealer".into());
        }
        let (action, primary) = match declaration {
            Some((contract @ ("Troel" | "Troela"), d, None)) => {
                (BidAction::parse(contract)?, Some(PlayerId::try_from(d)?.0))
            }
            None => (BidAction::Pass, None),
            _ => return Err("auction requires an anonymous Troel or Troela partner".into()),
        };
        Ok(Self {
            dealer,
            turned,
            cursor: clockwise[0],
            ranks: crate::tree::Ranks::new(false, 1 << turned.index(), declaration.is_some()),
            remaining: 4,
            standing: [false; 4],
            primary,
            bid: Bid {
                action,
                trump: None,
            },
        })
    }

    pub(super) fn roots(&self, alone: bool) -> Result<Vec<Bid>, String> {
        Ok(if alone {
            if self.next_bidder().is_some()
                || self.primary != Some(0)
                || self.bid.action != BidAction::Vraag
            {
                return Err("expected a completed, unjoined Vraag by seat zero".into());
            }
            vec![self.bid]
        } else {
            if self.next_bidder() != Some(0) {
                return Err("seat zero is not the next bidder".into());
            }
            self.legal_bids()
        })
    }

    pub(super) fn after(seat: u8) -> u8 {
        (seat + 1) % 4
    }

    pub(super) fn next_bidder(&self) -> Option<u8> {
        (self.remaining > 0).then_some(self.cursor)
    }

    pub(super) fn legal_bids(&self) -> Vec<Bid> {
        if self.remaining == 0 {
            return Vec::new();
        }
        self.bid.choices(
            self.standing.iter().filter(|v| **v).count(),
            Some(self.turned.suit),
        )
    }

    pub(super) fn replay(
        &mut self,
        seat: u8,
        label: &str,
        joins: Option<u8>,
        trump: Option<&str>,
    ) -> Result<Bid, String> {
        let action = BidAction::parse(label)?;
        let mut trump = parse_trump(trump)?;
        if trump.is_none() && matches!(action, BidAction::Vraag | BidAction::SoloSlim) {
            trump = Some(self.turned.suit);
        }
        let expected_join = if action == BidAction::Meegaan {
            self.primary
        } else {
            None
        };
        let bid = Bid { action, trump };
        if self.next_bidder() != Some(seat)
            || joins != expected_join
            || !self.legal_bids().contains(&bid)
        {
            return Err("illegal or out-of-turn bid".into());
        }
        self.advance(seat, bid);
        Ok(bid)
    }

    /// The caller has either validated the history or selected a legal bid.
    pub(super) fn advance(&mut self, seat: u8, bid: Bid) {
        use BidAction::*;
        debug_assert_eq!(self.next_bidder(), Some(seat));
        self.cursor = Self::after(seat);
        let count = self.standing.iter().filter(|v| **v).count();
        if self.bid.respond(count, bid.action, &mut self.remaining) {
            self.standing = [false; 4];
            self.primary = Some(seat);
        } else if bid.action == Pass {
            return;
        }
        self.standing[seat as usize] = true;
        self.bid = bid;
    }

    pub(super) fn resolve(&self, deal: &[Hand; 4]) -> Result<Option<ContractSpec>, String> {
        if self.next_bidder().is_some() {
            return Err("auction still needs a response".into());
        }
        self.standing_contract(deal)
    }

    // Private trials can price a provisional contract before the table closes.
    pub(super) fn standing_contract(
        &self,
        deal: &[Hand; 4],
    ) -> Result<Option<ContractSpec>, String> {
        use BidAction::*;
        let Some(d) = self.primary else {
            return Ok(None);
        };
        let action = self.bid.action;
        let spec = if matches!(action, Troel | Troela) {
            let (p, card) = (0..4)
                .find_map(|p| troel_forced_card(deal, action.label(), d, p).map(|c| (p, c)))
                .ok_or("deal contradicts declaration")?;
            ContractSpec::from_bid(
                d,
                Some(p),
                action.contract().expect("declaration"),
                Some(card.suit),
                p,
            )?
            .with_forced_lead(card)?
        } else {
            self.bid
                .ordinary_contract(d, self.standing, self.dealer, Some(self.turned.suit))?
        };
        Ok(Some(spec))
    }
}
#[cfg(test)]
mod auction_engine_tests {
    use super::*;

    use crate::{DealSampler, HashSet, SeedableRng, StdRng};
    fn auction() -> AuctionState {
        AuctionState::new(PlayerId(0), Card::parse("H9").unwrap(), &[], None).unwrap()
    }
    fn has(state: &AuctionState, action: &str) -> bool {
        state
            .legal_bids()
            .iter()
            .any(|b| b.action.label() == action)
    }

    #[test]
    fn displaced_bidders_and_passers_can_raise_again() {
        let mut state = auction();
        state.replay(1, "Vraag", None, None).unwrap();
        assert!(has(&state, "Meegaan"));
        assert!(!has(&state, "Vraag"));
        assert!(state.replay(2, "Meegaan", Some(3), None).is_err());
        state.replay(2, "Meegaan", Some(1), None).unwrap();
        state.replay(3, "Pass", None, None).unwrap();
        state.replay(0, "Piccolo", None, None).unwrap();
        for action in ["Vraag", "Meegaan", "Abondance 9"] {
            assert!(!has(&state, action));
        }
        assert!(has(&state, "Abondance 10"));
        assert_eq!(state.next_bidder(), Some(1));
        state.replay(1, "Piccolo", None, None).unwrap();
        state.replay(2, "Pass", None, None).unwrap();
        assert_eq!(state.next_bidder(), Some(3));
        assert!(state.resolve(&[Hand::default(); 4]).is_err());
        assert!(has(&state, "Piccolo") && has(&state, "Abondance 10"));
        state.replay(3, "Pass", None, None).unwrap();
        assert_eq!(state.next_bidder(), None);
        let spec = state.resolve(&[Hand::default(); 4]).unwrap().unwrap();
        assert_eq!(spec.independent, [true, true, false, false]);
        assert_eq!(spec.opening_leader, PlayerId(1));
        assert_eq!(spec.target, 1);
    }

    #[test]
    fn only_turned_suit_can_displace_equal_abondance() {
        let mut state = auction();
        state.replay(1, "Abondance 9", None, Some("C")).unwrap();
        assert!(state.replay(2, "Abondance 9", None, Some("S")).is_err());
        state.replay(2, "Abondance 9", None, Some("H")).unwrap();
        assert!(!has(&state, "Abondance 9"));
        assert!(has(&state, "Piccolo"));
        for p in [3, 0, 1] {
            state.replay(p, "Pass", None, None).unwrap();
        }
        let spec = state.resolve(&[Hand::default(); 4]).unwrap().unwrap();
        assert_eq!(spec.declarer, PlayerId(2));
        assert_eq!(spec.opening_leader, PlayerId(2));
        assert_eq!(spec.trump, Some(Suit::Hearts));
    }

    #[test]
    fn up_to_three_independent_bidders_and_no_mixed_open_closed() {
        for label in ["Piccolo", "Miserie", "Miserie op tafel"] {
            let mut state = auction();
            for p in 1..=3 {
                state.replay(p, label, None, None).unwrap();
            }
            assert!(!has(&state, label));
            assert!(has(&state, "Pass") && has(&state, "Solo"));
            state.replay(0, "Pass", None, None).unwrap();
            let spec = state.resolve(&[Hand::default(); 4]).unwrap().unwrap();
            assert_eq!(spec.independent, [false, true, true, true]);
            assert_eq!(spec.opening_leader, PlayerId(1));
        }
        let mut state = auction();
        state.replay(1, "Miserie", None, None).unwrap();
        state.replay(2, "Miserie op tafel", None, None).unwrap();
        assert!(!has(&state, "Miserie"));
        for p in [3, 0, 1] {
            state.replay(p, "Pass", None, None).unwrap();
        }
        let spec = state.resolve(&[Hand::default(); 4]).unwrap().unwrap();
        assert_eq!(spec.independent, [false, false, true, false]);
    }

    #[test]
    fn solo_variants_lead_and_no_trump_is_available() {
        for (action, trump) in [("Solo", None), ("Solo slim", Some(Suit::Hearts))] {
            let mut state = auction();
            state.replay(1, "Pass", None, None).unwrap();
            state.replay(2, action, None, None).unwrap();
            if action == "Solo" {
                for p in [3, 0, 1] {
                    state.replay(p, "Pass", None, None).unwrap();
                }
            }
            assert!(state.legal_bids().is_empty());
            let spec = state.resolve(&[Hand::default(); 4]).unwrap().unwrap();
            assert_eq!(spec.opening_leader, PlayerId(2));
            assert_eq!(spec.trump, trump);
        }
    }

    #[test]
    fn anonymous_troel_infers_forced_partner_from_each_sample() {
        let turned = Card::parse("H9").unwrap();
        let mut state =
            AuctionState::new(PlayerId(0), turned, &[], Some(("Troel", 1, None))).unwrap();
        assert_eq!(state.next_bidder(), Some(1));
        assert!(has(&state, "Solo slim") && has(&state, "Miserie op tafel"));
        assert!(!has(&state, "Abondance 12"));
        for p in [1, 2, 3, 0] {
            state.replay(p, "Pass", None, None).unwrap();
        }
        let mut known = [Hand::default(); 4];
        known[0].insert(turned).unwrap();
        let sampler =
            DealSampler::new(known, &[], [0; 4], Some(("Troel", 1, None)), None, true).unwrap();
        let mut rng = StdRng::seed_from_u64(2);
        let mut partners = HashSet::new();
        for _ in 0..50 {
            let hands = sampler.draw(&mut rng).unwrap();
            let spec = state.resolve(&hands).unwrap().unwrap();
            let opener = spec.opening_leader.0;
            partners.insert(opener);
            let card = spec.forced_opening.unwrap().card;
            assert_eq!(card.rank, Rank::Ace);
            assert!(hands[opener as usize].contains(card));
            assert_eq!(spec.trump, Some(card.suit));
        }
        assert_eq!(partners, HashSet::from([0, 2, 3]));
    }

    #[test]
    fn troel_requires_fourth_ace_partner_and_forced_card() {
        let mut hands = [Hand::default(); 4];
        for c in [
            "HA", "CA", "DA", "S2", "S3", "S4", "S5", "S6", "S7", "S8", "S9", "S10", "SJ",
        ] {
            hands[0].insert(Card::parse(c).unwrap()).unwrap();
        }
        for c in [
            "SA", "C2", "C3", "C4", "C5", "C6", "C7", "C8", "C9", "C10", "CJ", "CQ", "CK",
        ] {
            hands[1].insert(Card::parse(c).unwrap()).unwrap();
        }
        for c in [
            "D2", "D3", "D4", "D5", "D6", "D7", "D8", "D9", "D10", "DJ", "DQ", "DK", "H2",
        ] {
            hands[2].insert(Card::parse(c).unwrap()).unwrap();
        }
        // Construct a partial fixture directly for the predicate;
        // only uniqueness and the relevant ace/heart ownership matter here.
        assert_eq!(
            troel_forced_card(&hands, "Troel", 0, 1),
            Some(Card::parse("SA").unwrap())
        );
        assert!(troel_forced_card(&hands, "Troela", 0, 1).is_none());
    }

    #[test]
    fn pass_preserves_special_over_an_earlier_vraag() {
        let mut state = auction();
        for (p, action) in [
            (1, "Vraag"),
            (2, "Miserie"),
            (3, "Pass"),
            (0, "Pass"),
            (1, "Pass"),
        ] {
            state.replay(p, action, None, None).unwrap();
        }
        let spec = state.resolve(&[Hand::default(); 4]).unwrap().unwrap();
        assert_eq!(spec.kind, ContractKind::Miserie);
        assert_eq!(spec.declarer, PlayerId(2));
        assert_eq!(spec.trump, None);
        assert_eq!(spec.opening_leader, PlayerId(1));
    }

    #[test]
    fn troel_contract_rejects_an_inconsistent_deal() {
        let mut hands = [Hand::default(); 4];
        for i in 0..52u8 {
            hands[(i as usize) % 4].insert(Card::from_index(i)).unwrap();
        }
        assert_eq!(troel_forced_card(&hands, "Troel", 0, 2), None);
        let wrong = ContractSpec::new(0, Some(2), "Troel", 8, Some(Suit::Hearts), 2)
            .unwrap()
            .with_forced_lead(Card::parse("SA").unwrap());
        assert!(wrong.is_err());
        let valid = ContractSpec::new(0, Some(2), "Troel", 8, Some(Suit::Spades), 2)
            .unwrap()
            .with_forced_lead(Card::parse("SA").unwrap())
            .unwrap();
        assert_eq!(valid.forced_opening.unwrap().leader, PlayerId(2));
    }

    #[test]
    fn troela_forced_card_is_highest_heart_not_held_by_declarer() {
        let mut hands = [Hand::default(); 4];
        for c in [
            "HA", "CA", "DA", "SA", "H2", "C2", "C3", "C4", "C5", "C6", "C7", "C8", "C9",
        ] {
            hands[0].insert(Card::parse(c).unwrap()).unwrap();
        }
        for c in [
            "HK", "HQ", "HJ", "H10", "H9", "H8", "H7", "H6", "H5", "H4", "H3", "D2", "D3",
        ] {
            hands[1].insert(Card::parse(c).unwrap()).unwrap();
        }
        for c in [
            "D4", "D5", "D6", "D7", "D8", "D9", "D10", "DJ", "DQ", "DK", "S2", "S3", "S4",
        ] {
            hands[2].insert(Card::parse(c).unwrap()).unwrap();
        }
        for c in [
            "S5", "S6", "S7", "S8", "S9", "S10", "SJ", "SQ", "SK", "C10", "CJ", "CQ", "CK",
        ] {
            hands[3].insert(Card::parse(c).unwrap()).unwrap();
        }
        assert_eq!(
            troel_forced_card(&hands, "Troela", 0, 1),
            Some(Card::parse("HK").unwrap())
        );
        assert!(troel_forced_card(&hands, "Troela", 0, 2).is_none());
    }
}
#[cfg(test)]
mod auction_state_tests {
    use super::*;
    #[test]
    fn auction_state_rejects_non_clockwise_order() {
        let dealer = PlayerId(2);
        let card = Card::parse("H9").unwrap();
        assert!(AuctionState::new(dealer, card, &[3, 0, 1, 2], None).is_ok());
        assert!(AuctionState::new(dealer, card, &[0, 3, 1, 2], None).is_err());
        assert!(AuctionState::new(dealer, card, &[], Some(("Troela", 2, Some(3)))).is_err());
    }
}
