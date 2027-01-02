//! Nested Monte Carlo. The actual trajectory owns one deal. An actor's
//! search takes only public evidence and that actor's remaining hand.
use super::*;
use sampling::{Exchange, PrivateDraws, SplitBuffer};

pub(super) use crate::budget::{check_time, effort};
pub(super) use crate::tree::{Ranks, Tree};
pub(super) type Declaration<'a> = Option<(&'a str, u8, Option<u8>)>;

/// Small copyable state shared by root continuations and private trials.
#[derive(Clone, Copy)]
pub(super) struct Position {
    pub(super) spec: ContractSpec,
    pub(super) won: [u8; 4],
    pub(super) next: u8,
    pub(super) left: u8,
    pub spent: u64,
    trick_cards: u64,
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
            spent: 0,
            trick_cards: 0,
            lead: None,
            winning: None,
        };
        for play in &trick.plays {
            pos.play(play.card);
        }
        pos
    }

    #[cfg(feature = "rl")]
    pub(super) fn with_history(mut self, played: &[Hand; 4]) -> Self {
        self.spent = played.iter().fold(0, |mask, h| mask | h.0) & !self.trick_cards;
        self
    }

    pub(super) fn replay(spec: ContractSpec, records: &[(u8, Card)]) -> Result<Self, String> {
        let mut position = Self::new(spec, [0; 4], &Trick::default());
        for &(seat, card) in records {
            position.check_actor(seat)?;
            position.play(card);
        }
        Ok(position)
    }

    fn check_actor(self, seat: u8) -> Result<(), String> {
        if self.left == 0 || self.next != seat {
            return Err("Recorded play violates clockwise order or winner's lead".into());
        }
        Ok(())
    }

    #[cfg(all(test, feature = "rl"))]
    pub(super) fn current_winner(self) -> Option<PlayedCard> {
        self.winning
    }

    #[cfg(all(test, feature = "rl"))]
    pub(super) fn contest(self, last: Card, winner: u8, spent: u64) -> u64 {
        let card = if winner == self.next {
            last
        } else {
            self.winning.unwrap().card
        };
        let suit = 8191u64 << (card.suit as u8 * 13);
        if ((spent ^ self.spent) & suit).count_ones() > 1 {
            suit & (u64::MAX << card.index())
        } else {
            0
        }
    }

    pub(super) fn legal(self, hand: Hand) -> Hand {
        if let Some(suit) = self.lead {
            return hand.following(suit);
        } else if self.left == 52 {
            if let Some(opening) = self.spec.forced_opening {
                return Hand(1 << opening.card.index());
            }
        }
        hand
    }

    pub(super) fn play(&mut self, card: Card) {
        let lead = *self.lead.get_or_insert(card.suit);
        if self
            .winning
            .is_none_or(|w| beats(card, w.card, lead, self.spec.trump))
        {
            self.winning = Some(PlayedCard {
                player: PlayerId(self.next),
                card,
            });
        }
        self.trick_cards |= 1 << card.index();
        self.left -= 1;
        if self.left % 4 == 0 {
            self.spent |= self.trick_cards;
            self.trick_cards = 0;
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
        let spec = self.spec;
        scoring::payouts_fixed(
            spec.kind,
            spec.target,
            spec.declarer.0,
            spec.independent,
            self.won,
            self.left.div_ceil(4),
        )
    }

    /// The first check can be mid-trick. After that, only a completed
    /// trick changes the win counts or the number of remaining tricks.
    pub(super) fn settled_on_turn(self, first_check: bool) -> bool {
        (first_check || self.left % 4 == 0) && self.settled()
    }
}

type Slot = (u8, usize);
pub(super) type Coordinates = (Vec<Slot>, Option<Slot>, Vec<Slot>);

/// One observer. A recorded choice is consumed only after
/// reading its menu. There is deliberately no field for the other hands.
#[derive(Clone, Copy)]
pub(super) struct Cursor<'a> {
    pub observer: PlayerId,
    pub position: Position,
    pub hand: Hand,
    pub evidence: Evidence<'a>,
}

impl Cursor<'_> {
    /// Index the recorded decisions only. The optional play-alone response
    /// follows the auction, before any card. Exposures and swaps are not turns.
    pub fn coordinates(
        bids: &[PlayerId],
        alone: Option<PlayerId>,
        plays: &[PlayerId],
    ) -> Coordinates {
        let mut next = [0; 4];
        let mut slot = |PlayerId(p): PlayerId| {
            let turn = &mut next[p as usize];
            let key = (p, *turn);
            *turn += 1;
            key
        };
        (
            bids.iter().copied().map(&mut slot).collect(),
            alone.map(&mut slot),
            plays.iter().copied().map(slot).collect(),
        )
    }

    pub fn choices(self) -> Result<(Hand, decision::CardChoices, Option<bool>), String> {
        self.position.check_actor(self.observer.0)?;
        let legal = self.position.legal(self.hand);
        let follows = self
            .position
            .lead
            .map(|suit| legal.cards().any(|card| card.suit == suit));
        let choices = self.evidence.choices(self.position, legal);
        Ok((legal, choices, follows))
    }

    pub fn advance(&mut self, seat: PlayerId, card: Card) -> Result<(), String> {
        self.position.check_actor(seat.0)?;
        if self.evidence.played.iter().any(|h| h.contains(card)) {
            return Err("duplicate recorded play".into());
        }
        if seat == self.observer {
            if !self.position.legal(self.hand).contains(card) || !self.hand.remove(card) {
                return Err(format!("Illegal recorded move ({})", card.text()));
            }
        } else if self.hand.contains(card) {
            return Err("wrong player of an observer card".into());
        }
        if self.position.left == 52 && self.position.spec.kind.declaration().is_some() {
            self.position.spec = self.position.spec.with_forced_lead(card)?;
            self.evidence.opening = Some(card);
        }
        self.evidence.record(self.position, card);
        self.position.play(card);
        Ok(())
    }
}

/// The same actor utility and ordering apply at the table and inside a
/// simulation. Keep sums so equal integer payouts stay equal regardless
/// of the order in which the samples arrived.
#[derive(Clone, Copy, Default)]
pub(super) struct CardEstimate {
    points: f64,
    count: f64,
}

impl CardEstimate {
    pub(super) fn exact(points: f64) -> Self {
        Self { points, count: 1. }
    }

    pub(super) fn record(
        &mut self,
        pos: Position,
        won: [u8; 4],
        weight: f64,
    ) -> Result<f64, String> {
        let points = score_for_seat(won, pos.spec, pos.next)?;
        self.points += points * weight;
        self.count += weight;
        Ok(points)
    }

    pub(super) fn mean(self) -> f64 {
        self.points / self.count
    }

    /// Best first. Both callers keep the first legal card on an exact tie.
    pub(super) fn order(self, other: Self) -> std::cmp::Ordering {
        other.mean().total_cmp(&self.mean())
    }
}

#[derive(Clone, Copy)]
pub(super) struct Evidence<'a> {
    pub belief: Option<&'a Belief>,
    pub contract_ranks: bool,
    pub public: [Hand; 4],
    pub played: [Hand; 4],
    pub voids: [u8; 4],
    pub declaration: Declaration<'a>,
    pub opening: Option<Card>,
    pub complete: bool,
    pub swap: Option<Exchange>,
}

impl Evidence<'_> {
    pub(super) fn choices(&self, position: Position, legal: Hand) -> decision::CardChoices {
        let mut choices = decision::CardChoices::new(legal, self.ranks(), position.spent);
        // In second or third hand the next player sees the physical card.
        // Taking with the highest live rank proves that nobody can beat it
        // in suit. A lower winner from the same private run does not.
        if choices.kept != legal && matches!(position.left % 4, 2 | 3) {
            let lead = position.lead.unwrap();
            let winner = position.winning.unwrap().card;
            for suit in [Some(lead), position.spec.trump.filter(|&s| s != lead)]
                .into_iter()
                .flatten()
            {
                let live = (0x1fff_u64 << (13 * suit as u8)) & !position.spent;
                let top = live.isolate_highest_one();
                if legal.0 & top != 0 {
                    let card = Card::from_index(top.trailing_zeros() as u8);
                    if beats(card, winner, lead, position.spec.trump) {
                        choices.separate_run(card);
                    }
                }
            }
        }
        choices
    }

    pub(super) fn ranks(&self) -> Ranks {
        Ranks::new(self.contract_ranks, 0, self.declaration.is_some())
            .exposed(&self.public, self.opening)
    }

    pub(super) fn record(&mut self, pos: Position, card: Card) {
        transitions::record(
            &mut self.public,
            &mut self.played,
            &mut self.voids,
            pos.next,
            pos.lead,
            card,
        );
    }

    pub(crate) fn choose<R: std::borrow::BorrowMut<StdRng>>(
        self,
        pos: Position,
        hand: Hand,
        tree: &mut Tree,
        spare: &mut SplitBuffer,
        private_rng: impl FnOnce() -> R,
    ) -> Result<Card, String> {
        let legal = tree.ranks.choices(pos.legal(hand), pos.spent);
        if legal.len() == 1 {
            return Ok(legal.cards().next().unwrap());
        }
        let mut stream = private_rng();
        let rng = stream.borrow_mut();
        let mut known = self.public;
        known[pos.next as usize] = hand;
        let mut totals = [CardEstimate::default(); 13];
        let mut scale = belief::LikelihoodScale::default();
        tree.reset();
        let draws = PrivateDraws::prepare(
            known,
            self.played,
            self.voids,
            self.declaration,
            self.opening,
            self.complete,
            self.swap,
            std::mem::take(spare),
        )?;
        for _ in 0..effort() {
            check_time()?;
            let sample = draws.draw(rng)?;
            #[cfg(all(test, feature = "rl"))]
            crate::ordered::trace(|t| t.card_draws += 1);
            let weight = match self.belief.and_then(Belief::continuation) {
                Some(b) => scale.relative(b.proposal_weight(
                    &sample,
                    pos.next,
                    false,
                    &self.played,
                    self.swap,
                )?),
                None => 1.,
            };
            for (i, candidate) in legal.cards().enumerate() {
                let won = tree.trial(pos, sample, Some(candidate), true)?;
                totals[i].record(pos, won, weight)?;
            }
        }
        *spare = draws.recycle();
        Ok(legal
            .cards()
            .zip(totals)
            .min_by(|(_, a), (_, b)| a.order(*b))
            .unwrap()
            .0)
    }

    /// Only the selected card crosses from private trials to the fixed deal.
    pub(super) fn play(
        self,
        pos: Position,
        hands: [Hand; 4],
        first: Option<Card>,
        rng: &mut StdRng,
        scores_only: bool,
    ) -> Result<[u8; 4], String> {
        Ok(self
            .play_to::<0>(pos, hands, first, rng, scores_only)?
            .0
            .won)
    }

    /// Keep a trajectory's outer layout fixed. A nonzero limit hands the
    /// remaining position to an offline continuation at a trick boundary.
    pub(super) fn play_to<const LIMIT: u8>(
        self,
        pos: Position,
        hands: [Hand; 4],
        first: Option<Card>,
        rng: &mut StdRng,
        scores_only: bool,
    ) -> Result<(Position, [Hand; 4]), String> {
        self.play_to_until::<LIMIT>(pos, hands, first, rng, scores_only, |_, _| false)
    }

    fn play_to_until<const LIMIT: u8>(
        mut self,
        mut pos: Position,
        mut hands: [Hand; 4],
        first: Option<Card>,
        rng: &mut StdRng,
        scores_only: bool,
        mut stop: impl FnMut(Position, &[Hand; 4]) -> bool,
    ) -> Result<(Position, [Hand; 4]), String> {
        let mut tree = Tree::new(self.ranks());
        let mut spare = SplitBuffer::default();
        // Each candidate owns its simulated history. Never update the
        // root distribution or another candidate's view of earlier plays.
        let mut online = self.belief.filter(|b| b.follows.is_some()).cloned();
        let mut forced = first;
        let mut first_reply = true;
        while pos.left > LIMIT {
            check_time()?;
            if forced.is_none() && pos.settled_on_turn(first_reply) {
                if !scores_only {
                    tree.reset();
                    pos.won = tree.trial(pos, hands, None, false)?;
                }
                break;
            }
            if forced.is_none() && pos.left.is_multiple_of(4) && stop(pos, &hands) {
                break;
            }
            let hand = &mut hands[pos.next as usize];
            let card = match forced.take() {
                Some(card) => card,
                None => {
                    first_reply = false;
                    // Reserve every reply's seed in play order, even when
                    // a forced card needs no private generator.
                    let seed = rng.random();
                    let view = Evidence {
                        belief: online.as_ref().or(self.belief),
                        ..self
                    };
                    let chosen = view.choose(pos, *hand, &mut tree, &mut spare, || {
                        StdRng::seed_from_u64(seed)
                    })?;
                    decision::CardChoices::new(pos.legal(*hand), tree.ranks, pos.spent)
                        .execute(chosen, seed)
                }
            };
            debug_assert!(pos.legal(*hand).contains(card));
            hand.remove(card);
            if let Some(counts) = online.as_mut().and_then(|b| b.follows.as_mut()) {
                counts.record(pos.next, pos.lead, card);
            }
            self.record(pos, card);
            pos.play(card);
        }
        Ok((pos, hands))
    }
}

/// Compare keeping the card with each legal request on dealer-private deals.
/// As in the comparison tournament, a co-declarer refuses a request.
pub(crate) fn request(
    hand: Hand,
    dealer: u8,
    turned: Card,
    spec: ContractSpec,
    ranks: Ranks,
    rng: &mut StdRng,
) -> Result<Option<Card>, String> {
    let d = dealer as usize;
    let mut known = [Hand::default(); 4];
    known[d] = hand;
    let mut gains = [0.; 52];
    let mut baseline = Tree::new(ranks);
    let mut alternatives: [Tree; 52] = std::array::from_fn(|i| {
        Tree::new(Ranks {
            protected: ranks.protected | (1u64 << i),
            ..ranks
        })
    });
    let draws = PrivateDraws::new(known, [Hand::default(); 4], [0; 4], None, None, true, None)?;
    for _ in 0..effort() {
        check_time()?;
        let sample = draws.draw(rng)?;
        #[cfg(all(test, feature = "rl"))]
        crate::ordered::trace(|t| t.exchange_draws += 1);
        let keep = score_for_seat(baseline.contract(sample, spec)?, spec, dealer)?;
        for (p, owner) in sample.iter().enumerate() {
            if spec.independent[p] {
                continue;
            }
            for card in owner.cards() {
                let mut swapped = sample;
                let pair = (1 << turned.index()) | (1 << card.index());
                swapped[p].0 ^= pair;
                swapped[d].0 ^= pair;
                gains[card.index() as usize] += score_for_seat(
                    alternatives[card.index() as usize].contract(swapped, spec)?,
                    spec,
                    dealer,
                )? - keep;
            }
        }
    }
    Ok((0..52)
        .filter(|i| gains[*i] > 0.)
        .max_by(|a, b| gains[*a].total_cmp(&gains[*b]))
        .map(|i| Card::from_index(i as u8)))
}

#[allow(clippy::too_many_arguments)]
pub(super) fn play_contract(
    hands: [Hand; 4],
    spec: ContractSpec,
    dealer: u8,
    turned: Card,
    declaration: Declaration<'_>,
    rng: &mut StdRng,
    contract_ranks: bool,
    belief: Option<&Belief>,
) -> Result<[u8; 4], String> {
    Ok(play_contract_until(
        hands,
        spec,
        dealer,
        turned,
        declaration,
        rng,
        contract_ranks,
        belief,
        |_, _| false,
    )?
    .won)
}

#[allow(clippy::too_many_arguments)]
pub(super) fn play_contract_until(
    mut hands: [Hand; 4],
    spec: ContractSpec,
    dealer: u8,
    turned: Card,
    declaration: Declaration<'_>,
    rng: &mut StdRng,
    contract_ranks: bool,
    belief: Option<&Belief>,
    stop: impl FnMut(Position, &[Hand; 4]) -> bool,
) -> Result<Position, String> {
    let d = dealer as usize;
    let mut public = transitions::initial(dealer, turned);
    let declaration = transitions::reveal(spec, &hands, &mut public).or(declaration);
    let mut swap = None;
    if transitions::may_exchange(spec, dealer) {
        if let Some(requested) = request(
            hands[d],
            dealer,
            turned,
            spec,
            Ranks::new(contract_ranks, 1 << turned.index(), declaration.is_some()),
            &mut StdRng::seed_from_u64(rng.random()),
        )? {
            (_, swap) = transitions::request(
                &mut hands,
                &mut public,
                spec.independent,
                dealer,
                turned,
                requested,
                true,
            )?;
        }
    }
    let evidence = Evidence {
        belief,
        contract_ranks,
        public,
        played: [Hand::default(); 4],
        voids: [0; 4],
        declaration,
        opening: spec.forced_opening.map(|f| f.card),
        complete: true,
        swap,
    };
    Ok(evidence
        .play_to_until::<0>(
            Position::new(spec, [0; 4], &Trick::default()),
            hands,
            None,
            rng,
            true,
            stop,
        )?
        .0)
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
    fn only_a_winning_top_run_with_replies_left_is_split() {
        let ev = Evidence {
            belief: None,
            contract_ranks: false,
            public: [Hand::default(); 4],
            played: [Hand::default(); 4],
            voids: [0; 4],
            declaration: None,
            opening: None,
            complete: false,
            swap: None,
        };
        let reps = |prefix: &[&str], legal: &[&str]| {
            let mut pos = position("Abondance 10", 10, [0; 4]);
            for text in prefix {
                pos.play(Card::parse(text).unwrap());
            }
            let mut hand = Hand::default();
            for text in legal {
                hand.insert(Card::parse(text).unwrap()).unwrap();
            }
            let choices = ev.choices(pos, pos.legal(hand));
            hand.cards()
                .map(|c| Card::from_index(choices.representative(c) as u8).text())
                .collect::<Vec<_>>()
        };
        let cards = ["C3", "C4", "CJ", "CQ", "CK"];
        // The ace is still unseen, or is winning this trick.
        let grouped = ["C3", "C3", "CJ", "CJ", "CJ"];
        assert_eq!(reps(&["C8"], &cards), grouped);
        assert_eq!(reps(&["C8", "CA"], &cards), grouped);
        let mut plays = vec!["CA", "C2", "C5", "C6", "C8"];
        let split = ["C3", "C3", "CJ", "CQ", "CK"];
        assert_eq!(reps(&plays, &cards), split);
        plays.push("C9");
        assert_eq!(reps(&plays, &cards), split);
        plays.push("C10");
        assert_eq!(reps(&plays, &cards), grouped);
        // A trump already beats the club run. A higher ruff can still signal.
        plays.truncate(5);
        plays.push("H2");
        assert_eq!(reps(&plays, &cards), grouped);
        assert_eq!(reps(&plays, &["HK", "HA"]), ["HK", "HA"]);
    }

    #[test]
    fn replay_slots_follow_recorded_seats_across_phases() {
        let bids = [3, 0, 1, 2, 3].map(PlayerId);
        let cards = [0, 1, 2, 3, 3].map(PlayerId);
        let (offers, response, moves) = Cursor::coordinates(&bids, Some(PlayerId(3)), &cards);
        assert_eq!(offers, [(3, 0), (0, 0), (1, 0), (2, 0), (3, 1)]);
        assert_eq!(response, Some((3, 2)));
        assert_eq!(moves, [(0, 1), (1, 1), (2, 1), (3, 3), (3, 4)]);
        assert_eq!(Cursor::coordinates(&[], None, &cards).2[4], (3, 1));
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

    fn open_endgame(cards: [[&str; 2]; 4]) -> (Position, Evidence<'static>, [Hand; 4]) {
        let pos = position("Miserie op tafel", 0, [0, 4, 4, 3]);
        let mut info = Evidence {
            belief: None,
            contract_ranks: false,
            public: [Hand::default(); 4],
            played: [Hand::default(); 4],
            voids: [0; 4],
            declaration: None,
            opening: None,
            complete: false,
            swap: None,
        };
        let hands = cards.map(|pair| {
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
        (pos, info, hands)
    }

    #[test]
    fn cancellation_discards_the_in_progress_private_view() {
        let mut pos = position("Vraag alleen", 5, [0; 4]);
        pos.next = 2;
        let hand = Hand((0xfff << 13) | (1 << 26));
        let info = Evidence {
            belief: None,
            contract_ranks: false,
            public: [Hand::default(); 4],
            played: [Hand::default(); 4],
            voids: [0, 4, 0, 0],
            declaration: None,
            opening: None,
            complete: true,
            swap: None,
        };
        let mut spare = SplitBuffer::default();
        let mut tree = Tree::new(info.ranks());
        let search = |tree: &mut Tree, spare: &mut SplitBuffer| {
            info.choose(pos, hand, tree, spare, || StdRng::seed_from_u64(478))
        };
        let expected = search(&mut tree, &mut spare).unwrap();
        let signal = budget::SearchCancelToken::default();
        let mut plan = budget::Plan::timed(std::time::Instant::now(), 1, 298);
        plan.fixed = 1;
        plan.cancel = Some(&signal);
        let result = plan.budget().run(|| {
            info.choose(pos, hand, &mut tree, &mut spare, || {
                // After the outer check but before the first private draw.
                signal.cancel();
                StdRng::seed_from_u64(478)
            })
        });
        assert_eq!(result.unwrap_err(), "search cancelled");
        assert_eq!(search(&mut tree, &mut spare).unwrap(), expected);
    }

    #[test]
    fn forced_replies_reserve_seeds_but_skip_private_generators() {
        let (pos, info, hands) =
            open_endgame([["C4", "SA"], ["C5", "S3"], ["C6", "S4"], ["C2", "S2"]]);
        let lead = Card::parse("C4").unwrap();
        let mut next = pos;
        next.play(lead);
        let card = info
            .choose(
                next,
                hands[1],
                &mut Tree::default(),
                &mut SplitBuffer::default(),
                || -> StdRng { panic!("a forced follow needs no private draws") },
            )
            .unwrap();
        assert_eq!(card.text(), "C5");

        // The root lead has no seed. Every remaining turn is forced.
        let mut actual = StdRng::seed_from_u64(79);
        let mut expected = StdRng::seed_from_u64(79);
        let won = info
            .play(pos, hands, Some(lead), &mut actual, true)
            .unwrap();
        assert_eq!(won, [1, 4, 5, 3]);
        for _ in 0..7 {
            expected.random::<u64>();
        }
        assert_eq!(actual.random::<u64>(), expected.random::<u64>());
    }

    #[test]
    fn equal_point_estimates_keep_the_first_card_instead_of_discarding_the_ace() {
        // Defenders win either way. Duck now or win the ace and be
        // forced to return a low club to the declarer's ten next trick.
        let (mut pos, mut info, hands) =
            open_endgame([["CK", "C10"], ["CA", "C4"], ["C5", "C6"], ["C7", "C8"]]);
        let king = Card::parse("CK").unwrap();
        info.record(pos, king);
        pos.play(king);
        for flag in [false, true] {
            info.contract_ranks = flag;
            let chosen = info
                .choose(
                    pos,
                    hands[1],
                    &mut Tree::new(info.ranks()),
                    &mut SplitBuffer::default(),
                    || StdRng::seed_from_u64(7),
                )
                .unwrap();
            assert_eq!(chosen.text(), "C4");
        }
    }

    #[test]
    fn simulated_defender_uses_the_same_tie_rule_as_the_table() {
        // Seat 3 can force the exposed declarer to take the spade ace
        // now or after the owner of C5 wins and must return a spade.
        let (mut pos, mut info, hands) =
            open_endgame([["C4", "SA"], ["C5", "S3"], ["S4", "S5"], ["C2", "S2"]]);
        pos.next = 3;
        for flag in [false, true] {
            info.contract_ranks = flag;
            for seed in 0..16 {
                let card = info
                    .choose(
                        pos,
                        hands[3],
                        &mut Tree::new(info.ranks()),
                        &mut SplitBuffer::default(),
                        || StdRng::seed_from_u64(seed),
                    )
                    .unwrap();
                assert_eq!(card.text(), "C2");
            }
        }
    }

    #[test]
    fn defender_ducks_to_defeat_miserie_by_search_alone() {
        // After eleven tricks, four players each have two clubs. Taking
        // the king with the ace would let the declarer shed C2 safely.
        let (mut pos, mut info, hands) =
            open_endgame([["CK", "C2"], ["C7", "CJ"], ["CQ", "C10"], ["CA", "C4"]]);
        for text in ["CK", "C7", "CQ"] {
            let card = Card::parse(text).unwrap();
            info.record(pos, card);
            pos.play(card);
        }
        assert_eq!(info.public[0].len(), 1);
        for seed in 0..16 {
            info.contract_ranks = seed % 2 == 0;
            let choice = info
                .choose(
                    pos,
                    hands[3],
                    &mut Tree::new(info.ranks()),
                    &mut SplitBuffer::default(),
                    || StdRng::seed_from_u64(seed),
                )
                .unwrap();
            assert_eq!(choice.text(), "C4");
        }
    }

    #[test]
    fn settled_partial_trick_keeps_the_outer_root_and_skips_private_replies() {
        let (mut pos, mut info, mut hands) =
            open_endgame([["C4", "SA"], ["C5", "S3"], ["C6", "S4"], ["C2", "S2"]]);
        pos.won = [1, 3, 4, 3]; // The sole declarer already lost.
        let mut rng = StdRng::seed_from_u64(46);
        for text in ["C4", "C5", "C6", "C2"] {
            let card = Card::parse(text).unwrap();
            let mut after = pos;
            after.play(card);
            // A private trial can stop before the forced card. The outer
            // trajectory must apply it, even if it completes the trick.
            let short = Tree::default().trial(pos, hands, Some(card), true).unwrap();
            assert_eq!(short, pos.won);
            assert_eq!(
                info.play(pos, hands, None, &mut rng, true).unwrap(),
                pos.won
            );
            assert_eq!(
                info.play(pos, hands, Some(card), &mut rng, true).unwrap(),
                after.won
            );
            assert_eq!(
                info.play(pos, hands, Some(card), &mut rng, false).unwrap(),
                [2, 3, 5, 3]
            );
            hands[pos.next as usize].remove(card);
            info.record(pos, card);
            pos = after;
        }
        assert_eq!(
            rng.random::<u64>(),
            StdRng::seed_from_u64(46).random::<u64>()
        );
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
                let short = Tree::default().trial(pos, hands, None, true).unwrap();
                let full = Tree::default().trial(pos, hands, None, false).unwrap();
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
