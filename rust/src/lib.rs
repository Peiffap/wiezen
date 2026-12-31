//! Typed, allocation-light Wiezen simulation primitives.
//!
//! Invariants are represented in types where practical: cards are validated at
//! construction, seats cannot be outside 0..4, hands are 52-bit sets, and a
//! trick can contain at most four distinct player plays.
use pyo3::prelude::*;

mod auction;
mod belief;
mod bidding;
mod bindings;
mod budget;
mod card_api;
mod decision;
mod evidence;
mod exchange_review;
mod likelihoods;
mod manual;
mod ordered;
mod profile;
mod public_auction;
mod rules_api;
mod sampling;
mod scoring;
mod search;
mod seeded;
#[cfg(feature = "rl")]
mod table;
mod transitions;
mod tree;

use belief::Belief;
#[cfg(test)]
use bidding::troel_forced_card;
use bidding::{AuctionState, Bid, BidAction};
use rand::{rngs::StdRng, RngExt, SeedableRng};
use sampling::DealSampler;
use scoring::{contract_utility_value, score_for_seat};
use std::collections::HashMap;
#[cfg(test)]
use std::collections::HashSet;

type CardSample = (usize, [u8; 4]);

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
        let rank_text = chars.as_str();
        let suit = Suit::parse(suit_char).ok_or_else(|| format!("invalid suit: {s}"))?;
        let rank = Rank::parse(rank_text).ok_or_else(|| format!("invalid rank: {s}"))?;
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
    // Display labels may carry a parenthesized suit. The target still
    // belongs to the bid, including when a separate target is supplied.
    fn bid_label(label: &str) -> &str {
        let label = label.trim();
        label
            .strip_suffix(')')
            .and_then(|s| s.rsplit_once('('))
            .filter(|(_, suit)| !suit.contains(['(', ')']))
            .map_or(label, |(bid, _)| bid.trim_end())
    }

    /// Resolve recorded labels against the same bids used at the table.
    /// The short label "Vraag" depends on whether a partner joined.
    fn resolve(label: &str, target: Option<u8>, joined: bool) -> Result<(Self, u8), String> {
        let bid = match Self::bid_label(label) {
            "Vraag alleen" | "Alleen" => BidAction::Vraag,
            "Vraag + meegaan" => BidAction::Meegaan,
            "Vraag" if joined => BidAction::Meegaan,
            "High-heart variant" => BidAction::Troela,
            "Open Miserie" => BidAction::MiserieOpTafel,
            "Abondance" => {
                let level = target.ok_or("Abondance requires a target")?;
                let bid = BidAction::Abondance(level);
                if !BidAction::ACTIONS.iter().any(|&(action, _)| action == bid) {
                    return Err(format!("invalid target {level} for Abondance"));
                }
                bid
            }
            name => BidAction::parse(name)
                .map_err(|_| format!("unsupported simulation contract: {label}"))?,
        };
        let (kind, goal) = bid
            .contract()
            .ok_or_else(|| format!("unsupported simulation contract: {label}"))?;
        if let Some(value) = target.filter(|&value| value != goal) {
            if kind == Self::Abondance {
                return Err("Abondance target does not match bid label".into());
            }
            return Err(format!("invalid target {value} for {}", kind.label()));
        }
        Ok((kind, goal))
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

    fn is_partnership(self) -> bool {
        matches!(self, Self::VraagWithPartner | Self::Troel | Self::Troela)
    }
    fn independent(self) -> bool {
        matches!(self, Self::Miserie | Self::MiserieOnTable | Self::Piccolo)
    }
    fn display(self, target: u8) -> &'static str {
        if self == Self::Abondance {
            BidAction::Abondance(target).label()
        } else {
            self.label()
        }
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
const ACES: u64 = (1 << 12) | (1 << 25) | (1 << 38) | (1 << 51);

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
    fn declaration(self) -> Option<&'static str> {
        match (self.0 & ACES).count_ones() {
            3 => Some("Troel"),
            4 => Some("Troela"),
            _ => None,
        }
    }

    fn partner_lead(self, label: &str) -> Result<Card, String> {
        match label {
            "Troel" => {
                let mut aces = self.cards().filter(|c| c.rank == Rank::Ace);
                if let (Some(ace), None) = (aces.next(), aces.next()) {
                    return Ok(ace);
                }
                Err("Troel partner must hold exactly one ace".into())
            }
            "Troela" => self
                .cards()
                .filter(|c| c.suit == Suit::Hearts)
                .max_by_key(|c| c.rank)
                .ok_or_else(|| "Troela partner must hold the highest outside heart".into()),
            _ => Err("expected Troel or Troela".into()),
        }
    }

    fn following(self, lead: Suit) -> Self {
        let suited = self.0 & (0x1fff << (13 * lead as u8));
        if suited == 0 {
            self
        } else {
            Self(suited)
        }
    }
    fn contains(self, c: Card) -> bool {
        self.0 & (1u64 << c.index()) != 0
    }
    fn len(self) -> u32 {
        self.0.count_ones()
    }
    /// Capacity only. Ownership, voids and declarations still need validation.
    fn complete_after(self, plays: usize) -> bool {
        self.len() as usize + plays == 13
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
            ContractKind::resolve("High-heart variant", None, true)
                .unwrap()
                .0,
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

const AUCTION_POLICY: &str = "selective_vraag_v2_meegaan_v1";

// Register the CPU-bound kernels. Rayon parallelizes independent deals.
#[pymodule]
fn _wiezen_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    card_api::register(m)?;
    rules_api::register(m)?;
    public_auction::register(m)?;
    m.add("ORDERED_AUCTION", ordered::ID)?;
    m.add("PAIRED_REVIEW", 1)?;
    m.add("EXTENDED_REVIEW", true)?;
    m.add("API_VERSION", 17)?;
    m.add("RANK_GROUPING", "winning_signals_v2")?;
    m.add("AUCTION_POLICY", AUCTION_POLICY)?;
    #[cfg(feature = "rl")]
    table::register(m)?;
    m.add_class::<bindings::PublicCursor>()?;
    m.add_class::<profile::SearchProfile>()?;
    m.add_class::<budget::SearchCancelToken>()?;
    m.add_function(wrap_pyfunction!(budget::last_tree_visits, m)?)?;
    m.add_function(wrap_pyfunction!(bindings::contract_utility_fast, m)?)?;
    m.add_function(wrap_pyfunction!(bindings::evaluate, m)?)?;
    m.add_function(wrap_pyfunction!(bindings::grade_review, m)?)?;
    m.add_function(wrap_pyfunction!(bindings::review_exchange, m)?)?;
    m.add_function(wrap_pyfunction!(bindings::score_game_fast, m)?)?;
    Ok(())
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
    #[cfg(test)]
    fn new(
        declarer: u8,
        partner: Option<u8>,
        label: &str,
        target: u8,
        trump: Option<Suit>,
        leader: u8,
    ) -> Result<Self, String> {
        Self::from_bid(
            declarer,
            partner,
            ContractKind::resolve(label, Some(target), partner.is_some())?,
            trump,
            leader,
        )
    }

    fn from_bid(
        declarer: u8,
        partner: Option<u8>,
        contract: (ContractKind, u8),
        trump: Option<Suit>,
        leader: u8,
    ) -> Result<Self, String> {
        Self::from_prefix(
            PlayerId::try_from(declarer)?,
            partner.map(PlayerId::try_from).transpose()?,
            contract,
            trump,
            PlayerId::try_from(leader)?,
            None,
            None,
            None,
        )
    }

    /// Resolve a recorded opening or the partner's pending first lead using
    /// only their own holding. A contract created before play may lack both.
    #[allow(clippy::too_many_arguments)]
    fn from_prefix(
        declarer: PlayerId,
        partner: Option<PlayerId>,
        (kind, target): (ContractKind, u8),
        trump: Option<Suit>,
        opening_leader: PlayerId,
        first: Option<Card>,
        hand: Option<Hand>,
        players: Option<&[u8]>,
    ) -> Result<Self, String> {
        kind.validate_partner(declarer, partner)?;
        let opening = if let Some(name) = kind.declaration() {
            if partner != Some(opening_leader) {
                return Err("The partner must lead Troel/Troela".into());
            }
            match first {
                Some(card) => Some(card),
                None => hand.map(|cards| cards.partner_lead(name)).transpose()?,
            }
        } else {
            None
        };
        let trump = trump.or_else(|| opening.map(|c| c.suit));
        kind.validate_trump(trump)?;
        let spec = Self {
            kind,
            target,
            declarer,
            partner,
            trump,
            opening_leader,
            forced_opening: None,
            independent: declarer_mask(kind, declarer, players)?,
        };
        opening.map_or(Ok(spec), |card| spec.with_forced_lead(card))
    }
    fn public_declaration(
        self,
        declared: Option<(String, u8, Option<u8>)>,
    ) -> Result<search::Declaration<'static>, String> {
        if let Some(name) = self.kind.declaration() {
            let expected = (name, self.declarer.0, self.partner.map(|p| p.0));
            if declared
                .as_ref()
                .is_some_and(|(label, seat, partner)| (label.as_str(), *seat, *partner) != expected)
            {
                return Err("inconsistent declaration".into());
            }
            return Ok(Some(expected));
        }
        let Some((name, caller, partner)) = declared else {
            return Ok(None);
        };
        if partner.is_some() {
            return Err("overcalled declaration must keep the partner anonymous".into());
        }
        let label = ContractKind::resolve(&name, None, true)?
            .0
            .declaration()
            .ok_or("expected a declaration")?;
        Ok(Some((label, PlayerId::try_from(caller)?.0, None)))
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

fn play_history(records: &[(u8, Card)], void_mask: &mut [u8; 4]) -> Result<[Hand; 4], String> {
    let mut played = [Hand::default(); 4];
    let mut inferred = [0u8; 4];
    for trick in records.chunks(4) {
        let lead = trick[0].1.suit;
        for (offset, &(p, card)) in trick.iter().enumerate() {
            if p != (trick[0].0 + offset as u8) % 4 {
                return Err("plays must be clockwise within a trick".into());
            }
            let seat = p as usize;
            if inferred[seat] & (1 << card.suit as u8) != 0 {
                return Err(format!(
                    "seat {seat} played {} after showing void",
                    card.text()
                ));
            }
            // A void applies only after the player failed to follow suit.
            if card.suit != lead {
                inferred[seat] |= 1 << lead as u8;
            }
            played[seat].insert(card)?;
        }
    }
    for (mask, seen) in void_mask.iter_mut().zip(inferred) {
        *mask |= seen;
    }
    Ok(played)
}

#[cfg(test)]
mod statistics_tests {
    use super::*;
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
