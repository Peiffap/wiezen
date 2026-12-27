//! Typed, allocation-light Wiezen simulation primitives.
//!
//! Invariants are represented in types where practical: cards are validated at
//! construction, seats cannot be outside 0..4, hands are 52-bit sets, and a
//! trick can contain at most four distinct player plays.
use pyo3::prelude::*;

type AuctionRow = (String, Option<String>, f64, f64, Option<f64>, usize);
type CardRow = (String, f64, f64, usize, f64, f64, usize, bool);
mod auction;
mod budget;
mod open_miserie;
mod search;
mod tree;
use auction::{auction_outcomes_fast, auction_tree_advice_fast};
type CardSample = (usize, f64, f64);
use pyo3::types::PyDict;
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
    HighHeartVariant,
    Miserie,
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
            ContractKind::Troela | ContractKind::HighHeartVariant => target == 9,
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
                | ContractKind::HighHeartVariant
                | ContractKind::Abondance
                | ContractKind::SoloSlim
        );
        if kind != Self::Solo && needs_trump != trump.is_some() {
            return Err(format!(
                "trump presence is inconsistent with {}",
                kind.label()
            ));
        }
        if matches!(kind, Self::Troela | Self::HighHeartVariant) && trump != Some(Suit::Hearts) {
            return Err("Troela requires hearts as trump".into());
        }
        Ok(())
    }

    fn declaration(self) -> Option<&'static str> {
        match self {
            Self::Troel => Some("Troel"),
            Self::Troela | Self::HighHeartVariant => Some("Troela"),
            _ => None,
        }
    }

    fn parse(label: &str) -> Result<Self, String> {
        match label {
            "Vraag alleen" | "Alleen" => Ok(Self::VraagAlone),
            "Vraag + meegaan" | "Vraag" | "Meegaan" => Ok(Self::VraagWithPartner),
            "Troel" => Ok(Self::Troel),
            "Troela" => Ok(Self::Troela),
            "High-heart variant" => Ok(Self::HighHeartVariant),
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
        matches!(
            self,
            Self::VraagWithPartner | Self::Troel | Self::Troela | Self::HighHeartVariant
        )
    }
    fn avoids_tricks(self, won: u8) -> bool {
        self.independent() && (self != Self::Piccolo || won > 0)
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
            Self::HighHeartVariant => "High-heart variant",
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
    // Descending order is also the order in which the rollout policy tries bids.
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

/// A complete deal: exactly 13 cards per player, disjoint, covering all 52 cards.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Deal {
    hands: [Hand; 4],
    cards_per_hand: u32,
}
impl Deal {
    fn new(hands: [Hand; 4]) -> Result<Self, String> {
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
        Ok(Self {
            hands,
            cards_per_hand: expected,
        })
    }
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
fn legal(hand: Hand, trick: &Trick) -> Vec<Card> {
    let cards: Vec<Card> = hand.cards().collect();
    if let Some(lead) = trick.lead_suit() {
        let following: Vec<Card> = cards.iter().copied().filter(|c| c.suit == lead).collect();
        if !following.is_empty() {
            return following;
        }
    }
    cards
}
/// Route a simulated turn through the information available to that player.
fn policy_card(
    hands: &[Hand; 4],
    trick: &Trick,
    trump: Option<Suit>,
    player: PlayerId,
    sides: &[u8; 4],
    kind: ContractKind,
    won: &[u8; 4],
) -> Card {
    let p = player.0 as usize;
    if kind == ContractKind::MiserieOnTable {
        return open_miserie::choose(
            hands[p],
            player,
            trick,
            open_miserie::exposed(hands, sides),
            won,
        );
    }
    choose_card(
        hands[p],
        trick,
        trump,
        player,
        sides,
        sides[p] != 4 && kind.avoids_tricks(won[p]),
    )
}

fn choose_card(
    hand: Hand,
    trick: &Trick,
    trump: Option<Suit>,
    player: PlayerId,
    sides: &[u8; 4],
    avoid: bool,
) -> Card {
    let legal = legal(hand, trick);
    if legal.len() == 1 {
        return legal[0];
    }
    if !trick.plays.is_empty() {
        let winner = trick.winner(trump).unwrap();
        let winning = trick
            .plays
            .iter()
            .find(|p| p.player == winner)
            .unwrap()
            .card;
        let safe = sides[winner.0 as usize] == sides[player.0 as usize];
        if safe || avoid {
            return *legal
                .iter()
                .min_by_key(|c| (Some(c.suit) == trump, c.rank))
                .unwrap();
        }
        let lead = trick.lead_suit().unwrap();
        if let Some(c) = legal
            .iter()
            .filter(|c| beats(**c, winning, lead, trump))
            .min_by_key(|c| (Some(c.suit) == trump, c.rank))
        {
            return *c;
        }
        return *legal
            .iter()
            .min_by_key(|c| (Some(c.suit) == trump, c.rank))
            .unwrap();
    }
    if avoid {
        return *legal
            .iter()
            .min_by_key(|c| (c.rank, Some(c.suit) == trump))
            .unwrap();
    }
    let mut lengths = [0u8; 4];
    for c in hand.cards() {
        lengths[c.suit as usize] += 1;
    }
    *legal
        .iter()
        .max_by_key(|c| {
            (
                (c.rank as u8) >= 11,
                c.rank,
                lengths[c.suit as usize],
                Some(c.suit) == trump,
                c.suit,
            )
        })
        .unwrap()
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

/// Independent declarers have distinct goals. Only the bystanders share a side.
fn play_sides(
    kind: ContractKind,
    declarer: PlayerId,
    partner: Option<PlayerId>,
    independent: [bool; 4],
) -> [u8; 4] {
    std::array::from_fn(|i| {
        if kind.independent() {
            if independent[i] || i == declarer.0 as usize {
                i as u8
            } else {
                4
            }
        } else {
            u8::from(i != declarer.0 as usize && Some(PlayerId(i as u8)) != partner)
        }
    })
}

/// Full rollout over the supplied remaining hands. Inputs are validated before simulation.
fn simulate(
    deal: Deal,
    first: PlayerId,
    trump: Option<Suit>,
    declarer: PlayerId,
    partner: Option<PlayerId>,
    contract: &str,
    forced_opening: Option<ForcedOpening>,
) -> Result<[u8; 4], String> {
    simulate_with_declarers(
        deal,
        first,
        trump,
        declarer,
        partner,
        contract,
        forced_opening,
        [false; 4],
    )
}

#[allow(clippy::too_many_arguments)]
fn simulate_with_declarers(
    deal: Deal,
    first: PlayerId,
    trump: Option<Suit>,
    declarer: PlayerId,
    partner: Option<PlayerId>,
    contract: &str,
    forced_opening: Option<ForcedOpening>,
    independent: [bool; 4],
) -> Result<[u8; 4], String> {
    let mut hands = deal.hands;
    debug_assert!(hands.iter().all(|h| h.len() == deal.cards_per_hand));
    let kind = ContractKind::parse(contract)?;
    kind.validate_partner(declarer, partner)?;
    kind.validate_trump(trump)?;
    let sides = play_sides(kind, declarer, partner, independent);
    let forced_opening = if let Some(label) = kind.declaration() {
        if Some(first) != partner {
            return Err("Troel/Troela must be opened by the partner".into());
        }
        let card = troel_forced_card(&hands, label, declarer.0, first.0)
            .ok_or("deal contradicts Troel/Troela declaration")?;
        let expected = ForcedOpening {
            leader: first,
            card,
            trump: card.suit,
        };
        if Some(card.suit) != trump || forced_opening.is_some_and(|f| f != expected) {
            return Err("forced opening card/trump mismatch for Troel/Troela".into());
        }
        Some(expected)
    } else if forced_opening.is_some() {
        return Err("unexpected forced opening card for ordinary contract".into());
    } else {
        None
    };
    let mut won = [0u8; 4];
    let mut leader = first;
    let mut first_trick = true;
    while hands.iter().any(|h| h.len() > 0) {
        let mut trick = Trick::default();
        for off in 0..4 {
            let p = PlayerId((leader.0 + off) % 4);
            if hands[p.0 as usize].len() == 0 {
                continue;
            }
            let choose = || policy_card(&hands, &trick, trump, p, &sides, kind, &won);
            let c = if first_trick && off == 0 {
                forced_opening
                    .map(|opening| opening.card)
                    .unwrap_or_else(choose)
            } else {
                choose()
            };
            if !hands[p.0 as usize].remove(c) {
                return Err("simulated player does not hold selected card".into());
            }
            trick.push(PlayedCard { player: p, card: c })?;
        }
        if trick.plays.len() == 4 {
            leader = trick.winner(trump).unwrap();
            won[leader.0 as usize] += 1;
        }
        first_trick = false;
    }
    Ok(won)
}

#[pyfunction]
#[pyo3(signature = (hand, trick, trump=None))]
fn legal_cards_fast(
    hand: Vec<String>,
    trick: Vec<(u8, String)>,
    trump: Option<&str>,
) -> PyResult<Vec<String>> {
    parse_trump(trump).map_err(pyo3::exceptions::PyValueError::new_err)?;
    let mut h = Hand::default();
    for s in hand {
        h.insert(Card::parse(&s).map_err(pyo3::exceptions::PyValueError::new_err)?)
            .map_err(pyo3::exceptions::PyValueError::new_err)?;
    }
    let mut t = Trick::default();
    for (p, c) in trick {
        t.push(PlayedCard {
            player: PlayerId::try_from(p).map_err(pyo3::exceptions::PyValueError::new_err)?,
            card: Card::parse(&c).map_err(pyo3::exceptions::PyValueError::new_err)?,
        })
        .map_err(pyo3::exceptions::PyValueError::new_err)?;
    }
    Ok(legal(h, &t).into_iter().map(Card::text).collect())
}
#[pyfunction]
#[pyo3(signature = (trick, trump=None))]
fn trick_winner_fast(trick: Vec<(u8, String)>, trump: Option<&str>) -> PyResult<u8> {
    let mut t = Trick::default();
    for (p, c) in trick {
        t.push(PlayedCard {
            player: PlayerId::try_from(p).map_err(pyo3::exceptions::PyValueError::new_err)?,
            card: Card::parse(&c).map_err(pyo3::exceptions::PyValueError::new_err)?,
        })
        .map_err(pyo3::exceptions::PyValueError::new_err)?;
    }
    t.winner(parse_trump(trump).map_err(pyo3::exceptions::PyValueError::new_err)?)
        .map(|p| p.0)
        .ok_or_else(|| pyo3::exceptions::PyValueError::new_err("empty trick"))
}
#[pyfunction]
#[pyo3(signature = (hands, first_leader, trump, declarer, partner, contract, miserie_players=None))]
fn rollout_fast(
    hands: &Bound<'_, PyDict>,
    first_leader: u8,
    trump: Option<&str>,
    declarer: u8,
    partner: Option<u8>,
    contract: &str,
    miserie_players: Option<Vec<u8>>,
) -> PyResult<Vec<u16>> {
    let mut hs = [Hand::default(); 4];
    for (k, v) in hands.iter() {
        let seat: u8 = k.extract()?;
        let p = PlayerId::try_from(seat).map_err(pyo3::exceptions::PyValueError::new_err)?;
        let cards: Vec<String> = v.extract()?;
        for s in cards {
            hs[p.0 as usize]
                .insert(Card::parse(&s).map_err(pyo3::exceptions::PyValueError::new_err)?)
                .map_err(pyo3::exceptions::PyValueError::new_err)?;
        }
    }
    let deal = Deal::new(hs).map_err(pyo3::exceptions::PyValueError::new_err)?;
    let kind = ContractKind::parse(contract).map_err(pyo3::exceptions::PyValueError::new_err)?;
    let declarer = PlayerId::try_from(declarer).map_err(pyo3::exceptions::PyValueError::new_err)?;
    let players = declarer_mask(kind, declarer, miserie_players.as_deref())
        .map_err(pyo3::exceptions::PyValueError::new_err)?;
    let result = simulate_with_declarers(
        deal,
        PlayerId::try_from(first_leader).map_err(pyo3::exceptions::PyValueError::new_err)?,
        parse_trump(trump).map_err(pyo3::exceptions::PyValueError::new_err)?,
        declarer,
        partner
            .map(PlayerId::try_from)
            .transpose()
            .map_err(pyo3::exceptions::PyValueError::new_err)?,
        contract,
        None,
        players,
    )
    .map_err(pyo3::exceptions::PyValueError::new_err)?;
    // PyO3 maps Vec<u8> to bytes. Expose a list of trick counts instead.
    Ok(result.map(u16::from).to_vec())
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
        assert_eq!(legal(h, &t), vec![Card::parse("H2").unwrap()]);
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
    fn deal_rejects_uneven_hands() {
        let mut h = [Hand::default(); 4];
        h[0].insert(Card::parse("HA").unwrap()).unwrap();
        assert!(Deal::new(h).is_err());
    }
    #[test]
    fn full_deal_rollout_conserves_thirteen_tricks() {
        let mut hands = [Hand::default(); 4];
        for i in 0..52u8 {
            hands[(i as usize) % 4].insert(Card::from_index(i)).unwrap();
        }
        let deal = Deal::new(hands).unwrap();
        let won = simulate(
            deal,
            PlayerId(0),
            Some(Suit::Hearts),
            PlayerId(0),
            Some(PlayerId(2)),
            "Vraag + meegaan",
            None,
        )
        .unwrap();
        assert_eq!(won.iter().map(|x| *x as u16).sum::<u16>(), 13);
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

// ---------------------------------------------------------------------------
// Batched Monte Carlo primitives. These functions deliberately cross the FFI
// boundary once per batch, not once per candidate/card/trick.
// ---------------------------------------------------------------------------
use rand::rngs::StdRng;
use rand::Rng;
use rand::SeedableRng;
use rayon::prelude::*;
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

fn cards_to_strings(hands: &[Hand; 4]) -> HashMap<u8, Vec<String>> {
    (0..4u8)
        .map(|p| (p, hands[p as usize].cards().map(Card::text).collect()))
        .collect()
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

#[pyfunction]
fn sample_deals_fast(
    py: Python<'_>,
    known_hands: HashMap<u8, Vec<String>>,
    played: Vec<String>,
    played_records: Vec<(u8, String)>,
    voids: HashMap<u8, Vec<String>>,
    count: usize,
    seed: u64,
) -> PyResult<Vec<HashMap<u8, Vec<String>>>> {
    let known = parse_seat_map(known_hands).map_err(pyo3::exceptions::PyValueError::new_err)?;
    let played_cards: HashSet<Card> = played
        .iter()
        .map(|s| Card::parse(s).map_err(pyo3::exceptions::PyValueError::new_err))
        .collect::<PyResult<_>>()?;
    let records: Vec<(u8, Card)> = played_records
        .into_iter()
        .map(|(p, s)| {
            PlayerId::try_from(p).map_err(pyo3::exceptions::PyValueError::new_err)?;
            Ok((
                p,
                Card::parse(&s).map_err(pyo3::exceptions::PyValueError::new_err)?,
            ))
        })
        .collect::<PyResult<_>>()?;
    let record_cards: HashSet<Card> = records.iter().map(|(_, c)| *c).collect();
    if record_cards.len() != records.len()
        || record_cards != played_cards
        || played.len() != records.len()
    {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "played cards must match the unique cards in played_records",
        ));
    }
    let mut void_mask = [0u8; 4];
    for (p, suits) in voids {
        let seat = PlayerId::try_from(p).map_err(pyo3::exceptions::PyValueError::new_err)?;
        for s in suits {
            let mut chars = s.chars();
            let c = chars
                .next()
                .ok_or_else(|| pyo3::exceptions::PyValueError::new_err("empty void suit"))?;
            if chars.next().is_some() {
                return Err(pyo3::exceptions::PyValueError::new_err(format!(
                    "invalid void suit: {s}"
                )));
            }
            let suit = Suit::parse(c).ok_or_else(|| {
                pyo3::exceptions::PyValueError::new_err(format!("invalid void suit: {s}"))
            })?;
            void_mask[seat.0 as usize] |= 1 << (suit as u8);
        }
    }
    let sampler = DealSampler::new(known, &records, void_mask, None, None, false)
        .map_err(pyo3::exceptions::PyValueError::new_err)?;
    py.allow_threads(|| {
        (0..count)
            .into_par_iter()
            .map(|index| {
                let sample_seed =
                    seed.wrapping_add((index as u64).wrapping_mul(0x9E37_79B9_7F4A_7C15));
                let mut rng = StdRng::seed_from_u64(sample_seed);
                sampler.draw(&mut rng).map(|deal| cards_to_strings(&deal))
            })
            .collect::<Result<Vec<_>, _>>()
    })
    .map_err(pyo3::exceptions::PyValueError::new_err)
}

#[allow(clippy::too_many_arguments)]
fn validate_candidate(
    hands: [Hand; 4],
    candidate: Card,
    seat: PlayerId,
    current: &Trick,
    won: [u8; 4],
    trump: Option<Suit>,
    declarer: PlayerId,
    partner: Option<PlayerId>,
    kind: ContractKind,
) -> Result<(), String> {
    if !hands[seat.0 as usize].contains(candidate) {
        return Err("candidate card is not in acting player's hand".into());
    }
    if current.plays.len() >= 4 || current.plays.iter().any(|p| p.player == seat) {
        return Err("candidate is inconsistent with current trick".into());
    }
    if !legal(hands[seat.0 as usize], current).contains(&candidate) {
        return Err("candidate violates the follow-suit rule".into());
    }
    let completed = won.iter().map(|v| *v as usize).sum::<usize>();
    let mut trick_mask = 0u64;
    for play in &current.plays {
        let bit = 1u64 << play.card.index();
        if trick_mask & bit != 0 {
            return Err("current trick contains a duplicate card".into());
        }
        trick_mask |= bit;
        if hands.iter().any(|h| h.contains(play.card)) {
            return Err("a current-trick card is still present in a hand".into());
        }
        let lead = current.plays[0].card.suit;
        if play.card.suit != lead
            && hands[play.player.0 as usize]
                .cards()
                .any(|c| c.suit == lead)
        {
            return Err("current trick contains a revoke".into());
        }
    }
    for (p, hand) in hands.iter().enumerate() {
        let already_played = current.plays.iter().any(|play| play.player.0 as usize == p) as usize;
        let expected = 13usize
            .checked_sub(completed + already_played)
            .ok_or("too many completed/current tricks")?;
        if hand.len() as usize != expected {
            return Err(format!(
                "seat {p} has {} cards; state requires {expected}",
                hand.len()
            ));
        }
    }
    kind.validate_partner(declarer, partner)?;
    kind.validate_trump(trump)?;
    if let Some(label) = kind.declaration().filter(|_| completed == 0) {
        let mut original = hands;
        for play in &current.plays {
            original[play.player.0 as usize].insert(play.card)?;
        }
        let first = current.plays.first().copied().unwrap_or(PlayedCard {
            player: seat,
            card: candidate,
        });
        if Some(first.player) != partner
            || Some(first.card.suit) != trump
            || troel_forced_card(&original, label, declarer.0, first.player.0) != Some(first.card)
        {
            return Err("invalid forced opening".into());
        }
    }
    Ok(())
}

#[allow(clippy::too_many_arguments)]
fn candidate_to_end(
    mut hands: [Hand; 4],
    candidate: Card,
    seat: PlayerId,
    mut current: Trick,
    mut won: [u8; 4],
    trump: Option<Suit>,
    declarer: PlayerId,
    partner: Option<PlayerId>,
    kind: ContractKind,
    independent: [bool; 4],
) -> Result<[u8; 4], String> {
    validate_candidate(
        hands, candidate, seat, &current, won, trump, declarer, partner, kind,
    )?;
    hands[seat.0 as usize].remove(candidate);
    current.push(PlayedCard {
        player: seat,
        card: candidate,
    })?;
    let sides = play_sides(kind, declarer, partner, independent);
    let mut next = (seat.0 + 1) % 4;
    while current.plays.len() < 4 {
        let p = PlayerId(next);
        if hands[p.0 as usize].len() > 0 {
            let c = policy_card(&hands, &current, trump, p, &sides, kind, &won);
            hands[p.0 as usize].remove(c);
            current.push(PlayedCard { player: p, card: c })?;
        }
        next = (next + 1) % 4;
    }
    let mut leader = current.winner(trump).ok_or("empty trick")?;
    won[leader.0 as usize] += 1;
    while hands.iter().any(|h| h.len() > 0) {
        let mut trick = Trick::default();
        for offset in 0..4 {
            let p = PlayerId((leader.0 + offset) % 4);
            if hands[p.0 as usize].len() == 0 {
                continue;
            }
            let c = policy_card(&hands, &trick, trump, p, &sides, kind, &won);
            hands[p.0 as usize].remove(c);
            trick.push(PlayedCard { player: p, card: c })?;
        }
        if trick.plays.len() != 4 {
            return Err("simulated hands have unequal post-trick capacities".into());
        }
        leader = trick.winner(trump).ok_or("empty trick")?;
        won[leader.0 as usize] += 1;
    }
    Ok(won)
}

/// A review knows the outer deal. Simulated seats still see only the history
/// up to the reviewed move and their own hand. Without history this export
/// remains the previous deterministic policy for benchmark clients.
type ReviewContext = (
    Vec<(u8, String)>,
    Option<u8>,
    Option<String>,
    Option<(String, u8, Option<u8>)>,
    Option<(String, String, u8)>,
    Vec<(String, u8)>,
    u64,
);

#[pyfunction]
#[pyo3(signature = (deals, candidates, seat, trick, tricks_won, leader, trump, declarer, partner, contract, _target, miserie_players=None, review=None))]
#[allow(clippy::too_many_arguments)]
fn evaluate_candidates_fast(
    py: Python<'_>,
    deals: Vec<HashMap<u8, Vec<String>>>,
    candidates: Vec<String>,
    seat: u8,
    trick: Vec<(u8, String)>,
    tricks_won: Vec<u8>,
    leader: u8,
    trump: Option<&str>,
    declarer: u8,
    partner: Option<u8>,
    contract: &str,
    _target: u8,
    miserie_players: Option<Vec<u8>>,
    review: Option<ReviewContext>,
) -> PyResult<Vec<Vec<Vec<u16>>>> {
    let kind = ContractKind::parse(contract).map_err(pyo3::exceptions::PyValueError::new_err)?;
    kind.validate_target(contract, _target)
        .map_err(pyo3::exceptions::PyValueError::new_err)?;
    let seat = PlayerId::try_from(seat).map_err(pyo3::exceptions::PyValueError::new_err)?;
    let leader = PlayerId::try_from(leader).map_err(pyo3::exceptions::PyValueError::new_err)?;
    let declarer = PlayerId::try_from(declarer).map_err(pyo3::exceptions::PyValueError::new_err)?;
    let partner = partner
        .map(PlayerId::try_from)
        .transpose()
        .map_err(pyo3::exceptions::PyValueError::new_err)?;
    let trump = parse_trump(trump).map_err(pyo3::exceptions::PyValueError::new_err)?;
    let independent = declarer_mask(kind, declarer, miserie_players.as_deref())
        .map_err(pyo3::exceptions::PyValueError::new_err)?;
    if tricks_won.len() != 4 {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "tricks_won must contain four totals",
        ));
    }
    let won: [u8; 4] = tricks_won.try_into().map_err(|_| {
        pyo3::exceptions::PyValueError::new_err("tricks_won must contain four totals")
    })?;
    let mut current = Trick::default();
    for (p, c) in trick {
        current
            .push(PlayedCard {
                player: PlayerId::try_from(p).map_err(pyo3::exceptions::PyValueError::new_err)?,
                card: Card::parse(&c).map_err(pyo3::exceptions::PyValueError::new_err)?,
            })
            .map_err(pyo3::exceptions::PyValueError::new_err)?;
    }
    let cards: Vec<Card> = candidates
        .iter()
        .map(|s| Card::parse(s).map_err(pyo3::exceptions::PyValueError::new_err))
        .collect::<PyResult<_>>()?;
    if current.plays.is_empty() && leader != seat {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "with an empty trick, the acting player must be the leader",
        ));
    }
    if let Some(first) = current.plays.first() {
        if first.player != leader {
            return Err(pyo3::exceptions::PyValueError::new_err(
                "current trick does not start with the recorded leader",
            ));
        }
        for pair in current.plays.windows(2) {
            if pair[1].player.0 != (pair[0].player.0 + 1) % 4 {
                return Err(pyo3::exceptions::PyValueError::new_err(
                    "current trick plays are not in clockwise order",
                ));
            }
        }
        if current.plays.last().unwrap().player.0.wrapping_add(1) % 4 != seat.0 {
            return Err(pyo3::exceptions::PyValueError::new_err(
                "acting player is not next in clockwise trick order",
            ));
        }
    }
    let results: Result<Vec<Vec<Vec<u16>>>, String> = py.allow_threads(|| {
        deals
            .par_iter()
            .map(|raw| {
                let hands = parse_seat_map(raw.clone())?;
                let mut seen = 0u64;
                for h in hands {
                    if seen & h.0 != 0 {
                        return Err("sampled deal contains a card in multiple hands".into());
                    }
                    seen |= h.0;
                }
                let context = if let Some((prefix, dealer, turned, decl, exchange, refused, seed)) =
                    &review
                {
                    let records = prefix
                        .iter()
                        .map(|(p, c)| Ok((PlayerId::try_from(*p)?.0, Card::parse(c)?)))
                        .collect::<Result<Vec<_>, String>>()?;
                    if records.len()
                        != won.iter().map(|n| *n as usize).sum::<usize>() * 4 + current.plays.len()
                        || !records.ends_with(
                            &current
                                .plays
                                .iter()
                                .map(|p| (p.player.0, p.card))
                                .collect::<Vec<_>>(),
                        )
                    {
                        return Err("review prefix disagrees with current trick".into());
                    }
                    let mut public = [Hand::default(); 4];
                    let mut visible = HashMap::new();
                    if kind == ContractKind::MiserieOnTable {
                        for i in 0..4 {
                            if independent[i] {
                                public[i] = hands[i];
                                visible.insert(
                                    i as u8,
                                    raw.get(&(i as u8)).ok_or("missing exposed hand")?.clone(),
                                );
                            }
                        }
                    }
                    let swap = play_evidence(
                        &mut public,
                        &records,
                        seat,
                        kind,
                        independent,
                        dealer.map(PlayerId::try_from).transpose()?,
                        turned.as_deref().map(Card::parse).transpose()?,
                        visible,
                        exchange.clone(),
                        refused.clone(),
                    )?;
                    let declaration = kind
                        .declaration()
                        .map(|c| (c, declarer.0, partner.map(|p| p.0)))
                        .or_else(|| decl.as_ref().map(|(c, d, p)| (c.as_str(), *d, *p)));
                    if kind.declaration().is_none()
                        && declaration.is_some_and(|(_, _, p)| p.is_some())
                    {
                        return Err("overcalled declaration must remain anonymous".into());
                    }
                    let opening = kind.declaration().and_then(|_| {
                        records
                            .first()
                            .map(|r| r.1)
                            .or_else(|| cards.first().copied())
                    });
                    let mut voids = [0; 4];
                    let played = play_history(&records, &mut voids);
                    DealSampler::with_exchange(
                        hands,
                        &records,
                        voids,
                        declaration,
                        opening,
                        turned.is_some(),
                        swap,
                    )?;
                    if (0..4).any(|p| public[p].0 & !hands[p].0 != 0) {
                        return Err("wrong owner in reviewed deal".into());
                    }
                    let spec = ContractSpec {
                        kind,
                        target: _target,
                        declarer,
                        partner,
                        trump,
                        independent,
                        opening_leader: leader,
                        forced_opening: None,
                    };
                    let info = search::Evidence {
                        settlement_tiebreak: false,
                        public,
                        played,
                        voids,
                        declaration,
                        opening,
                        complete: turned.is_some(),
                        swap,
                    };
                    Some((info, search::Position::new(spec, won, &current), *seed))
                } else {
                    None
                };
                let mut per_candidate = Vec::with_capacity(cards.len());
                for candidate in &cards {
                    let totals = if let Some((info, pos, seed)) = context {
                        validate_candidate(
                            hands, *candidate, seat, &current, won, trump, declarer, partner, kind,
                        )?;
                        info.play(
                            pos,
                            hands,
                            Some(*candidate),
                            &mut StdRng::seed_from_u64(seed),
                            false,
                        )?
                    } else {
                        candidate_to_end(
                            hands,
                            *candidate,
                            seat,
                            current.clone(),
                            won,
                            trump,
                            declarer,
                            partner,
                            kind,
                            independent,
                        )?
                    };
                    per_candidate.push(totals.map(u16::from).to_vec());
                }
                Ok(per_candidate)
            })
            .collect()
    });
    results.map_err(pyo3::exceptions::PyValueError::new_err)
}

// Register the CPU-bound kernels; Rayon parallelizes independent deals/scenarios.
#[pymodule]
fn _wiezen_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("API_VERSION", 9)?;
    m.add_function(wrap_pyfunction!(budget::last_tree_visits, m)?)?;
    m.add_function(wrap_pyfunction!(legal_cards_fast, m)?)?;
    m.add_function(wrap_pyfunction!(trick_winner_fast, m)?)?;
    m.add_function(wrap_pyfunction!(rollout_fast, m)?)?;
    m.add_function(wrap_pyfunction!(sample_deals_fast, m)?)?;
    m.add_function(wrap_pyfunction!(evaluate_candidates_fast, m)?)?;
    m.add_function(wrap_pyfunction!(contract_utility_fast, m)?)?;
    m.add_function(wrap_pyfunction!(auction_tree_advice_fast, m)?)?;
    m.add_function(wrap_pyfunction!(auction_outcomes_fast, m)?)?;
    m.add_function(wrap_pyfunction!(recommend_fast, m)?)?;
    m.add_function(wrap_pyfunction!(search::exchange_request_fast, m)?)?;
    m.add_function(wrap_pyfunction!(score_game_fast, m)?)?;
    m.add_function(wrap_pyfunction!(rollouts_for_deal_fast, m)?)?;
    m.add_function(wrap_pyfunction!(rollouts_batch_fast, m)?)?;
    Ok(())
}

#[cfg(test)]
mod monte_carlo_tests {
    use super::*;

    #[test]
    fn hindsight_and_full_rollouts_use_the_same_independent_policy() {
        let hands = DealSampler::new([Hand::default(); 4], &[], [0; 4], None, None, true)
            .unwrap()
            .draw(&mut StdRng::seed_from_u64(92))
            .unwrap();
        let leader = PlayerId(2);
        let primary = PlayerId(0);
        for kind in [
            ContractKind::Piccolo,
            ContractKind::Miserie,
            ContractKind::MiserieOnTable,
        ] {
            let players = declarer_mask(kind, primary, Some(&[0, 2, 3])).unwrap();
            let sides = play_sides(kind, primary, None, players);
            assert_eq!(sides, [0, 4, 2, 3]);
            let candidate = policy_card(
                &hands,
                &Trick::default(),
                None,
                leader,
                &sides,
                kind,
                &[0; 4],
            );
            let totals = candidate_to_end(
                hands,
                candidate,
                leader,
                Trick::default(),
                [0; 4],
                None,
                primary,
                None,
                kind,
                players,
            )
            .unwrap();
            let full = simulate_with_declarers(
                Deal::new(hands).unwrap(),
                leader,
                None,
                primary,
                None,
                kind.label(),
                None,
                players,
            )
            .unwrap();
            assert_eq!(totals, full);
            assert_eq!(totals.iter().sum::<u8>(), 13);
        }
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

    #[test]
    fn candidate_rollout_conserves_all_tricks() {
        let mut hands = [Hand::default(); 4];
        for i in 0..52u8 {
            hands[(i as usize) % 4].insert(Card::from_index(i)).unwrap();
        }
        let candidate = hands[0].cards().next().unwrap();
        let result = candidate_to_end(
            hands,
            candidate,
            PlayerId(0),
            Trick::default(),
            [0; 4],
            Some(Suit::Hearts),
            PlayerId(0),
            Some(PlayerId(2)),
            ContractKind::VraagWithPartner,
            [false; 4],
        )
        .unwrap();
        assert_eq!(result.iter().map(|v| *v as u16).sum::<u16>(), 13);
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
        ContractKind::Troela | ContractKind::HighHeartVariant => match side_tricks {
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

/// The standing bidders sit out until displaced. Only a pass permanently
/// removes a seat. A Troel declaration sets the floor but nobody has bid yet.
#[derive(Clone, Copy, Debug)]
struct AuctionState {
    dealer: u8,
    turned: Card,
    cursor: u8,
    passed: [bool; 4],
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
            passed: [false; 4],
            standing: [false; 4],
            primary,
            bid: Bid {
                action,
                trump: None,
            },
        })
    }

    fn next_bidder(&self) -> Option<u8> {
        (0..4)
            .map(|i| (self.cursor + i) % 4)
            .find(|p| !self.passed[*p as usize] && !self.standing[*p as usize])
    }

    fn legal_bids(&self) -> Vec<Bid> {
        use BidAction::*;
        let current = self.bid.action;
        let level = current.priority();
        let mut bids = Vec::new();
        for (action, _) in BidAction::ACTIONS {
            let same = action == current;
            let legal = match action {
                Pass => true,
                Troel | Troela => false,
                Vraag => level == 0,
                Meegaan => current == Vraag,
                Piccolo | Miserie | MiserieOpTafel if same => {
                    self.standing.iter().filter(|v| **v).count() < 3
                }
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
        self.cursor = (seat + 1) % 4;
        if bid.action == Pass {
            self.passed[seat as usize] = true;
            return;
        }
        if !(bid.action == Meegaan
            || (bid.action == self.bid.action
                && matches!(bid.action, Piccolo | Miserie | MiserieOpTafel)))
        {
            self.standing = [false; 4];
            self.primary = Some(seat);
        }
        self.standing[seat as usize] = true;
        self.bid = bid;
    }

    fn resolve(&self, deal: &[Hand; 4]) -> Result<Option<ContractSpec>, String> {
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
        if matches!(
            kind,
            ContractKind::Troel | ContractKind::Troela | ContractKind::HighHeartVariant
        ) && partner != Some(opening_leader)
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
    tricks_w: f64,
}
impl OnlineStats {
    fn add(&mut self, value: f64, positive: bool, tricks: u8, weight: f64) {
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
        self.tricks_w += weight * tricks as f64;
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
    fn radius(self) -> f64 {
        1.96 * self.standard_error()
    }
    fn card_bounds(self) -> (f64, f64) {
        let radius = 3.25 * self.standard_error();
        (self.mean() - radius, self.mean() + radius)
    }
}

fn sigmoid_fast(x: f64) -> f64 {
    if x >= 0.0 {
        let z = (-x).exp();
        1.0 / (1.0 + z)
    } else {
        let z = x.exp();
        z / (1.0 + z)
    }
}
fn hand_strength(hand: Hand, trump: Option<Suit>) -> f64 {
    // Keep this model numerically aligned with Python's reference policy:
    // HCP estimate plus a modest trump-length/honour premium.
    let mut hcp: f64 = 0.0;
    let mut trump_count = 0.0;
    let mut trump_honours = 0.0;
    for c in hand.cards() {
        hcp += match c.rank {
            Rank::Ace => 4.0,
            Rank::King => 3.0,
            Rank::Queen => 2.0,
            Rank::Jack => 1.0,
            _ => 0.0,
        };
        if Some(c.suit) == trump {
            trump_count += 1.0;
            if matches!(c.rank, Rank::Ace | Rank::King | Rank::Queen | Rank::Jack) {
                trump_honours += 1.0;
            }
        }
    }
    (3.25
        + (hcp - 10.0) / 4.0
        + if trump.is_some() {
            0.35 * (trump_count - 3.25) + 0.12 * trump_honours
        } else {
            0.0
        })
    .clamp(0.25, 10.5)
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
fn negative_bid_probability(action: BidAction, hand: Hand) -> Option<f64> {
    let target = match action {
        BidAction::Piccolo => 1.0,
        BidAction::Miserie => 0.0,
        BidAction::MiserieOpTafel => -1.0,
        _ => return None,
    };
    Some(sigmoid_fast((target - hand_strength(hand, None)) / 0.65))
}

fn previous_request(hand: Hand, turned: Card) -> Option<Card> {
    if turned.rank < Rank::Eight {
        return None;
    }
    (0..turned.rank as u8)
        .map(|r| Card::new(turned.suit, Rank::from_index(r)))
        .find(|c| !hand.contains(*c))
}

/// In a closed Miserie the dealer may ask for a lower card. Choose a request
/// from the dealer's hand alone. A co-declarer refuses the exchange in this
/// policy, in which case the dealer keeps the original card.
fn simulate_exchange(
    hands: &mut [Hand; 4],
    dealer: u8,
    turned: Card,
    spec: ContractSpec,
) -> Result<(), String> {
    let d = dealer as usize;
    if spec.kind != ContractKind::Miserie || !spec.independent[d] {
        return Ok(());
    }
    let Some(request) = previous_request(hands[d], turned) else {
        return Ok(());
    };
    let owner = hands
        .iter()
        .position(|h| h.contains(request))
        .ok_or("missing requested card")?;
    if !spec.independent[owner] {
        if !hands[d].remove(turned) {
            return Err("dealer does not own turned card".into());
        }
        hands[owner].remove(request);
        hands[d].insert(request)?;
        hands[owner].insert(turned)?;
    }
    Ok(())
}
/// Accept the earlier two-field Python input as well as suit-aware bids.
#[derive(FromPyObject)]
enum ObservedBid {
    Suited((u8, String, Option<String>)),
    Pair((u8, String)),
}

fn bidding_likelihood_rust(
    deal: &[Hand; 4],
    records: &[(u8, Card)],
    bids: &[(u8, Bid)],
    turned: Option<Suit>,
    declared: bool,
) -> f64 {
    use BidAction::*;
    let mut logp = 0.0;
    let mut standing = if declared { Troel } else { Pass };
    for &(seat, bid) in bids {
        // A pass after losing a contract says nothing about willingness to
        // ask or join. A pass at the opening level declines only that option.
        if bid.action == Pass && !matches!(standing, Pass | Vraag) {
            continue;
        }
        let mut original = deal[seat as usize];
        for &(p, c) in records {
            if p == seat {
                let _ = original.insert(c);
            }
        }
        let ask = || sigmoid_fast((hand_strength(original, turned) - 5.0) / 0.8);
        let join = || sigmoid_fast((hand_strength(original, turned) - 3.0) / 0.7);
        let probability = match bid.action {
            Pass if standing == Vraag => 1.0 - join(),
            Pass => 1.0 - ask(),
            Vraag => ask(),
            Meegaan => join(),
            SoloSlim => sigmoid_fast((hand_strength(original, turned) - 13.0) / 0.8),
            Solo => sigmoid_fast((hand_strength(original, bid.trump) - 13.0) / 0.8),
            Abondance(n) => sigmoid_fast((hand_strength(original, bid.trump) - f64::from(n)) / 0.8),
            Piccolo | Miserie | MiserieOpTafel => {
                negative_bid_probability(bid.action, original).unwrap()
            }
            Troel | Troela => continue,
        };
        if bid.action != Pass {
            standing = bid.action;
        }
        // Rare high bids still distinguish a strong trump holding from an
        // ordinary hand despite the hand-strength model's upper bound.
        let floor = if matches!(bid.action, Abondance(_) | Solo | SoloSlim) {
            0.0001
        } else {
            0.03
        };
        logp += probability.clamp(floor, 1.0 - floor).ln();
    }
    logp.exp()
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

/// Complete native card recommendation pipeline: exact constrained deals,
/// auction-conditioned importance weights, candidate rollouts, weighted
/// statistics and confidence-bound elimination all execute without the GIL.
#[pyfunction]
#[pyo3(signature = (hand, played, played_records, trick, tricks_won, seat, dealer, turned_card, leader, trump, voids, contract, target, declarer, partner, bids, min_samples, seed, time_budget_ms, declaration=None, open_hand=None, miserie_players=None, open_hands=None, exchange=None, refused=None, exhaust_candidates=false, previous_policy=false, enhanced=false, settlement_tiebreak=false))]
#[allow(clippy::too_many_arguments)]
fn recommend_fast(
    py: Python<'_>,
    hand: Vec<String>,
    played: Vec<String>,
    played_records: Vec<(u8, String)>,
    trick: Vec<(u8, String)>,
    tricks_won: Vec<u8>,
    seat: u8,
    dealer: Option<u8>,
    turned_card: Option<&str>,
    leader: u8,
    trump: Option<&str>,
    voids: HashMap<u8, Vec<String>>,
    contract: &str,
    target: u8,
    declarer: u8,
    partner: Option<u8>,
    bids: Vec<ObservedBid>,
    min_samples: usize,
    seed: u64,
    time_budget_ms: u64,
    declaration: Option<(String, u8, Option<u8>)>,
    open_hand: Option<Vec<String>>,
    miserie_players: Option<Vec<u8>>,
    open_hands: Option<HashMap<u8, Vec<String>>>,
    exchange: Option<(String, String, u8)>,
    refused: Option<Vec<(String, u8)>>,
    exhaust_candidates: bool,
    previous_policy: bool,
    enhanced: bool,
    settlement_tiebreak: bool,
) -> PyResult<Vec<CardRow>> {
    let started = std::time::Instant::now();
    let seat = PlayerId::try_from(seat).map_err(pyo3::exceptions::PyValueError::new_err)?;
    let leader = PlayerId::try_from(leader).map_err(pyo3::exceptions::PyValueError::new_err)?;
    let declarer = PlayerId::try_from(declarer).map_err(pyo3::exceptions::PyValueError::new_err)?;
    let partner = partner
        .map(PlayerId::try_from)
        .transpose()
        .map_err(pyo3::exceptions::PyValueError::new_err)?;
    let trump = parse_trump(trump).map_err(pyo3::exceptions::PyValueError::new_err)?;
    let mut known = [Hand::default(); 4];
    for text in hand {
        known[seat.0 as usize]
            .insert(Card::parse(&text).map_err(pyo3::exceptions::PyValueError::new_err)?)
            .map_err(pyo3::exceptions::PyValueError::new_err)?;
    }
    let dealer = dealer
        .map(PlayerId::try_from)
        .transpose()
        .map_err(pyo3::exceptions::PyValueError::new_err)?;
    let turned_card = turned_card
        .map(Card::parse)
        .transpose()
        .map_err(pyo3::exceptions::PyValueError::new_err)?;
    let played_cards: HashSet<Card> = played
        .iter()
        .map(|s| Card::parse(s).map_err(pyo3::exceptions::PyValueError::new_err))
        .collect::<PyResult<_>>()?;
    let records: Vec<(u8, Card)> = played_records
        .into_iter()
        .map(|(p, s)| {
            PlayerId::try_from(p).map_err(pyo3::exceptions::PyValueError::new_err)?;
            Ok((
                p,
                Card::parse(&s).map_err(pyo3::exceptions::PyValueError::new_err)?,
            ))
        })
        .collect::<PyResult<_>>()?;
    let record_set: HashSet<Card> = records.iter().map(|(_, c)| *c).collect();
    if record_set.len() != records.len()
        || record_set != played_cards
        || played.len() != records.len()
    {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "played cards must match unique played_records cards",
        ));
    }
    let mut void_mask = [0u8; 4];
    for (p, suits) in voids {
        let player = PlayerId::try_from(p).map_err(pyo3::exceptions::PyValueError::new_err)?;
        for text in suits {
            let mut chars = text.chars();
            let c = chars
                .next()
                .ok_or_else(|| pyo3::exceptions::PyValueError::new_err("empty void suit"))?;
            if chars.next().is_some() {
                return Err(pyo3::exceptions::PyValueError::new_err("invalid void suit"));
            }
            let suit = Suit::parse(c)
                .ok_or_else(|| pyo3::exceptions::PyValueError::new_err("invalid void suit"))?;
            void_mask[player.0 as usize] |= 1 << (suit as u8);
        }
    }
    if tricks_won.len() != 4 {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "tricks_won must have four entries",
        ));
    }
    let won: [u8; 4] = tricks_won.try_into().map_err(|_| {
        pyo3::exceptions::PyValueError::new_err("tricks_won must have four entries")
    })?;
    if won.iter().map(|v| *v as usize).sum::<usize>() > 13 {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "completed tricks exceed 13",
        ));
    }
    let mut current = Trick::default();
    for (p, c) in trick {
        current
            .push(PlayedCard {
                player: PlayerId::try_from(p).map_err(pyo3::exceptions::PyValueError::new_err)?,
                card: Card::parse(&c).map_err(pyo3::exceptions::PyValueError::new_err)?,
            })
            .map_err(pyo3::exceptions::PyValueError::new_err)?;
    }
    if current.plays.is_empty() && leader != seat {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "with an empty trick, acting player must be leader",
        ));
    }
    if let Some(first) = current.plays.first() {
        if first.player != leader {
            return Err(pyo3::exceptions::PyValueError::new_err(
                "current trick leader mismatch",
            ));
        }
        for pair in current.plays.windows(2) {
            if pair[1].player.0 != (pair[0].player.0 + 1) % 4 {
                return Err(pyo3::exceptions::PyValueError::new_err(
                    "current trick is not clockwise",
                ));
            }
        }
        if (current.plays.last().unwrap().player.0 + 1) % 4 != seat.0 {
            return Err(pyo3::exceptions::PyValueError::new_err(
                "acting player is not next in trick",
            ));
        }
    }
    use pyo3::exceptions::PyValueError;
    let kind = ContractKind::parse(contract).map_err(PyValueError::new_err)?;
    kind.validate_partner(declarer, partner)
        .map_err(PyValueError::new_err)?;
    kind.validate_target(contract, target)
        .map_err(PyValueError::new_err)?;
    if records.len() > 52
        || current.plays.len() != records.len() % 4
        || !records.ends_with(
            &current
                .plays
                .iter()
                .map(|p| (p.player.0, p.card))
                .collect::<Vec<_>>(),
        )
    {
        return Err(PyValueError::new_err(
            "current trick must match played records",
        ));
    }
    let mut counted = [0u8; 4];
    let mut next_leader = None;
    for plays in records.chunks_exact(4) {
        if next_leader.is_some_and(|p| p != plays[0].0) {
            return Err(PyValueError::new_err("trick led by wrong player"));
        }
        let mut complete = Trick::default();
        for &(p, card) in plays {
            complete
                .push(PlayedCard {
                    player: PlayerId(p),
                    card,
                })
                .map_err(PyValueError::new_err)?;
        }
        let winner = complete.winner(trump).expect("four-card trick").0;
        counted[winner as usize] += 1;
        next_leader = Some(winner);
    }
    if counted != won || next_leader.is_some_and(|p| p != leader.0) {
        return Err(PyValueError::new_err(
            "trick totals or leader contradict play history",
        ));
    }
    if known[seat.0 as usize].len() as usize + records.iter().filter(|(p, _)| *p == seat.0).count()
        != 13
    {
        return Err(PyValueError::new_err("incomplete acting hand"));
    }
    let independent =
        declarer_mask(kind, declarer, miserie_players.as_deref()).map_err(PyValueError::new_err)?;
    let multi = independent.iter().filter(|v| **v).count() > 1;
    let mut visible = open_hands.unwrap_or_default();
    if let Some(cards) = open_hand {
        if visible.insert(declarer.0, cards).is_some() {
            return Err(PyValueError::new_err("duplicate exposed hand"));
        }
    }
    // Build the public evidence without seeding it with the root's private hand.
    let actor = seat.0 as usize;
    let private = known[actor];
    if kind != ContractKind::MiserieOnTable || !independent[actor] {
        known[actor] = Hand::default();
    }
    let swap = play_evidence(
        &mut known,
        &records,
        seat,
        kind,
        independent,
        dealer,
        turned_card,
        visible,
        exchange,
        refused.unwrap_or_default(),
    )
    .map_err(PyValueError::new_err)?;
    if known[actor].0 & !private.0 != 0 {
        return Err(PyValueError::new_err("actor is missing a public card"));
    }
    let public = known;
    known[actor] = private;
    let played_by = play_history(&records, &mut void_mask);
    let mut declared = declaration.as_ref().map(|(c, d, p)| (c.as_str(), *d, *p));
    let mut candidates = legal(known[seat.0 as usize], &current);
    let mut opening = None;
    let mut trump = trump;
    if let Some(label) = kind.declaration() {
        let p = partner.expect("validated partnership");
        let expected = (label, declarer.0, Some(p.0));
        if declared.is_some_and(|d| d != expected) {
            return Err(PyValueError::new_err("inconsistent declaration"));
        }
        declared = Some(expected);
        let (first, card) = if let Some(&play) = records.first() {
            play
        } else {
            let forced = candidates
                .iter()
                .copied()
                .filter(|c| {
                    if label == "Troel" {
                        c.rank == Rank::Ace
                    } else {
                        c.suit == Suit::Hearts
                    }
                })
                .max_by_key(|c| c.rank)
                .ok_or_else(|| PyValueError::new_err("missing forced opening card"))?;
            candidates = vec![forced];
            (seat.0, forced)
        };
        if first != p.0 || trump.is_some_and(|s| s != card.suit) {
            return Err(PyValueError::new_err("inconsistent Troel/Troela opening"));
        }
        trump = Some(card.suit);
        opening = Some(card);
    } else if declared.is_some_and(|(_, _, p)| p.is_some()) {
        return Err(PyValueError::new_err(
            "overcalled declaration must not disclose a partner",
        ));
    }
    kind.validate_trump(trump).map_err(PyValueError::new_err)?;
    let sampler = DealSampler::with_exchange(
        known,
        &records,
        void_mask,
        declared,
        opening,
        turned_card.is_some(),
        swap,
    )
    .map_err(PyValueError::new_err)?;
    if candidates.is_empty() {
        return Ok(Vec::new());
    }
    let spec = ContractSpec {
        kind,
        target,
        declarer,
        partner,
        trump,
        independent,
        opening_leader: leader,
        forced_opening: None,
    };
    let position = search::Position::new(spec, won, &current);
    let evidence = search::Evidence {
        settlement_tiebreak,
        public,
        played: played_by,
        voids: void_mask,
        declaration: declared,
        opening,
        complete: turned_card.is_some(),
        swap,
    };
    let declaring = seat == declarer || Some(seat) == partner;
    let mut bids_owned = Vec::with_capacity(bids.len());
    for record in bids {
        let (p, label, suit) = match record {
            ObservedBid::Suited(bid) => bid,
            ObservedBid::Pair((p, label)) => (p, label, None),
        };
        PlayerId::try_from(p).map_err(PyValueError::new_err)?;
        let action = BidAction::parse(&label).map_err(PyValueError::new_err)?;
        let trump = parse_trump(suit.as_deref()).map_err(PyValueError::new_err)?;
        bids_owned.push((p, Bid { action, trump }));
    }
    let mut budget = budget::Budget::new(started, time_budget_ms.clamp(1, 30_000));
    if enhanced && position.settled() {
        // Validate the position and legal cards first. No sampled worlds
        // are needed to report a known settlement, even in a replay.
        let points = score_for_seat(won, spec, seat.0).map_err(PyValueError::new_err)?;
        let value = if !multi && partner.is_none() && seat == declarer {
            points / 3.
        } else {
            points
        };
        let success = if (value > 0.) == (multi || declaring) {
            1.
        } else {
            0.
        };
        let elapsed = started.elapsed().as_secs_f64();
        return Ok(candidates
            .iter()
            .map(|card| (card.text(), value, success, 0, 0., elapsed, 0, false))
            .collect());
    }
    let batch_size = rayon::current_num_threads().min(16);

    let mut stats = vec![OnlineStats::default(); candidates.len()];
    let mut pruned = vec![false; candidates.len()];
    let mut attempts = 0usize;
    let mut accepted = 0u64;
    let result: Result<(), String> = py.allow_threads(|| {
        while budget.available() {
            let width = if accepted == 0 {
                min_samples.clamp(1, batch_size)
            } else {
                batch_size
            };
            let evaluated: Vec<Vec<CardSample>> =
                budget.batch(&sampler, seed, attempts as u64, width, |deal, stream| {
                    let weight = if previous_policy {
                        let original = original_hands(deal, &records, swap)?;
                        bidding_likelihood_rust(
                            &original,
                            &[],
                            &bids_owned,
                            turned_card.map(|c| c.suit).or(trump),
                            declared.is_some(),
                        )
                    } else {
                        1.0
                    };
                    let mut rows = Vec::with_capacity(candidates.len());
                    for (i, candidate) in candidates.iter().enumerate() {
                        if pruned[i] {
                            continue;
                        }
                        search::check_time()?;
                        let totals = if previous_policy {
                            candidate_to_end(
                                *deal,
                                *candidate,
                                seat,
                                current.clone(),
                                won,
                                trump,
                                declarer,
                                partner,
                                kind,
                                independent,
                            )?
                        } else {
                            evidence.play(
                                position,
                                *deal,
                                Some(*candidate),
                                &mut StdRng::seed_from_u64(stream),
                                true,
                            )?
                        };
                        let points = score_for_seat(totals, spec, seat.0)?;
                        let multiplier = if !multi && partner.is_none() && seat == declarer {
                            3.
                        } else {
                            1.
                        };
                        rows.push((i, points / multiplier, weight));
                    }
                    Ok(rows)
                })?;
            attempts += width;
            accepted += evaluated.len() as u64;
            for row in evaluated {
                for (i, value, weight) in row {
                    // Independent contracts report personal profit probability.
                    // Ordinary contracts report the declarer's chance of success.
                    let success = (value > 0.0) == (multi || declaring);
                    stats[i].add(value, success, 0, weight);
                }
            }
            if !exhaust_candidates && accepted >= 120 && stats.len() > 1 {
                let best_lower = stats
                    .iter()
                    .enumerate()
                    .filter(|(i, s)| !pruned[*i] && s.n > 0)
                    .map(|(_, s)| s.card_bounds().0)
                    .fold(f64::NEG_INFINITY, f64::max);
                for i in 0..stats.len() {
                    if !pruned[i] && stats[i].n > 0 && stats[i].card_bounds().1 < best_lower {
                        pruned[i] = true;
                    }
                }
                if pruned.iter().all(|v| *v) {
                    let best = stats
                        .iter()
                        .enumerate()
                        .max_by(|a, b| {
                            a.1.mean()
                                .partial_cmp(&b.1.mean())
                                .unwrap_or(std::cmp::Ordering::Equal)
                        })
                        .map(|(i, _)| i)
                        .unwrap();
                    pruned[best] = false;
                }
            }
            if !previous_policy && (position.settled() || candidates.len() == 1) && accepted > 0 {
                break;
            }
        }
        if accepted == 0 {
            return Err("card budget expired before a complete comparison".into());
        }
        Ok(())
    });
    result.map_err(pyo3::exceptions::PyValueError::new_err)?;
    let elapsed = started.elapsed().as_secs_f64();
    let mut output = Vec::new();
    for (i, card) in candidates.iter().enumerate() {
        let st = stats[i];
        if st.n == 0 {
            continue;
        }
        output.push((
            card.text(),
            st.mean(),
            if st.sum_w > 0.0 {
                st.wins_w / st.sum_w
            } else {
                0.0
            },
            st.n as usize,
            st.effective_n(),
            elapsed,
            attempts,
            pruned[i],
        ));
    }
    output.sort_by(|a, b| b.1.partial_cmp(&a.1).unwrap_or(std::cmp::Ordering::Equal));
    Ok(output)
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

#[pyfunction]
fn rollouts_for_deal_fast(
    py: Python<'_>,
    hands: HashMap<u8, Vec<String>>,
    first_leaders: Vec<u8>,
    trumps: Vec<Option<String>>,
    declarers: Vec<u8>,
    partners: Vec<Option<u8>>,
    contracts: Vec<String>,
) -> PyResult<Vec<Vec<u16>>> {
    let n = first_leaders.len();
    if [
        trumps.len(),
        declarers.len(),
        partners.len(),
        contracts.len(),
    ]
    .iter()
    .any(|len| *len != n)
    {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "rollout scenario fields must have equal lengths",
        ));
    }
    let typed_hands = parse_seat_map(hands).map_err(pyo3::exceptions::PyValueError::new_err)?;
    let deal = Deal::new(typed_hands).map_err(pyo3::exceptions::PyValueError::new_err)?;
    let mut scenarios = Vec::with_capacity(n);
    for i in 0..n {
        let first = PlayerId::try_from(first_leaders[i])
            .map_err(pyo3::exceptions::PyValueError::new_err)?;
        let declarer =
            PlayerId::try_from(declarers[i]).map_err(pyo3::exceptions::PyValueError::new_err)?;
        let partner = partners[i]
            .map(PlayerId::try_from)
            .transpose()
            .map_err(pyo3::exceptions::PyValueError::new_err)?;
        let trump =
            parse_trump(trumps[i].as_deref()).map_err(pyo3::exceptions::PyValueError::new_err)?;
        ContractKind::parse(&contracts[i]).map_err(pyo3::exceptions::PyValueError::new_err)?;
        scenarios.push((first, trump, declarer, partner, contracts[i].clone()));
    }
    let results: Result<Vec<Vec<u16>>, String> = py.allow_threads(|| {
        scenarios
            .par_iter()
            .map(|(first, trump, declarer, partner, contract)| {
                simulate(deal, *first, *trump, *declarer, *partner, contract, None)
                    .map(|won| won.map(u16::from).to_vec())
            })
            .collect()
    });
    results.map_err(pyo3::exceptions::PyValueError::new_err)
}

/// Parallelize one complete-game rollout per independently sampled deal.
#[pyfunction]
fn rollouts_batch_fast(
    py: Python<'_>,
    deals: Vec<HashMap<u8, Vec<String>>>,
    first_leaders: Vec<u8>,
    trumps: Vec<Option<String>>,
    declarers: Vec<u8>,
    partners: Vec<Option<u8>>,
    contracts: Vec<String>,
) -> PyResult<Vec<Vec<u16>>> {
    let n = deals.len();
    if [
        first_leaders.len(),
        trumps.len(),
        declarers.len(),
        partners.len(),
        contracts.len(),
    ]
    .iter()
    .any(|len| *len != n)
    {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "rollout batch fields must have equal lengths",
        ));
    }
    let mut specs = Vec::with_capacity(n);
    for i in 0..n {
        let hands =
            parse_seat_map(deals[i].clone()).map_err(pyo3::exceptions::PyValueError::new_err)?;
        let deal = Deal::new(hands).map_err(pyo3::exceptions::PyValueError::new_err)?;
        let first = PlayerId::try_from(first_leaders[i])
            .map_err(pyo3::exceptions::PyValueError::new_err)?;
        let declarer =
            PlayerId::try_from(declarers[i]).map_err(pyo3::exceptions::PyValueError::new_err)?;
        let partner = partners[i]
            .map(PlayerId::try_from)
            .transpose()
            .map_err(pyo3::exceptions::PyValueError::new_err)?;
        let trump =
            parse_trump(trumps[i].as_deref()).map_err(pyo3::exceptions::PyValueError::new_err)?;
        ContractKind::parse(&contracts[i]).map_err(pyo3::exceptions::PyValueError::new_err)?;
        specs.push((deal, first, trump, declarer, partner, contracts[i].clone()));
    }
    let results: Result<Vec<Vec<u16>>, String> = py.allow_threads(|| {
        specs
            .par_iter()
            .map(|(deal, first, trump, declarer, partner, contract)| {
                simulate(*deal, *first, *trump, *declarer, *partner, contract, None)
                    .map(|won| won.map(u16::from).to_vec())
            })
            .collect()
    });
    results.map_err(pyo3::exceptions::PyValueError::new_err)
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
    fn likelihood_uses_bid_suit_and_context_of_a_pass() {
        let mut hands = [Hand::default(); 4];
        for i in 0..13 {
            hands[0].insert(Card::from_index(i)).unwrap();
        }
        let heart = Some(Suit::Hearts);
        let pass = (
            0,
            Bid {
                action: BidAction::Pass,
                trump: None,
            },
        );
        let likelihood = |bids: &[(u8, Bid)], declared| {
            bidding_likelihood_rust(&hands, &[], bids, heart, declared)
        };
        assert_eq!(likelihood(&[pass], true), 1.0);
        assert!(likelihood(&[pass], false) < 1.0);
        for action in [BidAction::Solo, BidAction::Abondance(9)] {
            let best = (
                0,
                Bid {
                    action,
                    trump: heart,
                },
            );
            let off = (
                0,
                Bid {
                    action,
                    trump: Some(Suit::Spades),
                },
            );
            assert!(likelihood(&[best], false) > likelihood(&[off], false));
            let raised = (
                1,
                Bid {
                    action: BidAction::SoloSlim,
                    trump: heart,
                },
            );
            assert_eq!(
                likelihood(&[best, raised, pass], false),
                likelihood(&[best, raised], false)
            );
        }
    }

    #[test]
    fn displaced_bidders_return_while_passes_are_permanent() {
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
            for p in [3, 0] {
                state.replay(p, "Pass", None, None).unwrap();
            }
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
    fn exchange_requires_closed_dealer_and_a_willing_owner() {
        let turned = Card::parse("H9").unwrap();
        let request = Card::parse("H2").unwrap();
        let mut hands = [Hand::default(); 4];
        hands[0].insert(turned).unwrap();
        hands[1].insert(request).unwrap();
        let mut spec = ContractSpec::new(0, None, "Miserie", 0, None, 1).unwrap();
        spec.independent[1] = true;
        simulate_exchange(&mut hands, 0, turned, spec).unwrap();
        assert!(hands[0].contains(turned));
        spec.independent[1] = false;
        for kind in [ContractKind::MiserieOnTable, ContractKind::Piccolo] {
            simulate_exchange(&mut hands, 0, turned, ContractSpec { kind, ..spec }).unwrap();
            assert!(hands[0].contains(turned));
        }
        simulate_exchange(&mut hands, 0, turned, spec).unwrap();
        assert!(hands[0].contains(request) && !hands[0].contains(turned));
        assert!(hands[1].contains(turned) && !hands[1].contains(request));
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
        let deal = Deal::new(hands).unwrap();
        assert!(simulate(
            deal,
            PlayerId(2),
            Some(Suit::Hearts),
            PlayerId(0),
            Some(PlayerId(2)),
            "Troel",
            None
        )
        .is_err());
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
            stats.add(-14.0, false, 0, 0.07 / f64::from(i));
        }
        assert_eq!(stats.mean(), -14.0);
        assert_eq!(stats.radius(), 0.0);
        assert_eq!(stats.card_bounds(), (-14.0, -14.0));
    }

    #[test]
    fn weighted_auction_statistics_use_effective_sample_size() {
        let mut stats = OnlineStats::default();
        stats.add(2.0, true, 6, 1.0);
        stats.add(-1.0, false, 4, 0.5);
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
