use super::{Card, Hand, PlayerId, Rank, Suit, ACES};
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

struct SuitSplit {
    // Keep every bit of the endpoint without padding each row entry to
    // the alignment of u128. These bytes never leave the in-memory plan.
    end: [u8; 16],
    ways: u32,
    take: [u8; 4],
}

impl SuitSplit {
    fn new(end: u128, ways: u64, take: [u8; 4]) -> Result<Self, &'static str> {
        Ok(Self {
            end: end.to_ne_bytes(),
            // Each of at most 13 cards can go to one of four seats.
            ways: ways.try_into().map_err(|_| "suit count overflow")?,
            take,
        })
    }

    fn end(&self) -> u128 {
        u128::from_ne_bytes(self.end)
    }
}

// One plan per public position. Voids stay constant across all its branches.
// Keep the original allocation order so even indexed and stratified samples
// map the same ticket to the same cards.
struct Plan {
    first_only: bool,
    voids: [u8; 4],
    rows: HashMap<State, Box<[SuitSplit]>>,
}

impl Plan {
    fn new(voids: [u8; 4]) -> Self {
        Self {
            voids,
            first_only: false,
            rows: HashMap::new(),
        }
    }

    fn witness(voids: [u8; 4]) -> Self {
        Self {
            first_only: true,
            ..Self::new(voids)
        }
    }

    fn prepare(&mut self, state: State) -> Result<u128, String> {
        if state.suit == 4 {
            return Ok(u128::from(state.caps == [0; 4]));
        }
        if let Some(row) = self.rows.get(&state) {
            return Ok(row.last().map_or(0, SuitSplit::end));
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
                    if self.first_only {
                        // A witness is enough. Never retain positive rows for a picker.
                        return Ok(1);
                    }
                    let ways = multinomial4(n, take);
                    end = suffix
                        .checked_mul(u128::from(ways))
                        .and_then(|w| end.checked_add(w))
                        .ok_or("exact deal-count overflow")?;
                    row.push(SuitSplit::new(end, ways, take)?);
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
            let draw = ticket.unwrap_or_else(|| seeded::ticket128(rng, row.last().unwrap().end()));
            let i = row.partition_point(|split| split.end() <= draw);
            let split = &row[i];
            if let Some(rank) = &mut ticket {
                let start = if i == 0 { 0 } else { row[i - 1].end() };
                let local = draw - start;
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
    // A public opening fixes the identifying card. Even in an
    // overcalled auction it can never be one of the declarer's cards.
    let mut candidates = match kind {
        "Troel" => ACES,
        "Troela" => 0xfff,
        _ => return Err("expected Troel or Troela declaration".into()),
    };
    if let Some(card) = opening {
        candidates &= 1 << card.index();
    }
    let held = |p: usize| known[p].0 | played[p].0;
    candidates &= !held(d);
    let allowed = |p: usize, need: u64| {
        need & seen == 0
            && (held(p) | need).count_ones() <= 13
            && (voids[p] == 0
                || Hand(need)
                    .cards()
                    .all(|c| voids[p] & (1 << c.suit as u8) == 0))
    };

    // Preserve partner order, then ascending ace or heart order.
    // The branch weights still count all compatible completions.
    for p in (0..4).filter(|p| *p != d && partner.is_none_or(|seat| seat == *p)) {
        let eligible = if held(p).count_ones() == 13 {
            held(p)
        } else {
            held(p) | !seen
        };
        for forced in Hand(candidates & eligible).cards() {
            let bit = 1u64 << forced.index();
            let higher = if kind == "Troela" {
                0x1fff & (!0u64 << (forced.index() + 1))
            } else {
                0
            };
            let caller = ((ACES & !bit) | higher) & !held(d);
            let ally = bit & !held(p);
            if allowed(d, caller) && allowed(p, ally) {
                let mut fixed = known;
                fixed[d].0 |= caller;
                fixed[p].0 |= ally;
                add(fixed)?;
            }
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
        Self::build(
            known,
            played,
            Plan::new(voids),
            declaration,
            opening,
            declarations_complete,
            exchange,
        )
    }

    /// Check the same ownership, auction and suit constraints as a draw.
    /// A partial plan is never returned to a caller that could sample it.
    pub(super) fn validate(
        known: [Hand; 4],
        records: &[(u8, Card)],
        declaration: Option<(&str, u8, Option<u8>)>,
        opening: Option<Card>,
        exchange: Option<Exchange>,
    ) -> Result<(), String> {
        let mut voids = [0; 4];
        let played = crate::play_history(records, &mut voids)?;
        let plan = Plan::witness(voids);
        Self::build(known, played, plan, declaration, opening, true, exchange).map(drop)
    }

    fn build(
        known: [Hand; 4],
        played: [Hand; 4],
        plan: Plan,
        declaration: Option<(&str, u8, Option<u8>)>,
        opening: Option<Card>,
        declarations_complete: bool,
        exchange: Option<Exchange>,
    ) -> Result<Self, String> {
        let voids = plan.voids;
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
            plan,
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
        if self.plan.first_only && self.total > 0 {
            return Ok(());
        }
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
        if self.plan.first_only && self.total > 0 {
            return Ok(());
        }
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
        let unseen = Hand(((1u64 << 52) - 1) & !used);
        let counts =
            std::array::from_fn(|suit| ((unseen.0 >> (13 * suit)) & 0x1fff).count_ones() as u8);
        let state = State {
            suit: 0,
            caps: needs,
            counts,
        };
        if self.plan.first_only {
            // With no void, the validated capacities can take any remaining cards.
            self.total = if self.plan.voids == [0; 4] {
                1
            } else {
                self.plan.prepare(state)?
            };
            return Ok(());
        }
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
            let mut cards = Vec::with_capacity(unseen.len() as usize);
            cards.extend(unseen.cards());
            self.branches.push(Branch {
                fixed,
                unseen: cards,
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

#[cfg(all(test, feature = "rl"))]
pub(crate) mod private_audit;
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
struct Split {
    total: u64,
    fixed: [Hand; 4],
    // Unknown cards eligible for AB, AC, BC, or all three seats.
    groups: [u64; 4],
    counts: [u8; 4],
}

// Keep the first partition inline. A single legal split is common
// before voids are known, including a revealed Troel or Troela lead.
#[derive(Default)]
struct PrivateChoice {
    first: Split,
    more: Vec<Split>,
}
impl PrivateChoice {
    fn total(&self) -> u64 {
        self.more.last().unwrap_or(&self.first).total
    }

    fn consider(
        &mut self,
        mut fixed: [Hand; 4],
        played: [Hand; 4],
        seats: [usize; 3],
        voids: [u8; 4],
    ) {
        #[cfg(all(test, feature = "rl"))]
        private_audit::note(|m| m.considered += 1);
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
                #[cfg(all(test, feature = "rl"))]
                private_audit::note(|m| m.splits += 1);
                let split = Split {
                    total: self.total() + ways,
                    fixed,
                    groups,
                    counts: [x, y, z, more].map(|n| n as u8),
                };
                if self.first.total == 0 {
                    self.first = split;
                } else {
                    self.more.push(split);
                }
            }
        }
    }

    fn draw(&self, seats: [usize; 3], rng: &mut StdRng) -> Result<[Hand; 4], String> {
        if self.first.total == 0 {
            return Err(NO_PRIVATE_DEAL.into());
        }
        // Repeat the original weighted reservoir in enumeration order.
        // Each split after the first draws a ticket even if it loses.
        let mut selected = &self.first;
        let mut previous = self.first.total;
        for split in &self.more {
            if seeded::ticket64(rng, split.total) < split.total - previous {
                selected = split;
            }
            previous = split.total;
        }
        Ok(draw_partition(
            selected.fixed,
            seats,
            selected.groups,
            selected.counts.map(usize::from),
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

/// Empty overflow storage owned by one simulated play sequence. Never
/// carry a split, an actor's cards or a cumulative weight into another view.
#[derive(Default)]
pub(super) struct SplitBuffer(Vec<Split>);

/// One actor's information set inside a rollout. The caller supplies only
/// that actor's hand and public observations, including the incomplete trick.
pub(super) struct PrivateDraws {
    public: [Hand; 4],
    played: [Hand; 4],
    voids: [u8; 4],
    seats: [usize; 3],
    limits: Option<[u8; 4]>,
    choice: PrivateChoice,
}

impl PrivateDraws {
    pub(super) fn new(
        public: [Hand; 4],
        played: [Hand; 4],
        voids: [u8; 4],
        declaration: Option<(&str, u8, Option<u8>)>,
        opening: Option<Card>,
        declarations_complete: bool,
        exchange: Option<Exchange>,
    ) -> Result<Self, String> {
        Self::prepare(
            public,
            played,
            voids,
            declaration,
            opening,
            declarations_complete,
            exchange,
            SplitBuffer::default(),
        )
    }

    pub(super) fn recycle(mut self) -> SplitBuffer {
        self.choice.more.clear();
        SplitBuffer(self.choice.more)
    }

    #[allow(clippy::too_many_arguments)]
    pub(super) fn prepare(
        public: [Hand; 4],
        played: [Hand; 4],
        voids: [u8; 4],
        declaration: Option<(&str, u8, Option<u8>)>,
        opening: Option<Card>,
        declarations_complete: bool,
        exchange: Option<Exchange>,
        spare: SplitBuffer,
    ) -> Result<Self, String> {
        debug_assert!(spare.0.is_empty());
        #[cfg(all(test, feature = "rl"))]
        private_audit::start(declaration, opening, voids);
        let known = (0..4)
            .find(|&p| public[p].complete_after(played[p].len() as usize))
            .ok_or("a private draw needs the acting hand")?;
        let seats = std::array::from_fn(|offset| (known + 1 + offset) % 4);
        let mut choice = PrivateChoice {
            first: Split::default(),
            more: spare.0,
        };
        if let Some(declared) = declaration {
            let seen = public.iter().chain(&played).fold(0, |mask, h| mask | h.0);
            declaration_branches(public, played, voids, seen, declared, opening, |fixed| {
                choice.consider(fixed, played, seats, voids);
                Ok(())
            })?;
        } else if voids == [0; 4] {
            let (unseen, needs) = private_pool(public, played).ok_or(NO_PRIVATE_DEAL)?;
            let [a, b, _] = seats;
            choice.first = Split {
                total: 1,
                fixed: public,
                groups: [0, 0, 0, unseen],
                counts: [0, 0, needs[a] as u8, needs[b] as u8],
            };
        } else {
            choice.consider(public, played, seats, voids);
        }
        #[cfg(all(test, feature = "rl"))]
        private_audit::note(|m| {
            let bytes = choice.more.capacity() * std::mem::size_of::<Split>();
            m.heap += usize::from(bytes != 0);
            m.bytes += bytes;
            m.peak = m.peak.max(bytes);
        });
        let limits = (declaration.is_none() && (declarations_complete || exchange.is_some()))
            .then(|| exchange.map_or([2; 4], Exchange::ace_limits));
        Ok(Self {
            public,
            played,
            voids,
            seats,
            limits,
            choice,
        })
    }

    pub(super) fn draw(&self, rng: &mut StdRng) -> Result<[Hand; 4], String> {
        let hands = self.sample(rng)?;
        #[cfg(all(test, feature = "rl"))]
        private_audit::record(hands);
        Ok(hands)
    }

    fn sample(&self, rng: &mut StdRng) -> Result<[Hand; 4], String> {
        let Some(limits) = self.limits else {
            return self.choice.draw(self.seats, rng);
        };
        let Self {
            public,
            played,
            voids,
            ..
        } = *self;
        // Keep the rejection limit and exact ace fallback on every draw.
        for _ in 0..8 {
            #[cfg(all(test, feature = "rl"))]
            {
                private_audit::note(|m| m.attempts += 1);
                crate::table::ordered_probe::vraag::attempt(false);
            }
            let hands = self.choice.draw(self.seats, rng)?;
            if (0..4)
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
        #[cfg(all(test, feature = "rl"))]
        crate::table::ordered_probe::vraag::attempt(true);
        sampler.assign_aces(public, played, 0, limits)?;
        if sampler.total == 0 {
            return Err("no private deal satisfies the ace declarations".into());
        }
        sampler.draw(rng)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use rand::{RngExt, SeedableRng};

    #[test]
    fn suit_split_preserves_endpoints_and_all_suit_counts() {
        assert_eq!(std::mem::size_of::<SuitSplit>(), 24);
        for n in 0..=13 {
            let mut total = 0u64;
            for a in 0..=n {
                for b in 0..=n - a {
                    for c in 0..=n - a - b {
                        let take = [a, b, c, n - a - b - c];
                        let ways = multinomial4(n, take);
                        let split = SuitSplit::new(u128::MAX, ways, take).unwrap();
                        assert_eq!(split.end(), u128::MAX);
                        assert_eq!(split.take, take);
                        assert_eq!(u64::from(split.ways), ways);
                        total += ways;
                    }
                }
            }
            assert_eq!(total, 4u64.pow(u32::from(n)));
        }
    }

    #[test]
    fn private_ace_fallback_keeps_the_exact_deal_and_rng_position() {
        // Seat 1 already holds two aces. Only seat 2 can take HA and
        // its second slot can hold any of the twelve unseen non-aces.
        let public = [
            Hand(0xfff | (1 << 26)),
            Hand((1 << 25) | (1 << 38)),
            Hand(0x7ff << 13),
            Hand(0x1fff << 39),
        ];
        let voids = [0, 8, 0, 0];
        let played = [Hand(0); 4];
        let private = PrivateDraws::new(public, played, voids, None, None, true, None).unwrap();
        let exact = DealSampler::new(public, &[], voids, None, None, true).unwrap();
        assert_eq!(exact.total, 12);
        let ace = Card::parse("HA").unwrap();
        for seed in 0..64 {
            let mut reference = StdRng::seed_from_u64(seed);
            let rejected = (0..8).all(|_| {
                let hands = private.choice.draw(private.seats, &mut reference).unwrap();
                hands[1].contains(ace)
            });
            if rejected {
                let mut rng = StdRng::seed_from_u64(seed);
                let expected = exact.draw(&mut reference).unwrap();
                assert!(expected[2].contains(ace));
                #[cfg(feature = "rl")]
                crate::table::ordered_probe::vraag::check_fallback(
                    || private.draw(&mut StdRng::seed_from_u64(seed)).unwrap(),
                    expected,
                );
                assert_eq!(private.draw(&mut rng).unwrap(), expected);
                assert_eq!(rng.random::<u64>(), reference.random::<u64>());
                return;
            }
        }
        panic!("no stream reached the eight-rejection fallback");
    }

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
                let bytes = splits * std::mem::size_of::<SuitSplit>();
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
            choice.consider(public, played, [1, 2, 3], voids);
            let state = State {
                suit: 0,
                caps: [0, 2, 2, 2],
                counts: [0, 2, 2, 2],
            };
            let count = Plan::new(voids).prepare(state).unwrap();
            assert_eq!(u128::from(choice.total()), count, "{voids:?}");
            assert_eq!(
                Plan::witness(voids).prepare(state).unwrap(),
                u128::from(count > 0)
            );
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
                choice.consider(public, played, [2, 3, 0], [0; 4]);
                let expected = choice.draw([2, 3, 0], &mut reference).unwrap();
                let hands = PrivateDraws::new(public, played, [0; 4], None, None, false, None)
                    .unwrap()
                    .draw(&mut actual)
                    .unwrap();
                assert_eq!(hands, expected);
            }
            assert_eq!(actual.random::<u64>(), reference.random::<u64>());
        }
    }

    #[test]
    fn prepared_declaration_weights_cover_all_six_permutations() {
        // Three other seats each lack one card. The identifying
        // card can be held by any of them unless already exposed.
        for (kind, caller, lead) in [
            ("Troela", ACES | 0x1ff, "HK"),
            ("Troel", (ACES & !(1 << 51)) | 0x3ff, "SA"),
        ] {
            let public = [
                Hand(caller),
                Hand(0xfff << 13),
                Hand(0xfff << 26),
                Hand(0xfff << 39),
            ];
            let lead = Card::parse(lead).unwrap();
            for partner in [None, Some(1), Some(2), Some(3)] {
                for revealed in [false, true] {
                    let mut played = [Hand::default(); 4];
                    if revealed {
                        played[1].insert(lead).unwrap();
                    }
                    let opening = revealed.then_some(lead);
                    let declaration = Some((kind, 0, partner));
                    let plan =
                        PrivateDraws::new(public, played, [0; 4], declaration, opening, true, None)
                            .unwrap();
                    let expected = match (revealed, partner) {
                        (false, None) => 6,
                        (true, Some(2 | 3)) => 0,
                        _ => 2,
                    };
                    assert_eq!(plan.choice.total(), expected);
                    let mut rng = StdRng::seed_from_u64(797);
                    if expected == 0 {
                        assert!(plan.draw(&mut rng).is_err());
                        continue;
                    }
                    let mut support = std::collections::HashSet::new();
                    for _ in 0..96 {
                        let mut hands = plan.draw(&mut rng).unwrap();
                        hands[1].0 |= played[1].0;
                        crate::validate_deal(hands).unwrap();
                        assert_eq!(hands[0], public[0]);
                        if let Some(p) = partner {
                            assert!(hands[p as usize].contains(lead));
                        }
                        support.insert(hands.map(|h| h.0));
                    }
                    assert_eq!(support.len() as u64, expected);
                }
            }
        }
    }

    #[test]
    fn only_empty_capacity_survives_alternating_private_views() {
        let mut known = [Hand::default(); 4];
        known[2] = Hand((0xfff << 13) | (1 << 26));
        let mut played = [Hand::default(); 4];
        let lead = Card::parse("HQ").unwrap();
        played[1].insert(lead).unwrap();
        let hidden = Some(("Troel", 0, None));
        let identified = Some(("Troela", 0, Some(1)));
        let mut spare = SplitBuffer::default();
        let mut actual = StdRng::seed_from_u64(117);
        let mut control = StdRng::seed_from_u64(117);
        for (voids, declaration, opening) in [
            ([0, 4, 0, 0], None, None),
            ([0; 4], identified, Some(lead)),
            ([0; 4], hidden, None),
            ([0; 4], None, None),
            ([0, 15, 0, 0], None, None),
            ([0, 4, 0, 0], None, None),
        ] {
            let mut view = known;
            if declaration.is_none() && voids == [0; 4] {
                view.swap(2, 3);
            }
            let fresh =
                PrivateDraws::new(view, played, voids, declaration, opening, true, None).unwrap();
            let previous = spare.0.capacity();
            let addr = spare.0.as_ptr();
            let reused =
                PrivateDraws::prepare(view, played, voids, declaration, opening, true, None, spare)
                    .unwrap();
            assert_eq!(fresh.choice.total(), reused.choice.total());
            assert_eq!(fresh.choice.more.len(), reused.choice.more.len());
            if voids[1] == 4 {
                assert!(!reused.choice.more.is_empty());
            }
            if voids[1] == 15 {
                assert_eq!(reused.choice.total(), 0);
            }
            if previous > 0 && fresh.choice.more.len() <= previous {
                assert_eq!(addr, reused.choice.more.as_ptr());
            }
            for _ in 0..32 {
                assert_eq!(fresh.draw(&mut control), reused.draw(&mut actual));
            }
            assert_eq!(control.random::<u64>(), actual.random::<u64>());
            spare = reused.recycle();
            assert!(spare.0.is_empty());
            assert!(spare.0.capacity() >= previous.max(1));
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
        let pinned = PrivateDraws::new(
            public,
            played,
            [0; 4],
            Some(("Troela", 0, Some(1))),
            Some(opener),
            true,
            None,
        )
        .unwrap();
        let hidden = PrivateDraws::new(
            public,
            played,
            [0; 4],
            Some(("Troel", 0, None)),
            None,
            true,
            None,
        )
        .unwrap();
        assert_eq!(pinned.choice.more.capacity(), 0);
        let mut partners = 0u8;
        for _ in 0..64 {
            let hands = pinned.draw(&mut rng).unwrap();
            assert!(hands[0].contains(Card::parse("HK").unwrap()));
            assert_eq!(hands[1].len(), 12);
            assert_eq!(hands[2], public[2]);
            let hands = hidden.draw(&mut rng).unwrap();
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
        let exposed = PrivateDraws::new(public, played, [0; 4], None, None, true, None)
            .unwrap()
            .draw(&mut rng)
            .unwrap();
        assert_eq!(exposed[..2], public[..2]);
        let swap = Exchange {
            dealer: PlayerId(0),
            owner: PlayerId(1),
            turned: Card::parse("HA").unwrap(),
            requested: Card::parse("C2").unwrap(),
        };
        public[0] = Hand(0xfff | (1 << 13));
        public[1] = Hand((1 << 12) | (1 << 25) | (1 << 38));
        let plan = PrivateDraws::new(public, played, [0; 4], None, None, true, Some(swap)).unwrap();
        for _ in 0..32 {
            let mut deal = plan.draw(&mut rng).unwrap();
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
    fn validation_stops_at_one_witness_without_materializing_the_deals() {
        let records = [
            (0, Card::parse("S2").unwrap()),
            (1, Card::parse("H2").unwrap()),
        ];
        let mut voids = [0; 4];
        let played = crate::play_history(&records, &mut voids).unwrap();
        assert_eq!(voids, [0, 8, 0, 0]);
        for declaration in [None, Some(("Troel", 0, None)), Some(("Troela", 0, None))] {
            let plan = Plan::witness(voids);
            let witness =
                DealSampler::build([Hand(0); 4], played, plan, declaration, None, true, None)
                    .unwrap();
            assert_eq!(witness.total, 1);
            assert!(witness.branches.is_empty());
            assert!(witness.plan.rows.values().all(|row| row.is_empty()));
        }
        let mut known = [Hand(0); 4];
        known[1] = Hand(1 << 40);
        assert!(DealSampler::validate(known, &records, None, None, None).is_err());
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
