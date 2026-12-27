use super::{Card, Hand, PlayerId, Rank, Suit};
use rand::{rngs::StdRng, seq::SliceRandom, Rng};
use std::collections::HashMap;

// Exact constrained deal sampling.  For each suit, enumerate how many cards go
// to each seat.  A dynamic program weights each allocation by its multinomial
// number of distinct-card assignments, so every valid deal has equal mass.
// This replaces heuristic backtracking + finite MCMC burn-in.
fn multinomial4(n: u8, x: [u8; 4]) -> u128 {
    fn fact(n: u8) -> u128 {
        (1..=n as u128).product()
    }
    fact(n) / (fact(x[0]) * fact(x[1]) * fact(x[2]) * fact(x[3]))
}

fn suit_allocations(n: u8, caps: [u8; 4], voids: [u8; 4], suit: u8) -> Vec<[u8; 4]> {
    let mut out = Vec::new();
    for a in 0..=n.min(caps[0]) {
        if voids[0] & (1 << suit) != 0 && a > 0 {
            continue;
        }
        for b in 0..=n.saturating_sub(a).min(caps[1]) {
            if voids[1] & (1 << suit) != 0 && b > 0 {
                continue;
            }
            for c in 0..=n.saturating_sub(a + b).min(caps[2]) {
                if voids[2] & (1 << suit) != 0 && c > 0 {
                    continue;
                }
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
    suit: usize,
    caps: [u8; 4],
    counts: [u8; 4],
    voids: [u8; 4],
    memo: &mut HashMap<(usize, [u8; 4]), u128>,
) -> Result<u128, String> {
    if suit == 4 {
        return Ok(if caps == [0; 4] { 1 } else { 0 });
    }
    if let Some(v) = memo.get(&(suit, caps)) {
        return Ok(*v);
    }
    let mut total = 0u128;
    for alloc in suit_allocations(counts[suit], caps, voids, suit as u8) {
        let next = [
            caps[0] - alloc[0],
            caps[1] - alloc[1],
            caps[2] - alloc[2],
            caps[3] - alloc[3],
        ];
        let suffix = count_exact_completions(suit + 1, next, counts, voids, memo)?;
        let weight = multinomial4(counts[suit], alloc)
            .checked_mul(suffix)
            .ok_or("exact deal-count overflow")?;
        total = total
            .checked_add(weight)
            .ok_or("exact deal-count overflow")?;
    }
    memo.insert((suit, caps), total);
    Ok(total)
}

fn sample_exact_assignment(
    assigned: &mut [Hand; 4],
    unseen: &[Card],
    needs: [u8; 4],
    voids: [u8; 4],
    rng: &mut StdRng,
) -> Result<bool, String> {
    let mut by_suit: [Vec<Card>; 4] = std::array::from_fn(|_| Vec::new());
    for card in unseen {
        by_suit[card.suit as usize].push(*card);
    }
    let counts = [
        by_suit[0].len() as u8,
        by_suit[1].len() as u8,
        by_suit[2].len() as u8,
        by_suit[3].len() as u8,
    ];
    let mut memo = HashMap::new();
    let total = count_exact_completions(0, needs, counts, voids, &mut memo)?;
    if total == 0 {
        return Ok(false);
    }
    let mut caps = needs;
    for suit in 0..4 {
        let options = suit_allocations(counts[suit], caps, voids, suit as u8);
        let mut weighted = Vec::with_capacity(options.len());
        let mut sum = 0u128;
        for alloc in options {
            let next = [
                caps[0] - alloc[0],
                caps[1] - alloc[1],
                caps[2] - alloc[2],
                caps[3] - alloc[3],
            ];
            let suffix = count_exact_completions(suit + 1, next, counts, voids, &mut memo)?;
            let w = multinomial4(counts[suit], alloc)
                .checked_mul(suffix)
                .ok_or("exact deal-count overflow")?;
            if w > 0 {
                sum = sum.checked_add(w).ok_or("exact deal-count overflow")?;
                weighted.push((alloc, w));
            }
        }
        if sum == 0 {
            return Ok(false);
        }
        let mut draw = rng.gen_range(0..sum);
        let mut chosen = None;
        for (alloc, weight) in weighted {
            if draw < weight {
                chosen = Some(alloc);
                break;
            }
            draw -= weight;
        }
        let alloc = chosen.ok_or("weighted exact-sampler selection failed")?;
        by_suit[suit].shuffle(rng);
        let mut offset = 0usize;
        for player in 0..4 {
            for card in by_suit[suit]
                .iter()
                .skip(offset)
                .take(usize::from(alloc[player]))
            {
                assigned[player].insert(*card)?;
            }
            offset += alloc[player] as usize;
        }
        caps = [
            caps[0] - alloc[0],
            caps[1] - alloc[1],
            caps[2] - alloc[2],
            caps[3] - alloc[3],
        ];
    }
    Ok(caps == [0; 4])
}

/// Each possible forced card defines a disjoint set of completions. Weight
/// those sets by cardinality before sampling so the public declaration never
/// requires a potentially unbounded search for a rare deal.
struct Branch {
    fixed: [Hand; 4],
    unseen: Vec<Card>,
    needs: [u8; 4],
    weight: u128,
}

/// Sampling sees the hands used during play. Auction evidence and the
/// declaration round refer to the hands held before the exchange.
#[derive(Clone, Copy, Debug)]
pub(super) struct Exchange {
    pub dealer: PlayerId,
    pub owner: PlayerId,
    pub turned: Card,
    pub requested: Card,
}

impl Exchange {
    pub(super) fn restore(self, hands: &mut [Hand; 4]) -> Result<(), String> {
        let d = self.dealer.0 as usize;
        let p = self.owner.0 as usize;
        if !hands[d].remove(self.requested) || !hands[p].remove(self.turned) {
            return Err("exchange conflicts with recorded ownership".into());
        }
        hands[d].insert(self.turned)?;
        hands[p].insert(self.requested)?;
        Ok(())
    }
}

pub(super) struct DealSampler {
    branches: Vec<Branch>,
    voids: [u8; 4],
    total: u128,
}

impl DealSampler {
    pub(super) fn new(
        known: [Hand; 4],
        records: &[(u8, Card)],
        voids: [u8; 4],
        declaration: Option<(&str, u8, Option<u8>)>,
        opening: Option<Card>,
        declarations_complete: bool,
    ) -> Result<Self, String> {
        Self::with_exchange(
            known,
            records,
            voids,
            declaration,
            opening,
            declarations_complete,
            None,
        )
    }

    pub(super) fn with_exchange(
        known: [Hand; 4],
        records: &[(u8, Card)],
        mut voids: [u8; 4],
        declaration: Option<(&str, u8, Option<u8>)>,
        opening: Option<Card>,
        declarations_complete: bool,
        exchange: Option<Exchange>,
    ) -> Result<Self, String> {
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
        let mut seen = 0;
        for i in 0..4 {
            voids[i] |= inferred[i];
            for h in [known[i], played[i]] {
                if seen & h.0 != 0 {
                    return Err("duplicate known or played card".into());
                }
                seen |= h.0;
            }
            if known[i].len() + played[i].len() > 13 {
                return Err(format!("too many cards for seat {i}"));
            }
            if known[i]
                .cards()
                .any(|c| voids[i] & (1 << c.suit as u8) != 0)
            {
                return Err(format!(
                    "known hand for seat {i} contradicts its recorded void suit"
                ));
            }
        }
        let mut sampler = Self {
            branches: Vec::new(),
            voids,
            total: 0,
        };
        if let Some(swap) = exchange {
            if declaration.is_some() {
                return Err("Troel/Troela precludes a closed Miserie exchange".into());
            }
            let mut original = std::array::from_fn(|p| Hand(known[p].0 | played[p].0));
            swap.restore(&mut original)?;
            let mut limits = [2; 4];
            let extra = u8::from(swap.requested.rank == Rank::Ace);
            let given = u8::from(swap.turned.rank == Rank::Ace);
            limits[swap.dealer.0 as usize] = 2 + extra - given;
            limits[swap.owner.0 as usize] = 2 + given - extra;
            sampler.assign_aces(known, played, 0, limits)?;
        } else if let Some((kind, declarer, partner)) = declaration {
            let d = PlayerId::try_from(declarer)?.0 as usize;
            let partner = partner
                .map(PlayerId::try_from)
                .transpose()?
                .map(|p| p.0 as usize);
            if partner == Some(d) {
                return Err("declarer cannot be their own partner".into());
            }
            let aces =
                std::array::from_fn::<_, 4, _>(|i| Card::new(Suit::from_index(i as u8), Rank::Ace));
            let candidates: Vec<Card> = match kind {
                "Troel" => aces.to_vec(),
                "Troela" => (0..12)
                    .map(|r| Card::new(Suit::Hearts, Rank::from_index(r)))
                    .collect(),
                _ => return Err("expected Troel or Troela declaration".into()),
            };
            // Before the opening, every other player can own the identifying
            // card. Count these disjoint cases instead of choosing a partner
            // uniformly, which would bias partially known hands.
            for p in (0..4).filter(|p| *p != d && partner.map_or(true, |seat| seat == *p)) {
                for &forced in &candidates {
                    if opening.is_some_and(|c| c != forced) {
                        continue;
                    }
                    let mut fixed = known;
                    let mut require = |seat: usize, card: Card| {
                        if played[seat].contains(card) || fixed[seat].contains(card) {
                            return true;
                        }
                        if seen & (1u64 << card.index()) != 0
                            || voids[seat] & (1 << card.suit as u8) != 0
                        {
                            return false;
                        }
                        fixed[seat].insert(card).is_ok()
                    };
                    if !require(p, forced)
                        || !aces
                            .into_iter()
                            .filter(|c| *c != forced)
                            .all(|c| require(d, c))
                    {
                        continue;
                    }
                    if kind == "Troela"
                        && !(forced.rank as u8 + 1..12)
                            .all(|r| require(d, Card::new(Suit::Hearts, Rank::from_index(r))))
                    {
                        continue;
                    }
                    sampler.add(fixed, played)?;
                }
            }
        } else if declarations_complete {
            sampler.assign_aces(known, played, 0, [2; 4])?;
        } else {
            sampler.add(known, played)?;
        }
        if sampler.total == 0 {
            return Err("no hidden deals satisfy known cards, voids and declaration".into());
        }
        Ok(sampler)
    }

    // A completed negative declaration round limits every original hand to two aces.
    fn assign_aces(
        &mut self,
        fixed: [Hand; 4],
        played: [Hand; 4],
        suit: u8,
        limits: [u8; 4],
    ) -> Result<(), String> {
        let aces = |p: usize| {
            fixed[p]
                .cards()
                .chain(played[p].cards())
                .filter(|c| c.rank == Rank::Ace)
                .count()
        };
        if (0..4).any(|p| aces(p) > limits[p] as usize) {
            return Ok(());
        }
        if suit == 4 {
            return self.add(fixed, played);
        }
        let ace = Card::new(Suit::from_index(suit), Rank::Ace);
        if (0..4).any(|p| fixed[p].contains(ace) || played[p].contains(ace)) {
            return self.assign_aces(fixed, played, suit + 1, limits);
        }
        for p in 0..4 {
            if fixed[p].len() + played[p].len() < 13
                && self.voids[p] & (1 << suit) == 0
                && aces(p) < limits[p] as usize
            {
                let mut next = fixed;
                next[p].insert(ace)?;
                self.assign_aces(next, played, suit + 1, limits)?;
            }
        }
        Ok(())
    }

    fn add(&mut self, fixed: [Hand; 4], played: [Hand; 4]) -> Result<(), String> {
        let mut used = 0;
        let mut needs = [0u8; 4];
        for i in 0..4 {
            let count = fixed[i].len() + played[i].len();
            if count > 13 {
                return Ok(());
            }
            needs[i] = 13 - count as u8;
            used |= fixed[i].0 | played[i].0;
        }
        let unseen: Vec<_> = (0..52)
            .filter(|i| used & (1u64 << i) == 0)
            .map(Card::from_index)
            .collect();
        let mut counts = [0u8; 4];
        for c in &unseen {
            counts[c.suit as usize] += 1;
        }
        let weight = if self.voids == [0; 4] {
            // Multiply binomial coefficients incrementally. 52! alone overflows u128.
            let mut used = 0u128;
            let mut ways = 1u128;
            for n in needs {
                for k in 1..=u128::from(n) {
                    used += 1;
                    ways = ways * used / k;
                }
            }
            ways
        } else {
            count_exact_completions(0, needs, counts, self.voids, &mut HashMap::new())?
        };
        if weight > 0 {
            self.total = self
                .total
                .checked_add(weight)
                .ok_or("deal count overflow")?;
            self.branches.push(Branch {
                fixed,
                unseen,
                needs,
                weight,
            });
        }
        Ok(())
    }

    pub(super) fn draw(&self, rng: &mut StdRng) -> Result<[Hand; 4], String> {
        let mut draw = rng.gen_range(0..self.total);
        for b in &self.branches {
            if draw >= b.weight {
                draw -= b.weight;
                continue;
            }
            let mut hands = b.fixed;
            if self.voids == [0; 4] {
                let mut deck = b.unseen.clone();
                deck.shuffle(rng);
                let mut cards = deck.into_iter();
                for (hand, count) in hands.iter_mut().zip(b.needs) {
                    for card in cards.by_ref().take(count as usize) {
                        hand.insert(card)?;
                    }
                }
            } else if !sample_exact_assignment(&mut hands, &b.unseen, b.needs, self.voids, rng)? {
                return Err("no completion for a positive-weight allocation".into());
            }
            return Ok(hands);
        }
        Err("no allocation selected".into())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use rand::SeedableRng;

    #[test]
    fn a_swap_can_create_but_cannot_conceal_a_three_ace_hand() {
        let swap = Exchange {
            dealer: PlayerId(0),
            owner: PlayerId(1),
            turned: Card::parse("HA").unwrap(),
            requested: Card::parse("H2").unwrap(),
        };
        let mut fixed = [Hand::default(); 4];
        fixed[0].insert(swap.requested).unwrap();
        fixed[1].insert(swap.turned).unwrap();
        let extra = [Card::parse("CA").unwrap(), Card::parse("DA").unwrap()];
        let mut concealed = fixed;
        for ace in extra {
            fixed[1].insert(ace).unwrap();
            concealed[0].insert(ace).unwrap();
        }
        let sampler =
            DealSampler::with_exchange(fixed, &[], [0; 4], None, None, true, Some(swap)).unwrap();
        let mut rng = StdRng::seed_from_u64(17);
        for _ in 0..10 {
            let mut original = sampler.draw(&mut rng).unwrap();
            assert_eq!(
                original[1].cards().filter(|c| c.rank == Rank::Ace).count(),
                3
            );
            swap.restore(&mut original).unwrap();
            assert!(original
                .iter()
                .all(|h| h.cards().filter(|c| c.rank == Rank::Ace).count() <= 2));
        }
        assert!(
            DealSampler::with_exchange(concealed, &[], [0; 4], None, None, true, Some(swap))
                .is_err()
        );
    }

    #[test]
    fn no_declaration_limits_aces_in_original_hands() {
        let mut known = [Hand::default(); 4];
        let records = [(0, Card::parse("CA").unwrap())];
        let sampler = DealSampler::new(known, &records, [0; 4], None, None, true).unwrap();
        let mut rng = StdRng::seed_from_u64(7);
        for _ in 0..50 {
            let mut deal = sampler.draw(&mut rng).unwrap();
            deal[0].insert(records[0].1).unwrap();
            assert!(deal
                .iter()
                .all(|h| h.cards().filter(|c| c.rank == Rank::Ace).count() <= 2));
        }
        for card in ["HA", "DA"] {
            known[0].insert(Card::parse(card).unwrap()).unwrap();
        }
        assert!(DealSampler::new(known, &records, [0; 4], None, None, true).is_err());
    }

    #[test]
    fn constrained_sampler_respects_voids_and_hand_sizes() {
        let mut known = [Hand::default(); 4];
        for rank in 0..13u8 {
            known[0]
                .insert(Card::new(Suit::Hearts, Rank::from_index(rank)))
                .unwrap();
        }
        let mut voids = [0u8; 4];
        voids[1] = 1 << (Suit::Hearts as u8);
        let mut rng = StdRng::seed_from_u64(42);
        let deal = DealSampler::new(known, &[], voids, None, None, false)
            .unwrap()
            .draw(&mut rng)
            .unwrap();
        assert!(deal.iter().all(|h| h.len() == 13));
        assert!(deal[1].cards().all(|c| c.suit != Suit::Hearts));
        let mut seen = 0u64;
        for h in deal {
            assert_eq!(seen & h.0, 0);
            seen |= h.0;
        }
        assert_eq!(seen.count_ones(), 52);
    }

    #[test]
    fn exact_sampler_preserves_capacities_voids_and_card_partition() {
        let mut known = [Hand::default(); 4];
        for rank in 0..13u8 {
            known[0]
                .insert(Card::new(Suit::Hearts, Rank::from_index(rank)))
                .unwrap();
        }
        let mut voids = [0u8; 4];
        voids[1] = 1 << (Suit::Hearts as u8);
        let unseen: Vec<Card> = (0..52u8)
            .map(Card::from_index)
            .filter(|c| !known[0].contains(*c))
            .collect();
        let mut rng = StdRng::seed_from_u64(20261227);
        for _ in 0..20 {
            let mut hands = known;
            assert!(
                sample_exact_assignment(&mut hands, &unseen, [0, 13, 13, 13], voids, &mut rng)
                    .unwrap()
            );
            assert!(hands.iter().all(|h| h.len() == 13));
            assert!(hands[1].cards().all(|c| c.suit != Suit::Hearts));
            let mut mask = 0u64;
            for h in hands {
                assert_eq!(mask & h.0, 0);
                mask |= h.0;
            }
            assert_eq!(mask.count_ones(), 52);
        }
    }

    #[test]
    fn voids_only_constrain_subsequent_plays() {
        let mut records: Vec<_> = ["HA", "H2", "H3", "H4", "HK", "D2", "H5", "H6"]
            .iter()
            .enumerate()
            .map(|(i, c)| ((i % 4) as u8, Card::parse(c).unwrap()))
            .collect();
        let mut known = [Hand::default(); 4];
        for i in [5, 6, 7, 8, 9, 10, 27, 28, 29, 30, 31] {
            known[0].insert(Card::from_index(i)).unwrap();
        }
        let sampler = DealSampler::new(known, &records, [0, 1, 0, 0], None, None, false).unwrap();
        let deal = sampler.draw(&mut StdRng::seed_from_u64(33)).unwrap();
        assert!(deal[1].cards().all(|c| c.suit != Suit::Hearts));
        records.extend([
            (0, Card::parse("H7").unwrap()),
            (1, Card::parse("HQ").unwrap()),
        ]);
        assert!(
            DealSampler::new([Hand::default(); 4], &records, [0; 4], None, None, false).is_err()
        );
    }

    #[test]
    fn troela_conditions_on_played_and_remaining_hearts() {
        let opening = Card::parse("HQ").unwrap();
        let mut known = [Hand::default(); 4];
        for i in 13..25 {
            known[1].insert(Card::from_index(i)).unwrap();
        }
        let records = [(1, opening), (2, Card::parse("D2").unwrap())];
        let sampler = DealSampler::new(
            known,
            &records,
            [0; 4],
            Some(("Troela", 0, Some(1))),
            Some(opening),
            true,
        )
        .unwrap();
        let mut rng = StdRng::seed_from_u64(8);
        for _ in 0..4 {
            let mut original = sampler.draw(&mut rng).unwrap();
            for (p, c) in records {
                original[p as usize].insert(c).unwrap();
            }
            assert!(original[0].contains(Card::parse("HK").unwrap()));
            assert_eq!(
                super::super::troel_forced_card(&original, "Troela", 0, 1),
                Some(opening)
            );
        }
        known[2].insert(Card::parse("HK").unwrap()).unwrap();
        assert!(DealSampler::new(
            known,
            &records,
            [0; 4],
            Some(("Troela", 0, Some(1))),
            Some(opening),
            true
        )
        .is_err());
    }

    #[test]
    fn legitimate_troel_deals_force_the_ace() {
        let mut known = [Hand::default(); 4];
        for i in 13..26 {
            known[1].insert(Card::from_index(i)).unwrap();
        }
        let sampler =
            DealSampler::new(known, &[], [0; 4], Some(("Troel", 0, Some(1))), None, true).unwrap();
        assert_eq!(sampler.branches.len(), 1);
        let hands = sampler.draw(&mut StdRng::seed_from_u64(17)).unwrap();
        let deal = super::super::Deal::new(hands).unwrap();
        let won = super::super::simulate(
            deal,
            PlayerId(1),
            Some(Suit::Clubs),
            PlayerId(0),
            Some(PlayerId(1)),
            "Troel",
            None,
        )
        .unwrap();
        assert_eq!(won, [0, 13, 0, 0]);
        let wrong = super::super::candidate_to_end(
            hands,
            Card::parse("C2").unwrap(),
            PlayerId(1),
            super::super::Trick::default(),
            [0; 4],
            Some(Suit::Clubs),
            PlayerId(0),
            Some(PlayerId(1)),
            super::super::ContractKind::Troel,
            [false; 4],
        );
        assert!(wrong.is_err());
    }
}
