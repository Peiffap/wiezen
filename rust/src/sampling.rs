use super::{Card, Hand, PlayerId, Rank, Suit};
use crate::seeded;
use rand::{rngs::StdRng, SeedableRng};
use std::collections::HashMap;

// Exact constrained deal sampling.  For each suit, enumerate how many cards go
// to each seat.  A dynamic program weights each allocation by its multinomial
// number of distinct-card assignments, so every valid deal has equal mass.
// A suit holds at most 13 cards, so its factorial fits in u64.
fn multinomial4(n: u8, x: [u8; 4]) -> u64 {
    const FACT: [u64; 14] = {
        let mut f = [1; 14];
        let mut i = 1;
        while i < f.len() {
            f[i] = f[i - 1] * i as u64;
            i += 1;
        }
        f
    };
    FACT[n as usize] / x.into_iter().map(|k| FACT[k as usize]).product::<u64>()
}

#[derive(Hash, PartialEq, Eq, Clone, Copy)]
struct State {
    suit: u8,
    caps: [u8; 4],
    // Branches can reserve different numbers of hearts for Troela.
    // Only the remaining suit counts affect this suffix.
    counts: [u8; 4],
}

impl State {
    fn after(mut self, take: [u8; 4]) -> Self {
        self.caps = std::array::from_fn(|i| self.caps[i] - take[i]);
        self.counts[self.suit as usize] = 0;
        self.suit += 1;
        self
    }
}

struct Split {
    end: u128,
    ways: u64,
    take: [u8; 4],
}

// One plan per public position. Voids stay constant across all its branches.
// Keep the original allocation order so even indexed and stratified samples
// map the same ticket to the same cards.
struct Plan {
    voids: [u8; 4],
    rows: HashMap<State, Box<[Split]>>,
}

impl Plan {
    fn new(voids: [u8; 4]) -> Self {
        Self {
            voids,
            rows: HashMap::new(),
        }
    }

    fn prepare(&mut self, state: State) -> Result<u128, String> {
        if state.suit == 4 {
            return Ok(u128::from(state.caps == [0; 4]));
        }
        if let Some(row) = self.rows.get(&state) {
            return Ok(row.last().map_or(0, |split| split.end));
        }
        let n = state.counts[state.suit as usize];
        let limits: [u8; 4] = std::array::from_fn(|p| {
            if self.voids[p] & (1 << state.suit) == 0 {
                state.caps[p]
            } else {
                0
            }
        });
        let mut row = Vec::new();
        let mut end = 0u128;
        for a in 0..=n.min(limits[0]) {
            for b in 0..=(n - a).min(limits[1]) {
                let left = n - a - b;
                for c in left.saturating_sub(limits[3])..=left.min(limits[2]) {
                    let take = [a, b, c, left - c];
                    let suffix = self.prepare(state.after(take))?;
                    if suffix == 0 {
                        continue;
                    }
                    let ways = multinomial4(n, take);
                    end = suffix
                        .checked_mul(u128::from(ways))
                        .and_then(|w| end.checked_add(w))
                        .ok_or("exact deal-count overflow")?;
                    row.push(Split { end, ways, take });
                }
            }
        }
        self.rows.insert(state, row.into_boxed_slice());
        Ok(end)
    }
}

/// Assign one distinct hand partition by its index. With n cards left, a
/// seat needing k cards owns the next card in exactly k/n of completions.
/// Ignore order within each hand. The largest product is below 52 * 4^52.
fn unrank(
    hands: &mut [Hand; 4],
    cards: &[Card],
    mut needs: [u8; 4],
    mut ways: u128,
    mut index: u128,
) -> Result<(), String> {
    if index >= ways {
        return Err("deal index out of range".into());
    }
    for (n, &card) in cards.iter().enumerate().rev() {
        for seat in 0..4 {
            let count = ways * u128::from(needs[seat]) / (n as u128 + 1);
            if index < count {
                hands[seat].insert(card)?;
                needs[seat] -= 1;
                ways = count;
                break;
            }
            index -= count;
        }
    }
    debug_assert_eq!(needs, [0; 4]);
    Ok(())
}

/// Each block uses one draw per equal probability interval. Reversing
/// bits interleaves halves, quarters, etc. XOR with a fresh random byte
/// makes each slot marginally uniform even for an incomplete block.
/// The integer formula also splits deals that straddle a boundary.
fn stratified_ticket(total: u128, index: u8, shift: u8, jitter: u128) -> u128 {
    (u128::from(index.reverse_bits() ^ shift) * total + jitter) / 256
}

fn shuffle_into(
    hands: &mut [Hand; 4],
    cards: &[Card],
    take: [u8; 4],
    rng: &mut StdRng,
) -> Result<(), String> {
    let mut buffer = [Card::from_index(0); 52];
    let deck = &mut buffer[..cards.len()];
    deck.copy_from_slice(cards);
    seeded::shuffle(deck, rng);
    let mut cards = deck.iter();
    for (hand, count) in hands.iter_mut().zip(take) {
        for &card in cards.by_ref().take(count as usize) {
            hand.insert(card)?;
        }
    }
    Ok(())
}

impl Plan {
    fn assign(
        &self,
        assigned: &mut [Hand; 4],
        branch: &Branch,
        rng: &mut StdRng,
        mut ticket: Option<u128>,
    ) -> Result<(), String> {
        let mut state = branch.state;
        // Branch cards are in index order, hence already grouped by suit.
        let mut deck = branch.unseen.as_slice();
        for n in state.counts {
            let (cards, rest) = deck.split_at(n as usize);
            deck = rest;
            let row = &self.rows[&state];
            let draw = ticket.unwrap_or_else(|| seeded::ticket128(rng, row.last().unwrap().end));
            let i = row.partition_point(|split| split.end <= draw);
            let split = &row[i];
            if let Some(rank) = &mut ticket {
                let local = if i == 0 { draw } else { draw - row[i - 1].end };
                let ways = u128::from(split.ways);
                unrank(assigned, cards, split.take, ways, local % ways)?;
                *rank = local / ways;
            } else {
                shuffle_into(assigned, cards, split.take, rng)?;
            }
            state = state.after(split.take);
        }
        debug_assert_eq!(state.caps, [0; 4]);
        Ok(())
    }
}

/// Each possible forced card defines a disjoint set of completions. Weight
/// those sets by cardinality before sampling so the public declaration never
/// requires a potentially unbounded search for a rare deal.
struct Branch {
    fixed: [Hand; 4],
    unseen: Vec<Card>,
    state: State,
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
    /// Translate the pre-exchange limit to the cards held during play.
    fn ace_limits(self) -> [u8; 4] {
        let mut limits = [2; 4];
        let extra = u8::from(self.requested.rank == Rank::Ace);
        let given = u8::from(self.turned.rank == Rank::Ace);
        limits[self.dealer.0 as usize] = 2 + extra - given;
        limits[self.owner.0 as usize] = 2 + given - extra;
        limits
    }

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

/// Enumerate disjoint holdings of the identifying card, including a partner
/// who is anonymous because the auction is open or Troel was overcalled.
fn declaration_branches(
    known: [Hand; 4],
    played: [Hand; 4],
    voids: [u8; 4],
    seen: u64,
    (kind, declarer, partner): (&str, u8, Option<u8>),
    opening: Option<Card>,
    mut add: impl FnMut([Hand; 4]) -> Result<(), String>,
) -> Result<(), String> {
    let d = PlayerId::try_from(declarer)?.0 as usize;
    let partner = partner
        .map(PlayerId::try_from)
        .transpose()?
        .map(|p| p.0 as usize);
    if partner == Some(d) {
        return Err("declarer cannot be their own partner".into());
    }
    let aces = std::array::from_fn::<_, 4, _>(|i| Card::new(Suit::from_index(i as u8), Rank::Ace));
    let candidates = match kind {
        "Troel" => 4,
        "Troela" => 12,
        _ => return Err("expected Troel or Troela declaration".into()),
    };
    // Before the opening, every other player can own the identifying
    // card. Count these disjoint cases instead of choosing a partner
    // uniformly, which would bias partially known hands.
    for p in (0..4).filter(|p| *p != d && partner.is_none_or(|seat| seat == *p)) {
        for index in 0..candidates {
            let forced = if kind == "Troel" {
                aces[index as usize]
            } else {
                Card::new(Suit::Hearts, Rank::from_index(index))
            };
            if opening.is_some_and(|c| c != forced) {
                continue;
            }
            let mut fixed = known;
            let mut require = |seat: usize, card: Card| {
                if played[seat].contains(card) || fixed[seat].contains(card) {
                    return true;
                }
                if seen & (1u64 << card.index()) != 0 || voids[seat] & (1 << card.suit as u8) != 0 {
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
            add(fixed)?;
        }
    }
    Ok(())
}

pub(super) struct DealSampler {
    plan: Plan,
    branches: Vec<Branch>,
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
        let played = crate::play_history(records, &mut voids)?;
        Self::from_history(
            known,
            played,
            voids,
            declaration,
            opening,
            declarations_complete,
            exchange,
        )
    }

    pub(super) fn from_history(
        known: [Hand; 4],
        played: [Hand; 4],
        voids: [u8; 4],
        declaration: Option<(&str, u8, Option<u8>)>,
        opening: Option<Card>,
        declarations_complete: bool,
        exchange: Option<Exchange>,
    ) -> Result<Self, String> {
        let mut seen = 0;
        for i in 0..4 {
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
            plan: Plan::new(voids),
            total: 0,
        };
        if let Some(swap) = exchange {
            if declaration.is_some() {
                return Err("Troel/Troela precludes a closed Miserie exchange".into());
            }
            let mut original = std::array::from_fn(|p| Hand(known[p].0 | played[p].0));
            swap.restore(&mut original)?;
            sampler.assign_aces(known, played, 0, swap.ace_limits())?;
        } else if let Some(declared) = declaration {
            declaration_branches(known, played, voids, seen, declared, opening, |fixed| {
                sampler.add(fixed, played)
            })?;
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
                && self.plan.voids[p] & (1 << suit) == 0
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
        let state = State {
            suit: 0,
            caps: needs,
            counts,
        };
        let weight = if self.plan.voids == [0; 4] {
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
            self.plan.prepare(state)?
        };
        if weight > 0 {
            self.total = self
                .total
                .checked_add(weight)
                .ok_or("deal count overflow")?;
            self.branches.push(Branch {
                fixed,
                unseen,
                state,
                weight,
            });
        }
        Ok(())
    }

    pub(super) fn draw(&self, rng: &mut StdRng) -> Result<[Hand; 4], String> {
        let draw = seeded::ticket128(rng, self.total);
        self.assign(draw, false, rng)
    }

    /// Enumerate all compatible deals, or none if the limit would truncate
    /// them. Indexed assignment consumes no randomness, including for voids.
    pub(super) fn enumerate(
        &self,
        limit: u128,
    ) -> Option<impl Iterator<Item = Result<[Hand; 4], String>> + '_> {
        if self.total > limit {
            return None;
        }
        let mut rng = StdRng::seed_from_u64(0);
        Some((0..self.total).map(move |i| self.assign(i, true, &mut rng)))
    }

    pub(super) fn stratified(
        &self,
        index: u8,
        shift: u8,
        rng: &mut StdRng,
    ) -> Result<[Hand; 4], String> {
        let rank = stratified_ticket(self.total, index, shift, seeded::ticket128(rng, self.total));
        self.assign(rank, true, rng)
    }

    fn assign(&self, mut draw: u128, indexed: bool, rng: &mut StdRng) -> Result<[Hand; 4], String> {
        for b in &self.branches {
            if draw >= b.weight {
                draw -= b.weight;
                continue;
            }
            let mut hands = b.fixed;
            if indexed && b.unseen.is_empty() {
                return Ok(hands);
            }
            if self.plan.voids != [0; 4] {
                self.plan
                    .assign(&mut hands, b, rng, indexed.then_some(draw))?;
            } else if indexed {
                unrank(&mut hands, &b.unseen, b.state.caps, b.weight, draw)?;
            } else {
                shuffle_into(&mut hands, &b.unseen, b.state.caps, rng)?;
            }
            return Ok(hands);
        }
        Err("no allocation selected".into())
    }
}

// An actor knows one complete hand. Even the unrestricted case has at most
// 3^39 assignments, so all private counts fit in u64.
fn choose(n: usize, k: usize) -> u64 {
    static CHOOSE: [[u64; 14]; 40] = {
        let mut table = [[0; 14]; 40];
        let mut n = 0;
        while n < 40 {
            table[n][0] = 1;
            let mut k = 1;
            while k <= n && k <= 13 {
                table[n][k] = table[n - 1][k - 1] + table[n - 1][k];
                k += 1;
            }
            n += 1;
        }
        table
    };
    CHOOSE[n][k]
}

/// Unrank a uniform subset of k cards directly from a bitset.
fn subset(mut cards: u64, mut k: usize, rng: &mut StdRng) -> u64 {
    let mut n = cards.count_ones() as usize;
    if k == 0 || k == n {
        return if k == 0 { 0 } else { cards };
    }
    let mut ticket = seeded::ticket64(rng, choose(n, k));
    let mut result = 0;
    while k > 0 && n > k {
        n -= 1;
        let ways = choose(n, k - 1);
        // A random ticket makes this branch hard to predict. Select both
        // updates from the same comparison, preserving the exact ticket order.
        let take = ticket < ways;
        result |= if take { cards.isolate_lowest_one() } else { 0 };
        ticket -= if take { 0 } else { ways };
        k -= usize::from(take);
        cards &= cards - 1;
    }
    if k == 0 {
        result
    } else {
        result | cards
    }
}

const NO_PRIVATE_DEAL: &str = "no private deal satisfies the public facts";

fn private_pool(fixed: [Hand; 4], played: [Hand; 4]) -> Option<(u64, [usize; 4])> {
    let mut unseen = (1u64 << 52) - 1;
    let mut needs = [0; 4];
    for i in 0..4 {
        let seen = fixed[i].0 | played[i].0;
        needs[i] = 13usize.checked_sub(seen.count_ones() as usize)?;
        unseen &= !seen;
    }
    Some((unseen, needs))
}

#[derive(Default)]
struct PrivateChoice {
    total: u64,
    fixed: [Hand; 4],
    // Unknown cards eligible for AB, AC, BC, or all three seats.
    groups: [u64; 4],
    counts: [usize; 4],
}

impl PrivateChoice {
    fn consider(
        &mut self,
        mut fixed: [Hand; 4],
        played: [Hand; 4],
        seats: [usize; 3],
        voids: [u8; 4],
        rng: &mut StdRng,
    ) {
        let Some((unseen, mut needs)) = private_pool(fixed, played) else {
            return;
        };
        let [a, b, c] = seats;
        let mut groups = [0; 4];
        if voids == [0; 4] {
            groups[3] = unseen;
        } else {
            for suit in 0..4 {
                let cards = unseen & (0x1fff << (suit * 13));
                if cards == 0 {
                    continue;
                }
                let allowed = |p: usize| u8::from(needs[p] > 0 && voids[p] & (1 << suit) == 0);
                match allowed(a) | allowed(b) << 1 | allowed(c) << 2 {
                    0 => return,
                    3 => groups[0] |= cards,
                    5 => groups[1] |= cards,
                    6 => groups[2] |= cards,
                    7 => groups[3] |= cards,
                    only => {
                        let p = seats[only.trailing_zeros() as usize];
                        let Some(n) = needs[p].checked_sub(cards.count_ones() as usize) else {
                            return;
                        };
                        fixed[p].0 |= cards;
                        needs[p] = n;
                    }
                }
            }
        }

        // A takes x from AB, y from AC and z from ABC. The leftovers in AB
        // and AC are forced. B then picks the rest from BC and remaining ABC.
        // Weighted reservoir selection also spans all Troel ownership cases.
        let [u, v, w, t] = groups.map(|g| g.count_ones() as usize);
        for x in u.saturating_sub(needs[b])..=u.min(needs[a]) {
            let left = needs[a] - x;
            let more = needs[b] - (u - x);
            for y in left.saturating_sub(t).max(v.saturating_sub(needs[c]))..=v.min(left) {
                let z = left - y;
                let ways = choose(u, x) * choose(v, y) * choose(t, z) * choose(w + t - z, more);
                if ways == 0 {
                    continue;
                }
                self.total += ways;
                if self.total == ways || seeded::ticket64(rng, self.total) < ways {
                    self.fixed = fixed;
                    self.groups = groups;
                    self.counts = [x, y, z, more];
                }
            }
        }
    }

    fn draw(self, seats: [usize; 3], rng: &mut StdRng) -> Result<[Hand; 4], String> {
        if self.total == 0 {
            return Err(NO_PRIVATE_DEAL.into());
        }
        Ok(draw_partition(
            self.fixed,
            seats,
            self.groups,
            self.counts,
            rng,
        ))
    }
}

#[inline]
fn draw_partition(
    mut hands: [Hand; 4],
    [a, b, c]: [usize; 3],
    [ab, ac, bc, all]: [u64; 4],
    [x, y, z, more]: [usize; 4],
    rng: &mut StdRng,
) -> [Hand; 4] {
    let take = subset(ab, x, rng) | subset(ac, y, rng) | subset(all, z, rng);
    let pool = (bc | all) & !take;
    let second = subset(pool, more, rng);
    hands[a].0 |= take;
    hands[b].0 |= (ab & !take) | second;
    hands[c].0 |= (ac & !take) | (pool & !second);
    hands
}

/// One actor's information set inside a rollout. The caller supplies only
/// that actor's hand and public observations, including the incomplete trick.
#[allow(clippy::too_many_arguments)]
pub(super) fn private_draw(
    public: [Hand; 4],
    played: [Hand; 4],
    voids: [u8; 4],
    declaration: Option<(&str, u8, Option<u8>)>,
    opening: Option<Card>,
    declarations_complete: bool,
    exchange: Option<Exchange>,
    rng: &mut StdRng,
) -> Result<[Hand; 4], String> {
    let known = (0..4)
        .find(|&p| public[p].len() + played[p].len() == 13)
        .ok_or("a private draw needs the acting hand")?;
    let seats = std::array::from_fn(|offset| (known + 1 + offset) % 4);
    if let Some(declared) = declaration {
        let seen = public.iter().chain(&played).fold(0, |mask, h| mask | h.0);
        let mut choice = PrivateChoice::default();
        declaration_branches(public, played, voids, seen, declared, opening, |fixed| {
            choice.consider(fixed, played, seats, voids, rng);
            Ok(())
        })?;
        return choice.draw(seats, rng);
    }

    // Without a declaration or voids all unseen cards share one pool.
    // Its only split takes no reservoir ticket. Reuse the counts on retries.
    let single = if voids == [0; 4] {
        let (unseen, needs) = private_pool(public, played).ok_or(NO_PRIVATE_DEAL)?;
        let [a, b, _] = seats;
        Some((unseen, [0, 0, needs[a], needs[b]]))
    } else {
        None
    };

    // Most ordinary deals satisfy the negative ace declarations immediately.
    // Bound rejection, then use the exact ace partition for rare positions.
    const ACES: u64 = (1 << 12) | (1 << 25) | (1 << 38) | (1 << 51);
    let limits = exchange.map_or([2; 4], Exchange::ace_limits);
    for _ in 0..8 {
        let hands = if let Some((unseen, counts)) = single {
            draw_partition(public, seats, [0, 0, 0, unseen], counts, rng)
        } else {
            let mut choice = PrivateChoice::default();
            choice.consider(public, played, seats, voids, rng);
            choice.draw(seats, rng)?
        };
        if (!declarations_complete && exchange.is_none())
            || (0..4)
                .all(|p| ((hands[p].0 | played[p].0) & ACES).count_ones() <= u32::from(limits[p]))
        {
            return Ok(hands);
        }
    }
    let mut sampler = DealSampler {
        branches: Vec::new(),
        plan: Plan::new(voids),
        total: 0,
    };
    sampler.assign_aces(public, played, 0, limits)?;
    if sampler.total == 0 {
        return Err("no private deal satisfies the ace declarations".into());
    }
    sampler.draw(rng)
}

#[cfg(test)]
mod tests {
    use super::*;
    use rand::{RngExt, SeedableRng};

    // Include the next RNG word to detect even a change in unused tickets.
    // The fingerprint covers whole, ordered hands, not just suit lengths.
    #[test]
    fn constrained_sampling_streams() {
        let known = [Hand((0xfff << 39) | (1 << 26)), Hand(0), Hand(0), Hand(0)];
        let mut rng = StdRng::seed_from_u64(0xdc40_0000_0000_0001);
        let mut fingerprints = Vec::new();
        for declaration in [
            None,
            Some(("Troel", 1, None)),
            Some(("Troela", 1, None)),
            Some(("Troela", 1, Some(2))),
        ] {
            let opening =
                declaration.and_then(|(_, _, partner)| partner.map(|_| Card::parse("HK").unwrap()));
            for voids in [[0; 4], [0, 0, 2, 0], [0, 0, 2, 4]] {
                let sampler =
                    DealSampler::new(known, &[], voids, declaration, opening, true).unwrap();
                let rows = sampler.plan.rows.len();
                let splits = sampler.plan.rows.values().map(|r| r.len()).sum::<usize>();
                let roots = sampler
                    .branches
                    .iter()
                    .map(|b| b.state)
                    .collect::<std::collections::HashSet<_>>()
                    .len();
                assert_eq!(rows == 0, voids == [0; 4]);
                if declaration.is_none() && voids != [0; 4] {
                    assert!(roots < sampler.branches.len());
                }
                let branches = sampler.branches.len();
                let bytes = splits * std::mem::size_of::<Split>();
                println!(
                    "declaration={declaration:?} voids={voids:?} branches={branches} \
                    roots={roots} rows={rows} splits={splits} split_bytes={bytes} draws=32"
                );
                let mut digest = sampler.total;
                for i in 0..16 {
                    for hands in [
                        sampler.draw(&mut rng).unwrap(),
                        sampler.stratified(i, 57, &mut rng).unwrap(),
                    ] {
                        assert_eq!(hands[0], known[0]);
                        for (h, mask) in hands.into_iter().zip(voids) {
                            assert_eq!(h.len(), 13);
                            assert!(h.cards().all(|c| mask & (1 << c.suit as u8) == 0));
                            digest = (digest ^ u128::from(h.0))
                                .rotate_left(29)
                                .wrapping_mul(0x100000001b3);
                        }
                    }
                }
                fingerprints.push(digest ^ u128::from(rng.random::<u64>()));
            }
        }
        // Frozen on 73afc04 before reusing suit tables.
        assert_eq!(
            fingerprints,
            [
                0x438da27cb180f7b36c10adc881af43b1,
                0xe582d74cd00cbc684bb7b34307548c7f,
                0x109298602a122af55e218b77118be2a9,
                0xc1f7aa111db68d3340fbd153f9708427,
                0xeaee2359d3e611c6fa917ea860022006,
                0xe1bb1a0fbf7bea9bf0c10d6e0baefda3,
                0xa70d0e5bea07d9427bb81427bb9f67f8,
                0x80642d406b04d0c0f97968909d08617f,
                0x8117f31b758d5b9d4f51b8a85e3aeb8b,
                0x511477cc3ca170ad85257347a5f1e39,
                0xd9a3f48a05d3bef365e46030ee652175,
                0xbcc73d2f5ad9873bae2cf6e5f57d4db7
            ]
        );
    }

    #[test]
    fn stratification_keeps_rare_deals_at_their_exact_mass() {
        // Even when boundaries cut through deals, every possible index
        // occurs equally often under a random shift and within-slot jitter.
        for total in [1u128, 3, 12, 257] {
            let mut mass = vec![0; total as usize];
            for shift in 0..=255 {
                for jitter in 0..total {
                    mass[stratified_ticket(total, 57, shift, jitter) as usize] += 1;
                }
            }
            assert!(mass.iter().all(|&n| n == 256));
        }
        // Every power-of-two prefix spreads over the whole space.
        for k in 1..=8 {
            let n = 1u128 << k;
            let mut bins = vec![0; n as usize];
            for i in 0..n {
                bins[stratified_ticket(256, i as u8, 177, 19) as usize * n as usize / 256] += 1;
            }
            assert!(bins.iter().all(|&v| v == 1));
        }
    }

    #[test]
    fn indexed_sampling_covers_each_exact_deal_once() {
        use std::collections::BTreeSet;
        // Seat zero holds all spades. Opponents need 1, 1, 2 cards.
        // The unknown ace belongs to the last player in 6 of 12 deals.
        let missing = [12u8, 13, 26, 27];
        let mut known = [Hand::default(); 4];
        for i in 0..52 {
            if missing.contains(&i) {
                continue;
            }
            let seat = match i {
                0..=12 => 1,
                13..=25 => 2,
                26..=38 => 3,
                _ => 0,
            };
            known[seat].insert(Card::from_index(i)).unwrap();
        }
        for voids in [[0; 4], [0, 2, 4, 0]] {
            let sampler = DealSampler::new(known, &[], voids, None, None, true).unwrap();
            let mut expected = BTreeSet::new();
            for a in missing {
                for b in missing {
                    if a == b || voids[1] & (1 << (a / 13)) != 0 || voids[2] & (1 << (b / 13)) != 0
                    {
                        continue;
                    }
                    let mut hands = known;
                    for i in missing {
                        let seat = if i == a {
                            1
                        } else if i == b {
                            2
                        } else {
                            3
                        };
                        hands[seat].insert(Card::from_index(i)).unwrap();
                    }
                    expected.insert(hands.map(|h| h.0));
                }
            }
            assert_eq!(sampler.total, expected.len() as u128);
            assert!(sampler.enumerate(sampler.total - 1).is_none());
            let actual: BTreeSet<_> = sampler
                .enumerate(sampler.total)
                .unwrap()
                .map(|deal| deal.unwrap().map(|h| h.0))
                .collect();
            assert_eq!(actual, expected);
            if voids == [0; 4] {
                assert_eq!(actual.len(), 12);
                assert_eq!(actual.iter().filter(|h| h[3] & (1 << 12) != 0).count(), 6);
            }
        }
    }

    #[test]
    fn subset_covers_each_size_on_a_sparse_hand() {
        let mut rng = StdRng::seed_from_u64(90521);
        let cards = (1 << 51) | (1 << 38) | (1 << 20) | (1 << 13) | 1;
        for k in 0..=5 {
            let mut observed = std::collections::HashSet::new();
            for _ in 0..256 {
                let pick = subset(cards, k, &mut rng);
                assert_eq!(pick & !cards, 0);
                assert_eq!(pick.count_ones() as usize, k);
                observed.insert(pick);
            }
            assert_eq!(observed.len() as u64, choose(5, k));
        }
    }

    #[test]
    fn private_counts_match_exact_suit_dp_for_all_void_patterns() {
        // Three suits still have two unknown cards. Exercise every
        // combination of eligibility masks, including impossible positions.
        let public = [Hand(0x1800), Hand(0), Hand(0), Hand(0)];
        let played = [
            Hand(0x7ff),
            Hand(0x7ff << 13),
            Hand(0x7ff << 26),
            Hand(0x7ff << 39),
        ];
        let mut rng = StdRng::seed_from_u64(131);
        for mask in 0..512 {
            let voids = [
                0,
                (mask & 7) << 1,
                ((mask >> 3) & 7) << 1,
                ((mask >> 6) & 7) << 1,
            ]
            .map(|m| m as u8);
            let mut choice = PrivateChoice::default();
            choice.consider(public, played, [1, 2, 3], voids, &mut rng);
            let count = Plan::new(voids)
                .prepare(State {
                    suit: 0,
                    caps: [0, 2, 2, 2],
                    counts: [0, 2, 2, 2],
                })
                .unwrap();
            assert_eq!(u128::from(choice.total), count, "{voids:?}");
            if count > 0 {
                let mut deal = choice.draw([1, 2, 3], &mut rng).unwrap();
                for p in 0..4 {
                    assert!(deal[p].cards().all(|c| voids[p] & (1 << c.suit as u8) == 0));
                    deal[p].0 |= played[p].0;
                }
                crate::validate_deal(deal).unwrap();
            }
        }
    }

    #[test]
    fn single_pool_preserves_weighted_draws_and_stream_position() {
        // Seat 1 acts after the lead. Seat 3 may be fully exposed.
        let played = [Hand(1), Hand(0), Hand(0), Hand(0)];
        for exposed in [0, 0x1fff] {
            let public = [
                Hand(0),
                Hand(0x1fff << 13),
                Hand(1 << 27),
                Hand(exposed << 39),
            ];
            let mut reference = StdRng::seed_from_u64(193);
            let mut actual = StdRng::seed_from_u64(193);
            for _ in 0..64 {
                let mut choice = PrivateChoice::default();
                choice.consider(public, played, [2, 3, 0], [0; 4], &mut reference);
                let expected = choice.draw([2, 3, 0], &mut reference).unwrap();
                let hands =
                    private_draw(public, played, [0; 4], None, None, false, None, &mut actual)
                        .unwrap();
                assert_eq!(hands, expected);
            }
            assert_eq!(actual.random::<u64>(), reference.random::<u64>());
        }
    }

    #[test]
    fn private_draw_respects_troela_opening_and_anonymous_troel() {
        let mut rng = StdRng::seed_from_u64(227);
        let mut public = [Hand::default(); 4];
        public[2] = Hand((0xfff << 13) | (1 << 26));
        let mut played = [Hand::default(); 4];
        let opener = Card::parse("HQ").unwrap();
        played[1].insert(opener).unwrap();
        let mut partners = 0u8;
        for _ in 0..64 {
            let hands = private_draw(
                public,
                played,
                [0; 4],
                Some(("Troela", 0, Some(1))),
                Some(opener),
                true,
                None,
                &mut rng,
            )
            .unwrap();
            assert!(hands[0].contains(Card::parse("HK").unwrap()));
            assert_eq!(hands[1].len(), 12);
            assert_eq!(hands[2], public[2]);
            let hands = private_draw(
                public,
                played,
                [0; 4],
                Some(("Troel", 0, None)),
                None,
                true,
                None,
                &mut rng,
            )
            .unwrap();
            assert_eq!(hands[0].cards().filter(|c| c.rank == Rank::Ace).count(), 3);
            for (p, hand) in hands.iter().enumerate().skip(1) {
                if hand.cards().any(|c| c.rank == Rank::Ace) {
                    partners |= 1 << p;
                }
            }
        }
        assert_eq!(partners, 0b1010);
    }

    #[test]
    fn private_draw_preserves_exposed_cards_and_pre_swap_aces() {
        let mut rng = StdRng::seed_from_u64(94);
        let mut public = [Hand(0x1fff), Hand(0x1fff << 13), Hand(0), Hand(0)];
        let played = [Hand(0); 4];
        let exposed =
            private_draw(public, played, [0; 4], None, None, true, None, &mut rng).unwrap();
        assert_eq!(exposed[..2], public[..2]);
        let swap = Exchange {
            dealer: PlayerId(0),
            owner: PlayerId(1),
            turned: Card::parse("HA").unwrap(),
            requested: Card::parse("C2").unwrap(),
        };
        public[0] = Hand(0xfff | (1 << 13));
        public[1] = Hand((1 << 12) | (1 << 25) | (1 << 38));
        for _ in 0..32 {
            let mut deal = private_draw(
                public,
                played,
                [0; 4],
                None,
                None,
                true,
                Some(swap),
                &mut rng,
            )
            .unwrap();
            assert_eq!(deal[1].cards().filter(|c| c.rank == Rank::Ace).count(), 3);
            swap.restore(&mut deal).unwrap();
            assert!(deal
                .iter()
                .all(|h| h.cards().filter(|c| c.rank == Rank::Ace).count() <= 2));
            crate::validate_deal(deal).unwrap();
        }
    }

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
        let plan = DealSampler::new(known, &[], voids, None, None, false).unwrap();
        let mut rng = StdRng::seed_from_u64(20261227);
        for _ in 0..20 {
            let hands = plan.draw(&mut rng).unwrap();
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
        let spec = crate::ContractSpec::new(0, Some(1), "Troel", 8, Some(Suit::Clubs), 1)
            .unwrap()
            .with_forced_lead(Card::parse("CA").unwrap())
            .unwrap();
        let pos = crate::search::Position::new(spec, [0; 4], &crate::Trick::default());
        let legal = pos.legal(hands[1]);
        assert!(legal.contains(Card::parse("CA").unwrap()));
        assert!(!legal.contains(Card::parse("C2").unwrap()));
        let won = crate::tree::Tree::default().contract(hands, spec).unwrap();
        assert_eq!(won, [0, 13, 0, 0]);
    }
}
