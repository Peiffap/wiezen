//! Typed, allocation-light Wiezen simulation primitives.
//!
//! Invariants are represented in types where practical: cards are validated at
//! construction, seats cannot be outside 0..4, hands are 52-bit sets, and a
//! trick can contain at most four distinct player plays.
use pyo3::prelude::*;
use pyo3::types::PyDict;
use std::convert::TryFrom;

const SUITS: [char; 4] = ['H', 'C', 'D', 'S'];
const RANKS: [&str; 13] = ["2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K", "A"];

#[derive(Clone, Copy, Debug, Eq, PartialEq, Hash, Ord, PartialOrd)]
#[repr(u8)]
pub enum Suit { Hearts = 0, Clubs = 1, Diamonds = 2, Spades = 3 }
impl Suit {
    fn parse(c: char) -> Option<Self> { match c { 'H'=>Some(Self::Hearts),'C'=>Some(Self::Clubs),'D'=>Some(Self::Diamonds),'S'=>Some(Self::Spades),_=>None } }
    fn symbol(self) -> char { SUITS[self as usize] }
    fn from_index(i: u8) -> Self { [Self::Hearts,Self::Clubs,Self::Diamonds,Self::Spades][i as usize] }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Hash, Ord, PartialOrd)]
#[repr(u8)]
pub enum Rank { Two=0, Three, Four, Five, Six, Seven, Eight, Nine, Ten, Jack, Queen, King, Ace }
impl Rank {
    fn parse(s: &str) -> Option<Self> { RANKS.iter().position(|r| *r == s).map(|n| Self::from_index(n as u8)) }
    fn symbol(self) -> &'static str { RANKS[self as usize] }
    fn from_index(i: u8) -> Self { [Self::Two,Self::Three,Self::Four,Self::Five,Self::Six,Self::Seven,Self::Eight,Self::Nine,Self::Ten,Self::Jack,Self::Queen,Self::King,Self::Ace][i as usize] }
}

/// A validated card; its index is stable and unique in 0..52.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Hash)]
pub struct Card { suit: Suit, rank: Rank }
impl Card {
    pub fn new(suit: Suit, rank: Rank) -> Self { Self { suit, rank } }
    fn parse(s: &str) -> Result<Self, String> {
        let mut chars = s.chars();
        let suit_char = chars.next().ok_or_else(|| format!("invalid card: {s}"))?;
        let rank_text: String = chars.collect();
        let suit = Suit::parse(suit_char).ok_or_else(|| format!("invalid suit: {s}"))?;
        let rank = Rank::parse(&rank_text).ok_or_else(|| format!("invalid rank: {s}"))?;
        Ok(Self { suit, rank })
    }
    fn index(self) -> u8 { self.suit as u8 * 13 + self.rank as u8 }
    fn from_index(i: u8) -> Self { Self { suit: Suit::from_index(i / 13), rank: Rank::from_index(i % 13) } }
    fn text(self) -> String { format!("{}{}", self.suit.symbol(), self.rank.symbol()) }
}

/// A seat validated to be one of the four players.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Hash)]
pub struct PlayerId(u8);
impl TryFrom<u8> for PlayerId { type Error = String; fn try_from(v:u8)->Result<Self,String>{ if v<4 {Ok(Self(v))} else {Err(format!("seat must be 0..3, got {v}"))} } }

/// Closed set of contracts understood by the simulation. Unknown display labels
/// are rejected at the boundary instead of silently receiving a default policy.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ContractKind {
    VraagAlone, VraagWithPartner, Troel, Troela, HighHeartVariant,
    Miserie, MiserieOnTable, Piccolo, Abondance, Solo, SoloSlim,
}
impl ContractKind {
    fn parse(label: &str) -> Result<Self, String> {
        match label {
            "Vraag alleen" | "Alleen" => Ok(Self::VraagAlone),
            "Vraag + meegaan" | "Vraag" | "Meegaan" => Ok(Self::VraagWithPartner),
            "Troel" => Ok(Self::Troel), "Troela" => Ok(Self::Troela),
            "High-heart variant" => Ok(Self::HighHeartVariant),
            "Miserie" => Ok(Self::Miserie), "Miserie op tafel" => Ok(Self::MiserieOnTable),
            "Piccolo" => Ok(Self::Piccolo), "Abondance" | "Abondance 9" | "Abondance 10" | "Abondance 11" | "Abondance 12" => Ok(Self::Abondance),
            "Solo" => Ok(Self::Solo), "Solo slim" => Ok(Self::SoloSlim),
            _ => Err(format!("unsupported simulation contract: {label}")),
        }
    }
    fn is_partnership(self) -> bool { matches!(self, Self::VraagWithPartner | Self::Troel | Self::Troela | Self::HighHeartVariant) }
    fn avoids_tricks(self) -> bool { matches!(self, Self::Miserie | Self::MiserieOnTable | Self::Piccolo) }
    fn label(self) -> &'static str { match self {
        Self::VraagAlone=>"Vraag alleen",Self::VraagWithPartner=>"Vraag + meegaan",
        Self::Troel=>"Troel",Self::Troela=>"Troela",Self::HighHeartVariant=>"High-heart variant",
        Self::Miserie=>"Miserie",Self::MiserieOnTable=>"Miserie op tafel",Self::Piccolo=>"Piccolo",
        Self::Abondance=>"Abondance",Self::Solo=>"Solo",Self::SoloSlim=>"Solo slim",
    }}
}


/// Valid auction decision phases. The Python boundary's strings are parsed once;
/// internal transitions cannot accidentally treat an unknown phase as bidding.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum AuctionPhase { Auction, JoinRound }
impl AuctionPhase {
    fn parse(label:&str)->Result<Self,String>{match label{"auction"=>Ok(Self::Auction),"join_round"=>Ok(Self::JoinRound),_=>Err(format!("unsupported auction phase: {label}"))}}
}

/// Closed vocabulary of legal auction actions, including parameterized Abondance.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum BidAction { Pass, Vraag, Meegaan, Piccolo, Abondance(u8), Miserie, MiserieOpTafel, Troel, Troela, Solo, SoloSlim }
impl BidAction {
    fn parse(label:&str)->Result<Self,String>{
        Ok(match label {
            "Pass"=>Self::Pass,"Vraag"=>Self::Vraag,"Meegaan"=>Self::Meegaan,
            "Piccolo"=>Self::Piccolo,"Miserie"=>Self::Miserie,"Miserie op tafel"=>Self::MiserieOpTafel,
            "Troel"=>Self::Troel,"Troela"=>Self::Troela,"Solo"=>Self::Solo,"Solo slim"=>Self::SoloSlim,
            "Abondance 9"=>Self::Abondance(9),"Abondance 10"=>Self::Abondance(10),
            "Abondance 11"=>Self::Abondance(11),"Abondance 12"=>Self::Abondance(12),
            "Abondance 13"=>Self::Abondance(13),
            _=>return Err(format!("unsupported auction action: {label}")),
        })
    }
    fn priority(self)->u8{match self{
        Self::Pass|Self::Vraag|Self::Meegaan=>0,Self::Piccolo=>2,Self::Abondance(9)=>3,
        Self::Abondance(10)=>4,Self::Miserie=>5,Self::Abondance(11)=>6,
        Self::Abondance(12)=>7,Self::Troel|Self::Troela=>8,Self::MiserieOpTafel=>9,
        Self::Solo|Self::Abondance(13)=>10,Self::SoloSlim=>11,_=>0}}
}

/// A hand is a set of cards represented by one 64-bit word.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct Hand(u64);
impl Hand {
    fn insert(&mut self,c:Card)->Result<(),String>{let b=1u64<<c.index(); if self.0&b!=0{return Err(format!("duplicate card {}",c.text()));} self.0|=b;Ok(())}
    fn remove(&mut self,c:Card)->bool{let b=1u64<<c.index(); if self.0&b==0{false}else{self.0^=b;true}}
    fn contains(self,c:Card)->bool{self.0&(1u64<<c.index())!=0}
    fn len(self)->u32{self.0.count_ones()}
    fn cards(self)->impl Iterator<Item=Card>{(0..52).filter_map(move |i| {let c=Card::from_index(i); self.contains(c).then_some(c)})}
}

/// A complete deal: exactly 13 cards per player, disjoint, covering all 52 cards.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Deal { hands: [Hand; 4], cards_per_hand: u32 }
impl Deal {
    fn new(hands: [Hand; 4]) -> Result<Self, String> {
        let mut seen = 0u64;
        let expected = hands[0].len();
        if expected != 13 { return Err(format!("a complete Wiezen deal requires 13 cards per player, got {expected}")); }
        for h in hands {
            if h.len() != expected { return Err("all four hands must have equal card counts".into()); }
            if seen & h.0 != 0 { return Err("deal contains duplicate cards".into()); }
            seen |= h.0;
        }
        Ok(Self { hands, cards_per_hand: expected })
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PlayedCard { pub player: PlayerId, pub card: Card }
/// A trick cannot contain more than four plays or two plays by one player.
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct Trick { plays: Vec<PlayedCard> }
impl Trick {
    fn push(&mut self, play: PlayedCard)->Result<(),String>{
        if self.plays.len()>=4{return Err("a trick cannot contain more than four cards".into());}
        if self.plays.iter().any(|p|p.player==play.player){return Err("a player cannot play twice in one trick".into());}
        self.plays.push(play);Ok(())
    }
    fn lead_suit(&self)->Option<Suit>{self.plays.first().map(|p|p.card.suit)}
    fn winner(&self,trump:Option<Suit>)->Option<PlayerId>{
        let lead=self.lead_suit()?; let mut best=self.plays[0];
        for p in self.plays.iter().skip(1){if beats(p.card,best.card,lead,trump){best=*p;}}
        Some(best.player)
    }
}
fn tier(c:Card,lead:Suit,trump:Option<Suit>)->u8{if Some(c.suit)==trump{2}else if c.suit==lead{1}else{0}}
fn beats(a:Card,b:Card,lead:Suit,trump:Option<Suit>)->bool{let ta=tier(a,lead,trump);let tb=tier(b,lead,trump);ta>tb||(ta==tb&&a.rank>b.rank)}
fn legal(hand:Hand,trick:&Trick)->Vec<Card>{
    let cards:Vec<Card>=hand.cards().collect();
    if let Some(lead)=trick.lead_suit(){let following:Vec<Card>=cards.iter().copied().filter(|c|c.suit==lead).collect();if !following.is_empty(){return following;}}
    cards
}
fn choose_card(hand:Hand,trick:&Trick,trump:Option<Suit>,player:PlayerId,sides:&[u8;4],avoid_declarer:bool,declarer:PlayerId)->Card{
    let legal=legal(hand,trick); if legal.len()==1{return legal[0];}
    if !trick.plays.is_empty(){
        let winner=trick.winner(trump).unwrap(); let winning=trick.plays.iter().find(|p|p.player==winner).unwrap().card;
        let safe=sides[winner.0 as usize]==sides[player.0 as usize];
        if safe || (avoid_declarer&&player==declarer&&sides[winner.0 as usize]!=sides[player.0 as usize]){
            return *legal.iter().min_by_key(|c|(Some(c.suit)==trump,c.rank)).unwrap();
        }
        let lead=trick.lead_suit().unwrap();
        if let Some(c)=legal.iter().filter(|c|beats(**c,winning,lead,trump)).min_by_key(|c|(Some(c.suit)==trump,c.rank)){return *c;}
        return *legal.iter().min_by_key(|c|(Some(c.suit)==trump,c.rank)).unwrap();
    }
    if avoid_declarer&&player==declarer{return *legal.iter().min_by_key(|c|(c.rank,Some(c.suit)==trump)).unwrap();}
    let mut lengths=[0u8;4];for c in hand.cards(){lengths[c.suit as usize]+=1;}
    *legal.iter().max_by_key(|c|((c.rank as u8)>=11,c.rank,lengths[c.suit as usize],Some(c.suit)==trump,c.suit)).unwrap()
}
fn parse_trump(s:Option<&str>)->Result<Option<Suit>,String>{match s{None|Some("")=>Ok(None),Some(v) if v.len()==1=>Suit::parse(v.chars().next().unwrap()).map(Some).ok_or_else(||format!("invalid trump suit: {v}")),Some(v)=>Err(format!("invalid trump suit: {v}"))}}

/// Full rollout over the supplied remaining hands. Inputs are validated before simulation.
fn simulate(deal:Deal,first:PlayerId,trump:Option<Suit>,declarer:PlayerId,partner:Option<PlayerId>,contract:&str,forced_opening:Option<ForcedOpening>)->Result<[u8;4],String>{
    let mut hands=deal.hands;
    debug_assert!(hands.iter().all(|h| h.len() == deal.cards_per_hand));
    let kind = ContractKind::parse(contract)?;
    let partner=partner.unwrap_or(PlayerId((declarer.0+2)%4));
    let mut sides=[1u8;4];for i in 0..4{if i as u8==declarer.0||(kind.is_partnership()&&i as u8==partner.0){sides[i]=0;}}
    let avoid=kind.avoids_tricks();
    if matches!(kind,ContractKind::Troel|ContractKind::Troela) {
        let opening=forced_opening.ok_or("Troel/Troela simulation requires its forced opening card")?;
        let card=opening.card;
        if first!=partner || opening.leader!=first || !hands[first.0 as usize].contains(card) {return Err("forced opening card must be held and led by the Troel/Troela partner".into());}
        if Some(opening.trump)!=trump || (kind==ContractKind::Troel && (card.rank!=Rank::Ace || card.suit!=opening.trump)) || (kind==ContractKind::Troela && (card.suit!=Suit::Hearts || opening.trump!=Suit::Hearts || trump!=Some(Suit::Hearts))) {
            return Err("forced opening card/trump mismatch for Troel/Troela".into());
        }
    } else if forced_opening.is_some() { return Err("unexpected forced opening card for ordinary contract".into()); }
    let mut won=[0u8;4];let mut leader=first;
    let mut first_trick=true;
    while hands.iter().any(|h|h.len()>0){
        let mut trick=Trick::default();
        for off in 0..4{let p=PlayerId((leader.0+off)%4);if hands[p.0 as usize].len()==0{continue;}
            let c=if first_trick && off==0 {forced_opening.map(|opening|opening.card).unwrap_or_else(||choose_card(hands[p.0 as usize],&trick,trump,p,&sides,avoid,declarer))}
                else {choose_card(hands[p.0 as usize],&trick,trump,p,&sides,avoid,declarer)};
            if !hands[p.0 as usize].remove(c){return Err("simulated player does not hold selected card".into());}
            trick.push(PlayedCard{player:p,card:c})?;
        }
        if trick.plays.len()==4{leader=trick.winner(trump).unwrap();won[leader.0 as usize]+=1;}
        first_trick=false;
    }
    Ok(won)
}

#[pyfunction]
fn legal_cards_fast(hand:Vec<String>, trick:Vec<(u8,String)>, trump:Option<&str>)->PyResult<Vec<String>>{
    let mut h=Hand::default();for s in hand{h.insert(Card::parse(&s).map_err(pyo3::exceptions::PyValueError::new_err)?).map_err(pyo3::exceptions::PyValueError::new_err)?;}
    let mut t=Trick::default();for (p,c) in trick{t.push(PlayedCard{player:PlayerId::try_from(p).map_err(pyo3::exceptions::PyValueError::new_err)?,card:Card::parse(&c).map_err(pyo3::exceptions::PyValueError::new_err)?}).map_err(pyo3::exceptions::PyValueError::new_err)?;}
    Ok(legal(h,&t).into_iter().map(Card::text).collect())
}
#[pyfunction]
fn trick_winner_fast(trick:Vec<(u8,String)>,trump:Option<&str>)->PyResult<u8>{
    let mut t=Trick::default();for (p,c) in trick{t.push(PlayedCard{player:PlayerId::try_from(p).map_err(pyo3::exceptions::PyValueError::new_err)?,card:Card::parse(&c).map_err(pyo3::exceptions::PyValueError::new_err)?}).map_err(pyo3::exceptions::PyValueError::new_err)?;}
    t.winner(parse_trump(trump).map_err(pyo3::exceptions::PyValueError::new_err)?).map(|p|p.0).ok_or_else(||pyo3::exceptions::PyValueError::new_err("empty trick"))
}
#[pyfunction]
fn rollout_fast(hands:&Bound<'_,PyDict>,first_leader:u8,trump:Option<&str>,declarer:u8,partner:Option<u8>,contract:&str)->PyResult<Vec<u8>>{
    let mut hs=[Hand::default();4];
    for (k,v) in hands.iter(){let seat:u8=k.extract()?;let p=PlayerId::try_from(seat).map_err(pyo3::exceptions::PyValueError::new_err)?;let cards:Vec<String>=v.extract()?;for s in cards{hs[p.0 as usize].insert(Card::parse(&s).map_err(pyo3::exceptions::PyValueError::new_err)?).map_err(pyo3::exceptions::PyValueError::new_err)?;}}
    let deal=Deal::new(hs).map_err(pyo3::exceptions::PyValueError::new_err)?;
    let result=simulate(deal,PlayerId::try_from(first_leader).map_err(pyo3::exceptions::PyValueError::new_err)?,parse_trump(trump).map_err(pyo3::exceptions::PyValueError::new_err)?,PlayerId::try_from(declarer).map_err(pyo3::exceptions::PyValueError::new_err)?,partner.map(PlayerId::try_from).transpose().map_err(pyo3::exceptions::PyValueError::new_err)?,contract,None).map_err(pyo3::exceptions::PyValueError::new_err)?;
    Ok(result.to_vec())
}

#[cfg(test)] mod tests {
    use super::*;
    #[test] fn card_roundtrip_and_unique_index(){for s in SUITS{for r in RANKS{let c=Card::parse(&format!("{s}{r}")).unwrap();assert_eq!(Card::parse(&c.text()).unwrap(),c);assert!(c.index()<52);}}}
    #[test] fn follow_suit_is_mandatory(){let mut h=Hand::default();h.insert(Card::parse("H2").unwrap()).unwrap();h.insert(Card::parse("S3").unwrap()).unwrap();let mut t=Trick::default();t.push(PlayedCard{player:PlayerId(1),card:Card::parse("HA").unwrap()}).unwrap();assert_eq!(legal(h,&t),vec![Card::parse("H2").unwrap()]);}
    #[test] fn trump_beats_led_suit(){let mut t=Trick::default();t.push(PlayedCard{player:PlayerId(0),card:Card::parse("HA").unwrap()}).unwrap();t.push(PlayedCard{player:PlayerId(1),card:Card::parse("C2").unwrap()}).unwrap();assert_eq!(t.winner(Some(Suit::Clubs)),Some(PlayerId(1)));}
    #[test] fn duplicate_card_rejected(){let mut h=Hand::default();h.insert(Card::parse("HA").unwrap()).unwrap();assert!(h.insert(Card::parse("HA").unwrap()).is_err());}
    #[test] fn deal_rejects_uneven_hands(){let mut h=[Hand::default();4];h[0].insert(Card::parse("HA").unwrap()).unwrap();assert!(Deal::new(h).is_err());}
    #[test] fn full_deal_rollout_conserves_thirteen_tricks(){
        let mut hands=[Hand::default();4];
        for i in 0..52u8 { hands[(i as usize)%4].insert(Card::from_index(i)).unwrap(); }
        let deal=Deal::new(hands).unwrap();
        let won=simulate(deal,PlayerId(0),Some(Suit::Hearts),PlayerId(0),Some(PlayerId(2)),"Vraag + meegaan",None).unwrap();
        assert_eq!(won.iter().map(|x|*x as u16).sum::<u16>(),13);
    }
    #[test] fn trick_rejects_duplicate_seat(){let mut t=Trick::default();t.push(PlayedCard{player:PlayerId(0),card:Card::parse("HA").unwrap()}).unwrap();assert!(t.push(PlayedCard{player:PlayerId(0),card:Card::parse("C2").unwrap()}).is_err());}
}

// ---------------------------------------------------------------------------
// Batched Monte Carlo primitives. These functions deliberately cross the FFI
// boundary once per batch, not once per candidate/card/trick.
// ---------------------------------------------------------------------------
use rand::seq::SliceRandom;
use rand::rngs::StdRng;
use rand::SeedableRng;
use rand::Rng;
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
    (0..4u8).map(|p| (p, hands[p as usize].cards().map(Card::text).collect())).collect()
}

// Exact constrained deal sampling.  For each suit, enumerate how many cards go
// to each seat.  A dynamic program weights each allocation by its multinomial
// number of distinct-card assignments, so every valid deal has equal mass.
// This replaces heuristic backtracking + finite MCMC burn-in.
fn multinomial4(n: u8, x: [u8; 4]) -> u128 {
    fn fact(n: u8) -> u128 { (1..=n as u128).product() }
    fact(n) / (fact(x[0]) * fact(x[1]) * fact(x[2]) * fact(x[3]))
}

fn suit_allocations(n: u8, caps: [u8; 4], voids: [u8; 4], suit: u8) -> Vec<[u8; 4]> {
    let mut out = Vec::new();
    for a in 0..=n.min(caps[0]) {
        if voids[0] & (1 << suit) != 0 && a > 0 { continue; }
        for b in 0..=n.saturating_sub(a).min(caps[1]) {
            if voids[1] & (1 << suit) != 0 && b > 0 { continue; }
            for c in 0..=n.saturating_sub(a + b).min(caps[2]) {
                if voids[2] & (1 << suit) != 0 && c > 0 { continue; }
                let d = n - a - b - c;
                if d <= caps[3] && (d == 0 || voids[3] & (1 << suit) == 0) {
                    out.push([a, b, c, d]);
                }
            }
        }
    }
    out
}

fn count_exact_completions(
    suit: usize, caps: [u8; 4], counts: [u8; 4], voids: [u8; 4],
    memo: &mut HashMap<(usize, [u8; 4]), u128>,
) -> Result<u128, String> {
    if suit == 4 { return Ok(if caps == [0; 4] { 1 } else { 0 }); }
    if let Some(v) = memo.get(&(suit, caps)) { return Ok(*v); }
    let mut total = 0u128;
    for alloc in suit_allocations(counts[suit], caps, voids, suit as u8) {
        let next = [caps[0]-alloc[0], caps[1]-alloc[1], caps[2]-alloc[2], caps[3]-alloc[3]];
        let suffix = count_exact_completions(suit+1, next, counts, voids, memo)?;
        let weight = multinomial4(counts[suit], alloc).checked_mul(suffix)
            .ok_or("exact deal-count overflow")?;
        total = total.checked_add(weight).ok_or("exact deal-count overflow")?;
    }
    memo.insert((suit, caps), total);
    Ok(total)
}

fn sample_exact_assignment(
    assigned: &mut [Hand; 4], unseen: &[Card], needs: [u8; 4],
    voids: [u8; 4], rng: &mut StdRng,
) -> Result<bool, String> {
    let mut by_suit: [Vec<Card>; 4] = std::array::from_fn(|_| Vec::new());
    for card in unseen { by_suit[card.suit as usize].push(*card); }
    let counts = [by_suit[0].len() as u8, by_suit[1].len() as u8,
                  by_suit[2].len() as u8, by_suit[3].len() as u8];
    let mut memo = HashMap::new();
    let total = count_exact_completions(0, needs, counts, voids, &mut memo)?;
    if total == 0 { return Ok(false); }
    let mut caps = needs;
    for suit in 0..4 {
        let options = suit_allocations(counts[suit], caps, voids, suit as u8);
        let mut weighted = Vec::with_capacity(options.len());
        let mut sum = 0u128;
        for alloc in options {
            let next = [caps[0]-alloc[0], caps[1]-alloc[1], caps[2]-alloc[2], caps[3]-alloc[3]];
            let suffix = count_exact_completions(suit+1, next, counts, voids, &mut memo)?;
            let w = multinomial4(counts[suit], alloc).checked_mul(suffix)
                .ok_or("exact deal-count overflow")?;
            if w > 0 { sum = sum.checked_add(w).ok_or("exact deal-count overflow")?; weighted.push((alloc, w)); }
        }
        if sum == 0 { return Ok(false); }
        let mut draw = rng.gen_range(0..sum);
        let mut chosen = None;
        for (alloc, weight) in weighted {
            if draw < weight { chosen = Some(alloc); break; }
            draw -= weight;
        }
        let alloc = chosen.ok_or("weighted exact-sampler selection failed")?;
        by_suit[suit].shuffle(rng);
        let mut offset = 0usize;
        for player in 0..4 {
            for card in by_suit[suit].iter().skip(offset).take(alloc[player]) {
                assigned[player].insert(*card)?;
            }
            offset += alloc[player] as usize;
        }
        caps = [caps[0]-alloc[0], caps[1]-alloc[1], caps[2]-alloc[2], caps[3]-alloc[3]];
    }
    Ok(caps == [0; 4])
}

fn sample_one_deal(
    known: &[Hand; 4], played: &HashSet<Card>, played_records: &[(u8, Card)],
    voids: &[u8; 4], rng: &mut StdRng,
) -> Result<Option<[Hand; 4]>, String> {
    let mut fixed = *known;
    let mut seen = 0u64;
    for c in played { seen |= 1u64 << c.index(); }
    for h in fixed { if seen & h.0 != 0 { return Err("a known hand contains an already-played card".into()); } seen |= h.0; }
    for p in 0..4 {
        if fixed[p].cards().any(|c| (voids[p] & (1 << (c.suit as u8))) != 0) {
            return Err(format!("known hand for seat {p} contradicts its recorded void suit"));
        }
    }
    for (p, card) in played_records {
        if (voids[*p as usize] & (1 << (card.suit as u8))) != 0 {
            return Err(format!("played card {} contradicts seat {}'s recorded void suit", card.text(), p));
        }
    }
    let mut needs = [0i16; 4];
    for p in 0..4 {
        let already_played = played_records.iter().filter(|(seat, _)| *seat == p as u8).count() as i16;
        needs[p] = 13 - already_played - fixed[p].len() as i16;
        if needs[p] < 0 { return Err(format!("seat {p} has more known cards than its capacity")); }
    }
    let need_total: i32 = needs.iter().map(|n| *n as i32).sum();
    let unseen: Vec<Card> = (0..52u8).map(Card::from_index).filter(|c| seen & (1u64 << c.index()) == 0).collect();
    if need_total != unseen.len() as i32 { return Err(format!("inconsistent known cards: need {need_total} slots for {} unseen cards", unseen.len())); }
    if needs.iter().any(|n| *n > u8::MAX as i16) { return Err("hand capacity out of range".into()); }
    let needs_u8 = [needs[0] as u8, needs[1] as u8, needs[2] as u8, needs[3] as u8];
    let mut assigned = fixed;
    if sample_exact_assignment(&mut assigned, &unseen, needs_u8, *voids, rng)? {
        Ok(Some(assigned))
    } else { Ok(None) }
}

/// Returns the exact forced card for a valid public Troel/Troela declaration.
/// Troel: declarer has exactly three aces and partner holds the fourth.
/// Troela: declarer has all four aces and partner holds the highest heart outside
/// declarer's hand. Rejection sampling from the exact constrained-deal sampler
/// therefore remains uniform conditional on the public declaration.
fn troel_forced_card(deal:&[Hand;4], contract:&str, declarer:u8, partner:u8)->Option<Card>{
    if declarer>=4 || partner>=4 || declarer==partner{return None;}
    let declarer_hand=deal[declarer as usize];
    let partner_hand=deal[partner as usize];
    let aces:Vec<Card>=declarer_hand.cards().filter(|c|c.rank==Rank::Ace).collect();
    match contract {
        "Troel" => {
            if aces.len()!=3{return None;}
            let fourth=partner_hand.cards().find(|c|c.rank==Rank::Ace)?;
            let all_aces=deal.iter().flat_map(|h|h.cards()).filter(|c|c.rank==Rank::Ace).count();
            if all_aces!=4{return None;}
            Some(fourth)
        }
        "Troela" => {
            if aces.len()!=4{return None;}
            let highest=(0..13u8).rev().map(|r|Card::new(Suit::Hearts,Rank::from_index(r)))
                .find(|c|!declarer_hand.contains(*c))?;
            if !partner_hand.contains(highest){return None;}
            Some(highest)
        }
        _=>None,
    }
}

fn sample_troel_deal(known:&[Hand;4],played:&HashSet<Card>,records:&[(u8,Card)],voids:&[u8;4],
    contract:&str,declarer:u8,partner:u8,rng:&mut StdRng)->Result<Option<([Hand;4],Card)>,String>{
    // Rejection sampling preserves the exact conditional distribution; bounded
    // retries turn impossible public declarations into an explicit error.
    for _ in 0..50_000 {
        if let Some(deal)=sample_one_deal(known,played,records,voids,rng)? {
            if let Some(card)=troel_forced_card(&deal,contract,declarer,partner){return Ok(Some((deal,card)));}
        }
    }
    Err(format!("could not sample a deal consistent with the public {contract} declaration and confirmed partner"))
}

#[pyfunction]
fn sample_deals_fast(
    py: Python<'_>, known_hands: HashMap<u8, Vec<String>>, played: Vec<String>,
    played_records: Vec<(u8, String)>, voids: HashMap<u8, Vec<String>>,
    count: usize, seed: u64,
) -> PyResult<Vec<HashMap<u8, Vec<String>>>> {
    let known = parse_seat_map(known_hands).map_err(pyo3::exceptions::PyValueError::new_err)?;
    let played_cards: HashSet<Card> = played.iter().map(|s| Card::parse(s).map_err(pyo3::exceptions::PyValueError::new_err)).collect::<PyResult<_>>()?;
    let records: Vec<(u8, Card)> = played_records.into_iter().map(|(p, s)| {
        PlayerId::try_from(p).map_err(pyo3::exceptions::PyValueError::new_err)?;
        Ok((p, Card::parse(&s).map_err(pyo3::exceptions::PyValueError::new_err)?))
    }).collect::<PyResult<_>>()?;
    let record_cards: HashSet<Card> = records.iter().map(|(_, c)| *c).collect();
    if record_cards.len() != records.len() || record_cards != played_cards {
        return Err(pyo3::exceptions::PyValueError::new_err("played cards must match the unique cards in played_records"));
    }
    let mut void_mask = [0u8; 4];
    for (p, suits) in voids {
        let seat = PlayerId::try_from(p).map_err(pyo3::exceptions::PyValueError::new_err)?;
        for s in suits {
            let mut chars = s.chars();
            let c = chars.next().ok_or_else(|| pyo3::exceptions::PyValueError::new_err("empty void suit"))?;
            if chars.next().is_some() { return Err(pyo3::exceptions::PyValueError::new_err(format!("invalid void suit: {s}"))); }
            let suit = Suit::parse(c).ok_or_else(|| pyo3::exceptions::PyValueError::new_err(format!("invalid void suit: {s}")))?;
            void_mask[seat.0 as usize] |= 1 << (suit as u8);
        }
    }
    let max_attempts = count.saturating_mul(20).max(count);
    let generated: Result<Vec<Option<[Hand; 4]>>, String> = py.allow_threads(|| {
        (0..max_attempts).into_par_iter().map(|index| {
            let sample_seed = seed.wrapping_add((index as u64).wrapping_mul(0x9E37_79B9_7F4A_7C15));
            let mut rng = StdRng::seed_from_u64(sample_seed);
            sample_one_deal(&known, &played_cards, &records, &void_mask, &mut rng)
        }).collect()
    });
    let mut output = Vec::with_capacity(count);
    for deal in generated.map_err(pyo3::exceptions::PyValueError::new_err)?.into_iter().flatten().take(count) {
        output.push(cards_to_strings(&deal));
    }
    Ok(output)
}

fn candidate_to_end(
    mut hands: [Hand; 4], candidate: Card, seat: PlayerId, mut current: Trick,
    mut won: [u8; 4], trump: Option<Suit>, declarer: PlayerId,
    partner: Option<PlayerId>, contract: &str,
) -> Result<[u8; 4], String> {
    if !hands[seat.0 as usize].contains(candidate) { return Err("candidate card is not in acting player's hand".into()); }
    if current.plays.len() >= 4 || current.plays.iter().any(|p| p.player == seat) { return Err("candidate is inconsistent with current trick".into()); }
    if !legal(hands[seat.0 as usize], &current).contains(&candidate) {
        return Err("candidate violates the follow-suit rule".into());
    }
    let completed = won.iter().map(|v| *v as usize).sum::<usize>();
    let mut trick_mask = 0u64;
    for play in &current.plays {
        let bit = 1u64 << play.card.index();
        if trick_mask & bit != 0 { return Err("current trick contains a duplicate card".into()); }
        trick_mask |= bit;
        if hands.iter().any(|h| h.contains(play.card)) { return Err("a current-trick card is still present in a hand".into()); }
    }
    for p in 0..4 {
        let already_played = current.plays.iter().any(|play| play.player.0 as usize == p) as usize;
        let expected = 13usize.checked_sub(completed + already_played).ok_or("too many completed/current tricks")?;
        if hands[p].len() as usize != expected { return Err(format!("seat {p} has {} cards; state requires {expected}", hands[p].len())); }
    }
    hands[seat.0 as usize].remove(candidate);
    current.push(PlayedCard { player: seat, card: candidate })?;
    let kind = ContractKind::parse(contract)?;
    let partner_seat = partner.unwrap_or(PlayerId((declarer.0 + 2) % 4));
    let mut sides = [1u8; 4];
    for p in 0..4 { if p as u8 == declarer.0 || (kind.is_partnership() && p as u8 == partner_seat.0) { sides[p] = 0; } }
    let avoid = kind.avoids_tricks();
    let mut next = (seat.0 + 1) % 4;
    while current.plays.len() < 4 {
        let p = PlayerId(next);
        if hands[p.0 as usize].len() > 0 {
            let c = choose_card(hands[p.0 as usize], &current, trump, p, &sides, avoid, declarer);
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
            if hands[p.0 as usize].len() == 0 { continue; }
            let c = choose_card(hands[p.0 as usize], &trick, trump, p, &sides, avoid, declarer);
            hands[p.0 as usize].remove(c);
            trick.push(PlayedCard { player: p, card: c })?;
        }
        if trick.plays.len() != 4 { return Err("simulated hands have unequal post-trick capacities".into()); }
        leader = trick.winner(trump).ok_or("empty trick")?;
        won[leader.0 as usize] += 1;
    }
    Ok(won)
}

#[pyfunction]
fn evaluate_candidates_fast(
    py: Python<'_>, deals: Vec<HashMap<u8, Vec<String>>>, candidates: Vec<String>, seat: u8,
    trick: Vec<(u8, String)>, tricks_won: Vec<u8>, leader: u8,
    trump: Option<&str>, declarer: u8, partner: Option<u8>, contract: &str, _target: u8,
) -> PyResult<Vec<Vec<Vec<u8>>>> {
    let seat = PlayerId::try_from(seat).map_err(pyo3::exceptions::PyValueError::new_err)?;
    let leader = PlayerId::try_from(leader).map_err(pyo3::exceptions::PyValueError::new_err)?;
    let declarer = PlayerId::try_from(declarer).map_err(pyo3::exceptions::PyValueError::new_err)?;
    let partner = partner.map(PlayerId::try_from).transpose().map_err(pyo3::exceptions::PyValueError::new_err)?;
    let trump = parse_trump(trump).map_err(pyo3::exceptions::PyValueError::new_err)?;
    if tricks_won.len() != 4 { return Err(pyo3::exceptions::PyValueError::new_err("tricks_won must contain four totals")); }
    let won: [u8; 4] = tricks_won.try_into().map_err(|_| pyo3::exceptions::PyValueError::new_err("tricks_won must contain four totals"))?;
    let mut current = Trick::default();
    for (p, c) in trick {
        current.push(PlayedCard { player: PlayerId::try_from(p).map_err(pyo3::exceptions::PyValueError::new_err)?, card: Card::parse(&c).map_err(pyo3::exceptions::PyValueError::new_err)? }).map_err(pyo3::exceptions::PyValueError::new_err)?;
    }
    let cards: Vec<Card> = candidates.iter().map(|s| Card::parse(s).map_err(pyo3::exceptions::PyValueError::new_err)).collect::<PyResult<_>>()?;
    let results: Result<Vec<Vec<Vec<u8>>>, String> = py.allow_threads(|| deals.par_iter().map(|raw| {
        let hands = parse_seat_map(raw.clone())?;
        let mut seen = 0u64;
        for h in hands {
            if seen & h.0 != 0 { return Err("sampled deal contains a card in multiple hands".into()); }
            seen |= h.0;
        }
        let mut per_candidate = Vec::with_capacity(cards.len());
        for candidate in &cards {
            per_candidate.push(candidate_to_end(hands, *candidate, seat, current.clone(), won, trump, declarer, partner, contract)?.to_vec());
        }
        Ok(per_candidate)
    }).collect());
    if current.plays.is_empty() && leader != seat {
        return Err(pyo3::exceptions::PyValueError::new_err("with an empty trick, the acting player must be the leader"));
    }
    if let Some(first) = current.plays.first() {
        if first.player != leader { return Err(pyo3::exceptions::PyValueError::new_err("current trick does not start with the recorded leader")); }
        for pair in current.plays.windows(2) {
            if pair[1].player.0 != (pair[0].player.0 + 1) % 4 {
                return Err(pyo3::exceptions::PyValueError::new_err("current trick plays are not in clockwise order"));
            }
        }
        if current.plays.last().unwrap().player.0.wrapping_add(1) % 4 != seat.0 {
            return Err(pyo3::exceptions::PyValueError::new_err("acting player is not next in clockwise trick order"));
        }
    }
    results.map_err(pyo3::exceptions::PyValueError::new_err)
}

// Register the CPU-bound kernels; Rayon parallelizes independent deals/scenarios.
#[pymodule]
fn _wiezen_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(legal_cards_fast, m)?)?;
    m.add_function(wrap_pyfunction!(trick_winner_fast, m)?)?;
    m.add_function(wrap_pyfunction!(rollout_fast, m)?)?;
    m.add_function(wrap_pyfunction!(sample_deals_fast, m)?)?;
    m.add_function(wrap_pyfunction!(evaluate_candidates_fast, m)?)?;
    m.add_function(wrap_pyfunction!(contract_utility_fast, m)?)?;
    m.add_function(wrap_pyfunction!(auction_tree_advice_fast, m)?)?;
    m.add_function(wrap_pyfunction!(recommend_fast, m)?)?;
    m.add_function(wrap_pyfunction!(score_game_fast, m)?)?;
    m.add_function(wrap_pyfunction!(rollouts_for_deal_fast, m)?)?;
    m.add_function(wrap_pyfunction!(rollouts_batch_fast, m)?)?;
    Ok(())
}


#[cfg(test)]
mod monte_carlo_tests {
    use super::*;

    #[test]
    fn constrained_sampler_respects_voids_and_hand_sizes() {
        let mut known = [Hand::default(); 4];
        for rank in 0..13u8 { known[0].insert(Card::new(Suit::Hearts, Rank::from_index(rank))).unwrap(); }
        let mut voids = [0u8; 4];
        voids[1] = 1 << (Suit::Hearts as u8);
        let mut rng = StdRng::seed_from_u64(42);
        let deal = sample_one_deal(&known, &HashSet::new(), &[], &voids, &mut rng).unwrap().unwrap();
        assert!(deal.iter().all(|h| h.len() == 13));
        assert!(deal[1].cards().all(|c| c.suit != Suit::Hearts));
        let mut seen = 0u64;
        for h in deal { assert_eq!(seen & h.0, 0); seen |= h.0; }
        assert_eq!(seen.count_ones(), 52);
    }


    #[test]
    fn exact_sampler_preserves_capacities_voids_and_card_partition() {
        let mut known = [Hand::default(); 4];
        for rank in 0..13u8 { known[0].insert(Card::new(Suit::Hearts, Rank::from_index(rank))).unwrap(); }
        let mut voids = [0u8;4];
        voids[1] = 1 << (Suit::Hearts as u8);
        let unseen: Vec<Card> = (0..52u8).map(Card::from_index).filter(|c| !known[0].contains(*c)).collect();
        let mut rng = StdRng::seed_from_u64(20261227);
        for _ in 0..20 {
            let mut hands = known;
            assert!(sample_exact_assignment(&mut hands, &unseen, [0,13,13,13], voids, &mut rng).unwrap());
            assert!(hands.iter().all(|h| h.len()==13));
            assert!(hands[1].cards().all(|c| c.suit!=Suit::Hearts));
            let mut mask=0u64;
            for h in hands { assert_eq!(mask & h.0,0); mask|=h.0; }
            assert_eq!(mask.count_ones(),52);
        }
    }

    #[test]
    fn candidate_rollout_conserves_all_tricks() {
        let mut hands = [Hand::default(); 4];
        for i in 0..52u8 { hands[(i as usize) % 4].insert(Card::from_index(i)).unwrap(); }
        let candidate = hands[0].cards().next().unwrap();
        let result = candidate_to_end(hands, candidate, PlayerId(0), Trick::default(),
            [0; 4], Some(Suit::Hearts), PlayerId(0), Some(PlayerId(2)), "Vraag + meegaan").unwrap();
        assert_eq!(result.iter().map(|v| *v as u16).sum::<u16>(), 13);
    }
}

fn contract_utility_value(kind: ContractKind, target: u8, side_tricks: u8, declarer_tricks: u8) -> Result<i32, String> {
    let utility = match kind {
        ContractKind::VraagWithPartner => {
            if side_tricks == 13 { 14 }
            else if side_tricks >= 8 { 2 + side_tricks as i32 - 8 }
            else { -(2 + 7 - side_tricks as i32) }
        }
        ContractKind::Troel => {
            if side_tricks == 13 { 20 }
            else if side_tricks >= 8 { 4 + 2 * (side_tricks as i32 - 8) }
            else { -(4 + 2 * (7 - side_tricks as i32)) }
        }
        ContractKind::VraagAlone => {
            if side_tricks >= 5 { 2 + side_tricks as i32 - 5 }
            else { -(2 + 4 - side_tricks as i32) }
        }
        ContractKind::Troela | ContractKind::HighHeartVariant => if side_tricks >= 9 { 4 } else { -4 },
        ContractKind::Piccolo => if declarer_tricks == 1 { 5 } else { -5 },
        ContractKind::Miserie => if declarer_tricks == 0 { 7 } else { -7 },
        ContractKind::MiserieOnTable => if declarer_tricks == 0 { 14 } else { -14 },
        ContractKind::Abondance => {
            let points = match target { 9 => 4, 10 => 7, 11 => 8, 12 => 9,
                _ => return Err(format!("unsupported Abondance target {target}; expected 9–12")) };
            if side_tricks >= target { points } else { -points }
        }
        ContractKind::Solo => if declarer_tricks == 13 { 25 } else { -25 },
        ContractKind::SoloSlim => if declarer_tricks == 13 { 30 } else { -30 },
    };
    Ok(utility)
}

#[pyfunction]
fn contract_utility_fast(contract: &str, target: u8, side_tricks: u8, declarer_tricks: u8) -> PyResult<i32> {
    let kind = ContractKind::parse(contract).map_err(pyo3::exceptions::PyValueError::new_err)?;
    contract_utility_value(kind, target, side_tricks, declarer_tricks)
        .map_err(pyo3::exceptions::PyValueError::new_err)
}


#[derive(Clone, Debug)]
struct AuctionBid { seat: u8, action: String, trump: Option<Suit> }
#[derive(Clone, Debug)]
struct AuctionRoot { action: String, trump: Option<Suit>, target: u8 }

/// Validated public auction snapshot. The order is a fixed four-seat cycle
/// beginning immediately left of the dealer; malformed seat orders are rejected.
#[derive(Clone, Debug)]
struct AuctionState { phase:AuctionPhase, dealer:PlayerId, order:[PlayerId;4], bids:Vec<AuctionBid> }
impl AuctionState {
    fn new(phase:AuctionPhase,dealer:PlayerId,order:Vec<u8>,bids:Vec<AuctionBid>)->Result<Self,String>{
        if order.len()!=4{return Err("auction order must contain all four seats".into());}
        let ids:Vec<PlayerId>=order.into_iter().map(PlayerId::try_from).collect::<Result<_,_>>()?;
        let expected=[(dealer.0+1)%4,(dealer.0+2)%4,(dealer.0+3)%4,dealer.0];
        if ids.iter().map(|p|p.0).collect::<Vec<_>>()!=expected.to_vec(){return Err("auction order must proceed clockwise from left of dealer".into());}
        Ok(Self{phase,dealer,order:[ids[0],ids[1],ids[2],ids[3]],bids})
    }
}
/// A resolved terminal contract with cross-field invariants checked once.
/// A Troel/Troela opening is a rule-defined event, not an ordinary card choice.
/// Keeping leader, card and trump together prevents them drifting independently.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
struct ForcedOpening { leader:PlayerId, card:Card, trump:Suit }

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
struct ContractSpec {
    kind:ContractKind, target:u8, declarer:PlayerId, partner:Option<PlayerId>,
    trump:Option<Suit>, opening_leader:PlayerId, forced_opening:Option<ForcedOpening>,
}
impl ContractSpec {
    fn new(declarer:u8,partner:Option<u8>,label:&str,target:u8,trump:Option<Suit>,leader:u8)->Result<Self,String>{
        let declarer=PlayerId::try_from(declarer)?;
        let partner=partner.map(PlayerId::try_from).transpose()?;
        let opening_leader=PlayerId::try_from(leader)?;
        let kind=ContractKind::parse(label)?;
        if partner==Some(declarer){return Err("declarer cannot be their own partner".into());}
        if kind.is_partnership()!=partner.is_some(){return Err(format!("partner presence is inconsistent with {}",kind.label()));}
        let target_ok=match kind {
            ContractKind::VraagAlone=>target==5,
            ContractKind::VraagWithPartner=>target==8,
            ContractKind::Troel=>target==8,
            ContractKind::Troela|ContractKind::HighHeartVariant=>target==9,
            ContractKind::Miserie|ContractKind::MiserieOnTable=>target==0,
            ContractKind::Piccolo=>target==1,
            ContractKind::Abondance=>(9..=12).contains(&target),
            ContractKind::Solo|ContractKind::SoloSlim=>target==13,
        };
        if !target_ok{return Err(format!("invalid target {target} for {}",kind.label()));}
        let needs_trump=matches!(kind,ContractKind::VraagAlone|ContractKind::VraagWithPartner|ContractKind::Troel|ContractKind::Troela|ContractKind::HighHeartVariant|ContractKind::Abondance|ContractKind::Solo|ContractKind::SoloSlim);
        if needs_trump!=trump.is_some(){return Err(format!("trump presence is inconsistent with {}",kind.label()));}
        if matches!(kind,ContractKind::Troel|ContractKind::Troela|ContractKind::HighHeartVariant) && partner!=Some(opening_leader){
            return Err("forced partnership lead must be made by the partner".into());
        }
        Ok(Self{kind,target,declarer,partner,trump,opening_leader,forced_opening:None})
    }
    fn with_forced_lead(mut self, card:Card)->Result<Self,String>{
        if !matches!(self.kind,ContractKind::Troel|ContractKind::Troela){
            return Err("a forced opening card is only valid for Troel/Troela".into());
        }
        if self.partner!=Some(self.opening_leader){return Err("Troel/Troela partner must make the forced opening lead".into());}
        let trump=if self.kind==ContractKind::Troela {Suit::Hearts} else {self.trump.ok_or("Troel requires trump")?};
        if card.suit!=trump || (self.kind==ContractKind::Troel && card.rank!=Rank::Ace) || (self.kind==ContractKind::Troela && card.rank>Rank::King){
            return Err("forced opening card is inconsistent with Troel/Troela trump rules".into());
        }
        self.forced_opening=Some(ForcedOpening{leader:self.opening_leader,card,trump}); Ok(self)
    }
}

#[derive(Clone, Copy, Debug, Default)]
struct OnlineStats { n:u64, sum_w:f64, sum_w2:f64, sum_wv:f64, sum_wv2:f64, wins_w:f64, tricks_w:f64 }
impl OnlineStats {
    fn add(&mut self,value:f64,positive:bool,tricks:u8,weight:f64){
        self.n+=1;self.sum_w+=weight;self.sum_w2+=weight*weight;
        self.sum_wv+=weight*value;self.sum_wv2+=weight*value*value;
        if positive{self.wins_w+=weight;}self.tricks_w+=weight*tricks as f64;
    }
    fn mean(self)->f64{if self.sum_w>0.0{self.sum_wv/self.sum_w}else{0.0}}
    fn effective_n(self)->f64{if self.sum_w2>0.0{self.sum_w*self.sum_w/self.sum_w2}else{0.0}}
    fn radius(self)->f64{
        if self.n<2 || self.sum_w<=0.0{return f64::INFINITY;}
        let mean=self.mean();let variance=(self.sum_wv2/self.sum_w-mean*mean).max(0.0);
        1.96*(variance/self.effective_n().max(1.0)).sqrt()
    }
}

fn action_priority(a: &str) -> u8 { BidAction::parse(a).map(BidAction::priority).unwrap_or(0) }

fn sigmoid_fast(x: f64) -> f64 { if x >= 0.0 { let z=(-x).exp(); 1.0/(1.0+z) } else { let z=x.exp(); z/(1.0+z) } }
fn hand_strength(hand: Hand, trump: Option<Suit>) -> f64 {
    // Keep this model numerically aligned with Python's reference policy:
    // HCP estimate plus a modest trump-length/honour premium.
    let mut hcp=0.0;
    let mut trump_count=0.0;
    let mut trump_honours=0.0;
    for c in hand.cards() {
        hcp += match c.rank {Rank::Ace=>4.0,Rank::King=>3.0,Rank::Queen=>2.0,Rank::Jack=>1.0,_=>0.0};
        if Some(c.suit)==trump {
            trump_count+=1.0;
            if matches!(c.rank,Rank::Ace|Rank::King|Rank::Queen|Rank::Jack){trump_honours+=1.0;}
        }
    }
    (3.25+(hcp-10.0)/4.0+if trump.is_some(){0.35*(trump_count-3.25)+0.12*trump_honours}else{0.0}).clamp(0.25,10.5)
}

fn make_roots(phase: AuctionPhase, bids: &[AuctionBid], turned: Option<Suit>, troel: bool) -> Vec<AuctionRoot> {
    let asker = bids.iter().find(|b| b.action=="Vraag").map(|b| b.seat);
    let joined = bids.iter().any(|b| b.action=="Meegaan");
    let highest = if troel { bids.iter().map(|b| action_priority(&b.action)).max().unwrap_or(8).max(8) }
        else { bids.iter().map(|b| action_priority(&b.action)).max().unwrap_or(0) };
    let mut roots = vec![AuctionRoot{action:"Pass".into(),trump:None,target:0}];
    if phase==AuctionPhase::JoinRound {
        if asker.is_some() && !joined { roots.push(AuctionRoot{action:"Meegaan".into(),trump:None,target:8}); }
        return roots;
    }
    if asker.is_none() && !troel && highest < 1 { roots.push(AuctionRoot{action:"Vraag".into(),trump:turned,target:5}); }
    if asker.is_some() && !joined && !troel { roots.push(AuctionRoot{action:"Meegaan".into(),trump:None,target:8}); }
    let candidates: Vec<(&str,u8)> = if troel {
        vec![("Miserie op tafel",0),("Solo",13),("Abondance 13",13),("Solo slim",13)]
    } else {
        vec![("Piccolo",1),("Abondance 9",9),("Abondance 10",10),("Miserie",0),
             ("Abondance 11",11),("Abondance 12",12),("Miserie op tafel",0),
             ("Solo",13),("Abondance 13",13),("Solo slim",13)]
    };
    for (name,target) in candidates {
        let priority=action_priority(name);
        if priority<=highest { continue; }
        if name=="Solo slim" {
            if let Some(t)=turned { roots.push(AuctionRoot{action:name.into(),trump:Some(t),target}); }
        } else if name.starts_with("Abondance") || name=="Solo" {
            for suit in [Suit::Hearts,Suit::Clubs,Suit::Diamonds,Suit::Spades] {
                roots.push(AuctionRoot{action:name.into(),trump:Some(suit),target});
            }
        } else { roots.push(AuctionRoot{action:name.into(),trump:None,target}); }
    }
    roots
}
fn score_for_seat_zero(won:[u8;4], spec:ContractSpec) -> Result<f64,String> {
    let declarer=spec.declarer.0;let partner=spec.partner.map(|p|p.0);
    let side=won[declarer as usize]+partner.map(|p|won[p as usize]).unwrap_or(0);
    let utility=contract_utility_value(spec.kind,spec.target,side,won[declarer as usize])? as f64;
    Ok(if let Some(p)=partner{if declarer==0||p==0{2.0*utility}else{-2.0*utility}}
       else if declarer==0{3.0*utility}else{-utility})
}
fn auction_terminal(
    deal:&[Hand;4], root:&AuctionRoot, bids:&[AuctionBid], dealer:u8, turned:Option<Suit>,
    order:&[u8], phase:AuctionPhase, troel:bool, base_contract:Option<&str>,
    base_declarer:Option<u8>, base_partner:Option<u8>, rng:&mut StdRng,
) -> Result<Option<ContractSpec>,String> {
    let mut auction=bids.to_vec();
    auction.push(AuctionBid{seat:0,action:root.action.clone(),trump:root.trump});
    let root_direct = !matches!(root.action.as_str(),"Pass"|"Vraag"|"Meegaan");
    let mut asker=auction.iter().find(|b|b.action=="Vraag").map(|b|b.seat);
    let mut joiner=auction.iter().find(|b|b.action=="Meegaan").map(|b|b.seat);
    let has_existing_contract=auction.iter().any(|b|action_priority(&b.action)>0);
    if root.action=="Meegaan" { joiner=Some(0); }
    if phase!=AuctionPhase::JoinRound {
        for &seat in order {
            if seat==0 || auction.iter().any(|b|b.seat==seat) { continue; }
            let exp=hand_strength(deal[seat as usize],turned);
            if let Some(_asker)=asker {
                if joiner.is_none() && rng.gen_bool(sigmoid_fast((exp-3.0)/0.85).clamp(0.03,0.94)) {
                    joiner=Some(seat); auction.push(AuctionBid{seat,action:"Meegaan".into(),trump:None});
                }
            } else if !troel && !root_direct && !has_existing_contract && rng.gen_bool(sigmoid_fast((exp-5.0)/0.95).clamp(0.04,0.92)) {
                asker=Some(seat); auction.push(AuctionBid{seat,action:"Vraag".into(),trump:turned});
            }
        }
    }
    if asker.is_some() && joiner.is_none() {
        let a=asker.unwrap();
        for &seat in order {
            if seat==a || seat==0 || !auction.iter().any(|b|b.seat==seat && b.action=="Pass") {continue;}
            let exp=hand_strength(deal[seat as usize],turned);
            if rng.gen_bool(sigmoid_fast((exp-3.0)/0.8).clamp(0.03,0.85)) { joiner=Some(seat); break; }
        }
    }
    if troel && !root_direct {
        for &seat in order {
            if seat==0 || auction.iter().any(|b|b.seat==seat) {continue;}
            let exp=hand_strength(deal[seat as usize],turned);
            if exp>=8.6 && rng.gen_bool(sigmoid_fast((exp-8.7)/0.65).clamp(0.02,0.9)) {
                let mut suit_counts=[0u8;4];
                for c in deal[seat as usize].cards(){suit_counts[c.suit as usize]+=1;}
                let best=suit_counts.iter().enumerate().max_by_key(|(_,n)|*n).map(|(i,_)|i).unwrap_or(0);
                return Ok(Some(ContractSpec::new(seat,None,"Solo",13,Some(Suit::from_index(best as u8)),seat)?));
            }
        }
    }
    if root_direct {
        let mut declarer=0u8;
        let mut chosen=root.action.clone();
        let mut target=root.target;
        let mut trump=root.trump;
        let mut chosen_priority=action_priority(&chosen);
        if chosen=="Abondance 13" { chosen=if trump==turned && turned.is_some(){"Solo slim".into()}else{"Solo".into()}; target=13; chosen_priority=action_priority(&chosen); }
        // Opponents may overcall a lower contract. Their probability depends on
        // their hand strength; this is deliberately soft rather than optimal play.
        for &seat in order {
            if seat==0 || auction.iter().any(|b|b.seat==seat) { continue; }
            let exp=hand_strength(deal[seat as usize],turned);
            let overcall = if chosen_priority < 10 && exp >= 8.6 {
                rng.gen_bool(sigmoid_fast((exp-8.7)/0.65).clamp(0.02,0.9))
            } else if chosen_priority == 10 && turned.is_some() && exp >= 9.5 {
                rng.gen_bool(sigmoid_fast((exp-9.5)/0.55).clamp(0.02,0.8))
            } else { false };
            if overcall {
                declarer=seat;
                if chosen_priority < 10 {
                    chosen="Solo".into(); target=13;
                    let mut suit_counts=[0u8;4];
                    for c in deal[seat as usize].cards(){suit_counts[c.suit as usize]+=1;}
                    trump=Some(Suit::from_index(suit_counts.iter().enumerate().max_by_key(|(_,n)|*n).map(|(i,_)|i).unwrap_or(0) as u8));
                    chosen_priority=10;
                } else {
                    chosen="Solo slim".into(); target=13; trump=turned; chosen_priority=11;
                }
            }
        }
        if chosen=="Solo" || chosen=="Solo slim" { if trump.is_none(){trump=turned;} }
        if matches!(chosen.as_str(),"Miserie"|"Miserie op tafel"|"Piccolo") {trump=None;}
        let leader=if matches!(chosen.as_str(),"Solo slim"|"Miserie"|"Miserie op tafel"|"Piccolo") {(dealer+1)%4}else{declarer};
        return Ok(Some(ContractSpec::new(declarer,None,&chosen,target,trump,leader)?));
    }
    if let Some(a)=asker {
        let partner=joiner.filter(|p|*p!=a);
        let contract=if partner.is_some(){"Vraag + meegaan"}else{"Vraag alleen"};
        return Ok(Some(ContractSpec::new(a,partner,&contract,if partner.is_some(){8}else{5},turned,(dealer+1)%4)?));
    }
    if !root_direct && has_existing_contract && !troel {
        let current=auction.iter().filter(|b|action_priority(&b.action)>0)
            .max_by_key(|b|action_priority(&b.action));
        if let Some(current_bid)=current {
            let current_priority=action_priority(&current_bid.action);
            for &seat in order {
                if seat==0 || auction.iter().any(|b|b.seat==seat) {continue;}
                let exp=hand_strength(deal[seat as usize],turned);
                let overcall=if current_priority<10 && exp>=8.6 {
                    rng.gen_bool(sigmoid_fast((exp-8.7)/0.65).clamp(0.02,0.9))
                }else if current_priority==10 && turned.is_some() && exp>=9.5 {
                    rng.gen_bool(sigmoid_fast((exp-9.5)/0.55).clamp(0.02,0.8))
                }else{false};
                if overcall {
                    if current_priority<10 {
                        let mut counts=[0u8;4];for c in deal[seat as usize].cards(){counts[c.suit as usize]+=1;}
                        let best=counts.iter().enumerate().max_by_key(|(_,n)|*n).map(|(i,_)|i).unwrap_or(0);
                        return Ok(Some(ContractSpec::new(seat,None,"Solo",13,Some(Suit::from_index(best as u8)),seat)?));
                    }
                    return Ok(Some(ContractSpec::new(seat,None,"Solo slim",13,turned,(dealer+1)%4)?));
                }
            }
        }
    }
    if let Some(bid)=auction.iter().filter(|b| action_priority(&b.action)>0)
        .max_by_key(|b|action_priority(&b.action)) {
        let mut contract=bid.action.clone();
        let mut target=if contract.starts_with("Abondance ") { contract.split_whitespace().nth(1).and_then(|v|v.parse::<u8>().ok()).unwrap_or(9) }
            else if contract=="Piccolo" {1} else if contract=="Solo" || contract=="Solo slim" {13} else {0};
        if contract=="Abondance 13" {contract=if bid.trump==turned && turned.is_some(){"Solo slim".into()}else{"Solo".into()};target=13;}
        let trump=if matches!(contract.as_str(),"Miserie"|"Miserie op tafel"|"Piccolo") {None} else if contract=="Solo slim" {turned} else {bid.trump.or(turned)};
        let leader=if matches!(contract.as_str(),"Solo slim"|"Miserie"|"Miserie op tafel"|"Piccolo") {(dealer+1)%4}else{bid.seat};
        return Ok(Some(ContractSpec::new(bid.seat,None,&contract,target,trump,leader)?));
    }
    if troel {
        if let (Some(c),Some(d),Some(p))=(base_contract,base_declarer,base_partner) {
            let forced=match troel_forced_card(deal,c,d,p){Some(card)=>card,None=>return Ok(None)};
            let trump=if c=="Troela" {Some(Suit::Hearts)} else {Some(forced.suit)};
            return Ok(Some(ContractSpec::new(d,Some(p),c,if c=="Troela"{9}else{8},trump,p)?.with_forced_lead(forced)?));
        }
    }
    Ok(None)
}

/// Full Rust auction Monte Carlo. The same exact-uniform hidden deals are used
/// for every root action (common random numbers); independent opponent-policy
/// streams are derived from (seed, sample, action). Successive elimination is
/// best-arm identification, not alpha-beta: confidence bounds only discard an
/// action when its optimistic estimate is below another action's pessimistic one.
#[pyfunction]
fn auction_tree_advice_fast(
    py: Python<'_>, hand: Vec<String>, dealer:u8, turned_card:Option<&str>,
    bids:Vec<(u8,String,Option<u8>,Option<String>)>, phase:&str, bid_order:Vec<u8>,
    time_budget_ms:u64, seed:u64, troel_overcall:bool,
    base_contract:Option<&str>, base_declarer:Option<u8>, base_partner:Option<u8>,
) -> PyResult<Vec<(String,Option<String>,f64,f64,f64,usize)>> {
    let dealer=PlayerId::try_from(dealer).map_err(pyo3::exceptions::PyValueError::new_err)?;
    let mut known=[Hand::default();4];
    for text in hand { known[0].insert(Card::parse(&text).map_err(pyo3::exceptions::PyValueError::new_err)?).map_err(pyo3::exceptions::PyValueError::new_err)?; }
    if known[0].len()!=13 { return Err(pyo3::exceptions::PyValueError::new_err("auction analysis requires exactly 13 cards")); }
    let turned_card=turned_card.map(Card::parse).transpose().map_err(pyo3::exceptions::PyValueError::new_err)?;
    let turned=turned_card.map(|c|c.suit);
    if let Some(card)=turned_card {
        if dealer.0==0 {
            if !known[0].contains(card) { return Err(pyo3::exceptions::PyValueError::new_err("turned-up card must be in the dealer's known hand")); }
        } else {
            known[dealer.0 as usize].insert(card).map_err(pyo3::exceptions::PyValueError::new_err)?;
        }
    }
    let phase=AuctionPhase::parse(phase).map_err(pyo3::exceptions::PyValueError::new_err)?;
    let mut parsed_bids=Vec::new();
    for (seat,action,_joins,trump) in bids {
        PlayerId::try_from(seat).map_err(pyo3::exceptions::PyValueError::new_err)?;
        BidAction::parse(&action).map_err(pyo3::exceptions::PyValueError::new_err)?;
        let parsed_trump=trump.as_deref().map(|s|parse_trump(Some(s))).transpose()
            .map_err(pyo3::exceptions::PyValueError::new_err)?.flatten();
        parsed_bids.push(AuctionBid{seat,action,trump:parsed_trump});
    }
    let order_values:Vec<u8>=if bid_order.is_empty(){(1..=4).map(|i|(dealer.0+i)%4).collect()}else{bid_order};
    let state=AuctionState::new(phase,dealer,order_values,parsed_bids)
        .map_err(pyo3::exceptions::PyValueError::new_err)?;
    let order:Vec<u8>=state.order.iter().map(|p|p.0).collect();
    let likelihood_bids:Vec<(u8,String)>=state.bids.iter().map(|b|(b.seat,b.action.clone())).collect();
    let roots=make_roots(state.phase,&state.bids,turned,troel_overcall);
    if roots.is_empty(){return Ok(Vec::new());}
    let voids=[0u8;4]; let played=HashSet::new(); let records=Vec::new();
    let budget=std::time::Duration::from_millis(time_budget_ms.clamp(50,30_000));
    let started=std::time::Instant::now();
    let mut stats=vec![OnlineStats::default();roots.len()];
    let mut sample_index=0u64;
    let min_samples=if time_budget_ms<=125 {2u64} else if time_budget_ms<=300 {4u64} else {8u64};
    let batch_size=if time_budget_ms<=125 {2usize} else if time_budget_ms<=300 {4usize} else {8usize};
    while started.elapsed()<budget || sample_index<min_samples {
        let batch=batch_size;
        let sampled:Vec<Result<Option<[Hand;4]>,String>>=py.allow_threads(|| (0..batch).into_par_iter().map(|j|{
            let mut rng=StdRng::seed_from_u64(seed.wrapping_add((sample_index+j as u64).wrapping_mul(0x9E3779B97F4A7C15)));
            if troel_overcall {
                match (base_contract,base_declarer,base_partner) {
                    (Some(c),Some(d),Some(p)) => sample_troel_deal(&known,&played,&records,&voids,c,d,p,&mut rng).map(|v|v.map(|(deal,_)|deal)),
                    _ => Err("Troel/Troela analysis requires the declared contract, declarer and confirmed partner".into()),
                }
            } else { sample_one_deal(&known,&played,&records,&voids,&mut rng) }
        }).collect());
        let mut deals=Vec::new();
        for item in sampled { match item.map_err(pyo3::exceptions::PyValueError::new_err)? {Some(d)=>deals.push(d),None=>{}} }
        if deals.is_empty(){return Err(pyo3::exceptions::PyValueError::new_err("no valid hidden deals satisfy the public constraints"));}
        let active:Vec<usize>=(0..roots.len()).filter(|i|stats[*i].n>0 || sample_index==0).collect();
        let batch_results:Vec<Result<Vec<(usize,f64,bool,u8,f64)>,String>>=py.allow_threads(|| deals.par_iter().enumerate().map(|(j,deal)|{
            let mut rows=Vec::new();
            let weight=bidding_likelihood_rust(deal,&[],&likelihood_bids,turned);
            if weight<=1e-12{return Ok(rows);}
            for &i in &active {
                let mut rng=StdRng::seed_from_u64(seed ^ ((sample_index+j as u64+1).wrapping_mul(0xD6E8FEB86659FD93)) ^ ((i as u64+7).wrapping_mul(0xA0761D6478BD642F)));
                let root=&roots[i];
                if let Some(spec)=auction_terminal(
                    deal,root,&state.bids,state.dealer.0,turned,&order,state.phase,troel_overcall,
                    base_contract,base_declarer,base_partner,&mut rng)? {
                    let label=spec.kind.label();
                    let won=simulate(Deal::new(*deal)?,spec.opening_leader,spec.trump,
                        spec.declarer,spec.partner,label,spec.forced_opening)?;
                    let value=score_for_seat_zero(won,spec)?;
                    rows.push((i,value,value>0.0,won[0],weight));
                } else { rows.push((i,0.0,false,0,weight)); }
            }
            Ok(rows)
        }).collect());
        for result in batch_results { for (i,value,positive,tricks,weight) in result.map_err(pyo3::exceptions::PyValueError::new_err)? {stats[i].add(value,positive,tricks,weight);} }
        sample_index+=deals.len() as u64;
        if sample_index>=min_samples {
            let best_lcb=stats.iter().enumerate().filter(|(i,s)|s.n>0 && active.contains(i))
                .map(|(_,s)|s.mean()-s.radius()).fold(f64::NEG_INFINITY,f64::max);
            for s in stats.iter_mut() {
                if s.n>0 && s.mean()+s.radius()<best_lcb { s.n=0; }
            }
        }
        if started.elapsed()>=budget && sample_index>=min_samples {break;}
    }
    let mut output=Vec::new();
    for (i,root) in roots.iter().enumerate() {
        let st=stats[i]; if st.n==0 {continue;}
        output.push((root.action.clone(),root.trump.map(|s|s.symbol().to_string()),
            st.mean(),if st.sum_w>0.0{st.wins_w/st.sum_w}else{0.0},
            if st.sum_w>0.0{st.tricks_w/st.sum_w}else{0.0},st.n as usize));
    }
    output.sort_by(|a,b|b.2.partial_cmp(&a.2).unwrap_or(std::cmp::Ordering::Equal));
    Ok(output)
}


#[derive(Clone, Copy, Debug, Default)]
struct WeightedCardStats { n:u64, sum_w:f64, sum_w2:f64, sum_wv:f64, sum_wv2:f64, wins_w:f64 }
impl WeightedCardStats {
    fn add(&mut self, value:f64, weight:f64) {
        self.n+=1; self.sum_w+=weight; self.sum_w2+=weight*weight;
        self.sum_wv+=weight*value; self.sum_wv2+=weight*value*value;
        if value>0.0 {self.wins_w+=weight;}
    }
    fn mean(self)->f64 { if self.sum_w>0.0 {self.sum_wv/self.sum_w}else{0.0} }
    fn effective_n(self)->f64 { if self.sum_w2>0.0 {self.sum_w*self.sum_w/self.sum_w2}else{0.0} }
    fn bounds(self)->(f64,f64) {
        let mean=self.mean(); let variance=(self.sum_wv2/self.sum_w-mean*mean).max(0.0);
        let radius=3.25*(variance/self.effective_n().max(1.0)).sqrt(); (mean-radius,mean+radius)
    }
}
fn python_hcp_strength(hand:Hand,trump:Option<Suit>)->f64 { hand_strength(hand,trump) }

fn sigmoid_likelihood(x:f64)->f64 { sigmoid_fast(x) }
fn bidding_likelihood_rust(deal:&[Hand;4],records:&[(u8,Card)],bids:&[(u8,String)],trump:Option<Suit>)->f64 {
    let mut logp=0.0;
    for (seat,action) in bids {
        if *seat>=4 || !matches!(action.as_str(),"Pass"|"Vraag"|"Meegaan") {continue;}
        let mut original=deal[*seat as usize];
        for (p,c) in records {if p==seat {let _=original.insert(*c);}}
        let expected=python_hcp_strength(original,trump);
        let probability=if action=="Meegaan" {
            sigmoid_likelihood((expected-3.0)/0.7).clamp(0.03,0.97)
        } else {
            let ask=sigmoid_likelihood((expected-5.0)/0.8).clamp(0.03,0.97);
            if action=="Vraag" {ask}else{1.0-ask}
        };
        logp+=probability.ln();
    }
    logp.exp()
}

/// Complete native card recommendation pipeline: exact constrained deals,
/// auction-conditioned importance weights, candidate rollouts, weighted
/// statistics and confidence-bound elimination all execute without the GIL.
#[pyfunction]
fn recommend_fast(
    py:Python<'_>, hand:Vec<String>, played:Vec<String>, played_records:Vec<(u8,String)>,
    trick:Vec<(u8,String)>, tricks_won:Vec<u8>, seat:u8, dealer:Option<u8>, turned_card:Option<&str>,
    leader:u8, trump:Option<&str>, voids:HashMap<u8,Vec<String>>, contract:&str, target:u8, declarer:u8, partner:Option<u8>,
    bids:Vec<(u8,String)>, min_samples:usize, seed:u64, time_budget_ms:u64,
) -> PyResult<Vec<(String,f64,f64,usize,f64,f64,usize,bool)>> {
    let seat=PlayerId::try_from(seat).map_err(pyo3::exceptions::PyValueError::new_err)?;
    let leader=PlayerId::try_from(leader).map_err(pyo3::exceptions::PyValueError::new_err)?;
    let declarer=PlayerId::try_from(declarer).map_err(pyo3::exceptions::PyValueError::new_err)?;
    let partner=partner.map(PlayerId::try_from).transpose().map_err(pyo3::exceptions::PyValueError::new_err)?;
    let trump=parse_trump(trump).map_err(pyo3::exceptions::PyValueError::new_err)?;
    let mut known=[Hand::default();4];
    for text in hand {known[seat.0 as usize].insert(Card::parse(&text).map_err(pyo3::exceptions::PyValueError::new_err)?).map_err(pyo3::exceptions::PyValueError::new_err)?;}
    let dealer=dealer.map(PlayerId::try_from).transpose().map_err(pyo3::exceptions::PyValueError::new_err)?;
    let turned_card=turned_card.map(Card::parse).transpose().map_err(pyo3::exceptions::PyValueError::new_err)?;
    let played_cards:HashSet<Card>=played.iter().map(|s|Card::parse(s).map_err(pyo3::exceptions::PyValueError::new_err)).collect::<PyResult<_>>()?;
    if let (Some(d),Some(card))=(dealer,turned_card) {
        if !played_cards.contains(&card) {
            if d==seat {
                if !known[seat.0 as usize].contains(card) {return Err(pyo3::exceptions::PyValueError::new_err("unplayed turned-up card is missing from dealer's hand"));}
            } else {
                if known[seat.0 as usize].contains(card) {return Err(pyo3::exceptions::PyValueError::new_err("turned-up card cannot be in a non-dealer's hand"));}
                known[d.0 as usize].insert(card).map_err(pyo3::exceptions::PyValueError::new_err)?;
            }
        }
    }
    let records:Vec<(u8,Card)>=played_records.into_iter().map(|(p,s)|{
        PlayerId::try_from(p).map_err(pyo3::exceptions::PyValueError::new_err)?;
        Ok((p,Card::parse(&s).map_err(pyo3::exceptions::PyValueError::new_err)?))
    }).collect::<PyResult<_>>()?;
    let record_set:HashSet<Card>=records.iter().map(|(_,c)|*c).collect();
    if record_set.len()!=records.len() || record_set!=played_cards {return Err(pyo3::exceptions::PyValueError::new_err("played cards must match unique played_records cards"));}
    let mut void_mask=[0u8;4];
    for (p,suits) in voids {let player=PlayerId::try_from(p).map_err(pyo3::exceptions::PyValueError::new_err)?;for text in suits {
        let mut chars=text.chars();let c=chars.next().ok_or_else(||pyo3::exceptions::PyValueError::new_err("empty void suit"))?;
        if chars.next().is_some(){return Err(pyo3::exceptions::PyValueError::new_err("invalid void suit"));}
        let suit=Suit::parse(c).ok_or_else(||pyo3::exceptions::PyValueError::new_err("invalid void suit"))?;
        void_mask[player.0 as usize]|=1<<(suit as u8);
    }}
    if tricks_won.len()!=4{return Err(pyo3::exceptions::PyValueError::new_err("tricks_won must have four entries"));}
    let won:[u8;4]=tricks_won.try_into().map_err(|_|pyo3::exceptions::PyValueError::new_err("tricks_won must have four entries"))?;
    if won.iter().map(|v|*v as usize).sum::<usize>()>13{return Err(pyo3::exceptions::PyValueError::new_err("completed tricks exceed 13"));}
    let mut current=Trick::default();
    for (p,c) in trick {current.push(PlayedCard{player:PlayerId::try_from(p).map_err(pyo3::exceptions::PyValueError::new_err)?,card:Card::parse(&c).map_err(pyo3::exceptions::PyValueError::new_err)?}).map_err(pyo3::exceptions::PyValueError::new_err)?;}
    if current.plays.is_empty() && leader!=seat{return Err(pyo3::exceptions::PyValueError::new_err("with an empty trick, acting player must be leader"));}
    if let Some(first)=current.plays.first(){if first.player!=leader{return Err(pyo3::exceptions::PyValueError::new_err("current trick leader mismatch"));}
        for pair in current.plays.windows(2){if pair[1].player.0!=(pair[0].player.0+1)%4{return Err(pyo3::exceptions::PyValueError::new_err("current trick is not clockwise"));}}
        if (current.plays.last().unwrap().player.0+1)%4!=seat.0{return Err(pyo3::exceptions::PyValueError::new_err("acting player is not next in trick"));}
    }
    let candidates=legal(known[seat.0 as usize],&current);
    if candidates.is_empty(){return Ok(Vec::new());}
    let bids_owned=bids;
    let deadline=std::time::Duration::from_millis(time_budget_ms.clamp(1,30_000));
    let started=std::time::Instant::now();
    let minimum=min_samples.max(1) as u64;
    let batch_size=if time_budget_ms<=125 {2usize}else if time_budget_ms<=300 {4usize}else{16usize};
    let mut stats=vec![WeightedCardStats::default();candidates.len()];
    let mut pruned=vec![false;candidates.len()];
    let mut attempts=0usize; let mut accepted=0u64; let mut sample_index=0u64;
    let result:Result<(),String>=py.allow_threads(||{
        while started.elapsed()<deadline || accepted<minimum {
            let batch=batch_size;
            let sampled:Vec<Result<Option<[Hand;4]>,String>>=(0..batch).into_par_iter().map(|j|{
                let mut rng=StdRng::seed_from_u64(seed.wrapping_add((sample_index+j as u64).wrapping_mul(0x9E3779B97F4A7C15)));
                sample_one_deal(&known,&played_cards,&records,&void_mask,&mut rng)
            }).collect();
            let mut deals=Vec::new();
            for d in sampled {attempts+=1;if let Some(deal)=d?{deals.push(deal);}}
            if deals.is_empty(){sample_index+=batch as u64;if attempts>1000{return Err("could not sample a valid hidden deal".into());}continue;}
            let evaluated:Vec<Result<Vec<(usize,f64,f64)>,String>>=deals.par_iter().map(|deal|{
                let weight=bidding_likelihood_rust(deal,&records,&bids_owned,trump);
                if weight<=1e-12{return Ok(Vec::new());}
                let mut rows=Vec::with_capacity(candidates.len());
                for (i,candidate) in candidates.iter().enumerate(){if pruned[i]{continue;}
                    let totals=candidate_to_end(*deal,*candidate,seat,current.clone(),won,trump,declarer,partner,contract)?;
                    let side=if let Some(p)=partner {totals[declarer.0 as usize]+totals[p.0 as usize]}
                        else if matches!(contract,"Vraag + meegaan"|"Troel"|"Troela"|"High-heart variant") {totals[declarer.0 as usize]+totals[(declarer.0 as usize+2)%4]}
                        else {totals[declarer.0 as usize]};
                    let value=contract_utility_value(ContractKind::parse(contract)?,target,side,totals[declarer.0 as usize])? as f64;
                    rows.push((i,value,weight));
                }
                Ok(rows)
            }).collect();
            for row in evaluated {for (i,value,weight) in row? {stats[i].add(value,weight);}}
            sample_index+=deals.len() as u64;
            accepted=sample_index;
            if accepted>=120 && stats.len()>1 {
                let best_lower=stats.iter().enumerate().filter(|(i,s)|!pruned[*i]&&s.n>0).map(|(_,s)|s.bounds().0).fold(f64::NEG_INFINITY,f64::max);
                for i in 0..stats.len(){if !pruned[i]&&stats[i].n>0&&stats[i].bounds().1<best_lower{pruned[i]=true;}}
                if pruned.iter().all(|v|*v){let best=stats.iter().enumerate().max_by(|a,b|a.1.mean().partial_cmp(&b.1.mean()).unwrap_or(std::cmp::Ordering::Equal)).map(|(i,_)|i).unwrap();pruned[best]=false;}
            }
            if started.elapsed()>=deadline && accepted>=minimum{break;}
        }
        Ok(())
    });
    result.map_err(pyo3::exceptions::PyValueError::new_err)?;
    let elapsed=started.elapsed().as_secs_f64();
    let mut output=Vec::new();
    for (i,card) in candidates.iter().enumerate(){let st=stats[i];if st.n==0{continue;}
        output.push((card.text(),st.mean(),if st.sum_w>0.0{st.wins_w/st.sum_w}else{0.0},st.n as usize,st.effective_n(),elapsed,attempts,pruned[i]));
    }
    output.sort_by(|a,b|b.1.partial_cmp(&a.1).unwrap_or(std::cmp::Ordering::Equal));
    Ok(output)
}


#[pyfunction]
fn score_game_fast(contract:&str,target:u8,tricks_won:Vec<u8>,declarer:u8,partner:Option<u8>)->PyResult<(i32,Vec<i32>)>{
    let declarer=PlayerId::try_from(declarer).map_err(pyo3::exceptions::PyValueError::new_err)?;
    let partner=partner.map(PlayerId::try_from).transpose().map_err(pyo3::exceptions::PyValueError::new_err)?;
    if partner==Some(declarer){return Err(pyo3::exceptions::PyValueError::new_err("declarer cannot be their own partner"));}
    if tricks_won.len()!=4 || tricks_won.iter().map(|v|*v as usize).sum::<usize>()!=13 {
        return Err(pyo3::exceptions::PyValueError::new_err("scoring requires four trick totals summing to 13"));
    }
    let won:[u8;4]=tricks_won.try_into().map_err(|_|pyo3::exceptions::PyValueError::new_err("four trick totals required"))?;
    let mut kind=ContractKind::parse(contract).map_err(pyo3::exceptions::PyValueError::new_err)?;
    let resolved_target=if kind==ContractKind::VraagWithPartner {if partner.is_some(){8}else{kind=ContractKind::VraagAlone;5}}else{target};
    let side=won[declarer.0 as usize]+partner.map(|p|won[p.0 as usize]).unwrap_or(0);
    let utility=contract_utility_value(kind,resolved_target,side,won[declarer.0 as usize]).map_err(pyo3::exceptions::PyValueError::new_err)?;
    let changes=if let Some(p)=partner {
        let mut v=vec![-2*utility;4];v[declarer.0 as usize]=2*utility;v[p.0 as usize]=2*utility;v
    }else{
        let mut v=vec![-utility;4];v[declarer.0 as usize]=3*utility;v
    };
    if changes.iter().sum::<i32>()!=0{return Err(pyo3::exceptions::PyValueError::new_err("score settlement is not zero-sum"));}
    Ok((utility,changes))
}

#[pyfunction]
fn rollouts_for_deal_fast(
    py: Python<'_>, hands: HashMap<u8, Vec<String>>, first_leaders: Vec<u8>,
    trumps: Vec<Option<String>>, declarers: Vec<u8>, partners: Vec<Option<u8>>,
    contracts: Vec<String>,
) -> PyResult<Vec<Vec<u8>>> {
    let n = first_leaders.len();
    if [trumps.len(), declarers.len(), partners.len(), contracts.len()].iter().any(|len| *len != n) {
        return Err(pyo3::exceptions::PyValueError::new_err("rollout scenario fields must have equal lengths"));
    }
    let typed_hands = parse_seat_map(hands).map_err(pyo3::exceptions::PyValueError::new_err)?;
    let deal = Deal::new(typed_hands).map_err(pyo3::exceptions::PyValueError::new_err)?;
    let mut scenarios = Vec::with_capacity(n);
    for i in 0..n {
        let first = PlayerId::try_from(first_leaders[i]).map_err(pyo3::exceptions::PyValueError::new_err)?;
        let declarer = PlayerId::try_from(declarers[i]).map_err(pyo3::exceptions::PyValueError::new_err)?;
        let partner = partners[i].map(PlayerId::try_from).transpose().map_err(pyo3::exceptions::PyValueError::new_err)?;
        let trump = parse_trump(trumps[i].as_deref()).map_err(pyo3::exceptions::PyValueError::new_err)?;
        ContractKind::parse(&contracts[i]).map_err(pyo3::exceptions::PyValueError::new_err)?;
        scenarios.push((first, trump, declarer, partner, contracts[i].clone()));
    }
    let results: Result<Vec<Vec<u8>>, String> = py.allow_threads(|| scenarios.par_iter().map(|(first, trump, declarer, partner, contract)| {
        simulate(deal, *first, *trump, *declarer, *partner, contract, None).map(|won| won.to_vec())
    }).collect());
    results.map_err(pyo3::exceptions::PyValueError::new_err)
}

/// Parallelize one complete-game rollout per independently sampled deal.
#[pyfunction]
fn rollouts_batch_fast(
    py: Python<'_>, deals: Vec<HashMap<u8, Vec<String>>>, first_leaders: Vec<u8>,
    trumps: Vec<Option<String>>, declarers: Vec<u8>, partners: Vec<Option<u8>>,
    contracts: Vec<String>,
) -> PyResult<Vec<Vec<u8>>> {
    let n = deals.len();
    if [first_leaders.len(), trumps.len(), declarers.len(), partners.len(), contracts.len()].iter().any(|len| *len != n) {
        return Err(pyo3::exceptions::PyValueError::new_err("rollout batch fields must have equal lengths"));
    }
    let mut specs = Vec::with_capacity(n);
    for i in 0..n {
        let hands = parse_seat_map(deals[i].clone()).map_err(pyo3::exceptions::PyValueError::new_err)?;
        let deal = Deal::new(hands).map_err(pyo3::exceptions::PyValueError::new_err)?;
        let first = PlayerId::try_from(first_leaders[i]).map_err(pyo3::exceptions::PyValueError::new_err)?;
        let declarer = PlayerId::try_from(declarers[i]).map_err(pyo3::exceptions::PyValueError::new_err)?;
        let partner = partners[i].map(PlayerId::try_from).transpose().map_err(pyo3::exceptions::PyValueError::new_err)?;
        let trump = parse_trump(trumps[i].as_deref()).map_err(pyo3::exceptions::PyValueError::new_err)?;
        ContractKind::parse(&contracts[i]).map_err(pyo3::exceptions::PyValueError::new_err)?;
        specs.push((deal, first, trump, declarer, partner, contracts[i].clone()));
    }
    let results: Result<Vec<Vec<u8>>, String> = py.allow_threads(|| specs.par_iter().map(|(deal, first, trump, declarer, partner, contract)| {
        simulate(*deal, *first, *trump, *declarer, *partner, contract, None).map(|won| won.to_vec())
    }).collect());
    results.map_err(pyo3::exceptions::PyValueError::new_err)
}

#[cfg(test)]
mod auction_engine_tests {
    use super::*;

    #[test]
    fn asking_player_opens_meegaan_and_overcall_choices() {
        let bids = vec![AuctionBid {
            seat: 1,
            action: "Vraag".to_string(),
            trump: Some(Suit::Hearts),
        }];
        let roots = make_roots(AuctionPhase::Auction, &bids, Some(Suit::Hearts), false);
        assert!(roots.iter().any(|r| r.action == "Pass"));
        assert!(roots.iter().any(|r| r.action == "Meegaan"));
        assert!(!roots.iter().any(|r| r.action == "Vraag"));
        assert!(roots.iter().any(|r| r.action == "Piccolo"));
    }

    #[test]
    fn troel_overcall_only_offers_higher_contracts() {
        let roots = make_roots(AuctionPhase::Auction, &[], Some(Suit::Hearts), true);
        assert!(roots.iter().any(|r| r.action == "Miserie op tafel"));
        assert!(roots.iter().any(|r| r.action == "Solo"));
        assert!(roots.iter().any(|r| r.action == "Abondance 13"));
        assert!(roots.iter().any(|r| r.action == "Solo slim"));
        assert!(!roots.iter().any(|r| r.action == "Vraag"));
        assert!(!roots.iter().any(|r| r.action == "Abondance 9"));
    }


    #[test]
    fn troel_requires_fourth_ace_partner_and_forced_card(){
        let mut hands=[Hand::default();4];
        for c in ["HA","CA","DA","S2","S3","S4","S5","S6","S7","S8","S9","S10","SJ"] {hands[0].insert(Card::parse(c).unwrap()).unwrap();}
        for c in ["SA","C2","C3","C4","C5","C6","C7","C8","C9","C10","CJ","CQ","CK"] {hands[1].insert(Card::parse(c).unwrap()).unwrap();}
        for c in ["D2","D3","D4","D5","D6","D7","D8","D9","D10","DJ","DQ","DK","H2"] {hands[2].insert(Card::parse(c).unwrap()).unwrap();}
        // Construct a partial fixture directly for the predicate;
        // only uniqueness and the relevant ace/heart ownership matter here.
        assert_eq!(troel_forced_card(&hands,"Troel",0,1),Some(Card::parse("SA").unwrap()));
        assert!(troel_forced_card(&hands,"Troela",0,1).is_none());
    }

    #[test]
    fn troel_contract_requires_a_typed_forced_opening_before_simulation(){
        let mut hands=[Hand::default();4];
        for i in 0..52u8 { hands[(i as usize)%4].insert(Card::from_index(i)).unwrap(); }
        let deal=Deal::new(hands).unwrap();
        assert!(simulate(deal,PlayerId(2),Some(Suit::Hearts),PlayerId(0),Some(PlayerId(2)),"Troel",None).is_err());
        let wrong=ContractSpec::new(0,Some(2),"Troel",8,Some(Suit::Hearts),2).unwrap()
            .with_forced_lead(Card::parse("SA").unwrap());
        assert!(wrong.is_err());
        let valid=ContractSpec::new(0,Some(2),"Troel",8,Some(Suit::Spades),2).unwrap()
            .with_forced_lead(Card::parse("SA").unwrap()).unwrap();
        assert_eq!(valid.forced_opening.unwrap().leader,PlayerId(2));
    }

    #[test]
    fn troela_forced_card_is_highest_heart_not_held_by_declarer(){
        let mut hands=[Hand::default();4];
        for c in ["HA","CA","DA","SA","H2","C2","C3","C4","C5","C6","C7","C8","C9"] {hands[0].insert(Card::parse(c).unwrap()).unwrap();}
        for c in ["HK","HQ","HJ","H10","H9","H8","H7","H6","H5","H4","H3","D2","D3"] {hands[1].insert(Card::parse(c).unwrap()).unwrap();}
        for c in ["D4","D5","D6","D7","D8","D9","D10","DJ","DQ","DK","S2","S3","S4"] {hands[2].insert(Card::parse(c).unwrap()).unwrap();}
        for c in ["S5","S6","S7","S8","S9","S10","SJ","SQ","SK","C10","CJ","CQ","CK"] {hands[3].insert(Card::parse(c).unwrap()).unwrap();}
        assert_eq!(troel_forced_card(&hands,"Troela",0,1),Some(Card::parse("HK").unwrap()));
        assert!(troel_forced_card(&hands,"Troela",0,2).is_none());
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
        let dealer=PlayerId::try_from(2).unwrap();
        assert!(AuctionState::new(AuctionPhase::Auction,dealer,vec![3,0,1,2],vec![]).is_ok());
        assert!(AuctionState::new(AuctionPhase::Auction,dealer,vec![0,3,1,2],vec![]).is_err());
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
    fn unknown_auction_actions_and_phases_are_rejected() {
        assert!(BidAction::parse("Not a contract").is_err());
        assert!(AuctionPhase::parse("not-a-phase").is_err());
    }
}
