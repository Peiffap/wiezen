//! Deal and public action history shared across practice, tournaments and training.
//! Only the acting seat's observations are visible to a player.
use crate::{
    sampling::{self, Exchange},
    score_for_seat,
    search::Position,
    transitions, AuctionState, Bid, BidAction, Card, ContractKind, ContractSpec, Hand, PlayedCard,
    PlayerId, Rank, Trick,
};
use rand::{rngs::StdRng, seq::SliceRandom, Rng, SeedableRng};

pub(super) const ACCEPT: usize = 80;
pub(super) const DECLINE: usize = 81;
pub(super) const KEEP: usize = 82;
pub(super) const ACTIONS: usize = KEEP + 1;

// Card play and an exchange request both name a card by its index (0..52).
// Every bid has a stable id, independent of which bids remain legal.
pub(super) fn bid_id(bid: Bid) -> usize {
    use BidAction::*;
    let suit = bid.trump.map_or(4, |s| s as usize);
    match bid.action {
        Pass => 52,
        Vraag => 53,
        Meegaan => 54,
        Piccolo => 55,
        Abondance(n) => 56 + 4 * usize::from(n - 9) + suit,
        Miserie => 72,
        MiserieOpTafel => 73,
        Solo => 74 + suit,
        SoloSlim => 79,
        Troel | Troela => unreachable!("compulsory declarations are not bids"),
    }
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub(super) enum Phase {
    Auction,
    Alone,
    Exchange,
    Play,
    Done,
}

#[derive(Clone)]
pub(super) struct Game {
    pub(super) phase: Phase,
    pub(super) auction: AuctionState,
    pub(super) declaration: Option<(&'static str, u8, Option<u8>)>,
    pub(super) bids: Vec<(u8, Bid)>,
    pub(super) spec: Option<ContractSpec>,
    pub(super) hands: [Hand; 4],
    pub(super) public: [Hand; 4],
    pub(super) played: [Hand; 4],
    pub(super) voids: [u8; 4],
    pub(super) exchange: Option<Exchange>,
    pub(super) refused: Vec<(Card, u8)>,
    pub(super) records: Vec<(u8, Card)>,
    pub(super) leader: u8,
    pub(super) trick: Trick,
    pub(super) won: [u8; 4],
}

impl Game {
    pub(super) fn deal(seed: u64) -> Self {
        Self::deal_at(seed, None)
    }

    pub(super) fn deal_at(seed: u64, dealer: Option<u8>) -> Self {
        let mut rng = StdRng::seed_from_u64(seed);
        let dealer = dealer.unwrap_or_else(|| rng.gen_range(0..4));
        let mut deck = std::array::from_fn::<_, 52, _>(|i| Card::from_index(i as u8));
        deck.shuffle(&mut rng);
        let mut hands = [Hand::default(); 4];
        for (i, card) in deck.iter().enumerate() {
            hands[(dealer as usize + 1 + i) % 4].0 |= 1 << card.index();
        }
        Self::start(hands, dealer, deck[51])
    }

    pub(super) fn start(hands: [Hand; 4], dealer: u8, turned: Card) -> Self {
        let declaration = hands.iter().enumerate().find_map(|(p, hand)| {
            let name = match hand.cards().filter(|c| c.rank == Rank::Ace).count() {
                3 => "Troel",
                4 => "Troela",
                _ => return None,
            };
            Some((name, p as u8, None))
        });
        let auction = AuctionState::new(PlayerId(dealer), turned, &[], declaration)
            .expect("generated declaration and clockwise order");
        Self {
            phase: Phase::Auction,
            auction,
            declaration,
            bids: Vec::new(),
            spec: None,
            hands,
            public: transitions::initial(dealer, turned),
            played: [Hand::default(); 4],
            voids: [0; 4],
            exchange: None,
            refused: Vec::new(),
            records: Vec::new(),
            leader: (dealer + 1) % 4,
            trick: Trick::default(),
            won: [0; 4],
        }
    }

    pub(super) fn actor(&self) -> Option<u8> {
        match self.phase {
            Phase::Auction => self.auction.next_bidder(),
            Phase::Alone => self.auction.primary,
            Phase::Exchange => Some(self.auction.dealer),
            Phase::Play => Some((self.leader + self.trick.plays.len() as u8) % 4),
            Phase::Done => None,
        }
    }

    pub(super) fn bidding(&self) -> bool {
        matches!(self.phase, Phase::Auction | Phase::Alone)
    }

    pub(super) fn contract(&self) -> &'static str {
        match self.spec {
            Some(spec) if spec.kind == ContractKind::Abondance => self.auction.bid.action.label(),
            Some(spec) => spec.kind.label(),
            None if self.phase == Phase::Done => "Redeal",
            None => "Auction",
        }
    }

    pub(super) fn position(&self) -> Position {
        let mut spec = self.spec.expect("play requires a contract");
        spec.opening_leader = PlayerId(self.leader);
        Position::new(spec, self.won, &self.trick)
    }

    pub(super) fn legal(&self) -> Vec<usize> {
        match self.phase {
            Phase::Auction => self.auction.legal_bids().into_iter().map(bid_id).collect(),
            Phase::Alone => vec![ACCEPT, DECLINE],
            Phase::Exchange => {
                let held = self.hands[self.auction.dealer as usize];
                (0..52)
                    .filter(|i| held.0 & (1u64 << i) == 0)
                    .chain([KEEP])
                    .collect()
            }
            Phase::Play => {
                let pos = self.position();
                pos.legal(self.hands[pos.next as usize])
                    .cards()
                    .map(|c| c.index() as usize)
                    .collect()
            }
            Phase::Done => Vec::new(),
        }
    }

    pub(super) fn step(&mut self, action: usize) -> Result<(), String> {
        let actor = self.actor().ok_or("cannot act after settlement")?;
        match self.phase {
            Phase::Auction => {
                let bid = self
                    .auction
                    .legal_bids()
                    .into_iter()
                    .find(|b| bid_id(*b) == action)
                    .ok_or("illegal bid")?;
                self.auction.advance(actor, bid);
                self.bids.push((actor, bid));
                if self.auction.next_bidder().is_none() {
                    self.resolve()?;
                }
            }
            Phase::Alone if action == ACCEPT => self.phase = Phase::Play,
            Phase::Alone if action == DECLINE => {
                self.spec = None;
                self.phase = Phase::Done;
            }
            Phase::Exchange if action == KEEP => self.phase = Phase::Play,
            Phase::Exchange if action < 52 => self.request(Card::from_index(action as u8), true)?,
            Phase::Play if action < 52 => self.play(Card::from_index(action as u8))?,
            _ => return Err("illegal action for current phase".into()),
        }
        Ok(())
    }

    fn resolve(&mut self) -> Result<(), String> {
        self.spec = self.auction.resolve(&self.hands)?;
        let Some(spec) = self.spec else {
            self.phase = Phase::Done;
            return Ok(());
        };
        self.leader = spec.opening_leader.0;
        self.declaration =
            transitions::reveal(spec, &self.hands, &mut self.public).or(self.declaration);
        self.phase = match spec.kind {
            ContractKind::VraagAlone => Phase::Alone,
            _ if transitions::may_exchange(spec, self.auction.dealer) => Phase::Exchange,
            _ => Phase::Play,
        };
        Ok(())
    }

    // Tournament policy: a co-declarer refuses and the dealer keeps the turn.
    pub(super) fn request(&mut self, requested: Card, refuse: bool) -> Result<(), String> {
        let (holder, swap) = transitions::request(
            &mut self.hands,
            &mut self.public,
            self.spec.expect("closed Miserie"),
            self.auction.dealer,
            self.auction.turned,
            requested,
            refuse,
        )?;
        if swap.is_none() {
            self.refused.push((requested, holder));
        }
        self.exchange = swap;
        self.phase = Phase::Play;
        Ok(())
    }

    fn play(&mut self, card: Card) -> Result<(), String> {
        let mut pos = self.position();
        let p = pos.next as usize;
        if !pos.legal(self.hands[p]).contains(card) {
            return Err("illegal card".into());
        }
        let lead = self.trick.lead_suit();
        self.trick.push(PlayedCard {
            player: PlayerId(pos.next),
            card,
        })?;
        self.hands[p].remove(card);
        transitions::record(
            &mut self.public,
            &mut self.played,
            &mut self.voids,
            pos.next,
            lead,
            card,
        );
        self.records.push((pos.next, card));
        pos.play(card);
        if self.trick.plays.len() == 4 {
            self.trick.plays.clear();
            self.leader = pos.next;
            self.won = pos.won;
            if pos.settled() {
                self.phase = Phase::Done;
            }
        }
        Ok(())
    }

    pub(super) fn scores(&self) -> Result<[f32; 4], String> {
        if self.phase != Phase::Done {
            return Err("deal is not settled".into());
        }
        let mut scores = [0.0; 4];
        if let Some(spec) = self.spec {
            for (p, value) in scores.iter_mut().enumerate() {
                *value = score_for_seat(self.won, spec, p as u8)? as f32;
            }
        }
        Ok(scores)
    }

    pub(super) fn sample(&self, rng: &mut StdRng) -> Result<Self, String> {
        let actor = self.actor().ok_or("cannot sample a settled deal")?;
        let mut known = self.public;
        known[actor as usize] = self.hands[actor as usize];
        let opening = self.spec.and_then(|s| s.forced_opening).map(|o| o.card);
        let hands = sampling::private_draw(
            known,
            self.played,
            self.voids,
            self.declaration,
            opening,
            true,
            self.exchange,
            rng,
        )?;
        Ok(Self {
            hands,
            ..self.clone()
        })
    }

    /// Sparse binary input. Seats are clockwise offsets from the acting player.
    /// No sampled opponent card or anonymous partner enters the observation.
    pub(super) fn features(&self) -> Vec<usize> {
        let Some(actor) = self.actor() else {
            return Vec::new();
        };
        let rel = |p: u8| usize::from((p + 4 - actor) % 4);
        let mut f = Vec::with_capacity(112);
        let hand = self.hands[actor as usize];
        let mut lengths = [0usize; 4];
        for c in hand.cards() {
            f.push(c.index() as usize);
            lengths[c.suit as usize] += 1;
        }
        // Played and publicly held cards by owner, then this trick in order.
        for r in 0..4 {
            let p = (actor as usize + r) % 4;
            f.extend(
                self.played[p]
                    .cards()
                    .map(|c| 52 + 52 * r + c.index() as usize),
            );
            f.extend(
                self.public[p]
                    .cards()
                    .map(|c| 260 + 52 * r + c.index() as usize),
            );
            f.push(676 + 14 * r + self.won[p] as usize);
            for s in 0..4 {
                if self.voids[p] & (1 << s) != 0 {
                    f.push(732 + 4 * r + s);
                }
            }
            if self.auction.standing[p] {
                f.push(892 + r);
            }
        }
        for (i, p) in self.trick.plays.iter().enumerate() {
            f.push(468 + 52 * i + p.card.index() as usize);
        }
        f.push(624 + self.auction.turned.index() as usize);

        // Preserve the checkpoint's historical pass features. A seat can
        // pass at many levels, but each feature is binary.
        let mut seen_pass = [false; 4];
        for &(p, bid) in &self.bids {
            if bid.action == BidAction::Pass {
                if std::mem::replace(&mut seen_pass[p as usize], true) {
                    continue;
                }
                f.push(888 + rel(p));
            }
            f.push(748 + 28 * rel(p) + bid_id(bid) - 52);
        }
        if !matches!(
            self.auction.bid.action,
            BidAction::Troel | BidAction::Troela
        ) {
            f.push(860 + bid_id(self.auction.bid) - 52);
        }
        f.push(896 + rel(self.auction.dealer));
        if let Some(p) = self.auction.primary {
            f.push(900 + rel(p));
        }
        if let Some((kind, p, _)) = self.declaration {
            f.push(920 + 4 * usize::from(kind == "Troela") + rel(p));
        }
        f.push(928 + self.phase as usize);
        if let Some(s) = self.spec {
            f.push(904 + rel(self.leader));
            f.push(908 + rel(s.declarer.0));
            if let Some(p) = s.partner {
                f.push(912 + rel(p.0));
            }
            for (p, participating) in s.independent.iter().enumerate() {
                if *participating {
                    f.push(916 + rel(p as u8));
                }
            }
            f.push(932 + s.kind as usize);
            f.push(943 + s.target as usize);
            f.push(957 + s.trump.map_or(4, |t| t as usize));
            if let Some(w) = self.trick.winner(s.trump) {
                f.push(962 + rel(w.0));
            }
        }
        if let Some(x) = self.exchange {
            f.push(966 + rel(x.owner.0));
        }
        if let Some(suit) = self.trick.lead_suit() {
            f.push(970 + suit as usize);
        }
        f.push(974 + hand.len() as usize);
        for (s, n) in lengths.into_iter().enumerate() {
            f.push(988 + s * 9 + n.min(8));
        }
        f
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::HashSet;

    fn suits() -> [Hand; 4] {
        std::array::from_fn(|p| Hand(0x1fff << (13 * p)))
    }
    fn table() -> Game {
        Game::start(suits(), 3, Card::parse("S2").unwrap())
    }
    fn actions(g: &mut Game, ids: &[usize]) {
        for &a in ids {
            g.step(a).unwrap();
        }
    }

    #[test]
    fn every_abondance_level_and_trump_has_its_own_action_and_observation() {
        let mut observations = HashSet::new();
        for action in 56..72 {
            let mut game = table();
            assert!(game.legal().contains(&action));
            actions(&mut game, &[action, 52, 52, 52]);
            let level = 9 + (action - 56) / 4;
            let spec = game.spec.unwrap();
            assert_eq!(game.contract(), format!("Abondance {level}"));
            assert_eq!(spec.target as usize, level);
            assert_eq!(spec.trump.unwrap() as usize, (action - 56) % 4);
            let features = game.features();
            assert!(features.contains(&(943 + level)));
            assert!(observations.insert(features));
        }
    }

    #[test]
    fn private_observation_survives_redrawing_opponents() {
        let mut rng = StdRng::seed_from_u64(31);
        for seed in 0..12 {
            let mut g = Game::deal(seed);
            while let Some(p) = g.actor() {
                let f = g.features();
                let legal = g.legal();
                assert!(f.iter().all(|i| *i < 1024));
                assert_eq!(f.iter().collect::<HashSet<_>>().len(), f.len());
                assert_eq!(legal.iter().collect::<HashSet<_>>().len(), legal.len());
                assert!(legal.iter().all(|a| *a < ACTIONS));
                let drawn = g.sample(&mut rng).unwrap();
                assert_eq!(drawn.hands[p as usize], g.hands[p as usize]);
                assert_eq!(drawn.features(), f);
                assert_eq!(drawn.legal(), legal);
                g.step(*legal.choose(&mut rng).unwrap()).unwrap();
            }
            assert_eq!(g.scores().unwrap().iter().sum::<f32>(), 0.);
            assert!(g.step(52).is_err());
        }
    }

    #[test]
    fn anonymous_partner_and_forced_ace() {
        let mut hands = suits();
        for (seat, ace, low) in [(1, "CA", "H2"), (2, "DA", "H3")] {
            let pair =
                (1 << Card::parse(ace).unwrap().index()) | (1 << Card::parse(low).unwrap().index());
            hands[0].0 ^= pair;
            hands[seat].0 ^= pair;
        }
        let turn = Card::parse("S2").unwrap();
        let mut g = Game::start(hands, 3, turn);
        let swap =
            (1 << Card::parse("SA").unwrap().index()) | (1 << Card::parse("D2").unwrap().index());
        hands[2].0 ^= swap;
        hands[3].0 ^= swap;
        let mut other = Game::start(hands, 3, turn);
        assert_eq!(g.declaration, Some(("Troel", 0, None)));
        assert_eq!(g.features(), other.features());
        for game in [&mut g, &mut other] {
            actions(game, &[52; 4]);
            assert_eq!(game.legal(), vec![51]);
            assert!(game.step(39).is_err());
        }
        assert_eq!(g.actor(), Some(3));
        assert_eq!(other.actor(), Some(2));
    }

    #[test]
    fn only_a_still_unjoined_asker_gets_the_final_choice() {
        for dealer in 0..4u8 {
            let left = (dealer + 1) % 4;
            for earlier_passes in 0..4 {
                let mut g = Game::start(suits(), dealer, Card::from_index(13 * dealer));
                for _ in 0..earlier_passes {
                    g.step(52).unwrap();
                }
                let asker = (left + earlier_passes) % 4;
                assert_eq!(g.actor(), Some(asker));
                assert!(!g.legal().contains(&54));
                g.step(53).unwrap();
                for offset in 1..4 {
                    let partner = (asker + offset) % 4;
                    assert_eq!(g.actor(), Some(partner));
                    assert_eq!(g.phase, Phase::Auction);
                    assert!(g.legal().contains(&54));
                    assert!(g.legal().contains(&55));
                    assert!(g.step(ACCEPT).is_err());
                    assert!(g.step(DECLINE).is_err());

                    // Try joining at every eligible seat, including the last.
                    let mut joined = g.clone();
                    joined.step(54).unwrap();
                    for _ in (offset + 1)..4 {
                        assert_eq!(joined.phase, Phase::Auction);
                        assert!(!joined.legal().contains(&54));
                        joined.step(52).unwrap();
                    }
                    assert_eq!(joined.phase, Phase::Play);
                    let spec = joined.spec.unwrap();
                    assert_eq!(spec.declarer, PlayerId(asker));
                    assert_eq!(spec.partner, Some(PlayerId(partner)));
                    assert_eq!(spec.target, 8);
                    assert_eq!(joined.actor(), Some(left));
                    g.step(52).unwrap();
                }
                assert_eq!(g.actor(), Some(asker));
                assert_eq!(g.legal(), [ACCEPT, DECLINE]);
                let features = g.features();
                assert_eq!(
                    features.iter().collect::<HashSet<_>>().len(),
                    features.len()
                );
                let mut declined = g.clone();
                declined.step(DECLINE).unwrap();
                assert_eq!(declined.scores().unwrap(), [0.; 4]);
                g.step(ACCEPT).unwrap();
                assert_eq!(g.phase, Phase::Play);
                assert_eq!(g.actor(), Some(left));
                assert_eq!(g.spec.unwrap().declarer, PlayerId(asker));
                assert_eq!(g.spec.unwrap().target, 5);
            }
        }
    }

    #[test]
    fn opening_passer_can_join_then_raise_when_overbid() {
        let mut g = table();
        // 0 passes, 1 passes, 2 asks, 3 passes, 0 joins and 1 bids Piccolo.
        actions(&mut g, &[52, 52, 53, 52, 54, 55, 52, 52]);
        assert_eq!(g.actor(), Some(0));
        assert!(g.legal().contains(&60)); // Abondance 10 in hearts
        actions(&mut g, &[60, 52, 52, 52]);
        assert_eq!(g.contract(), "Abondance 10");
        assert_eq!(g.spec.unwrap().declarer, PlayerId(0));
    }

    #[test]
    fn an_overcall_reopens_bidding_without_offering_vraag_alone() {
        let mut g = table();
        actions(&mut g, &[53, 54, 55, 52]);
        for seat in [0, 1] {
            assert_eq!(g.actor(), Some(seat));
            assert_eq!(g.phase, Phase::Auction);
            assert!(!g.legal().contains(&54));
            assert!(g.step(ACCEPT).is_err());
            g.step(52).unwrap();
        }
        assert_eq!(g.phase, Phase::Play);
        assert_eq!(g.contract(), "Piccolo");
    }

    #[test]
    fn join_stays_legal_and_both_partners_receive_the_payout() {
        let mut g = table();
        g.step(53).unwrap();
        assert!(g.legal().contains(&54));
        actions(&mut g, &[54, 52, 52]);
        assert_eq!(g.contract(), "Vraag + meegaan");
        assert_eq!(g.spec.unwrap().partner, Some(PlayerId(1)));
        while let Some(&c) = g.legal().first() {
            g.step(c).unwrap();
        }
        assert_eq!(g.scores().unwrap(), [-20., -20., 20., 20.]);
    }

    #[test]
    fn unjoined_vraag_and_early_solo_failure() {
        let mut g = table();
        actions(&mut g, &[53, 52, 52, 52]);
        assert_eq!(g.phase, Phase::Alone);
        let mut declined = g.clone();
        declined.step(DECLINE).unwrap();
        assert_eq!(declined.scores().unwrap(), [0.; 4]);
        g.step(ACCEPT).unwrap();
        while let Some(&c) = g.legal().first() {
            g.step(c).unwrap();
        }
        assert_eq!(g.records.len(), 52);
        assert_eq!(g.scores().unwrap(), [-36., 12., 12., 12.]);
        let mut solo = table();
        actions(&mut solo, &[79, 0, 13, 26, 39]);
        assert_eq!(solo.actor(), None);
        assert_eq!(solo.scores().unwrap(), [-90., 30., 30., 30.]);
    }

    #[test]
    fn exposure_refusal_and_swap_fix_only_public_cards() {
        let mut g = table();
        actions(&mut g, &[52, 73, 73, 52, 52]);
        assert_eq!(g.public[1..3], g.hands[1..3]);
        assert_eq!(g.public[0].len(), 0);
        let mut g = table();
        actions(&mut g, &[52, 72, 52, 72, 52]);
        assert_eq!(g.phase, Phase::Exchange);
        let mut refused = g.clone();
        refused.step(13).unwrap();
        assert_eq!(refused.hands, g.hands);
        assert_eq!(refused.refused, vec![(Card::from_index(13), 1)]);
        assert!(refused.public[1].contains(Card::from_index(13)));
        g.step(26).unwrap();
        let sampled = g.sample(&mut StdRng::seed_from_u64(17)).unwrap();
        assert!(sampled.hands[2].contains(Card::from_index(39)));
        assert!(sampled.hands[3].contains(Card::from_index(26)));
    }

    #[test]
    fn a_later_exchange_keeps_prior_refusals_public() {
        let mut g = table();
        actions(&mut g, &[52, 72, 52, 72, 52]);
        let refused = Card::parse("C2").unwrap();
        let accepted = Card::parse("C3").unwrap();
        g.request(refused, true).unwrap();
        g.phase = Phase::Exchange; // A human dealer asks again.
        g.request(accepted, false).unwrap();
        assert_eq!(g.refused, [(refused, 1)]);
        assert_eq!(g.public[1].len(), 2);
        assert!(g.public[1].contains(refused));
        assert!(g.public[1].contains(g.auction.turned));
        assert!(g.public[3].contains(accepted));
        let mut original = g.hands;
        g.exchange.unwrap().restore(&mut original).unwrap();
        assert_eq!(original, suits());
        for seed in 0..8 {
            let sampled = g.sample(&mut StdRng::seed_from_u64(seed)).unwrap();
            assert!(sampled.hands[1].contains(refused));
        }
    }

    #[test]
    fn table_and_search_track_the_same_public_facts_after_each_play() {
        for auction in [
            &[52, 73, 73, 52, 52][..], // Two exposed declarers.
            &[52, 72, 52, 72, 52, 13], // C2 refused.
            &[52, 72, 52, 72, 52, 0],  // H2 swapped for S2.
            &[52, 72, 52, 72, 52, KEEP],
        ] {
            let mut g = table();
            actions(&mut g, auction);
            let start = g.clone();
            let mut evidence = crate::table::baseline::evidence(&start);
            let mut pos = start.position();
            while let Some(actor) = g.actor() {
                assert_eq!(actor, pos.next);
                let id = g.legal()[0];
                let card = Card::from_index(id as u8);
                evidence.record(pos, card);
                pos.play(card);
                g.step(id).unwrap();
                assert_eq!(g.won, pos.won);
                assert_eq!(evidence.voids, g.voids);
                assert_eq!(evidence.public, g.public);
                assert_eq!(evidence.played, g.played);
                // The dealer follows the first heart only when holding
                // the exchanged H2, then shows void on the next trick.
                if g.records.len() == 4 {
                    assert_eq!(g.voids, [0, 1, 1, u8::from(g.exchange.is_none())]);
                }
                if g.records.len() == 8 {
                    assert_eq!(g.voids, [0, 1, 1, 1]);
                }
                for p in 0..4 {
                    assert_eq!(g.public[p].0, start.public[p].0 & g.hands[p].0);
                    assert_eq!(g.played[p].0, start.hands[p].0 & !g.hands[p].0);
                }
            }
            assert_eq!(g.records.len(), 52);
            // After the swap, seat 0 leads S2 on trick 13. Both middle
            // seats now show a second void in spades.
            let middle = if g.exchange.is_some() { 0b1001 } else { 1 };
            assert_eq!(g.voids, [0, middle, middle, 1]);
        }
    }
}
