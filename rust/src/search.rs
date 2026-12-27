//! Nested Monte Carlo. The actual trajectory owns one deal. An actor's
//! search takes only public evidence and that actor's remaining hand.
use super::*;
use sampling::{private_draw, Exchange};

const PRIVATE_DRAWS: usize = 4;
type Declaration<'a> = Option<(&'a str, u8, Option<u8>)>;

/// Small copyable state shared by root continuations and private trials.
#[derive(Clone, Copy)]
pub(super) struct Position {
    spec: ContractSpec,
    won: [u8; 4],
    next: u8,
    left: u8,
    lead: Option<Suit>,
    winning: Option<PlayedCard>,
}

impl Position {
    pub(super) fn new(spec: ContractSpec, won: [u8; 4], trick: &Trick) -> Self {
        let mut pos = Self {
            spec,
            won,
            next: spec.opening_leader.0,
            left: 52 - 4 * won.iter().sum::<u8>(),
            lead: None,
            winning: None,
        };
        for play in &trick.plays {
            pos.play(play.card);
        }
        pos
    }

    fn legal(self, hand: Hand) -> Hand {
        if let Some(suit) = self.lead {
            let following = hand.0 & (0x1fff << (13 * suit as u8));
            if following != 0 {
                return Hand(following);
            }
        } else if self.left == 52 {
            if let Some(opening) = self.spec.forced_opening {
                return Hand(1 << opening.card.index());
            }
        }
        hand
    }

    fn play(&mut self, card: Card) {
        let lead = *self.lead.get_or_insert(card.suit);
        if self
            .winning
            .map_or(true, |w| beats(card, w.card, lead, self.spec.trump))
        {
            self.winning = Some(PlayedCard {
                player: PlayerId(self.next),
                card,
            });
        }
        self.left -= 1;
        if self.left % 4 == 0 {
            self.next = self.winning.take().unwrap().player.0;
            self.won[self.next as usize] += 1;
            self.lead = None;
        } else {
            self.next = (self.next + 1) % 4;
        }
    }

    /// Does every legal completion have exactly the same four settlements?
    /// A failed co-declarer is still interested in the others' results.
    pub(super) fn settled(self) -> bool {
        if self.left == 0 {
            return true;
        }
        let remaining = self.left.div_ceil(4);
        let spec = self.spec;
        let taken = self.won[spec.declarer.0 as usize];
        match spec.kind {
            ContractKind::Solo | ContractKind::SoloSlim | ContractKind::Abondance => {
                taken >= spec.target || taken + remaining < spec.target
            }
            kind if kind.independent() => {
                (0..4).all(|p| !spec.independent[p] || self.won[p] > spec.target)
            }
            // Vraag, Troel and Troela pay for overtricks and undertricks.
            _ => false,
        }
    }

    /// Finite recursion boundary. Shared random numbers by play index couple
    /// alternatives. No card priorities or access to other players' cards.
    fn finish(mut self, mut hands: [Hand; 4], random: &[u32; 52], scores_only: bool) -> [u8; 4] {
        while self.left > 0 {
            if scores_only && self.left % 4 == 0 && self.settled() {
                break;
            }
            let hand = &mut hands[self.next as usize];
            let legal = self.legal(*hand);
            let mut bits = legal.0;
            let index = (u64::from(random[self.left as usize - 1]) * u64::from(legal.len())) >> 32;
            for _ in 0..index {
                bits &= bits - 1;
            }
            let card = Card::from_index(bits.trailing_zeros() as u8);
            hand.remove(card);
            self.play(card);
        }
        self.won
    }
}

fn noise(rng: &mut StdRng) -> [u32; 52] {
    let mut draws = [0; 52];
    rng.fill(&mut draws[..]);
    draws
}

pub(super) fn random_contract(hands: [Hand; 4], spec: ContractSpec, rng: &mut StdRng) -> [u8; 4] {
    Position::new(spec, [0; 4], &Trick::default()).finish(hands, &noise(rng), true)
}

#[derive(Clone, Copy)]
pub(super) struct Evidence<'a> {
    pub public: [Hand; 4],
    pub played: [Hand; 4],
    pub voids: [u8; 4],
    pub declaration: Declaration<'a>,
    pub opening: Option<Card>,
    pub complete: bool,
    pub swap: Option<Exchange>,
}

impl Evidence<'_> {
    fn record(&mut self, pos: Position, card: Card) {
        let seat = pos.next as usize;
        if let Some(lead) = pos.lead {
            if lead != card.suit {
                self.voids[seat] |= 1 << (lead as u8);
            }
        }
        self.public[seat].remove(card);
        self.played[seat].0 |= 1 << card.index();
    }

    fn choose(self, pos: Position, hand: Hand, rng: &mut StdRng) -> Result<Card, String> {
        let legal = pos.legal(hand);
        if legal.len() == 1 {
            return Ok(legal.cards().next().unwrap());
        }
        let mut known = self.public;
        known[pos.next as usize] = hand;
        let mut totals = [0.; 13];
        for _ in 0..PRIVATE_DRAWS {
            let sample = private_draw(
                known,
                self.played,
                self.voids,
                self.declaration,
                self.opening,
                self.complete,
                self.swap,
                rng,
            )?;
            let random = noise(rng);
            for (i, candidate) in legal.cards().enumerate() {
                let mut hands = sample;
                hands[pos.next as usize].remove(candidate);
                let mut child = pos;
                child.play(candidate);
                let won = child.finish(hands, &random, true);
                totals[i] += score_for_seat(won, pos.spec, pos.next)?;
            }
        }
        // Uniform tie-breaking avoids a preference for a particular suit or rank.
        let best = totals[..legal.len() as usize]
            .iter()
            .copied()
            .fold(f64::NEG_INFINITY, f64::max);
        let options = || legal.cards().zip(totals).filter(|(_, v)| *v == best);
        Ok(options()
            .nth(rng.gen_range(0..options().count()))
            .unwrap()
            .0)
    }

    /// Only the selected card crosses from private trials to the fixed deal.
    pub(super) fn play(
        mut self,
        mut pos: Position,
        mut hands: [Hand; 4],
        first: Option<Card>,
        rng: &mut StdRng,
        scores_only: bool,
    ) -> Result<[u8; 4], String> {
        let mut forced = first;
        while pos.left > 0 {
            if forced.is_none() && pos.settled() {
                return Ok(if scores_only {
                    pos.won
                } else {
                    pos.finish(hands, &noise(rng), false)
                });
            }
            let hand = &mut hands[pos.next as usize];
            let card = match forced.take() {
                Some(card) => card,
                None => self.choose(pos, *hand, &mut StdRng::seed_from_u64(rng.gen()))?,
            };
            debug_assert!(pos.legal(*hand).contains(card));
            hand.remove(card);
            self.record(pos, card);
            pos.play(card);
        }
        Ok(pos.won)
    }
}

/// Compare keeping the card with each legal request on dealer-private deals.
/// As in the comparison tournament, a co-declarer refuses a request.
fn request(
    hand: Hand,
    dealer: u8,
    turned: Card,
    spec: ContractSpec,
    rng: &mut StdRng,
) -> Result<Option<Card>, String> {
    let d = dealer as usize;
    let mut known = [Hand::default(); 4];
    known[d] = hand;
    let mut gains = [0.; 52];
    for _ in 0..PRIVATE_DRAWS {
        let sample = private_draw(
            known,
            [Hand::default(); 4],
            [0; 4],
            None,
            None,
            true,
            None,
            rng,
        )?;
        let random = noise(rng);
        let start = Position::new(spec, [0; 4], &Trick::default());
        let keep = score_for_seat(start.finish(sample, &random, true), spec, dealer)?;
        for (p, owner) in sample.iter().enumerate() {
            if spec.independent[p] {
                continue;
            }
            for card in owner.cards() {
                let mut swapped = sample;
                let pair = (1 << turned.index()) | (1 << card.index());
                swapped[p].0 ^= pair;
                swapped[d].0 ^= pair;
                gains[card.index() as usize] +=
                    score_for_seat(start.finish(swapped, &random, true), spec, dealer)? - keep;
            }
        }
    }
    Ok((0..52)
        .filter(|i| gains[*i] > 0.)
        .max_by(|a, b| gains[*a].total_cmp(&gains[*b]))
        .map(|i| Card::from_index(i as u8)))
}

/// The tournament dealer gets exactly the same choices as a simulated dealer.
#[pyfunction]
#[pyo3(signature=(hand,dealer,turned,players,seed,previous_policy=false))]
pub(super) fn exchange_request_fast(
    hand: Vec<String>,
    dealer: u8,
    turned: &str,
    players: Vec<u8>,
    seed: u64,
    previous_policy: bool,
) -> PyResult<Option<String>> {
    use pyo3::exceptions::PyValueError;
    let select = || -> Result<Option<Card>, String> {
        let d = PlayerId::try_from(dealer)?.0;
        let turned = Card::parse(turned)?;
        let mut cards = Hand::default();
        for text in hand {
            cards.insert(Card::parse(&text)?)?;
        }
        let primary = *players.first().ok_or("missing declarers")?;
        let mut spec = ContractSpec::new(primary, None, "Miserie", 0, None, (d + 1) % 4)?;
        spec.independent = declarer_mask(spec.kind, spec.declarer, Some(&players))?;
        if cards.len() != 13
            || !cards.contains(turned)
            || !spec.independent[d as usize]
            || cards.cards().filter(|c| c.rank == Rank::Ace).count() > 2
        {
            return Err("invalid closed Miserie dealer hand or seat".into());
        }
        if previous_policy {
            return Ok(previous_request(cards, turned));
        }
        request(cards, d, turned, spec, &mut StdRng::seed_from_u64(seed))
    };
    Ok(select().map_err(PyValueError::new_err)?.map(Card::text))
}

pub(super) fn play_contract(
    mut hands: [Hand; 4],
    spec: ContractSpec,
    dealer: u8,
    turned: Card,
    declaration: Declaration<'_>,
    rng: &mut StdRng,
) -> Result<[u8; 4], String> {
    let d = dealer as usize;
    let mut public = [Hand::default(); 4];
    public[d].insert(turned)?;
    let mut swap = None;
    if spec.kind == ContractKind::Miserie && spec.independent[d] {
        if let Some(requested) = request(
            hands[d],
            dealer,
            turned,
            spec,
            &mut StdRng::seed_from_u64(rng.gen()),
        )? {
            let p = hands
                .iter()
                .position(|h| h.contains(requested))
                .ok_or("missing requested card")?;
            if spec.independent[p] {
                public[p].insert(requested)?;
            } else {
                hands[d].remove(turned);
                hands[p].remove(requested);
                hands[p].insert(turned)?;
                hands[d].insert(requested)?;
                public[d].remove(turned);
                public[d].insert(requested)?;
                public[p].insert(turned)?;
                swap = Some(Exchange {
                    dealer: PlayerId(dealer),
                    owner: PlayerId(p as u8),
                    turned,
                    requested,
                });
            }
        }
    }
    if spec.kind == ContractKind::MiserieOnTable {
        for p in 0..4 {
            if spec.independent[p] {
                public[p] = hands[p];
            }
        }
    }
    let evidence = Evidence {
        public,
        played: [Hand::default(); 4],
        voids: [0; 4],
        declaration: spec
            .kind
            .declaration()
            .map(|name| (name, spec.declarer.0, spec.partner.map(|p| p.0)))
            .or(declaration),
        opening: spec.forced_opening.map(|f| f.card),
        complete: true,
        swap,
    };
    evidence.play(
        Position::new(spec, [0; 4], &Trick::default()),
        hands,
        None,
        rng,
        false,
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    fn position(label: &str, target: u8, won: [u8; 4]) -> Position {
        let trump =
            (!matches!(label, "Miserie" | "Miserie op tafel" | "Piccolo")).then_some(Suit::Hearts);
        let spec = ContractSpec::new(0, None, label, target, trump, 0).unwrap();
        Position::new(spec, won, &Trick::default())
    }

    #[test]
    fn early_returns_require_every_payout_to_be_fixed() {
        let mut closed = position("Miserie", 0, [1, 0, 0, 0]);
        assert!(closed.settled());
        closed.spec.independent[1] = true;
        assert!(!closed.settled());
        closed.won[1] = 1;
        assert!(closed.settled());
        assert!(!position("Piccolo", 1, [1, 9, 0, 0]).settled());
        assert!(position("Piccolo", 1, [2, 0, 0, 0]).settled());
        assert!(position("Solo", 13, [0, 1, 0, 0]).settled());
        assert!(!position("Vraag alleen", 5, [5, 6, 0, 0]).settled());
        assert!(position("Abondance 9", 9, [9, 0, 0, 0]).settled());
        let mut near = position("Abondance 9", 9, [8, 4, 0, 0]);
        near.play(Card::parse("HA").unwrap());
        assert!(!near.settled());
        assert!(position("Abondance 9", 9, [7, 5, 0, 0]).settled());
    }

    #[test]
    fn defender_ducks_to_defeat_miserie_by_search_alone() {
        // After eleven tricks, four players each have two clubs. Taking
        // the king with the ace would let the declarer shed C2 safely.
        let mut pos = position("Miserie op tafel", 0, [0, 4, 4, 3]);
        let mut info = Evidence {
            public: [Hand::default(); 4],
            played: [Hand::default(); 4],
            voids: [0; 4],
            declaration: None,
            opening: None,
            complete: false,
            swap: None,
        };
        let hands = [["CK", "C2"], ["C7", "CJ"], ["CQ", "C10"], ["CA", "C4"]].map(|pair| {
            let mut hand = Hand::default();
            for text in pair {
                hand.insert(Card::parse(text).unwrap()).unwrap();
            }
            hand
        });
        info.public[0] = hands[0];
        let remaining = hands.iter().fold(0, |bits, h| bits | h.0);
        for (i, c) in Hand(((1 << 52) - 1) ^ remaining).cards().enumerate() {
            info.played[i / 11].insert(c).unwrap();
        }
        for text in ["CK", "C7", "CQ"] {
            let card = Card::parse(text).unwrap();
            info.record(pos, card);
            pos.play(card);
        }
        assert_eq!(info.public[0].len(), 1);
        for seed in 0..16 {
            let choice = info
                .choose(pos, hands[3], &mut StdRng::seed_from_u64(seed))
                .unwrap();
            assert_eq!(choice.text(), "C4");
        }
    }

    #[test]
    fn score_cutoff_matches_finishing_the_same_leaf() {
        let mut rng = StdRng::seed_from_u64(771);
        let sampler =
            DealSampler::new([Hand::default(); 4], &[], [0; 4], None, None, false).unwrap();
        for (label, target) in [
            ("Miserie", 0),
            ("Piccolo", 1),
            ("Abondance 9", 9),
            ("Solo", 13),
            ("Vraag alleen", 5),
        ] {
            let mut pos = position(label, target, [0; 4]);
            for i in 0..30 {
                pos.spec.independent[2] = pos.spec.kind.independent() && i % 2 == 0;
                let hands = sampler.draw(&mut rng).unwrap();
                let stream = noise(&mut rng);
                let short = pos.finish(hands, &stream, true);
                let full = pos.finish(hands, &stream, false);
                assert_eq!(full.iter().sum::<u8>(), 13);
                for seat in 0..4 {
                    assert_eq!(
                        score_for_seat(short, pos.spec, seat),
                        score_for_seat(full, pos.spec, seat)
                    );
                }
            }
        }
    }
}
