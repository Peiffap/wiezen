//! Auction continuations and conditional contract outcomes for seat zero.
use super::*;

// Initial estimate, initial sample count, finalist status, effective deals.
type Audit = (Option<f64>, usize, Option<bool>, f64);
type OutcomeRow = (
    AuctionRow,
    Option<f64>,
    Option<f64>,
    Option<f64>,
    usize,
    Audit,
);
type AuctionSample = (usize, f64, bool, u8, f64);
type Declaration<'a> = Option<(&'a str, u8, Option<u8>)>;
type Standing = (Bid, Option<u8>, [bool; 4]);
/// Keep separate play histories for distinct resolved contracts. In particular,
/// two samples of the same anonymous Troel bid may expose different partners.
#[derive(Default)]
struct Trials(Vec<(ContractSpec, [Hand; 4], search::Tree)>);
impl Trials {
    fn points(&mut self, seat: u8, state: AuctionState, hands: [Hand; 4]) -> Result<f64, String> {
        let spec = state.resolve(&hands)?.ok_or("missing standing contract")?;
        let exposed = std::array::from_fn(|p| {
            if spec.kind == ContractKind::MiserieOnTable && spec.independent[p] {
                hands[p]
            } else {
                Hand::default()
            }
        });
        let index = self
            .0
            .iter()
            .position(|(s, v, _)| *s == spec && *v == exposed)
            .unwrap_or_else(|| {
                self.0.push((spec, exposed, search::Tree::default()));
                self.0.len() - 1
            });
        let won = self.0[index].2.contract(hands, spec)?;
        score_for_seat(won, spec, seat)
    }
}

/// Each actor redraws the other hands even inside a simulated reply. Seed
/// streams are assigned before sampling, independent of the hidden cards.
struct World {
    hands: [Hand; 4],
    seeds: [u64; 4],
}

impl World {
    fn vraag_actor(&self, seat: u8, state: AuctionState, width: usize) -> Result<Bidder, String> {
        // Vraag cannot occur over a compulsory declaration.
        Bidder::sample(
            seat,
            self.hands[seat as usize],
            state,
            None,
            self.seeds[seat as usize],
            width,
        )
    }
}

/// One reply policy per actor and outer deal. All alternatives see the same
/// private draws. A score cache never crosses an actor or outer deal.
struct Bidder {
    seat: u8,
    worlds: Vec<World>,
    scores: Vec<(Standing, f64)>,
}

impl Bidder {
    fn new(
        seat: u8,
        hand: Hand,
        state: AuctionState,
        declaration: Declaration<'_>,
        seed: u64,
    ) -> Result<Self, String> {
        Self::sample(seat, hand, state, declaration, seed, search::effort())
    }

    fn sample(
        seat: u8,
        hand: Hand,
        state: AuctionState,
        declaration: Declaration<'_>,
        seed: u64,
        count: usize,
    ) -> Result<Self, String> {
        let mut public = [Hand::default(); 4];
        public[seat as usize] = hand;
        if seat != state.dealer {
            public[state.dealer as usize].insert(state.turned)?;
        }
        let mut seeds = StdRng::seed_from_u64(seed);
        let mut worlds = Vec::with_capacity(count);
        for _ in 0..count {
            search::check_time()?;
            let mut rng = StdRng::seed_from_u64(seeds.gen());
            let hands = sampling::private_draw(
                public,
                [Hand::default(); 4],
                [0; 4],
                declaration,
                None,
                true,
                None,
                &mut rng,
            )?;
            worlds.push(World {
                hands,
                seeds: seeds.gen(),
            });
        }
        Ok(Self {
            seat,
            worlds,
            scores: Vec::new(),
        })
    }

    /// The value of actually playing the standing contract. The unjoined
    /// asker's choice to decline is evaluated separately, on their own view.
    fn standing_value(&mut self, state: AuctionState) -> Result<f64, String> {
        if state.primary.is_none() {
            return Ok(0.0);
        }
        let key = (state.bid, state.primary, state.standing);
        if let Some((_, value)) = self.scores.iter().find(|(k, _)| *k == key) {
            return Ok(*value);
        }
        let mut trials = Trials::default();
        let mut total = 0.0;
        for world in &self.worlds {
            search::check_time()?;
            total += trials.points(self.seat, state, world.hands)?;
        }
        let value = total / self.worlds.len() as f64;
        self.scores.push((key, value));
        Ok(value)
    }

    /// At the extra bidding layer, compare joining with letting the asker
    /// decide. Do not count a declined solo as income for the defender.
    fn joins(&mut self, state: AuctionState, width: usize) -> Result<bool, String> {
        let mut joined = state;
        joined.advance(
            self.seat,
            Bid {
                action: BidAction::Meegaan,
                trump: None,
            },
        );
        let join = self.standing_value(joined)?;
        let pass = self.vraag_value(state, width, false)?;
        Ok(join > pass)
    }

    /// A Vraag can still receive a partner after this action. Model the
    /// remaining invitations clockwise, then the private solo decision.
    /// The outer auction, including overcalls and re-entry, continues in full.
    fn vraag_value(
        &mut self,
        state: AuctionState,
        width: usize,
        invite: bool,
    ) -> Result<f64, String> {
        let asker = state.primary.ok_or("unjoined Vraag has no asker")?;
        // Never allow an asker to accept only the favourable hidden deals.
        let accept = if self.seat == asker {
            let value = self.standing_value(state)?;
            if !invite || state.next_bidder().is_none() {
                return Ok(value.max(0.0));
            }
            Some(value > 0.0)
        } else {
            None
        };

        let mut trials = Trials::default();
        let mut total = 0.0;
        for world in &self.worlds {
            search::check_time()?;
            let mut next = state;
            if invite {
                while let Some(p) = next.next_bidder() {
                    search::check_time()?;
                    let join = world.vraag_actor(p, next, width)?.joins(next, width)?;
                    next.advance(
                        p,
                        Bid {
                            action: if join {
                                BidAction::Meegaan
                            } else {
                                BidAction::Pass
                            },
                            trump: None,
                        },
                    );
                    if join {
                        break;
                    }
                }
            }
            if next.bid.action == BidAction::Vraag {
                let play = match accept {
                    Some(choice) => choice,
                    None => {
                        world
                            .vraag_actor(asker, next, width)?
                            .standing_value(next)?
                            > 0.0
                    }
                };
                if !play {
                    continue;
                }
            }
            total += trials.points(self.seat, next, world.hands)?;
        }
        Ok(total / self.worlds.len() as f64)
    }

    fn choose(&mut self, state: AuctionState) -> Result<Bid, String> {
        self.rank(state, None).map(|(bid, _)| bid)
    }

    fn rank(&mut self, state: AuctionState, observed: Option<Bid>) -> Result<(Bid, f64), String> {
        let mut observed_value = f64::NEG_INFINITY;
        // Bound the extra invitation and opt-out layers to roughly quadratic
        // cost in private effort, instead of cubic search at every question.
        let width = (self.worlds.len() as f64).sqrt().ceil() as usize;
        let mut best = Bid {
            action: BidAction::Pass,
            trump: None,
        };
        let mut value = f64::NEG_INFINITY;
        for bid in state.legal_bids() {
            search::check_time()?;
            let mut next = state;
            next.advance(self.seat, bid);
            let candidate = if next.bid.action == BidAction::Vraag {
                self.vraag_value(next, width, true)?
            } else {
                self.standing_value(next)?
            };
            if observed == Some(bid) {
                observed_value = candidate;
            }
            if candidate > value || (candidate == value && bid.action == BidAction::Pass) {
                best = bid;
                value = candidate;
            }
        }
        Ok((best, value - observed_value))
    }
}

type Observation = (AuctionState, u8, Bid);

/// Re-evaluate the observed bids from each actor's own hand and prefix.
/// A two-point regret scale discounts implausible choices. Temper the
/// product because these small searches are noisy and rebids correlated.
/// Every physically possible world retains some support.
fn evidence_weight(
    history: &[Observation],
    deal: &[Hand; 4],
    declaration: Declaration<'_>,
    seed: u64,
) -> Result<f64, String> {
    if history.is_empty() {
        return Ok(1.);
    }
    let mut rng = StdRng::seed_from_u64(seed ^ 0x3f122b82);
    let mut log_weight = 0.;
    for &(prefix, p, bid) in history {
        let mut actor = Bidder::sample(p, deal[p as usize], prefix, declaration, rng.gen(), 4)?;
        let (_, regret) = actor.rank(prefix, Some(bid))?;
        log_weight -= (regret / 2.).min(4.);
    }
    Ok((log_weight / history.len() as f64).exp())
}

/// The shortlist is fixed before sampling any confirmation worlds.
fn finalists(roots: &[Bid], stats: &[OnlineStats]) -> Vec<usize> {
    let mut ids: Vec<_> = (0..roots.len())
        .filter(|&i| roots[i].action != BidAction::Pass)
        .collect();
    ids.sort_by(|&a, &b| stats[b].mean().total_cmp(&stats[a].mean()));
    ids.truncate(3);
    ids.extend(roots.iter().position(|b| b.action == BidAction::Pass));
    ids.sort_unstable();
    ids
}

/// The public card and declaration are fixed throughout a sweep. Allocate
/// each actor's stream before visiting any roots so evaluation order, hidden
/// cards and the decisions made by other bidders never select its seed.
struct Replies<'a> {
    declaration: Declaration<'a>,
    seeds: [u64; 4],
    bidders: [Option<Bidder>; 4],
}

impl<'a> Replies<'a> {
    fn new(declaration: Declaration<'a>, rng: &mut StdRng) -> Self {
        Self {
            declaration,
            seeds: rng.gen(),
            bidders: std::array::from_fn(|_| None),
        }
    }

    fn bidder(&mut self, seat: u8, hand: Hand, state: AuctionState) -> Result<&mut Bidder, String> {
        let i = seat as usize;
        let slot = &mut self.bidders[i];
        if let Some(bidder) = slot {
            return Ok(bidder);
        }
        Ok(slot.insert(Bidder::new(
            seat,
            hand,
            state,
            self.declaration,
            self.seeds[i],
        )?))
    }
}

/// Attempt contracts in descending order, using only the bidder's own cards.
/// For each bid compare the available strains once, including no-trump Solo.
fn previous_response(state: &AuctionState, hand: Hand, rng: &mut StdRng) -> Bid {
    use BidAction::*;
    let choices = state.legal_bids();
    let mut remaining = choices.as_slice();
    while let Some(first) = remaining.first() {
        let n = remaining
            .iter()
            .take_while(|b| b.action == first.action)
            .count();
        let (group, rest) = remaining.split_at(n);
        remaining = rest;
        let mut best = group[0];
        let target = match best.action {
            Pass => return best,
            Troel | Troela => unreachable!("declarations are not auction bids"),
            Piccolo | Miserie | MiserieOpTafel => {
                if rng.gen_bool(negative_bid_probability(best.action, hand).unwrap()) {
                    return best;
                }
                continue;
            }
            Solo | SoloSlim => 13,
            Abondance(n) => n,
            Vraag => 5,
            Meegaan => 3,
        };
        let strength = |b: Bid| {
            hand_strength(
                hand,
                if b.action == Meegaan {
                    Some(state.turned.suit)
                } else {
                    b.trump
                },
            )
        };
        let mut score = strength(best);
        for &bid in &group[1..] {
            let alternative = strength(bid);
            if alternative > score {
                best = bid;
                score = alternative;
            }
        }
        if rng.gen_bool(sigmoid_fast((score - f64::from(target)) / 0.8)) {
            return best;
        }
    }
    unreachable!("pass is always available")
}

fn pass_on_declaration(state: AuctionState, bid: Bid) -> bool {
    bid.action == BidAction::Pass
        && state.primary == Some(0)
        && matches!(state.bid.action, BidAction::Troel | BidAction::Troela)
}

fn auction_terminal(
    deal: &[Hand; 4],
    mut state: AuctionState,
    root: Bid,
    rng: &mut StdRng,
    mut replies: Option<&mut Replies<'_>>,
) -> Result<(Option<ContractSpec>, bool), String> {
    let declared = pass_on_declaration(state, root);
    state.advance(0, root);
    let mut stands = state.standing[0];
    // Each non-pass raises the bid, improves an Abondance to the turned
    // suit or adds one declarer. Passes are permanent, so this terminates.
    while let Some(p) = state.next_bidder() {
        let hand = deal[p as usize];
        let bid = if let Some(search) = replies.as_deref_mut() {
            search::check_time()?;
            search.bidder(p, hand, state)?.choose(state)?
        } else {
            previous_response(&state, hand, rng)
        };
        state.advance(p, bid);
        // Seat zero may bid again after an overcall. Its new contract does
        // not count as having played the original one.
        stands &= state.standing[0];
    }
    if let Some(search) = replies {
        if state.bid.action == BidAction::Vraag {
            let p = state.primary.ok_or("unjoined Vraag has no asker")?;
            if search
                .bidder(p, deal[p as usize], state)?
                .standing_value(state)?
                <= 0.0
            {
                return Ok((None, false));
            }
        }
    }
    stands |= declared && pass_on_declaration(state, root);
    Ok((state.resolve(deal)?, stands))
}

/// Keep the original six-column PyO3 interface for benchmark clients.
#[pyfunction]
#[pyo3(signature = (hand, dealer, turned_card, bids, phase, bid_order, time_budget_ms, seed, troel_overcall, base_contract=None, base_declarer=None, base_partner=None))]
#[allow(clippy::too_many_arguments)]
pub(super) fn auction_tree_advice_fast(
    py: Python<'_>,
    hand: Vec<String>,
    dealer: u8,
    turned_card: Option<&str>,
    bids: Vec<(u8, String, Option<u8>, Option<String>)>,
    phase: &str,
    bid_order: Vec<u8>,
    time_budget_ms: u64,
    seed: u64,
    troel_overcall: bool,
    base_contract: Option<&str>,
    base_declarer: Option<u8>,
    base_partner: Option<u8>,
) -> PyResult<Vec<AuctionRow>> {
    Ok(auction_outcomes_fast(
        py,
        hand,
        dealer,
        turned_card,
        bids,
        phase,
        bid_order,
        time_budget_ms,
        seed,
        troel_overcall,
        base_contract,
        base_declarer,
        base_partner,
        false,
        false,
        false,
    )?
    .into_iter()
    .map(|row| row.0)
    .collect())
}

/// Use shared hidden deals for all legal actions. Track the conditional result
/// of playing the original bid separately from its whole-auction value.
#[pyfunction]
#[pyo3(signature = (hand, dealer, turned_card, bids, phase, bid_order, time_budget_ms, seed, troel_overcall, base_contract=None, base_declarer=None, base_partner=None, previous_policy=false, enhanced=false, settlement_tiebreak=false))]
#[allow(clippy::too_many_arguments)]
pub(super) fn auction_outcomes_fast(
    py: Python<'_>,
    hand: Vec<String>,
    dealer: u8,
    turned_card: Option<&str>,
    bids: Vec<(u8, String, Option<u8>, Option<String>)>,
    phase: &str,
    bid_order: Vec<u8>,
    time_budget_ms: u64,
    seed: u64,
    troel_overcall: bool,
    base_contract: Option<&str>,
    base_declarer: Option<u8>,
    base_partner: Option<u8>,
    previous_policy: bool,
    enhanced: bool,
    settlement_tiebreak: bool,
) -> PyResult<Vec<OutcomeRow>> {
    let started = std::time::Instant::now();
    let dealer = PlayerId::try_from(dealer).map_err(pyo3::exceptions::PyValueError::new_err)?;
    let mut known = [Hand::default(); 4];
    for text in hand {
        known[0]
            .insert(Card::parse(&text).map_err(pyo3::exceptions::PyValueError::new_err)?)
            .map_err(pyo3::exceptions::PyValueError::new_err)?;
    }
    if known[0].len() != 13 {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "auction analysis requires exactly 13 cards",
        ));
    }
    let turned_card = turned_card
        .map(Card::parse)
        .transpose()
        .map_err(pyo3::exceptions::PyValueError::new_err)?;
    let turned = turned_card.map(|c| c.suit);
    if let Some(card) = turned_card {
        if dealer.0 == 0 {
            if !known[0].contains(card) {
                return Err(pyo3::exceptions::PyValueError::new_err(
                    "turned-up card must be in the dealer's known hand",
                ));
            }
        } else {
            known[dealer.0 as usize]
                .insert(card)
                .map_err(pyo3::exceptions::PyValueError::new_err)?;
        }
    }
    use pyo3::exceptions::PyValueError;
    let alone = phase == "ask_alone";
    if !alone && phase != "auction" {
        return Err(PyValueError::new_err("unsupported auction phase"));
    }
    let card =
        turned_card.ok_or_else(|| PyValueError::new_err("auction requires a turned card"))?;
    let declaration = match (troel_overcall, base_contract, base_declarer, base_partner) {
        (true, Some(c), Some(d), None) => Some((c, d, None)),
        (false, None, None, None) => None,
        _ => {
            return Err(PyValueError::new_err(
                "incomplete or unexpected Troel/Troela declaration",
            ))
        }
    };
    let mut state =
        AuctionState::new(dealer, card, &bid_order, declaration).map_err(PyValueError::new_err)?;
    let enhanced = enhanced && !previous_policy;
    let mut history = Vec::new();
    let mut likelihood_bids = Vec::new();
    for (seat, action, joins, trump) in bids {
        let prefix = state;
        let bid = state
            .replay(seat, &action, joins, trump.as_deref())
            .map_err(PyValueError::new_err)?;
        if enhanced && seat != 0 {
            history.push((prefix, seat, bid));
        }
        likelihood_bids.push((seat, bid));
    }
    let roots = if alone {
        if state.next_bidder().is_some()
            || state.primary != Some(0)
            || state.bid.action != BidAction::Vraag
        {
            return Err(PyValueError::new_err(
                "expected a completed, unjoined Vraag by seat zero",
            ));
        }
        vec![state.bid]
    } else {
        if state.next_bidder() != Some(0) {
            return Err(PyValueError::new_err("seat zero is not the next bidder"));
        }
        state.legal_bids()
    };
    let sampler = DealSampler::new(known, &[], [0; 4], declaration, None, true)
        .map_err(pyo3::exceptions::PyValueError::new_err)?;
    let mut budget = budget::Budget::new(started, time_budget_ms.clamp(1, 120_000));
    let mut stats = vec![OnlineStats::default(); roots.len()];
    let mut standing = vec![OnlineStats::default(); roots.len()];
    let mut active: Vec<usize> = (0..roots.len()).collect();
    let mut sample_index = 0u64;
    let batch_size = rayon::current_num_threads().min(16);
    let mut confirmation = None;
    while budget.available() {
        if enhanced
            && !alone
            && confirmation.is_none()
            && stats[0].n >= 8
            && started.elapsed().as_millis() * 2 >= u128::from(time_budget_ms)
        {
            active = finalists(&roots, &stats);
            confirmation = Some((
                vec![OnlineStats::default(); roots.len()],
                vec![OnlineStats::default(); roots.len()],
            ));
            budget.deepen();
        }
        let batch_results: Vec<Vec<AuctionSample>> = py
            .allow_threads(|| {
                budget.batch(
                    &sampler,
                    seed,
                    sample_index,
                    batch_size,
                    |deal, sweep_seed| {
                        let mut rows = Vec::with_capacity(active.len());
                        // Identical terminal contracts share the full trajectory,
                        // never the private information used to reach the bid.
                        let mut outcomes = Vec::new();
                        let weight = if previous_policy {
                            bidding_likelihood_rust(
                                deal,
                                &[],
                                &likelihood_bids,
                                turned,
                                troel_overcall,
                            )
                        } else {
                            evidence_weight(&history, deal, declaration, sweep_seed)?
                        };
                        let mut streams = StdRng::seed_from_u64(sweep_seed);
                        let mut replies = (!previous_policy && !alone)
                            .then(|| Replies::new(declaration, &mut streams));
                        let play_seed = streams.gen();

                        for &i in &active {
                            search::check_time()?;
                            // Reset common random numbers for every root, including
                            // the full game after the auction has resolved.
                            let mut rng = StdRng::seed_from_u64(if previous_policy {
                                sweep_seed ^ ((i as u64 + 7).wrapping_mul(0xA0761D6478BD642F))
                            } else {
                                play_seed
                            });
                            let (spec, stands) = if alone {
                                (state.resolve(deal)?, true)
                            } else {
                                auction_terminal(deal, state, roots[i], &mut rng, replies.as_mut())?
                            };
                            if let Some(spec) = spec {
                                let won = if previous_policy {
                                    let mut hands = *deal;
                                    simulate_exchange(
                                        &mut hands,
                                        state.dealer,
                                        state.turned,
                                        spec,
                                    )?;
                                    simulate_with_declarers(
                                        Deal::new(hands)?,
                                        spec.opening_leader,
                                        spec.trump,
                                        spec.declarer,
                                        spec.partner,
                                        spec.kind.label(),
                                        spec.forced_opening,
                                        spec.independent,
                                    )?
                                } else if let Some((_, won)) =
                                    outcomes.iter().find(|(contract, _)| *contract == spec)
                                {
                                    *won
                                } else {
                                    let won = search::play_contract(
                                        *deal,
                                        spec,
                                        state.dealer,
                                        state.turned,
                                        declaration,
                                        &mut rng,
                                        search::Continuation {
                                            scores_only: enhanced,
                                            settlement_tiebreak,
                                        },
                                    )?;
                                    outcomes.push((spec, won));
                                    won
                                };
                                let value = score_for_seat(won, spec, 0)?;
                                rows.push((i, value, stands, won[0], weight));
                            } else {
                                rows.push((i, 0.0, false, 0, weight));
                            }
                        }
                        Ok(rows)
                    },
                )
            })
            .map_err(PyValueError::new_err)?;
        for result in batch_results {
            for (i, value, stands, tricks, weight) in result {
                let (stats, standing) = match &mut confirmation {
                    Some((s, t)) => (s, t),
                    None => (&mut stats, &mut standing),
                };
                stats[i].add(value, value > 0.0, tricks, weight);
                if stands {
                    // For a standing bid (including an independent declarer),
                    // personal points are positive exactly when it succeeds.
                    standing[i].add(value, value > 0.0, tricks, weight);
                }
            }
        }
        sample_index += batch_size as u64;
        // Only the previous policy prunes alternatives in short sessions.
        if previous_policy && time_budget_ms < 1000 && sample_index >= 120 && active.len() > 1 {
            let best_lcb = stats
                .iter()
                .enumerate()
                .filter(|(i, s)| s.n > 0 && active.contains(i))
                .map(|(_, s)| s.mean() - s.radius())
                .fold(f64::NEG_INFINITY, f64::max);
            active.retain(|i| stats[*i].mean() + stats[*i].radius() >= best_lcb);
        }
    }
    if stats.iter().all(|stat| stat.n == 0) {
        return Err(PyValueError::new_err(
            "bid budget expired before a complete comparison",
        ));
    }
    let mut output = Vec::new();
    for (i, root) in roots.iter().enumerate() {
        let checked = confirmation.as_ref().filter(|(s, _)| s[active[0]].n > 0);
        let finalist = checked.map(|(s, _)| s[i].n > 0);
        let (st, played) = match checked {
            Some((s, t)) if s[i].n > 0 => (s[i], t[i]),
            _ => (stats[i], standing[i]),
        };
        if st.n == 0 {
            continue;
        }
        let name = if alone {
            "Vraag alleen"
        } else {
            root.action.label()
        };
        let row = (
            name.to_owned(),
            root.trump.map(|s| s.symbol().to_string()),
            st.mean(),
            st.wins_w / st.sum_w,
            (!enhanced).then_some(st.tricks_w / st.sum_w),
            st.n as usize,
        );
        output.push((
            row,
            (root.action != BidAction::Pass || pass_on_declaration(state, *root))
                .then_some(played.sum_w / st.sum_w),
            (played.n > 0).then_some(played.wins_w / played.sum_w),
            (played.n > 0).then_some(played.mean()),
            played.n as usize,
            (
                checked.map(|_| stats[i].mean()),
                stats[i].n as usize,
                finalist,
                st.effective_n(),
            ),
        ));
    }
    output.sort_by(|left, right| {
        let a = &left.0;
        let b = &right.0;
        let promoted = right.5 .2.cmp(&left.5 .2);
        if !promoted.is_eq() {
            return promoted;
        }
        if !previous_policy && a.2 == 0.0 && b.2 == 0.0 {
            (b.0 == "Pass").cmp(&(a.0 == "Pass"))
        } else {
            b.2.total_cmp(&a.2)
        }
    });
    Ok(output)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn suit(suit: Suit) -> Hand {
        let mut hand = Hand::default();
        for r in 0..13 {
            hand.insert(Card::new(suit, Rank::from_index(r))).unwrap();
        }
        hand
    }

    #[test]
    fn shortlisting_preserves_pass_even_when_it_ranks_last() {
        let state = AuctionState::new(PlayerId(3), Card::parse("S2").unwrap(), &[], None).unwrap();
        let roots = state.legal_bids();
        let mut stats = vec![OnlineStats::default(); roots.len()];
        for (i, bid) in roots.iter().enumerate() {
            stats[i].add(
                if bid.action == BidAction::Pass {
                    -99.
                } else {
                    i as f64
                },
                false,
                0,
                1.,
            );
        }
        let ids = finalists(&roots, &stats);
        assert_eq!(ids.len(), 4);
        assert!(ids.iter().any(|&i| roots[i].action == BidAction::Pass));
        let min = ids
            .iter()
            .filter(|&&i| roots[i].action != BidAction::Pass)
            .min()
            .unwrap();
        assert!((0..roots.len())
            .filter(|i| !ids.contains(i))
            .all(|i| i < *min));
    }

    #[test]
    fn evidence_uses_only_the_observed_actors_view() {
        let state = AuctionState::new(PlayerId(0), Card::parse("HA").unwrap(), &[], None).unwrap();
        let mut deal = [
            suit(Suit::Hearts),
            suit(Suit::Clubs),
            suit(Suit::Diamonds),
            suit(Suit::Spades),
        ];
        let history = [(
            state,
            1,
            Bid {
                action: BidAction::Pass,
                trump: None,
            },
        )];
        assert_eq!(evidence_weight(&[], &deal, None, 17).unwrap(), 1.);
        let weight = evidence_weight(&history, &deal, None, 17).unwrap();
        assert!(weight > 0. && weight < 1.);
        deal.swap(2, 3);
        assert_eq!(evidence_weight(&history, &deal, None, 17).unwrap(), weight);
    }

    #[test]
    fn unjoined_vraag_compares_private_actor_points_with_redeal() {
        // The asker cannot win a trick: nobody else has a heart to lead,
        // and the turned spade supplies the trump suit.
        let mut state =
            AuctionState::new(PlayerId(3), Card::parse("S2").unwrap(), &[], None).unwrap();
        state.replay(0, "Pass", None, None).unwrap();
        state.replay(1, "Vraag", None, None).unwrap();
        let mut weak = Bidder::new(1, suit(Suit::Hearts), state, None, 7).unwrap();
        assert_eq!(weak.standing_value(state).unwrap(), -36.0);
        state.replay(2, "Pass", None, None).unwrap();
        assert_eq!(weak.standing_value(state).unwrap(), -36.0);
        assert_eq!(weak.scores.len(), 1);

        // Conversely a dealer holding all trumps is sure to sweep.
        let mut state =
            AuctionState::new(PlayerId(0), Card::parse("HA").unwrap(), &[], None).unwrap();
        for seat in 1..4 {
            state.replay(seat, "Pass", None, None).unwrap();
        }
        let mut rng = StdRng::seed_from_u64(1);
        let mut replies = Replies::new(None, &mut rng);
        let root = Bid {
            action: BidAction::Vraag,
            trump: Some(Suit::Hearts),
        };
        let deal = [
            suit(Suit::Hearts),
            suit(Suit::Clubs),
            suit(Suit::Diamonds),
            suit(Suit::Spades),
        ];
        let (spec, stands) =
            auction_terminal(&deal, state, root, &mut rng, Some(&mut replies)).unwrap();
        assert!(stands);
        assert_eq!(spec.unwrap().kind, ContractKind::VraagAlone);
    }

    #[test]
    fn passing_does_not_collect_points_for_a_declined_solo() {
        let mut state =
            AuctionState::new(PlayerId(3), Card::parse("S2").unwrap(), &[], None).unwrap();
        state.replay(0, "Pass", None, None).unwrap();
        state.replay(1, "Vraag", None, None).unwrap();
        state.replay(2, "Pass", None, None).unwrap();
        state.replay(3, "Pass", None, None).unwrap();
        let hands = [
            suit(Suit::Clubs),
            suit(Suit::Hearts),
            suit(Suit::Diamonds),
            suit(Suit::Spades),
        ];
        let mut responder = Bidder {
            seat: 3,
            worlds: vec![World {
                hands,
                seeds: [1, 2, 3, 4],
            }],
            scores: vec![],
        };
        assert_eq!(responder.standing_value(state).unwrap(), 12.0);
        assert_eq!(responder.vraag_value(state, 2, true).unwrap(), 0.0);
        let mut asker = Bidder::new(1, hands[1], state, None, 7).unwrap();
        assert_eq!(asker.vraag_value(state, 2, true).unwrap(), 0.0);
    }

    #[test]
    fn displaced_asker_reenters_on_their_own_view() {
        let mut state =
            AuctionState::new(PlayerId(3), Card::parse("S2").unwrap(), &[], None).unwrap();
        state.replay(0, "Pass", None, None).unwrap();
        state.replay(1, "Vraag", None, None).unwrap();
        state.replay(2, "Solo", None, Some("C")).unwrap();
        state.replay(3, "Pass", None, None).unwrap();
        assert_eq!(state.next_bidder(), Some(1));
        // All hearts cannot win a Solo slim in spades.
        let mut actor = Bidder::new(1, suit(Suit::Hearts), state, None, 31).unwrap();
        let bid = actor.choose(state).unwrap();
        assert_eq!(bid.action, BidAction::Pass);
        state.advance(1, bid);
        assert_eq!(state.next_bidder(), None);
    }

    #[test]
    fn declaration_pass_and_partner_specific_trees() {
        let mut state = AuctionState::new(
            PlayerId(3),
            Card::parse("S2").unwrap(),
            &[],
            Some(("Troel", 0, None)),
        )
        .unwrap();
        let pass = Bid {
            action: BidAction::Pass,
            trump: None,
        };
        assert!(pass_on_declaration(state, pass));
        let mut hands = [
            suit(Suit::Hearts),
            suit(Suit::Clubs),
            suit(Suit::Diamonds),
            suit(Suit::Spades),
        ];
        for (seat, honor, low) in [(1, "CA", "H2"), (2, "DA", "H3")] {
            let pair = (1u64 << Card::parse(honor).unwrap().index())
                | (1u64 << Card::parse(low).unwrap().index());
            hands[0].0 ^= pair;
            hands[seat].0 ^= pair;
        }
        let mut trials = Trials::default();
        trials.points(0, state, hands).unwrap();
        trials.points(0, state, hands).unwrap();
        assert_eq!(trials.0.len(), 1);
        let pair = (1u64 << Card::parse("SA").unwrap().index())
            | (1u64 << Card::parse("D2").unwrap().index());
        hands[2].0 ^= pair;
        hands[3].0 ^= pair;
        trials.points(0, state, hands).unwrap();
        assert_eq!(trials.0.len(), 2);
        state.replay(0, "Pass", None, None).unwrap();
        state.replay(1, "Miserie op tafel", None, None).unwrap();
        assert!(!pass_on_declaration(state, pass));
    }

    #[test]
    fn private_draws_are_independent_of_other_seats_and_query_order() {
        let state = AuctionState::new(PlayerId(3), Card::parse("S2").unwrap(), &[], None).unwrap();
        let hand = suit(Suit::Hearts);
        let mut first = Replies::new(None, &mut StdRng::seed_from_u64(7));
        let mut second = Replies::new(None, &mut StdRng::seed_from_u64(7));
        second.bidder(1, suit(Suit::Clubs), state).unwrap();
        let a = first.bidder(0, hand, state).unwrap();
        let b = second.bidder(0, hand, state).unwrap();
        for (left, right) in a.worlds.iter().zip(&b.worlds) {
            assert_eq!(left.hands, right.hands);
            assert_eq!(left.hands[0], hand);
            assert!(left.hands[3].contains(state.turned));
        }
        let choice = a.choose(state).unwrap();
        assert_eq!(choice, b.choose(state).unwrap());
        let count = a.scores.len();
        assert_eq!(count, state.legal_bids().len() - 1); // Pass yields a redeal.
        assert_eq!(choice, a.choose(state).unwrap());
        assert_eq!(a.scores.len(), count);
    }
}
