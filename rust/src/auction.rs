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
type AuctionSample = (usize, f64, bool, f64);
type Declaration<'a> = Option<(&'a str, u8, Option<u8>)>;
type Standing = (Bid, Option<u8>, [bool; 4]);
/// Keep separate play histories for distinct resolved contracts. In particular,
/// two samples of the same anonymous Troel bid may expose different partners.
#[derive(Default)]
struct Trials(Vec<(ContractSpec, [Hand; 4], search::Tree)>);
impl Trials {
    fn points(&mut self, seat: u8, state: AuctionState, hands: [Hand; 4]) -> Result<f64, String> {
        let spec = state
            .standing_contract(&hands)?
            .ok_or("missing standing contract")?;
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
                let public = exposed
                    .iter()
                    .fold(1u64 << state.turned.index(), |mask, h| mask | h.0);
                self.0.push((
                    spec,
                    exposed,
                    search::Tree::new(state.contract_ranks, public),
                ));
                self.0.len() - 1
            });
        let won = self.0[index].2.contract(hands, spec)?;
        score_for_seat(won, spec, seat)
    }
}

/// Each actor redraws the other hands even inside a simulated reply. Seed
/// streams are assigned before sampling, independent of the hidden cards.
struct World {
    weight: f64,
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
pub(crate) struct Bidder {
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

    pub(crate) fn sample(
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
                weight: 1.,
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
    pub(crate) fn standing_value(&mut self, state: AuctionState) -> Result<f64, String> {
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
            total += world.weight * trials.points(self.seat, state, world.hands)?;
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
            total += world.weight * trials.points(self.seat, next, world.hands)?;
        }
        Ok(total / self.worlds.len() as f64)
    }

    pub(crate) fn choose(&mut self, state: AuctionState) -> Result<Bid, String> {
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

/// Counters cover accepted sweeps only. The table always uses the default.
#[derive(Default)]
pub(crate) struct AuctionWork {
    pub belief: Option<Belief>,
    pub prune: bool,
    pub full: u64,
    pub draws: u64,
    pub confirmations: u64,
    pub eliminated: u64,
    pub skipped: u64,
    pub private_skips: u64,
}

struct BidScreen {
    gaps: Vec<Vec<search::Gap>>,
}

impl BidScreen {
    fn new(width: usize) -> Self {
        Self {
            gaps: vec![vec![search::Gap::default(); width]; width],
        }
    }

    fn observe(&mut self, row: &[AuctionSample]) {
        // A shared positive evidence weight scales the paired difference.
        // Its sum has the same sign as the weighted mean score gap.
        for &(i, a, _, weight) in row {
            for &(j, b, _, _) in row {
                self.gaps[i][j] = self.gaps[i][j].add(weight * (a - b));
            }
        }
    }

    fn narrow(&self, roots: &[Bid], stats: &[OnlineStats], active: &mut Vec<usize>) {
        let leader = *active
            .iter()
            .max_by(|&&i, &&j| stats[i].mean().total_cmp(&stats[j].mean()))
            .unwrap();
        if stats[leader].effective_n() < 8. {
            return;
        }
        // Always preserve Pass and the leading three non-pass alternatives
        // for independent confirmation. Eliminated roots cannot return on
        // the strength of stale estimates.
        let protected = finalists(roots, stats, active);
        active.retain(|&i| {
            protected.contains(&i) || !self.gaps[leader][i].clear(stats[leader].n as usize)
        });
    }
}

/// The shortlist is fixed before sampling any confirmation worlds.
fn finalists(roots: &[Bid], stats: &[OnlineStats], active: &[usize]) -> Vec<usize> {
    let mut ids: Vec<_> = active
        .iter()
        .copied()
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
    belief: Option<Belief>,
    declaration: Declaration<'a>,
    seeds: [u64; 4],
    bidders: [Option<Bidder>; 4],
}

impl<'a> Replies<'a> {
    fn new(declaration: Declaration<'a>, rng: &mut StdRng) -> Self {
        Self {
            declaration,
            seeds: rng.gen(),
            belief: None,
            bidders: std::array::from_fn(|_| None),
        }
    }

    fn bidder(&mut self, seat: u8, hand: Hand, state: AuctionState) -> Result<&mut Bidder, String> {
        let i = seat as usize;
        let slot = &mut self.bidders[i];
        if slot.is_none() {
            *slot = Some(Bidder::new(
                seat,
                hand,
                state,
                self.declaration,
                self.seeds[i],
            )?);
        }
        let bidder = slot.as_mut().unwrap();
        if let Some(belief) = &self.belief {
            // The same seat may respond to different hypothetical prefixes.
            // Retain its private samples but discard their previous prices.
            bidder.scores.clear();
            let mut sum = 0.;
            for w in &mut bidder.worlds {
                w.weight = belief.weight(&w.hands, seat);
                sum += w.weight;
            }
            let scale = bidder.worlds.len() as f64 / sum;
            for w in &mut bidder.worlds {
                w.weight *= scale;
            }
        }
        Ok(bidder)
    }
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
    replies: &mut Replies<'_>,
) -> Result<(Option<ContractSpec>, bool), String> {
    let declared = pass_on_declaration(state, root);
    if let Some(b) = &mut replies.belief {
        b.bid(state, 0, root);
    }
    state.advance(0, root);
    let mut stands = state.standing[0];
    // Each non-pass raises the bid, improves an Abondance to the turned
    // suit or adds one declarer. Each level invites every eligible seat at most once.
    while let Some(p) = state.next_bidder() {
        let hand = deal[p as usize];
        search::check_time()?;
        let bid = replies.bidder(p, hand, state)?.choose(state)?;
        if let Some(b) = &mut replies.belief {
            b.bid(state, p, bid);
        }
        state.advance(p, bid);
        // Seat zero may bid again after an overcall. Its new contract does
        // not count as having played the original one.
        stands &= state.standing[0];
    }
    if state.bid.action == BidAction::Vraag {
        let p = state.primary.ok_or("unjoined Vraag has no asker")?;
        if replies
            .bidder(p, deal[p as usize], state)?
            .standing_value(state)?
            <= 0.
        {
            return Ok((None, false));
        }
        if let Some(b) = &mut replies.belief {
            b.accepted(p, state.turned);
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
    )?
    .into_iter()
    .map(|row| row.0)
    .collect())
}

/// Use shared hidden deals for all legal actions. Track the conditional result
/// of playing the original bid separately from its whole-auction value.
#[pyfunction]
#[pyo3(signature = (hand, dealer, turned_card, bids, phase, bid_order, time_budget_ms, seed, troel_overcall, base_contract=None, base_declarer=None, base_partner=None, contract_ranks=false))]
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
    contract_ranks: bool,
) -> PyResult<Vec<OutcomeRow>> {
    assess(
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
        contract_ranks,
        &mut AuctionWork::default(),
    )
}

#[allow(clippy::too_many_arguments)]
pub(super) fn assess(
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
    contract_ranks: bool,
    work: &mut AuctionWork,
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
    state.contract_ranks = contract_ranks;
    let mut history = Vec::new();
    for (seat, action, joins, trump) in bids {
        let prefix = state;
        let bid = state
            .replay(seat, &action, joins, trump.as_deref())
            .map_err(PyValueError::new_err)?;
        if seat != 0 {
            history.push((prefix, seat, bid));
        }
    }
    let plan = budget::Plan::timed(started, time_budget_ms.clamp(1, 120_000), seed);
    let results = py
        .allow_threads(|| evaluate(state, known, declaration, &history, alone, plan, work, None))
        .map_err(PyValueError::new_err)?;
    Ok(results
        .into_iter()
        .map(|r| {
            let root = r.bid;
            let st = r.stats;
            let played = r.played;
            let name = if alone {
                "Vraag alleen"
            } else {
                root.action.label()
            };
            (
                (
                    name.to_owned(),
                    root.trump.map(|s| s.symbol().to_string()),
                    st.mean(),
                    st.wins_w / st.sum_w,
                    None,
                    st.n as usize,
                ),
                (root.action != BidAction::Pass || pass_on_declaration(state, root))
                    .then_some(played.sum_w / st.sum_w),
                (played.n > 0).then_some(played.wins_w / played.sum_w),
                (played.n > 0).then_some(played.mean()),
                played.n as usize,
                (r.initial, r.initial_count, r.finalist, st.effective_n()),
            )
        })
        .collect())
}

pub(super) struct BidResult {
    pub bid: Bid,
    pub stats: OnlineStats,
    played: OnlineStats,
    initial: Option<f64>,
    initial_count: usize,
    finalist: Option<bool>,
}

/// Seat zero owns the private hand. The only other known card is the turn.
#[allow(clippy::too_many_arguments)]
pub(super) fn evaluate(
    state: AuctionState,
    known: [Hand; 4],
    declaration: Declaration<'_>,
    history: &[Observation],
    alone: bool,
    plan: budget::Plan,
    work: &mut AuctionWork,
    mut audit: Option<&mut decision::Comparison>,
) -> Result<Vec<BidResult>, String> {
    debug_assert!(audit.is_none() || (plan.review && !work.prune));
    let contract_ranks = state.contract_ranks;
    let seed = plan.seed;
    let roots = if alone {
        if state.next_bidder().is_some()
            || state.primary != Some(0)
            || state.bid.action != BidAction::Vraag
        {
            return Err("expected a completed, unjoined Vraag by seat zero".into());
        }
        vec![state.bid]
    } else {
        if state.next_bidder() != Some(0) {
            return Err("seat zero is not the next bidder".into());
        }
        state.legal_bids()
    };
    let sampler = DealSampler::new(known, &[], [0; 4], declaration, None, true)?;
    let belief = work.belief.as_ref();
    let mut budget = plan.budget();
    let mut stats = vec![OnlineStats::default(); roots.len()];
    let mut standing = vec![OnlineStats::default(); roots.len()];
    let mut active: Vec<usize> = (0..roots.len()).collect();
    let mut sample_index = 0u64;
    let batch_size = plan.width();
    let prune = work.prune;
    let mut screen = (prune && roots.len() > 4).then(|| BidScreen::new(roots.len()));
    let mut confirmation = None;
    while budget.available() {
        if !alone
            && !plan.review
            && confirmation.is_none()
            && stats[0].n >= 8
            && plan.halfway(stats[0].n)
        {
            active = finalists(&roots, &stats, &active);
            screen = None;
            confirmation = Some((
                vec![OnlineStats::default(); roots.len()],
                vec![OnlineStats::default(); roots.len()],
            ));
            budget.deepen(sample_index);
        }
        let batch_results = budget.batch(
            &sampler,
            seed,
            sample_index,
            batch_size,
            |deal, sweep_seed| {
                let mut rows = Vec::with_capacity(active.len());
                let mut private_skips = 0;
                // Identical terminal contracts share the full trajectory,
                // never the private information used to reach the bid.
                let mut outcomes = Vec::new();
                let weight = match belief {
                    Some(b) => b.weight(deal, 0),
                    None => evidence_weight(history, deal, declaration, sweep_seed)?,
                };
                let mut streams = StdRng::seed_from_u64(sweep_seed);
                let mut replies = (!alone).then(|| Replies::new(declaration, &mut streams));
                let play_seed = streams.gen();

                for &i in &active {
                    search::check_time()?;
                    // Reset common random numbers for every root, including
                    // the full game after the auction has resolved.
                    let mut rng = StdRng::seed_from_u64(play_seed);
                    let (spec, stands) = if let Some(reply) = &mut replies {
                        reply.belief = belief.cloned();
                        auction_terminal(deal, state, roots[i], reply)?
                    } else {
                        (state.resolve(deal)?, true)
                    };
                    if let Some(spec) = spec {
                        let won = if let Some((_, won)) = outcomes
                            .iter()
                            .find(|(contract, _)| *contract == spec && belief.is_none())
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
                                contract_ranks,
                                replies.as_ref().and_then(|r| r.belief.as_ref()).or(belief),
                                prune.then_some(&mut private_skips),
                            )?;
                            outcomes.push((spec, won));
                            won
                        };
                        let value = score_for_seat(won, spec, 0)?;
                        rows.push((i, value, stands, weight));
                    } else {
                        rows.push((i, 0.0, false, weight));
                    }
                }
                Ok((rows, private_skips))
            },
        )?;
        for (result, private_skips) in batch_results {
            work.private_skips += private_skips;
            work.full += result.len() as u64;
            if let Some(audit) = audit.as_deref_mut() {
                let mut values = [0.; 28];
                for &(i, points, _, _) in &result {
                    values[i] = points;
                }
                audit.record(&values[..if alone { 2 } else { roots.len() }], result[0].3);
            }
            if confirmation.is_some() {
                work.confirmations += 1;
            } else {
                work.draws += 1;
                work.skipped += (roots.len() - active.len()) as u64;
                if let Some(screen) = &mut screen {
                    screen.observe(&result);
                }
            }
            for (i, value, stands, weight) in result {
                let (stats, standing) = match &mut confirmation {
                    Some((s, t)) => (s, t),
                    None => (&mut stats, &mut standing),
                };
                stats[i].add(value, value > 0.0, weight);
                if stands {
                    // For a standing bid (including an independent declarer),
                    // personal points are positive exactly when it succeeds.
                    standing[i].add(value, value > 0.0, weight);
                }
            }
        }
        if let Some(screen) = &screen {
            let before = active.len();
            screen.narrow(&roots, &stats, &mut active);
            work.eliminated += (before - active.len()) as u64;
        }
        sample_index += batch_size as u64;
    }
    if stats.iter().all(|stat| stat.n == 0) {
        return Err("bid budget expired before a complete comparison".into());
    }
    let mut output = Vec::new();
    for (i, root) in roots.iter().enumerate() {
        if prune && !active.contains(&i) {
            continue;
        }
        let checked = confirmation.as_ref().filter(|(s, _)| s[active[0]].n > 0);
        let finalist = checked.map(|(s, _)| s[i].n > 0);
        let (st, played) = match checked {
            Some((s, t)) if s[i].n > 0 => (s[i], t[i]),
            _ => (stats[i], standing[i]),
        };
        if st.n == 0 {
            continue;
        }
        output.push(BidResult {
            bid: *root,
            stats: st,
            played,
            initial: checked.map(|_| stats[i].mean()),
            initial_count: stats[i].n as usize,
            finalist,
        });
    }
    output.sort_by(|left, right| {
        let promoted = right.finalist.cmp(&left.finalist);
        if !promoted.is_eq() {
            return promoted;
        }
        if left.stats.mean() == 0. && right.stats.mean() == 0. {
            (right.bid.action == BidAction::Pass).cmp(&(left.bid.action == BidAction::Pass))
        } else {
            right.stats.mean().total_cmp(&left.stats.mean())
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
                1.,
            );
        }
        let ids = finalists(&roots, &stats, &(0..roots.len()).collect::<Vec<_>>());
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
    fn paired_bids_protect_pass_and_three_alternatives_and_require_effective_draws() {
        let state = AuctionState::new(PlayerId(3), Card::parse("S2").unwrap(), &[], None).unwrap();
        let roots = state.legal_bids();
        let mut stats = vec![OnlineStats::default(); roots.len()];
        let mut screen = BidScreen::new(roots.len());
        let mut active: Vec<_> = (0..roots.len()).collect();
        let expected = roots.len();
        for draw in 0..16 {
            let weight = if draw == 0 { 0.1 } else { 1. };
            let row = roots
                .iter()
                .enumerate()
                .map(|(i, bid)| {
                    let score = if bid.action == BidAction::Pass {
                        -100.
                    } else {
                        i as f64
                    };
                    stats[i].add(score, score > 0., weight);
                    (i, score, true, weight)
                })
                .collect::<Vec<_>>();
            screen.observe(&row);
            screen.narrow(&roots, &stats, &mut active);
            if draw < 8 {
                assert_eq!(active.len(), expected);
            }
        }
        assert_eq!(active.len(), 4);
        assert!(active.iter().any(|&i| roots[i].action == BidAction::Pass));
        let dropped = (0..expected).find(|i| !active.contains(i)).unwrap();
        stats[dropped].add(1e6, true, 1.);
        assert_eq!(finalists(&roots, &stats, &active), active);
    }

    #[test]
    fn paired_bids_preserve_uncertain_contenders() {
        let state = AuctionState::new(PlayerId(3), Card::parse("S2").unwrap(), &[], None).unwrap();
        let roots = state.legal_bids();
        let mut stats = vec![OnlineStats::default(); roots.len()];
        let mut screen = BidScreen::new(roots.len());
        let mut active: Vec<_> = (0..roots.len()).collect();
        for draw in 0..16 {
            let row = (0..roots.len())
                .map(|i| {
                    let value = if i == 5 {
                        if draw % 2 == 0 {
                            10.
                        } else {
                            -11.
                        }
                    } else {
                        0.
                    };
                    stats[i].add(value, value > 0., 1.);
                    (i, value, false, 1.)
                })
                .collect::<Vec<_>>();
            screen.observe(&row);
            screen.narrow(&roots, &stats, &mut active);
        }
        assert_eq!(active.len(), roots.len());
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
        let (spec, stands) = auction_terminal(&deal, state, root, &mut replies).unwrap();
        // Each opponent holds a full suit and can now overbid the Vraag.
        assert!(!stands);
        assert_ne!(spec.unwrap().kind, ContractKind::VraagAlone);

        // Only three passes *after* Vraag leave the dealer the choice.
        if let Some(b) = &mut replies.belief {
            b.bid(state, 0, root);
        }
        state.advance(0, root);
        for seat in 1..4 {
            state.replay(seat, "Pass", None, None).unwrap();
        }
        let mut strong = Bidder::new(0, deal[0], state, None, 7).unwrap();
        assert!(strong.vraag_value(state, 2, true).unwrap() > 0.0);
        assert_eq!(
            state.resolve(&deal).unwrap().unwrap().kind,
            ContractKind::VraagAlone
        );
    }

    #[test]
    fn passing_does_not_collect_points_for_a_declined_solo() {
        let mut state =
            AuctionState::new(PlayerId(3), Card::parse("S2").unwrap(), &[], None).unwrap();
        state.replay(0, "Pass", None, None).unwrap();
        state.replay(1, "Vraag", None, None).unwrap();
        state.replay(2, "Pass", None, None).unwrap();
        state.replay(3, "Pass", None, None).unwrap();
        // The opening pass did not decline the still-open invitation.
        assert_eq!(state.next_bidder(), Some(0));
        assert!(state
            .legal_bids()
            .iter()
            .any(|b| b.action == BidAction::Piccolo));
        state.replay(0, "Pass", None, None).unwrap();
        assert_eq!(state.next_bidder(), None);
        let hands = [
            suit(Suit::Clubs),
            suit(Suit::Hearts),
            suit(Suit::Diamonds),
            suit(Suit::Spades),
        ];
        let mut responder = Bidder {
            seat: 3,
            worlds: vec![World {
                weight: 1.,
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
        assert_eq!(state.next_bidder(), Some(0));
        state.replay(0, "Pass", None, None).unwrap();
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
