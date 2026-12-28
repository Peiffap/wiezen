//! Nested Monte Carlo. The actual trajectory owns one deal. An actor's
//! search takes only public evidence and that actor's remaining hand.
use super::*;
use sampling::{private_draw, Exchange};

pub(super) use crate::budget::{check_time, effort};
pub(super) use crate::tree::Tree;
type Declaration<'a> = Option<(&'a str, u8, Option<u8>)>;

/// Paired differences in acting-seat points on common hidden deals.
#[derive(Clone, Copy, Default)]
pub(crate) struct Gap {
    sum: f64,
    squares: f64,
    pub(crate) unequal: usize,
}
impl Gap {
    pub(crate) fn add(mut self, d: f64) -> Self {
        self.sum += d;
        self.squares += d * d;
        self.unequal += usize::from(d != 0.);
        self
    }

    // One-sided paired margin in seat points. Repeated looks and leader
    // selection make this an allocation heuristic, not a confidence guarantee.
    pub(crate) fn clear(self, draws: usize) -> bool {
        if draws < 8 || self.unequal < 6 || self.sum <= 0. {
            return false;
        }
        let n = draws as f64;
        let width_sq = 2.75_f64.powi(2) + (n / 8.).ln();
        (n - 1.) * self.sum * self.sum > width_sq * (n * self.squares - self.sum * self.sum)
    }
}

/// Small copyable state shared by root continuations and private trials.
#[derive(Clone, Copy)]
pub(super) struct Position {
    pub(super) spec: ContractSpec,
    pub(super) won: [u8; 4],
    pub(super) next: u8,
    pub(super) left: u8,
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

    pub(super) fn legal(self, hand: Hand) -> Hand {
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

    pub(super) fn play(&mut self, card: Card) {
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
        let spec = self.spec;
        payouts_fixed(
            spec.kind,
            spec.target,
            spec.declarer.0,
            spec.independent,
            self.won,
            self.left.div_ceil(4),
        )
    }
}

/// Shared by running searches and the scoring boundary. A partial trick
/// stays winnable until the fourth card determines its owner.
pub(super) fn payouts_fixed(
    kind: ContractKind,
    target: u8,
    declarer: u8,
    independent: [bool; 4],
    won: [u8; 4],
    remaining: u8,
) -> bool {
    if remaining == 0 {
        return true;
    }
    let taken = won[declarer as usize];
    match kind {
        ContractKind::Solo | ContractKind::SoloSlim | ContractKind::Abondance => {
            taken >= target || taken + remaining < target
        }
        k if k.independent() => (0..4).all(|p| !independent[p] || won[p] > target),
        _ => false,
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

    pub(crate) fn choose(
        self,
        pos: Position,
        hand: Hand,
        tree: &mut Tree,
        rng: &mut StdRng,
    ) -> Result<Card, String> {
        self.choose_inner::<false>(pos, hand, tree, rng, &mut 0)
    }

    fn choose_inner<const PRUNE: bool>(
        self,
        pos: Position,
        hand: Hand,
        tree: &mut Tree,
        rng: &mut StdRng,
        skipped: &mut u64,
    ) -> Result<Card, String> {
        let legal = tree.choices(pos.legal(hand));
        if legal.len() == 1 {
            return Ok(legal.cards().next().unwrap());
        }
        let mut known = self.public;
        known[pos.next as usize] = hand;
        let mut totals = [CardEstimate::default(); 13];
        tree.reset();
        let limit = effort();
        let prune = PRUNE && limit > 8;
        let mut active = legal;
        // The private effort controller allows at most 32 draws. Reuse
        // the actor's own outcomes, never an outer-deal score.
        let mut history = [[0.; 13]; crate::budget::MAX_EFFORT];
        for draw in 0..limit {
            check_time()?;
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
            let weight = self.belief.map_or(1., |b| b.weight(&sample, pos.next));
            for (i, candidate) in legal.cards().enumerate() {
                if PRUNE && !active.contains(candidate) {
                    continue;
                }
                let won = tree.trial(pos, sample, Some(candidate), true)?;
                let score = totals[i].record(pos, won, weight)?;
                if prune {
                    history[draw][i] = score;
                }
            }
            // Check in blocks to avoid spending more on tests than on
            // the short private searches. A cut saves all remaining trials.
            let n = draw + 1;
            if prune && n % 8 == 0 && n < limit {
                let leader = legal
                    .cards()
                    .enumerate()
                    .filter(|(_, c)| active.contains(*c))
                    .min_by(|(a, _), (b, _)| totals[*a].order(totals[*b]))
                    .unwrap()
                    .0;
                for (i, c) in legal.cards().enumerate() {
                    if i == leader || !active.contains(c) {
                        continue;
                    }
                    let gap = history[..n]
                        .iter()
                        .fold(Gap::default(), |g, row| g.add(row[leader] - row[i]));
                    if gap.clear(n) {
                        active.remove(c);
                        *skipped += (limit - n) as u64;
                    }
                }
                if active.len() == 1 {
                    *skipped += (limit - n) as u64;
                    break;
                }
            }
        }
        Ok(legal
            .cards()
            .zip(totals)
            .filter(|(c, _)| !PRUNE || active.contains(*c))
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
        self.play_until(pos, hands, first, rng, scores_only, None, |_| Ok(false))?
            .ok_or_else(|| "unexpected cutoff in exhaustive play".into())
    }

    /// The caller can abandon a losing challenger after a completed trick.
    /// No partial settlement is returned for an abandoned continuation.
    #[allow(clippy::too_many_arguments)]
    pub(super) fn play_until(
        mut self,
        mut pos: Position,
        mut hands: [Hand; 4],
        first: Option<Card>,
        rng: &mut StdRng,
        scores_only: bool,
        mut private_skips: Option<&mut u64>,
        stop: impl Fn(Position) -> Result<bool, String>,
    ) -> Result<Option<[u8; 4]>, String> {
        let public = self.public.iter().fold(0, |mask, h| mask | h.0);
        let mut tree = Tree::new(self.contract_ranks, public);
        let mut forced = first;
        while pos.left > 0 {
            check_time()?;
            if forced.is_none() && pos.settled() {
                return Ok(Some(if scores_only {
                    pos.won
                } else {
                    Tree::default().trial(pos, hands, None, false)?
                }));
            }
            if forced.is_none() && pos.left % 4 == 0 && stop(pos)? {
                return Ok(None);
            }
            let hand = &mut hands[pos.next as usize];
            let card = match forced.take() {
                Some(card) => card,
                None => {
                    let mut stream = StdRng::seed_from_u64(rng.gen());
                    if let Some(counter) = private_skips.as_deref_mut() {
                        self.choose_inner::<true>(pos, *hand, &mut tree, &mut stream, counter)?
                    } else {
                        self.choose(pos, *hand, &mut tree, &mut stream)?
                    }
                }
            };
            debug_assert!(pos.legal(*hand).contains(card));
            hand.remove(card);
            self.record(pos, card);
            pos.play(card);
        }
        Ok(Some(pos.won))
    }
}

/// Compare keeping the card with each legal request on dealer-private deals.
/// As in the comparison tournament, a co-declarer refuses a request.
pub(crate) fn request(
    hand: Hand,
    dealer: u8,
    turned: Card,
    spec: ContractSpec,
    contract_ranks: bool,
    rng: &mut StdRng,
) -> Result<Option<Card>, String> {
    let d = dealer as usize;
    let mut known = [Hand::default(); 4];
    known[d] = hand;
    let mut gains = [0.; 52];
    let visible = 1u64 << turned.index();
    let mut baseline = Tree::new(contract_ranks, visible);
    let mut alternatives: [Tree; 52] =
        std::array::from_fn(|i| Tree::new(contract_ranks, visible | (1u64 << i)));
    for _ in 0..effort() {
        check_time()?;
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

/// The tournament dealer gets exactly the same choices as a simulated dealer.
#[pyfunction]
#[pyo3(signature=(hand,dealer,turned,players,seed,contract_ranks=false))]
pub(super) fn exchange_request_fast(
    hand: Vec<String>,
    dealer: u8,
    turned: &str,
    players: Vec<u8>,
    seed: u64,
    contract_ranks: bool,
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
        request(
            cards,
            d,
            turned,
            spec,
            contract_ranks,
            &mut StdRng::seed_from_u64(seed),
        )
    };
    Ok(select().map_err(PyValueError::new_err)?.map(Card::text))
}

#[allow(clippy::too_many_arguments)]
pub(super) fn play_contract(
    mut hands: [Hand; 4],
    spec: ContractSpec,
    dealer: u8,
    turned: Card,
    declaration: Declaration<'_>,
    rng: &mut StdRng,
    contract_ranks: bool,
    belief: Option<&Belief>,
    private_skips: Option<&mut u64>,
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
            contract_ranks,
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
        belief,
        contract_ranks,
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
    evidence
        .play_until(
            Position::new(spec, [0; 4], &Trick::default()),
            hands,
            None,
            rng,
            true,
            private_skips,
            |_| Ok(false),
        )?
        .ok_or_else(|| "unexpected cutoff in auction play".into())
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
                    &mut Tree::new(info.contract_ranks, info.public[0].0),
                    &mut StdRng::seed_from_u64(7),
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
                        &mut Tree::new(info.contract_ranks, info.public[0].0),
                        &mut StdRng::seed_from_u64(seed),
                    )
                    .unwrap();
                assert_eq!(card.text(), "C2");
            }
        }
    }

    #[test]
    fn bid_play_cuts_losing_private_trials_but_never_cuts_a_tie() {
        let mut budget = crate::budget::Budget::new(std::time::Instant::now(), 1000);
        budget.deepen(0);
        budget.deepen(0);
        for (cards, expected_skips) in [
            (
                [["CK", "C2"], ["C7", "CJ"], ["CQ", "C10"], ["CA", "C4"]],
                16,
            ),
            ([["CK", "C10"], ["CA", "C4"], ["C5", "C6"], ["C7", "C8"]], 0),
        ] {
            let (mut pos, mut info, hands) = open_endgame(cards);
            let seats = if expected_skips == 0 { 1 } else { 3 };
            for pair in &cards[..seats] {
                let card = Card::parse(pair[0]).unwrap();
                info.record(pos, card);
                pos.play(card);
            }
            let mut skipped = 0;
            let chosen = budget
                .run(|| {
                    info.choose_inner::<true>(
                        pos,
                        hands[seats],
                        &mut Tree::default(),
                        &mut StdRng::seed_from_u64(7),
                        &mut skipped,
                    )
                })
                .unwrap()
                .unwrap();
            assert_eq!(chosen.text(), "C4");
            assert_eq!(skipped, expected_skips);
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
                    &mut Tree::new(info.contract_ranks, info.public[0].0),
                    &mut StdRng::seed_from_u64(seed),
                )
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
