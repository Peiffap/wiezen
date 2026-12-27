//! Auction continuations and conditional contract outcomes for seat zero.
use super::*;

type OutcomeRow = (AuctionRow, Option<f64>, Option<f64>, Option<f64>, usize);
type AuctionSample = (usize, f64, bool, u8, f64);

/// Attempt contracts in descending order, using only the bidder's own cards.
/// For each bid compare the available strains once, including no-trump Solo.
fn response(state: &AuctionState, hand: Hand, rng: &mut StdRng) -> Bid {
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
) -> Result<(Option<ContractSpec>, bool), String> {
    state.advance(0, root);
    let mut stands = state.standing[0];
    // Each non-pass raises the bid, improves an Abondance to the turned
    // suit or adds one declarer. Passes are permanent, so this terminates.
    while let Some(p) = state.next_bidder() {
        let bid = response(&state, deal[p as usize], rng);
        state.advance(p, bid);
        // Seat zero may bid again after an overcall. Its new contract does
        // not count as having played the original one.
        stands &= state.standing[0];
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
    )?
    .into_iter()
    .map(|row| row.0)
    .collect())
}

/// Use shared hidden deals for all legal actions. Track the conditional result
/// of playing the original bid separately from its whole-auction value.
#[pyfunction]
#[pyo3(signature = (hand, dealer, turned_card, bids, phase, bid_order, time_budget_ms, seed, troel_overcall, base_contract=None, base_declarer=None, base_partner=None))]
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
    let min_samples = if time_budget_ms <= 125 {
        2u64
    } else if time_budget_ms <= 300 {
        4u64
    } else {
        8u64
    };
    let batch_size = if time_budget_ms <= 125 {
        2usize
    } else if time_budget_ms <= 300 {
        4usize
    } else {
        8usize
    };
    while started.elapsed() < budget || sample_index < min_samples {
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
                    let mut rows = Vec::new();
                    let weight = bidding_likelihood_rust(
                        deal,
                        &[],
                        &likelihood_bids,
                        turned,
                        troel_overcall,
                    );

                    for &i in &active {
                        let mut rng = StdRng::seed_from_u64(
                            seed ^ ((sample_index + j as u64 + 1).wrapping_mul(0xD6E8FEB86659FD93))
                                ^ ((i as u64 + 7).wrapping_mul(0xA0761D6478BD642F)),
                        );
                        let (spec, stands) = if alone {
                            (state.resolve(deal)?, true)
                        } else {
                            auction_terminal(deal, state, roots[i], &mut rng)?
                        };
                        if let Some(spec) = spec {
                            let mut hands = *deal;
                            simulate_exchange(&mut hands, state.dealer, state.turned, spec)?;
                            let label = spec.kind.label();
                            let won = simulate_with_declarers(
                                Deal::new(hands)?,
                                spec.opening_leader,
                                spec.trump,
                                spec.declarer,
                                spec.partner,
                                label,
                                spec.forced_opening,
                                spec.independent,
                            )?;
                            let value = score_for_seat_zero(won, spec)?;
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
        // For longer sessions keep sampling all alternatives, including
        // unlikely bids, to support full comparisons in the review.
        if time_budget_ms < 1000 && sample_index >= 120 && active.len() > 1 {
            let best_lcb = stats
                .iter()
                .enumerate()
                .filter(|(i, s)| s.n > 0 && active.contains(i))
                .map(|(_, s)| s.mean() - s.radius())
                .fold(f64::NEG_INFINITY, f64::max);
            active.retain(|i| stats[*i].mean() + stats[*i].radius() >= best_lcb);
        }
        if started.elapsed() >= budget && sample_index >= min_samples {
            break;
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
