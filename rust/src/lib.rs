//! Typed, allocation-light Wiezen simulation primitives.
//!
//! Invariants are represented in types where practical: cards are validated at
//! construction, seats cannot be outside 0..4, hands are 52-bit sets, and a
//! trick can contain at most four distinct player plays.
use pyo3::prelude::*;

mod auction;
mod belief;
mod bindings;
mod likelihoods;
use belief::Belief;
mod budget;
mod decision;
mod profile;
mod search;
#[cfg(feature = "rl")]
mod table;
mod transitions;
mod tree;
type CardSample = (usize, [u8; 4]);
use std::convert::TryFrom;

const SUITS: [char; 4] = ['H', 'C', 'D', 'S'];
const RANKS: [&str; 13] = [
    "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K", "A",
];

#[derive(Clone, Copy, Debug, Eq, PartialEq, Hash, Ord, PartialOrd)]
#[repr(u8)]
pub enum Suit {
    Hearts = 0,
    Clubs = 1,
    Diamonds = 2,
    Spades = 3,
}
impl Suit {
    fn parse(c: char) -> Option<Self> {
        match c {
            'H' => Some(Self::Hearts),
            'C' => Some(Self::Clubs),
            'D' => Some(Self::Diamonds),
            'S' => Some(Self::Spades),
            _ => None,
        }
    }
    fn symbol(self) -> char {
        SUITS[self as usize]
    }
    fn from_index(i: u8) -> Self {
        [Self::Hearts, Self::Clubs, Self::Diamonds, Self::Spades][i as usize]
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Hash, Ord, PartialOrd)]
#[repr(u8)]
pub enum Rank {
    Two = 0,
    Three,
    Four,
    Five,
    Six,
    Seven,
    Eight,
    Nine,
    Ten,
    Jack,
    Queen,
    King,
    Ace,
}
impl Rank {
    fn parse(s: &str) -> Option<Self> {
        RANKS
            .iter()
            .position(|r| *r == s)
            .map(|n| Self::from_index(n as u8))
    }
    fn symbol(self) -> &'static str {
        RANKS[self as usize]
    }
    fn from_index(i: u8) -> Self {
        [
            Self::Two,
            Self::Three,
            Self::Four,
            Self::Five,
            Self::Six,
            Self::Seven,
            Self::Eight,
            Self::Nine,
            Self::Ten,
            Self::Jack,
            Self::Queen,
            Self::King,
            Self::Ace,
        ][i as usize]
    }
}

/// A validated card; its index is stable and unique in 0..52.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Hash)]
pub struct Card {
    suit: Suit,
    rank: Rank,
}
impl Card {
    pub fn new(suit: Suit, rank: Rank) -> Self {
        Self { suit, rank }
    }
    fn parse(s: &str) -> Result<Self, String> {
        let mut chars = s.chars();
        let suit_char = chars.next().ok_or_else(|| format!("invalid card: {s}"))?;
        let rank_text: String = chars.collect();
        let suit = Suit::parse(suit_char).ok_or_else(|| format!("invalid suit: {s}"))?;
        let rank = Rank::parse(&rank_text).ok_or_else(|| format!("invalid rank: {s}"))?;
        Ok(Self { suit, rank })
    }
    fn index(self) -> u8 {
        self.suit as u8 * 13 + self.rank as u8
    }
    fn from_index(i: u8) -> Self {
        Self {
            suit: Suit::from_index(i / 13),
            rank: Rank::from_index(i % 13),
        }
    }
    fn text(self) -> String {
        format!("{}{}", self.suit.symbol(), self.rank.symbol())
    }
}

/// A seat validated to be one of the four players.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Hash)]
pub struct PlayerId(u8);
impl TryFrom<u8> for PlayerId {
    type Error = String;
    fn try_from(v: u8) -> Result<Self, String> {
        if v < 4 {
            Ok(Self(v))
        } else {
            Err(format!("seat must be 0..3, got {v}"))
        }
    }
}

/// Closed set of contracts understood by the simulation. Unknown display labels
/// are rejected at the boundary instead of silently receiving a default policy.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ContractKind {
    VraagAlone,
    VraagWithPartner,
    Troel,
    Troela,
    // IDs feed frozen neural features and saved position fingerprints.
    // Slot 4 was a duplicate spelling of Troela. Keep it reserved.
    Miserie = 5,
    MiserieOnTable,
    Piccolo,
    Abondance,
    Solo,
    SoloSlim,
}
impl ContractKind {
    fn validate_target(self, label: &str, target: u8) -> Result<(), String> {
        let kind = self;
        let target_ok = match kind {
            ContractKind::VraagAlone => target == 5,
            ContractKind::VraagWithPartner => target == 8,
            ContractKind::Troel => target == 8,
            ContractKind::Troela => target == 9,
            ContractKind::Miserie | ContractKind::MiserieOnTable => target == 0,
            ContractKind::Piccolo => target == 1,
            ContractKind::Abondance => (9..=12).contains(&target),
            ContractKind::Solo | ContractKind::SoloSlim => target == 13,
        };
        if !target_ok {
            return Err(format!("invalid target {target} for {}", kind.label()));
        }
        if let Some(number) = label.strip_prefix("Abondance ") {
            if number.parse::<u8>() != Ok(target) {
                return Err("Abondance target does not match bid label".into());
            }
        }
        Ok(())
    }

    fn validate_partner(self, declarer: PlayerId, partner: Option<PlayerId>) -> Result<(), String> {
        let kind = self;
        if partner == Some(declarer) {
            return Err("declarer cannot be their own partner".into());
        }
        if kind.is_partnership() != partner.is_some() {
            return Err(format!(
                "partner presence is inconsistent with {}",
                kind.label()
            ));
        }
        Ok(())
    }

    fn validate_trump(self, trump: Option<Suit>) -> Result<(), String> {
        let kind = self;
        let needs_trump = matches!(
            kind,
            ContractKind::VraagAlone
                | ContractKind::VraagWithPartner
                | ContractKind::Troel
                | ContractKind::Troela
                | ContractKind::Abondance
                | ContractKind::SoloSlim
        );
        if kind != Self::Solo && needs_trump != trump.is_some() {
            return Err(format!(
                "trump presence is inconsistent with {}",
                kind.label()
            ));
        }
        if kind == Self::Troela && trump != Some(Suit::Hearts) {
            return Err("Troela requires hearts as trump".into());
        }
        Ok(())
    }

    fn declaration(self) -> Option<&'static str> {
        match self {
            Self::Troel => Some("Troel"),
            Self::Troela => Some("Troela"),
            _ => None,
        }
    }

    fn parse(label: &str) -> Result<Self, String> {
        match label {
            "Vraag alleen" | "Alleen" => Ok(Self::VraagAlone),
            "Vraag + meegaan" | "Vraag" | "Meegaan" => Ok(Self::VraagWithPartner),
            "Troel" => Ok(Self::Troel),
            "Troela" | "High-heart variant" => Ok(Self::Troela),
            "Miserie" => Ok(Self::Miserie),
            "Miserie op tafel" => Ok(Self::MiserieOnTable),
            "Piccolo" => Ok(Self::Piccolo),
            "Abondance" | "Abondance 9" | "Abondance 10" | "Abondance 11" | "Abondance 12" => {
                Ok(Self::Abondance)
            }
            "Solo" => Ok(Self::Solo),
            "Solo slim" => Ok(Self::SoloSlim),
            _ => Err(format!("unsupported simulation contract: {label}")),
        }
    }
    fn is_partnership(self) -> bool {
        matches!(self, Self::VraagWithPartner | Self::Troel | Self::Troela)
    }
    fn independent(self) -> bool {
        matches!(self, Self::Miserie | Self::MiserieOnTable | Self::Piccolo)
    }
    fn label(self) -> &'static str {
        match self {
            Self::VraagAlone => "Vraag alleen",
            Self::VraagWithPartner => "Vraag + meegaan",
            Self::Troel => "Troel",
            Self::Troela => "Troela",
            Self::Miserie => "Miserie",
            Self::MiserieOnTable => "Miserie op tafel",
            Self::Piccolo => "Piccolo",
            Self::Abondance => "Abondance",
            Self::Solo => "Solo",
            Self::SoloSlim => "Solo slim",
        }
    }
}

/// Closed vocabulary of legal auction actions, including parameterized Abondance.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum BidAction {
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
    fn parse(label: &str) -> Result<Self, String> {
        Self::ACTIONS
            .iter()
            .find(|(_, s)| *s == label)
            .map(|(a, _)| *a)
            .ok_or_else(|| format!("unsupported auction action: {label}"))
    }
    const ACTIONS: [(Self, &'static str); 14] = [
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
    fn label(self) -> &'static str {
        Self::ACTIONS
            .iter()
            .find(|(a, _)| *a == self)
            .expect("known bid")
            .1
    }
    fn priority(self) -> u8 {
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

/// A hand is a set of cards represented by one 64-bit word.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct Hand(u64);
impl Hand {
    fn insert(&mut self, c: Card) -> Result<(), String> {
        let b = 1u64 << c.index();
        if self.0 & b != 0 {
            return Err(format!("duplicate card {}", c.text()));
        }
        self.0 |= b;
        Ok(())
    }
    fn remove(&mut self, c: Card) -> bool {
        let b = 1u64 << c.index();
        if self.0 & b == 0 {
            false
        } else {
            self.0 ^= b;
            true
        }
    }
    fn contains(self, c: Card) -> bool {
        self.0 & (1u64 << c.index()) != 0
    }
    fn len(self) -> u32 {
        self.0.count_ones()
    }
    fn cards(self) -> impl Iterator<Item = Card> {
        let mut bits = self.0;
        std::iter::from_fn(move || {
            if bits == 0 {
                return None;
            }
            let i = bits.trailing_zeros();
            bits &= bits - 1;
            Some(Card::from_index(i as u8))
        })
    }
}

#[cfg(test)]
fn validate_deal(hands: [Hand; 4]) -> Result<(), String> {
    let mut seen = 0u64;
    let expected = hands[0].len();
    if expected != 13 {
        return Err(format!(
            "a complete Wiezen deal requires 13 cards per player, got {expected}"
        ));
    }
    for h in hands {
        if h.len() != expected {
            return Err("all four hands must have equal card counts".into());
        }
        if seen & h.0 != 0 {
            return Err("deal contains duplicate cards".into());
        }
        seen |= h.0;
    }
    Ok(())
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PlayedCard {
    pub player: PlayerId,
    pub card: Card,
}
/// A trick cannot contain more than four plays or two plays by one player.
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct Trick {
    plays: Vec<PlayedCard>,
}
#[cfg(any(test, feature = "rl"))]
impl Trick {
    fn push(&mut self, play: PlayedCard) -> Result<(), String> {
        if self.plays.len() >= 4 {
            return Err("a trick cannot contain more than four cards".into());
        }
        if self.plays.iter().any(|p| p.player == play.player) {
            return Err("a player cannot play twice in one trick".into());
        }
        self.plays.push(play);
        Ok(())
    }
    fn lead_suit(&self) -> Option<Suit> {
        self.plays.first().map(|p| p.card.suit)
    }
    fn winner(&self, trump: Option<Suit>) -> Option<PlayerId> {
        let lead = self.lead_suit()?;
        let mut best = self.plays[0];
        for p in self.plays.iter().skip(1) {
            if beats(p.card, best.card, lead, trump) {
                best = *p;
            }
        }
        Some(best.player)
    }
}
fn tier(c: Card, lead: Suit, trump: Option<Suit>) -> u8 {
    if Some(c.suit) == trump {
        2
    } else if c.suit == lead {
        1
    } else {
        0
    }
}
fn beats(a: Card, b: Card, lead: Suit, trump: Option<Suit>) -> bool {
    let ta = tier(a, lead, trump);
    let tb = tier(b, lead, trump);
    ta > tb || (ta == tb && a.rank > b.rank)
}
fn parse_trump(s: Option<&str>) -> Result<Option<Suit>, String> {
    match s {
        None | Some("") => Ok(None),
        Some(v) if v.len() == 1 => Suit::parse(v.chars().next().unwrap())
            .map(Some)
            .ok_or_else(|| format!("invalid trump suit: {v}")),
        Some(v) => Err(format!("invalid trump suit: {v}")),
    }
}

/// Identify all independent declarers, including the primary bidder.
fn declarer_mask(
    kind: ContractKind,
    primary: PlayerId,
    players: Option<&[u8]>,
) -> Result<[bool; 4], String> {
    let mut mask = [false; 4];
    let players = players.unwrap_or_default();
    if players.is_empty() {
        mask[primary.0 as usize] = kind.independent();
        return Ok(mask);
    }
    if !kind.independent() || players.len() > 3 || players[0] != primary.0 {
        return Err("Piccolo and Miserie allow up to three declarers, primary first".into());
    }
    for &p in players {
        let i = PlayerId::try_from(p)?.0 as usize;
        if mask[i] {
            return Err("duplicate independent declarer".into());
        }
        mask[i] = true;
    }
    Ok(mask)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn card_roundtrip_and_unique_index() {
        for s in SUITS {
            for r in RANKS {
                let c = Card::parse(&format!("{s}{r}")).unwrap();
                assert_eq!(Card::parse(&c.text()).unwrap(), c);
                assert!(c.index() < 52);
            }
        }
    }
    #[test]
    fn follow_suit_is_mandatory() {
        let mut h = Hand::default();
        h.insert(Card::parse("H2").unwrap()).unwrap();
        h.insert(Card::parse("S3").unwrap()).unwrap();
        let mut t = Trick::default();
        t.push(PlayedCard {
            player: PlayerId(1),
            card: Card::parse("HA").unwrap(),
        })
        .unwrap();
        let spec = ContractSpec::new(1, None, "Vraag alleen", 5, Some(Suit::Hearts), 1).unwrap();
        let pos = search::Position::new(spec, [0; 4], &t);
        assert_eq!(
            pos.legal(h).cards().collect::<Vec<_>>(),
            vec![Card::parse("H2").unwrap()]
        );
    }
    #[test]
    fn trump_beats_led_suit() {
        let mut t = Trick::default();
        t.push(PlayedCard {
            player: PlayerId(0),
            card: Card::parse("HA").unwrap(),
        })
        .unwrap();
        t.push(PlayedCard {
            player: PlayerId(1),
            card: Card::parse("C2").unwrap(),
        })
        .unwrap();
        assert_eq!(t.winner(Some(Suit::Clubs)), Some(PlayerId(1)));
    }
    #[test]
    fn duplicate_card_rejected() {
        let mut h = Hand::default();
        h.insert(Card::parse("HA").unwrap()).unwrap();
        assert!(h.insert(Card::parse("HA").unwrap()).is_err());
    }
    #[test]
    fn legacy_high_heart_label_maps_to_troela() {
        assert_eq!(
            ContractKind::parse("High-heart variant").unwrap(),
            ContractKind::Troela
        );
    }

    #[test]
    fn deal_rejects_uneven_hands() {
        let mut h = [Hand::default(); 4];
        h[0].insert(Card::parse("HA").unwrap()).unwrap();
        assert!(validate_deal(h).is_err());
    }
    #[test]
    fn trick_rejects_duplicate_seat() {
        let mut t = Trick::default();
        t.push(PlayedCard {
            player: PlayerId(0),
            card: Card::parse("HA").unwrap(),
        })
        .unwrap();
        assert!(t
            .push(PlayedCard {
                player: PlayerId(0),
                card: Card::parse("C2").unwrap()
            })
            .is_err());
    }
}

use rand::rngs::StdRng;
use rand::Rng;
use rand::SeedableRng;
use std::collections::{HashMap, HashSet};

fn parse_seat_map(raw: HashMap<u8, Vec<String>>) -> Result<[Hand; 4], String> {
    let mut hands = [Hand::default(); 4];
    for (seat, cards) in raw {
        let p = PlayerId::try_from(seat)?;
        for text in cards {
            hands[p.0 as usize].insert(Card::parse(&text)?)?;
        }
    }
    Ok(hands)
}

/// Hindsight replaces only the outer sampler's known cards. Check the
/// decision-time evidence before replacing it. DealSampler then checks
/// exclusivity, voids, declarations and pre-exchange ownership as usual.
fn review_hands(
    raw: HashMap<u8, Vec<String>>,
    known: [Hand; 4],
    played: [Hand; 4],
) -> Result<[Hand; 4], String> {
    if raw.len() != 4 {
        return Err("fixed_hands must contain all four seats, including empty hands".into());
    }
    let hands = parse_seat_map(raw)?;
    for p in 0..4 {
        if hands[p].len() + played[p].len() != 13 {
            return Err(format!(
                "wrong remaining hand size in fixed_hands for seat {p}"
            ));
        }
        if known[p].0 & !hands[p].0 != 0 {
            return Err(format!("fixed_hands contradict known cards for seat {p}"));
        }
    }
    Ok(hands)
}

mod sampling;
use sampling::DealSampler;

/// Check opening ownership against the original full deal.
fn troel_forced_card(deal: &[Hand; 4], contract: &str, declarer: u8, partner: u8) -> Option<Card> {
    if declarer >= 4 || partner >= 4 || declarer == partner {
        return None;
    }
    let declarer_hand = deal[declarer as usize];
    let partner_hand = deal[partner as usize];
    let aces: Vec<Card> = declarer_hand
        .cards()
        .filter(|c| c.rank == Rank::Ace)
        .collect();
    match contract {
        "Troel" => {
            if aces.len() != 3 {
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
            if aces.len() != 4 {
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

// Register the CPU-bound kernels; Rayon parallelizes independent deals/scenarios.
#[pymodule]
fn _wiezen_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("API_VERSION", 14)?;
    #[cfg(feature = "rl")]
    table::register(m)?;
    m.add_class::<profile::SearchProfile>()?;
    m.add_function(wrap_pyfunction!(budget::last_tree_visits, m)?)?;
    m.add_function(wrap_pyfunction!(contract_utility_fast, m)?)?;
    m.add_function(wrap_pyfunction!(bindings::evaluate, m)?)?;
    m.add_function(wrap_pyfunction!(score_game_fast, m)?)?;
    Ok(())
}

#[cfg(test)]
mod monte_carlo_tests {
    use super::*;

    #[test]
    fn hindsight_requires_exact_remaining_sizes_and_all_known_owners() {
        let hands = std::array::from_fn(|p| Hand(0x1fff << (13 * p)));
        let raw: HashMap<u8, Vec<String>> = (0..4)
            .map(|p| (p, hands[p as usize].cards().map(Card::text).collect()))
            .collect();
        let mut known = [Hand::default(); 4];
        known[0] = hands[0];
        known[3] = Hand(1 << 39);
        let mut played = [Hand::default(); 4];
        assert_eq!(review_hands(raw.clone(), known, played).unwrap(), hands);

        let mut wrong_owner = raw.clone();
        wrong_owner.insert(3, raw[&2].clone());
        wrong_owner.insert(2, raw[&3].clone());
        assert!(review_hands(wrong_owner, known, played).is_err());
        let mut remaining = raw;
        remaining.insert(1, vec![]);
        assert!(review_hands(remaining.clone(), known, played).is_err());
        played[1] = hands[1];
        assert!(review_hands(remaining.clone(), known, played).is_ok());
        remaining.remove(&1);
        assert!(review_hands(remaining, known, played).is_err());
    }

    #[test]
    fn declarer_lists_reject_wrong_primary_duplicate_or_fourth_player() {
        for players in [&[1, 0][..], &[0, 0], &[0, 1, 2, 3], &[0, 4]] {
            assert!(declarer_mask(ContractKind::Miserie, PlayerId(0), Some(players)).is_err());
        }
        assert!(declarer_mask(ContractKind::Solo, PlayerId(0), Some(&[0, 2])).is_err());
    }

    #[test]
    fn all_open_declarers_are_required_before_play() {
        let mut known = [Hand::default(); 4];
        let mut visible = HashMap::from([(
            1,
            (13..26)
                .map(|i| Card::from_index(i).text())
                .collect::<Vec<_>>(),
        )]);
        let validate = |hands: &mut [Hand; 4], shown| {
            play_evidence(
                hands,
                &[],
                PlayerId(0),
                ContractKind::MiserieOnTable,
                [false, true, true, false],
                None,
                None,
                shown,
                None,
                vec![],
            )
        };
        assert!(validate(&mut known, visible.clone()).is_err());
        visible.insert(2, (26..39).map(|i| Card::from_index(i).text()).collect());
        assert!(validate(&mut known, visible).is_ok());
        assert!(known[1].contains(Card::parse("CA").unwrap()));
        assert!(known[2].contains(Card::parse("DA").unwrap()));
    }

    #[test]
    fn played_exchange_and_refusal_constrain_sampling_and_bidding() {
        let mut known = [Hand::default(); 4];
        let turned = Card::parse("HA").unwrap();
        let requested = Card::parse("H2").unwrap();
        let refused = Card::parse("H3").unwrap();
        let records = [(0, requested), (1, turned), (2, refused)];
        let evidence = |hands: &mut [Hand; 4], owner| {
            play_evidence(
                hands,
                &records,
                PlayerId(3),
                ContractKind::Miserie,
                [true, false, true, false],
                Some(PlayerId(0)),
                Some(turned),
                HashMap::new(),
                Some((turned.text(), requested.text(), 1)),
                vec![(refused.text(), owner)],
            )
        };
        assert!(evidence(&mut known, 1).is_err());
        let swap = evidence(&mut known, 2).unwrap();
        let sampler =
            DealSampler::with_exchange(known, &records, [0; 4], None, None, true, swap).unwrap();
        let deal = sampler.draw(&mut StdRng::seed_from_u64(1)).unwrap();
        let original = original_hands(&deal, &records, swap).unwrap();
        assert!(original[0].contains(turned) && original[1].contains(requested));
        assert!(original[2].contains(refused));
        assert!(original.iter().all(|h| h.len() == 13));
    }

    #[test]
    fn unplayed_refusal_is_known_even_if_the_dealer_withdrew() {
        let mut known = [Hand::default(); 4];
        let turned = Card::parse("HA").unwrap();
        let refused = Card::parse("S2").unwrap();
        play_evidence(
            &mut known,
            &[],
            PlayerId(0),
            ContractKind::Miserie,
            [false, true, false, false],
            Some(PlayerId(0)),
            Some(turned),
            HashMap::new(),
            None,
            vec![(refused.text(), 1)],
        )
        .unwrap();
        assert!(known[0].contains(turned) && known[1].contains(refused));
    }
}

fn contract_utility_value(
    kind: ContractKind,
    target: u8,
    side_tricks: u8,
    declarer_tricks: u8,
) -> Result<i32, String> {
    let utility = match kind {
        ContractKind::VraagWithPartner => match side_tricks {
            13 => 14,
            8..=12 => 2 + i32::from(side_tricks) - 8,
            _ => 2 * i32::from(side_tricks) - 20,
        },
        ContractKind::Troel => match side_tricks {
            13 => 28,
            8..=12 => 4 + 2 * (i32::from(side_tricks) - 8),
            _ => 2 * i32::from(side_tricks) - 20,
        },
        ContractKind::VraagAlone => match side_tricks {
            13 => 20,
            5..=12 => 2 + i32::from(side_tricks) - 5,
            _ => 2 * i32::from(side_tricks) - 12,
        },
        ContractKind::Troela => match side_tricks {
            13 => 24,
            9..=12 => 4 + 2 * (i32::from(side_tricks) - 9),
            _ => 2 * i32::from(side_tricks) - 22,
        },
        ContractKind::Piccolo => {
            if declarer_tricks == 1 {
                5
            } else {
                -5
            }
        }
        ContractKind::Miserie => {
            if declarer_tricks == 0 {
                7
            } else {
                -7
            }
        }
        ContractKind::MiserieOnTable => {
            if declarer_tricks == 0 {
                14
            } else {
                -14
            }
        }
        ContractKind::Abondance => {
            let points = match target {
                9 => 5,
                10 => 6,
                11 => 8,
                12 => 9,
                _ => {
                    return Err(format!(
                        "unsupported Abondance target {target}; expected 9–12"
                    ))
                }
            };
            if side_tricks >= target {
                points
            } else {
                -points
            }
        }
        ContractKind::Solo => {
            if declarer_tricks == 13 {
                25
            } else {
                -25
            }
        }
        ContractKind::SoloSlim => {
            if declarer_tricks == 13 {
                30
            } else {
                -30
            }
        }
    };
    Ok(utility)
}

#[pyfunction]
fn contract_utility_fast(
    contract: &str,
    target: u8,
    side_tricks: u8,
    declarer_tricks: u8,
) -> PyResult<i32> {
    let kind = ContractKind::parse(contract).map_err(pyo3::exceptions::PyValueError::new_err)?;
    kind.validate_target(contract, target)
        .map_err(pyo3::exceptions::PyValueError::new_err)?;
    if side_tricks > 13
        || declarer_tricks > side_tricks
        || (!kind.is_partnership() && side_tricks != declarer_tricks)
    {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "inconsistent trick totals",
        ));
    }
    contract_utility_value(kind, target, side_tricks, declarer_tricks)
        .map_err(pyo3::exceptions::PyValueError::new_err)
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
struct Bid {
    action: BidAction,
    trump: Option<Suit>,
}

/// Responses are contiguous clockwise. A pass or match uses one turn.
/// A fresh bid gives all three other seats a new turn, even after a pass.
#[derive(Clone, Copy, Debug)]
struct AuctionState {
    contract_ranks: bool,
    dealer: u8,
    turned: Card,
    cursor: u8,
    remaining: u8,
    standing: [bool; 4],
    primary: Option<u8>,
    bid: Bid,
}

impl AuctionState {
    fn new(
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
            contract_ranks: false,
            remaining: 4,
            standing: [false; 4],
            primary,
            bid: Bid {
                action,
                trump: None,
            },
        })
    }

    fn next_bidder(&self) -> Option<u8> {
        (self.remaining > 0).then_some(self.cursor)
    }

    fn invitation(&self) -> Option<BidAction> {
        use BidAction::*;
        match self.bid.action {
            Vraag => Some(Meegaan),
            a @ (Piccolo | Miserie | MiserieOpTafel)
                if self.standing.iter().filter(|v| **v).count() < 3 =>
            {
                Some(a)
            }
            _ => None,
        }
    }

    fn legal_bids(&self) -> Vec<Bid> {
        use BidAction::*;
        if self.remaining == 0 {
            return Vec::new();
        }
        let current = self.bid.action;
        let invitation = self.invitation();
        let level = current.priority();
        let mut bids = Vec::new();
        for (action, _) in BidAction::ACTIONS {
            let same = action == current;
            let legal = match action {
                Pass => true,
                Troel | Troela => false,
                Vraag => level == 0,
                Meegaan => invitation == Some(Meegaan),
                Piccolo | Miserie | MiserieOpTafel if same => invitation == Some(action),
                Abondance(_) if same => self.bid.trump != Some(self.turned.suit),
                _ => action.priority() > level,
            };
            if !legal {
                continue;
            }
            let mut add = |trump| bids.push(Bid { action, trump });
            match action {
                Vraag | SoloSlim => add(Some(self.turned.suit)),
                Abondance(_) if same => add(Some(self.turned.suit)),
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

    fn replay(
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
    fn advance(&mut self, seat: u8, bid: Bid) {
        use BidAction::*;
        debug_assert_eq!(self.next_bidder(), Some(seat));
        self.cursor = (seat + 1) % 4;
        if bid.action == Pass {
            self.remaining -= 1;
            return;
        }
        if self.invitation() == Some(bid.action) {
            self.remaining -= 1;
        } else {
            // Includes an equal Abondance improved to the turned suit.
            self.standing = [false; 4];
            self.primary = Some(seat);
            self.remaining = if bid.action == SoloSlim { 0 } else { 3 };
        }
        self.standing[seat as usize] = true;
        self.bid = bid;
    }

    fn resolve(&self, deal: &[Hand; 4]) -> Result<Option<ContractSpec>, String> {
        if self.next_bidder().is_some() {
            return Err("auction still needs a response".into());
        }
        self.standing_contract(deal)
    }

    // Private trials can price a provisional contract before the table closes.
    fn standing_contract(&self, deal: &[Hand; 4]) -> Result<Option<ContractSpec>, String> {
        use BidAction::*;
        let Some(d) = self.primary else {
            return Ok(None);
        };
        let left = (self.dealer + 1) % 4;
        let turned = Some(self.turned.suit);
        let action = self.bid.action;
        let spec = match action {
            Pass => return Ok(None),
            Vraag => ContractSpec::new(d, None, "Vraag alleen", 5, turned, left)?,
            Meegaan => {
                let partner = (0..4)
                    .find(|&p| p != d && self.standing[p as usize])
                    .ok_or("missing Vraag partner")?;
                ContractSpec::new(d, Some(partner), "Vraag + meegaan", 8, turned, left)?
            }
            Piccolo | Miserie | MiserieOpTafel => {
                let mut spec = ContractSpec::new(
                    d,
                    None,
                    action.label(),
                    u8::from(action == Piccolo),
                    None,
                    left,
                )?;
                spec.independent = self.standing;
                spec
            }
            Abondance(n) => ContractSpec::new(d, None, action.label(), n, self.bid.trump, d)?,
            Solo | SoloSlim => ContractSpec::new(d, None, action.label(), 13, self.bid.trump, d)?,
            Troel | Troela => {
                let (p, card) = (0..4)
                    .find_map(|p| troel_forced_card(deal, action.label(), d, p).map(|c| (p, c)))
                    .ok_or("deal contradicts declaration")?;
                ContractSpec::new(
                    d,
                    Some(p),
                    action.label(),
                    if action == Troel { 8 } else { 9 },
                    Some(card.suit),
                    p,
                )?
                .with_forced_lead(card)?
            }
        };
        Ok(Some(spec))
    }
}
/// A resolved terminal contract with cross-field invariants checked once.
/// A Troel/Troela opening is a rule-defined event, not an ordinary card choice.
/// Keeping leader, card and trump together prevents them drifting independently.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
struct ForcedOpening {
    leader: PlayerId,
    card: Card,
    trump: Suit,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
struct ContractSpec {
    kind: ContractKind,
    target: u8,
    declarer: PlayerId,
    partner: Option<PlayerId>,
    trump: Option<Suit>,
    opening_leader: PlayerId,
    forced_opening: Option<ForcedOpening>,
    independent: [bool; 4],
}
impl ContractSpec {
    fn new(
        declarer: u8,
        partner: Option<u8>,
        label: &str,
        target: u8,
        trump: Option<Suit>,
        leader: u8,
    ) -> Result<Self, String> {
        let declarer = PlayerId::try_from(declarer)?;
        let partner = partner.map(PlayerId::try_from).transpose()?;
        let opening_leader = PlayerId::try_from(leader)?;
        let kind = ContractKind::parse(label)?;
        kind.validate_target(label, target)?;
        kind.validate_partner(declarer, partner)?;
        kind.validate_trump(trump)?;
        if matches!(kind, ContractKind::Troel | ContractKind::Troela)
            && partner != Some(opening_leader)
        {
            return Err("forced partnership lead must be made by the partner".into());
        }
        Ok(Self {
            kind,
            target,
            declarer,
            partner,
            trump,
            opening_leader,
            forced_opening: None,
            independent: std::array::from_fn(|i| kind.independent() && i == declarer.0 as usize),
        })
    }
    fn with_forced_lead(mut self, card: Card) -> Result<Self, String> {
        if !matches!(self.kind, ContractKind::Troel | ContractKind::Troela) {
            return Err("a forced opening card is only valid for Troel/Troela".into());
        }
        if self.partner != Some(self.opening_leader) {
            return Err("Troel/Troela partner must make the forced opening lead".into());
        }
        let trump = if self.kind == ContractKind::Troela {
            Suit::Hearts
        } else {
            self.trump.ok_or("Troel requires trump")?
        };
        if card.suit != trump
            || (self.kind == ContractKind::Troel && card.rank != Rank::Ace)
            || (self.kind == ContractKind::Troela && card.rank > Rank::King)
        {
            return Err("forced opening card is inconsistent with Troel/Troela trump rules".into());
        }
        self.forced_opening = Some(ForcedOpening {
            leader: self.opening_leader,
            card,
            trump,
        });
        Ok(self)
    }
}

#[derive(Clone, Copy, Debug, Default)]
struct OnlineStats {
    n: u64,
    sum_w: f64,
    sum_w2: f64,
    mean_value: f64,
    m2: f64,
    wins_w: f64,
}
impl OnlineStats {
    fn add(&mut self, value: f64, positive: bool, weight: f64) {
        if weight <= 0.0 {
            return;
        }
        self.n += 1;
        self.sum_w += weight;
        self.sum_w2 += weight * weight;
        // Weighted Welford updates preserve zero variance for constant
        // samples without subtracting nearly equal second moments.
        let delta = value - self.mean_value;
        self.mean_value += (weight / self.sum_w) * delta;
        self.m2 += weight * delta * (value - self.mean_value);
        if positive {
            self.wins_w += weight;
        }
    }
    fn mean(self) -> f64 {
        self.mean_value
    }
    fn effective_n(self) -> f64 {
        if self.sum_w2 > 0.0 {
            self.sum_w * self.sum_w / self.sum_w2
        } else {
            0.0
        }
    }
    fn standard_error(self) -> f64 {
        if self.n < 2 || self.sum_w <= 0.0 {
            return f64::INFINITY;
        }
        ((self.m2 / self.sum_w).max(0.0) / self.effective_n().max(1.0)).sqrt()
    }
    #[cfg(test)]
    fn radius(self) -> f64 {
        1.96 * self.standard_error()
    }
    fn card_bounds(self) -> (f64, f64) {
        let radius = 3.25 * self.standard_error();
        (self.mean() - radius, self.mean() + radius)
    }
}

/// Each independent contract settles against all three other seats, including
/// the other declarers. Contributions from the separate contracts add up.
fn independent_changes(won: [u8; 4], spec: ContractSpec) -> Result<[i32; 4], String> {
    independent_settlement(won, spec.kind, spec.target, spec.independent)
}

fn independent_settlement(
    won: [u8; 4],
    kind: ContractKind,
    target: u8,
    independent: [bool; 4],
) -> Result<[i32; 4], String> {
    let mut changes = [0; 4];
    for (p, tricks) in won.into_iter().enumerate() {
        if independent[p] {
            let unit = contract_utility_value(kind, target, tricks, tricks)?;
            for score in &mut changes {
                *score -= unit;
            }
            changes[p] += 4 * unit;
        }
    }
    Ok(changes)
}

fn score_for_seat(won: [u8; 4], spec: ContractSpec, seat: u8) -> Result<f64, String> {
    if spec.kind.independent() {
        return Ok(independent_changes(won, spec)?[seat as usize] as f64);
    }
    let declarer = spec.declarer.0;
    let partner = spec.partner.map(|p| p.0);
    let side = won[declarer as usize] + partner.map(|p| won[p as usize]).unwrap_or(0);
    let utility =
        contract_utility_value(spec.kind, spec.target, side, won[declarer as usize])? as f64;
    Ok(if let Some(p) = partner {
        if declarer == seat || p == seat {
            utility
        } else {
            -utility
        }
    } else if declarer == seat {
        3.0 * utility
    } else {
        -utility
    })
}

/// Public cards constrain the deal used for play, even when already played.
/// The exchange is reversed only for auction evidence and ace-count checks.
fn record_owner(
    known: &mut [Hand; 4],
    records: &[(u8, Card)],
    owner: PlayerId,
    card: Card,
) -> Result<(), String> {
    if let Some((seat, _)) = records.iter().find(|(_, played)| *played == card) {
        if *seat != owner.0 {
            return Err("wrong player of a public card".into());
        }
    } else {
        let hand = &mut known[owner.0 as usize];
        if !hand.contains(card) {
            hand.insert(card)?;
        }
    }
    Ok(())
}

#[allow(clippy::too_many_arguments)]
fn play_evidence(
    known: &mut [Hand; 4],
    records: &[(u8, Card)],
    seat: PlayerId,
    kind: ContractKind,
    players: [bool; 4],
    dealer: Option<PlayerId>,
    turned: Option<Card>,
    visible: HashMap<u8, Vec<String>>,
    exchange: Option<(String, String, u8)>,
    refused: Vec<(String, u8)>,
) -> Result<Option<sampling::Exchange>, String> {
    let shown: [bool; 4] = std::array::from_fn(|i| visible.contains_key(&(i as u8)));
    let mut exposed = parse_seat_map(visible)?;
    for (p, hand) in exposed.iter_mut().enumerate() {
        let shown = shown[p];
        if kind == ContractKind::MiserieOnTable && players[p] {
            if !shown && p == seat.0 as usize {
                *hand = known[p];
            }
            if (!shown && p != seat.0 as usize)
                || (p == seat.0 as usize && *hand != known[p])
                || hand.len() as usize + records.iter().filter(|(s, _)| *s as usize == p).count()
                    != 13
            {
                return Err("every open declarer must expose their complete remaining hand".into());
            }
            known[p] = *hand;
        } else if shown {
            return Err("only open Miserie declarers expose their hands".into());
        }
    }

    let Some(turned) = turned else {
        if exchange.is_some() || !refused.is_empty() {
            return Err("exchange evidence requires a turned card".into());
        }
        return Ok(None);
    };
    let dealer = dealer.ok_or("turned card requires dealer")?;
    let mut public = HashSet::from([turned]);
    let swap = if let Some((given, wanted, holder)) = exchange {
        let owner = PlayerId::try_from(holder)?;
        let requested = Card::parse(&wanted)?;
        if kind != ContractKind::Miserie
            || !players[dealer.0 as usize]
            || owner == dealer
            || Card::parse(&given)? != turned
            || !public.insert(requested)
        {
            return Err("invalid closed Miserie dealer exchange".into());
        }
        record_owner(known, records, owner, turned)?;
        record_owner(known, records, dealer, requested)?;
        Some(sampling::Exchange {
            dealer,
            owner,
            turned,
            requested,
        })
    } else {
        record_owner(known, records, dealer, turned)?;
        None
    };
    // A dealer who withdrew after a refusal need not be a declarer anymore.
    for (text, holder) in refused {
        let owner = PlayerId::try_from(holder)?;
        let card = Card::parse(&text)?;
        if kind != ContractKind::Miserie
            || !players[owner.0 as usize]
            || owner == dealer
            || !public.insert(card)
        {
            return Err("invalid refused exchange request".into());
        }
        record_owner(known, records, owner, card)?;
    }
    Ok(swap)
}

#[cfg(test)]
fn original_hands(
    deal: &[Hand; 4],
    records: &[(u8, Card)],
    swap: Option<sampling::Exchange>,
) -> Result<[Hand; 4], String> {
    let mut original = *deal;
    for &(seat, card) in records {
        original[seat as usize].insert(card)?;
    }
    if let Some(swap) = swap {
        swap.restore(&mut original)?;
    }
    Ok(original)
}

fn play_history(records: &[(u8, Card)], void_mask: &mut [u8; 4]) -> [Hand; 4] {
    let mut played_by = [Hand::default(); 4];
    for trick in records.chunks(4) {
        let lead = trick[0].1.suit;
        for &(p, card) in trick {
            played_by[p as usize].0 |= 1 << card.index();
            if lead != card.suit {
                void_mask[p as usize] |= 1 << lead as u8;
            }
        }
    }
    played_by
}

#[pyfunction]
#[pyo3(signature = (contract, target, tricks_won, declarer, partner=None, miserie_players=None))]
fn score_game_fast(
    contract: &str,
    target: u8,
    tricks_won: Vec<u8>,
    declarer: u8,
    partner: Option<u8>,
    miserie_players: Option<Vec<u8>>,
) -> PyResult<(Option<i32>, Vec<i32>)> {
    let declarer = PlayerId::try_from(declarer).map_err(pyo3::exceptions::PyValueError::new_err)?;
    let partner = partner
        .map(PlayerId::try_from)
        .transpose()
        .map_err(pyo3::exceptions::PyValueError::new_err)?;
    if partner == Some(declarer) {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "declarer cannot be their own partner",
        ));
    }
    if tricks_won.len() != 4 || tricks_won.iter().map(|v| *v as usize).sum::<usize>() > 13 {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "scoring requires four trick totals summing to at most 13",
        ));
    }
    let won: [u8; 4] = tricks_won
        .try_into()
        .map_err(|_| pyo3::exceptions::PyValueError::new_err("four trick totals required"))?;
    let contract = if contract == "Vraag" && partner.is_none() {
        "Vraag alleen"
    } else {
        contract
    };
    let kind = ContractKind::parse(contract).map_err(pyo3::exceptions::PyValueError::new_err)?;
    kind.validate_partner(declarer, partner)
        .map_err(pyo3::exceptions::PyValueError::new_err)?;
    kind.validate_target(contract, target)
        .map_err(pyo3::exceptions::PyValueError::new_err)?;
    let mask = declarer_mask(kind, declarer, miserie_players.as_deref())
        .map_err(pyo3::exceptions::PyValueError::new_err)?;
    if !search::payouts_fixed(
        kind,
        target,
        declarer.0,
        mask,
        won,
        13 - won.iter().sum::<u8>(),
    ) {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "remaining tricks can change settlement",
        ));
    }
    if mask.iter().filter(|v| **v).count() > 1 {
        let changes = independent_settlement(won, kind, target, mask)
            .map_err(pyo3::exceptions::PyValueError::new_err)?;
        return Ok((None, changes.to_vec()));
    }
    let side = won[declarer.0 as usize] + partner.map(|p| won[p.0 as usize]).unwrap_or(0);
    let utility = contract_utility_value(kind, target, side, won[declarer.0 as usize])
        .map_err(pyo3::exceptions::PyValueError::new_err)?;
    let changes = if let Some(p) = partner {
        let mut v = vec![-utility; 4];
        v[declarer.0 as usize] = utility;
        v[p.0 as usize] = utility;
        v
    } else {
        let mut v = vec![-utility; 4];
        v[declarer.0 as usize] = 3 * utility;
        v
    };
    if changes.iter().sum::<i32>() != 0 {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "score settlement is not zero-sum",
        ));
    }
    Ok((Some(utility), changes))
}

#[cfg(test)]
mod auction_engine_tests {
    use super::*;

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
    fn partnership_utility_applies_once_per_seat() {
        let troel = ContractSpec::new(0, Some(2), "Troel", 8, Some(Suit::Hearts), 2).unwrap();
        assert_eq!(score_for_seat([4, 3, 4, 2], troel, 0).unwrap(), 4.0);
        let troela = ContractSpec::new(1, Some(3), "Troela", 9, Some(Suit::Hearts), 3).unwrap();
        for (total, amount) in [(0, -22), (7, -8), (8, -6), (9, 4), (10, 6), (13, 24)] {
            assert_eq!(
                score_for_seat([13 - total, total, 0, 0], troela, 0).unwrap(),
                -f64::from(amount)
            );
        }
    }

    #[test]
    fn independent_declarers_settle_each_contract_separately() {
        for (kind, target, stake) in [
            ("Piccolo", 1, 5),
            ("Miserie", 0, 7),
            ("Miserie op tafel", 0, 14),
        ] {
            let mut spec = ContractSpec::new(0, None, kind, target, None, 1).unwrap();
            spec.independent[2] = true;
            assert_eq!(
                independent_changes([target, 4, target, 9 - 2 * target], spec).unwrap(),
                [2 * stake, -2 * stake, 2 * stake, -2 * stake]
            );
            assert_eq!(
                independent_changes([target, 4, 2, 7 - target], spec).unwrap(),
                [4 * stake, 0, -4 * stake, 0]
            );
            spec.independent[1] = true;
            assert_eq!(
                independent_changes([target, target, 2, 11 - 2 * target], spec).unwrap(),
                [3 * stake, 3 * stake, -5 * stake, -stake]
            );
            assert_eq!(
                independent_changes([2, 4, 2, 5], spec).unwrap(),
                [-stake, -stake, -stake, 3 * stake]
            );
        }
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
    fn settlement_progressions_and_sweeps() {
        use ContractKind::*;
        for (kind, target, loss, sweep) in [
            (VraagAlone, 5, -12, 20),
            (VraagWithPartner, 8, -20, 14),
            (Troel, 8, -20, 28),
            (Troela, 9, -22, 24),
        ] {
            for t in 0..target {
                assert_eq!(
                    contract_utility_value(kind, target, t, t),
                    Ok(loss + 2 * i32::from(t))
                );
            }
            assert_eq!(contract_utility_value(kind, target, 13, 13), Ok(sweep));
        }
        for (target, points) in [(9, 5), (10, 6), (11, 8), (12, 9)] {
            assert_eq!(
                contract_utility_value(Abondance, target, target, target),
                Ok(points)
            );
            assert_eq!(contract_utility_value(Abondance, target, 0, 0), Ok(-points));
        }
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

    #[test]
    fn constant_weighted_outcomes_keep_exact_ties() {
        let mut stats = OnlineStats::default();
        for i in 1..=128 {
            stats.add(-14.0, false, 0.07 / f64::from(i));
        }
        assert_eq!(stats.mean(), -14.0);
        assert_eq!(stats.radius(), 0.0);
        assert_eq!(stats.card_bounds(), (-14.0, -14.0));
    }

    #[test]
    fn weighted_auction_statistics_use_effective_sample_size() {
        let mut stats = OnlineStats::default();
        stats.add(2.0, true, 1.0);
        stats.add(-1.0, false, 0.5);
        assert_eq!(stats.n, 2);
        assert!((stats.effective_n() - 1.8).abs() < 1e-9);
        assert!(stats.mean() > 0.0);
        assert!(stats.radius().is_finite());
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

#[cfg(test)]
mod contract_spec_tests {
    use super::*;

    #[test]
    fn contract_spec_rejects_inconsistent_partnership_and_targets() {
        assert!(ContractSpec::new(0, Some(0), "Troel", 8, Some(Suit::Hearts), 0).is_err());
        assert!(ContractSpec::new(0, None, "Troel", 8, Some(Suit::Hearts), 1).is_err());
        assert!(ContractSpec::new(0, None, "Solo", 12, Some(Suit::Spades), 0).is_err());
        assert!(ContractSpec::new(0, Some(2), "Troel", 8, Some(Suit::Hearts), 1).is_err());
        assert!(ContractSpec::new(0, Some(2), "Troel", 8, Some(Suit::Hearts), 2).is_ok());
    }

    #[test]
    fn unknown_auction_actions_are_rejected() {
        assert!(BidAction::parse("Not a contract").is_err());
        assert!(BidAction::parse("Abondance 13").is_err());
    }
}
