//! Auction continuations and conditional contract outcomes for seat zero.
use super::*;

type OutcomeRow = (AuctionRow, Option<f64>, Option<f64>, Option<f64>, usize);
type AuctionSample = (usize, f64, bool, u8, f64);
type Declaration<'a> = Option<(&'a str, u8, Option<u8>)>;
type Standing = (Bid, Option<u8>, [bool; 4]);
const PRIVATE_DRAWS: usize = 8;

/// One reply policy per actor and outer deal. No other seat's hand enters
/// this search. All alternatives see the same draws and rollout streams.
struct Bidder {
    seat: u8,
    worlds: Vec<([Hand; 4], StdRng)>,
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
        let mut public = [Hand::default(); 4];
        public[seat as usize] = hand;
        if seat != state.dealer {
            public[state.dealer as usize].insert(state.turned)?;
        }
        let mut seeds = StdRng::seed_from_u64(seed);
        let mut worlds = Vec::with_capacity(PRIVATE_DRAWS);
        for _ in 0..PRIVATE_DRAWS {
            // A variable number of random draws to construct a legal deal
            // cannot change the play stream or the next trial's seed.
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
            worlds.push((hands, StdRng::seed_from_u64(seeds.gen())));
        }
        Ok(Self {
            seat,
            worlds,
            scores: Vec::new(),
        })
    }

    /// At the search limit everyone else passes. Turn order and previous
    /// passers cannot affect that result. Troel still resolves separately in
    /// each private world, without consulting the outer deal's partner.
    fn standing_value(&mut self, state: AuctionState) -> Result<f64, String> {
        if state.primary.is_none() {
            return Ok(0.0);
        }
        let key = (state.bid, state.primary, state.standing);
        if let Some((_, value)) = self.scores.iter().find(|(k, _)| *k == key) {
            return Ok(*value);
        }
        let mut total = 0.0;
        for (hands, stream) in &self.worlds {
            let spec = state.resolve(hands)?.ok_or("missing standing contract")?;
            let won = search::random_contract(*hands, spec, &mut stream.clone());
            total += score_for_seat(won, spec, self.seat)?;
        }
        let value = total / self.worlds.len() as f64;
        self.scores.push((key, value));
        Ok(value)
    }

    fn choose(&mut self, state: AuctionState) -> Result<Bid, String> {
        let mut best = Bid {
            action: BidAction::Pass,
            trump: None,
        };
        let mut value = self.standing_value(state)?;
        for bid in state.legal_bids() {
            if bid.action == BidAction::Pass {
                continue;
            }
            let mut next = state;
            next.advance(self.seat, bid);
            let candidate = self.standing_value(next)?;
            if candidate > value {
                best = bid;
                value = candidate;
            }
        }
        Ok(best)
    }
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

fn auction_terminal(
    deal: &[Hand; 4],
    mut state: AuctionState,
    root: Bid,
    rng: &mut StdRng,
    mut replies: Option<&mut Replies<'_>>,
) -> Result<(Option<ContractSpec>, bool), String> {
    state.advance(0, root);
    let mut stands = state.standing[0];
    // Each non-pass raises the bid, improves an Abondance to the turned
    // suit or adds one declarer. Passes are permanent, so this terminates.
    while let Some(p) = state.next_bidder() {
        let hand = deal[p as usize];
        let bid = if let Some(search) = replies.as_deref_mut() {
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
#[pyo3(signature = (hand, dealer, turned_card, bids, phase, bid_order, time_budget_ms, seed, troel_overcall, base_contract=None, base_declarer=None, base_partner=None, previous_policy=false))]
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
) -> PyResult<Vec<OutcomeRow>> {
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
    let mut likelihood_bids = Vec::new();
    for (seat, action, joins, trump) in bids {
        let bid = state
            .replay(seat, &action, joins, trump.as_deref())
            .map_err(PyValueError::new_err)?;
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
    let budget = std::time::Duration::from_millis(time_budget_ms.clamp(50, 120_000));
    let started = std::time::Instant::now();
    let mut stats = vec![OnlineStats::default(); roots.len()];
    let mut standing = vec![OnlineStats::default(); roots.len()];
    let mut active: Vec<usize> = (0..roots.len()).collect();
    let mut sample_index = 0u64;
    let batch_size = if !previous_policy {
        rayon::current_num_threads()
    } else if time_budget_ms <= 125 {
        2usize
    } else if time_budget_ms <= 300 {
        4usize
    } else {
        8usize
    };
    while started.elapsed() < budget || sample_index == 0 {
        let batch = batch_size;
        let deals = py
            .allow_threads(|| {
                (0..batch)
                    .into_par_iter()
                    .map(|j| {
                        let mut rng = StdRng::seed_from_u64(seed.wrapping_add(
                            (sample_index + j as u64).wrapping_mul(0x9E3779B97F4A7C15),
                        ));
                        sampler.draw(&mut rng)
                    })
                    .collect::<Result<Vec<_>, _>>()
            })
            .map_err(pyo3::exceptions::PyValueError::new_err)?;
        let batch_results: Vec<Result<Vec<AuctionSample>, String>> = py.allow_threads(|| {
            deals
                .par_iter()
                .enumerate()
                .map(|(j, deal)| {
                    let mut rows = Vec::with_capacity(active.len());
                    // Identical terminal contracts share the full trajectory,
                    // never the private information used to reach the bid.
                    let mut outcomes = Vec::new();
                    let weight = if previous_policy {
                        bidding_likelihood_rust(deal, &[], &likelihood_bids, turned, troel_overcall)
                    } else {
                        1.0
                    };
                    let sweep_seed =
                        seed ^ ((sample_index + j as u64 + 1).wrapping_mul(0xD6E8FEB86659FD93));
                    let mut streams = StdRng::seed_from_u64(sweep_seed);
                    let mut replies = (!previous_policy && !alone)
                        .then(|| Replies::new(declaration, &mut streams));
                    let play_seed = streams.gen();

                    for &i in &active {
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
                                simulate_exchange(&mut hands, state.dealer, state.turned, spec)?;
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
                })
                .collect()
        });
        for result in batch_results {
            for (i, value, stands, tricks, weight) in
                result.map_err(pyo3::exceptions::PyValueError::new_err)?
            {
                stats[i].add(value, value > 0.0, tricks, weight);
                if stands {
                    // For a standing bid (including an independent declarer),
                    // personal points are positive exactly when it succeeds.
                    standing[i].add(value, value > 0.0, tricks, weight);
                }
            }
        }
        sample_index += deals.len() as u64;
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
    let mut output = Vec::new();
    for (i, root) in roots.iter().enumerate() {
        let st = stats[i];
        if st.n == 0 {
            continue;
        }
        let played = standing[i];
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
            st.tricks_w / st.sum_w,
            st.n as usize,
        );
        output.push((
            row,
            (root.action != BidAction::Pass).then_some(played.sum_w / st.sum_w),
            (played.n > 0).then_some(played.wins_w / played.sum_w),
            (played.n > 0).then_some(played.mean()),
            played.n as usize,
        ));
    }
    output.sort_by(|(a, ..), (b, ..)| b.2.total_cmp(&a.2));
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
    fn private_draws_are_independent_of_other_seats_and_query_order() {
        let state = AuctionState::new(PlayerId(3), Card::parse("S2").unwrap(), &[], None).unwrap();
        let hand = suit(Suit::Hearts);
        let mut first = Replies::new(None, &mut StdRng::seed_from_u64(7));
        let mut second = Replies::new(None, &mut StdRng::seed_from_u64(7));
        second.bidder(1, suit(Suit::Clubs), state).unwrap();
        let a = first.bidder(0, hand, state).unwrap();
        let b = second.bidder(0, hand, state).unwrap();
        for ((left, _), (right, _)) in a.worlds.iter().zip(&b.worlds) {
            assert_eq!(left, right);
            assert_eq!(left[0], hand);
            assert!(left[3].contains(state.turned));
        }
        let choice = a.choose(state).unwrap();
        assert_eq!(choice, b.choose(state).unwrap());
        let count = a.scores.len();
        assert_eq!(count, state.legal_bids().len() - 1); // Pass yields a redeal.
        assert_eq!(choice, a.choose(state).unwrap());
        assert_eq!(a.scores.len(), count);
    }
}
