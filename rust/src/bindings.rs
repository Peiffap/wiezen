//! One advisory boundary. Observation contains only the actor's information.
//! A known outer deal for postgame analysis is a separate search setting.
use super::*;
use evidence::{play_evidence, review_hands};
use pyo3::{exceptions::PyValueError, types::PyDict};

type Hands = HashMap<u8, Vec<String>>;
type Rows = Vec<Py<PyDict>>;
type Action = (u8, String, Option<u8>, Option<String>);

#[derive(FromPyObject)]
pub(super) struct Observation {
    hand: Vec<String>,
    dealer: Option<u8>,
    turned_card: Option<String>,
    bids: Vec<Action>,
    declaration: Option<(String, u8, Option<u8>)>,
    phase: String,
    play: Option<PlayState>,
}

#[derive(FromPyObject)]
struct PlayState {
    seat: u8,
    played_records: Vec<(u8, String)>,
    trump: Option<String>,
    voids: Hands,
    contract: String,
    target: u8,
    declarer: u8,
    partner: Option<u8>,
    miserie_players: Option<Vec<u8>>,
    open_hands: Hands,
    exchange: Option<(String, String, u8)>,
    refused: Vec<(String, u8)>,
}

#[derive(FromPyObject)]
pub(super) struct SearchConfig {
    time_budget_ms: u64,
    seed: u64,
    min_samples: usize,
    exhaust_candidates: bool,
    contract_ranks: bool,
    fixed_hands: Option<Hands>,
}

pyo3::import_exception!(concurrent.futures, CancelledError);

#[pyfunction]
#[pyo3(signature = (observation, config, profile=None, *, cancel=None, ordered_auction=false))]
pub(super) fn evaluate(
    py: Python<'_>,
    mut observation: Observation,
    config: SearchConfig,
    profile: Option<&profile::SearchProfile>,
    cancel: Option<&budget::SearchCancelToken>,
    ordered_auction: bool,
) -> PyResult<Rows> {
    budget::reset_visits();
    let check_cancel = || {
        if cancel.is_some_and(budget::SearchCancelToken::cancelled) {
            return Err(CancelledError::new_err("search cancelled"));
        }
        Ok(())
    };
    check_cancel()?;
    let started = std::time::Instant::now();
    if config.min_samples == 0 || config.time_budget_ms == 0 {
        return Err(PyValueError::new_err(
            "search requires a positive batch size and clock",
        ));
    }
    let limit = if observation.play.is_some() {
        30_000
    } else {
        120_000
    };
    let mut plan = budget::Plan::timed(started, config.time_budget_ms.min(limit), config.seed);
    plan.profile = profile;
    plan.cancel = cancel;
    plan.review = config.fixed_hands.is_some() || config.exhaust_candidates;
    if ordered_auction && config.contract_ranks {
        return Err(PyValueError::new_err(
            "ordered auction cannot be combined with contract_ranks",
        ));
    }
    let rows = match (observation.phase.as_str(), observation.play.take()) {
        ("play", Some(state)) => cards(py, observation, state, config, plan, ordered_auction),
        ("auction" | "ask_alone", None) => bids(py, observation, config, plan, ordered_auction),
        _ => return Err(PyValueError::new_err("phase and play state disagree")),
    };
    // A worker may have finished, timed out or stopped mid-sweep. Once
    // cancelled, no result (including a forced move) can cross the boundary.
    check_cancel()?;
    let rows = rows?;
    let elapsed = started.elapsed().as_secs_f64();
    let visits = budget::last_tree_visits();
    for row in &rows {
        row.bind(py).set_item("elapsed_seconds", elapsed)?;
        row.bind(py).set_item("elapsed_ms", elapsed * 1000.)?;
        row.bind(py).set_item("tree_visits", visits)?;
    }
    Ok(rows)
}

fn estimate(
    py: Python<'_>,
    points: f64,
    positive: f64,
    samples: usize,
    effective: f64,
    error: Option<f64>,
) -> PyResult<Bound<'_, PyDict>> {
    let row = PyDict::new(py);
    row.set_item("expected_score", points)?;
    row.set_item("positive_probability", positive)?;
    row.set_item("samples", samples)?;
    row.set_item("effective_samples", effective)?;
    row.set_item("standard_error", error.filter(|v| v.is_finite()))?;
    row.set_item("exact", samples == 0)?;
    Ok(row)
}

fn bids(
    py: Python<'_>,
    observation: Observation,
    config: SearchConfig,
    plan: budget::Plan<'_>,
    ordered: bool,
) -> PyResult<Rows> {
    let Observation {
        hand,
        dealer,
        turned_card,
        bids,
        declaration,
        phase,
        ..
    } = observation;
    let SearchConfig {
        contract_ranks,
        fixed_hands,
        ..
    } = config;
    let dealer = dealer.ok_or_else(|| PyValueError::new_err("auction requires a dealer"))?;
    let turned_card = turned_card.as_deref();
    let dealer = PlayerId::try_from(dealer).map_err(PyValueError::new_err)?;
    let mut known = [Hand::default(); 4];
    for text in hand {
        known[0]
            .insert(Card::parse(&text).map_err(PyValueError::new_err)?)
            .map_err(PyValueError::new_err)?;
    }
    if known[0].len() != 13 {
        return Err(PyValueError::new_err(
            "auction analysis requires exactly 13 cards",
        ));
    }
    let turned_card = turned_card
        .map(Card::parse)
        .transpose()
        .map_err(PyValueError::new_err)?;
    if let Some(card) = turned_card {
        if dealer.0 == 0 {
            if !known[0].contains(card) {
                return Err(PyValueError::new_err(
                    "turned-up card must be in the dealer's known hand",
                ));
            }
        } else {
            known[dealer.0 as usize]
                .insert(card)
                .map_err(PyValueError::new_err)?;
        }
    }
    let alone = phase == "ask_alone";
    if !alone && phase != "auction" {
        return Err(PyValueError::new_err("unsupported auction phase"));
    }
    let card =
        turned_card.ok_or_else(|| PyValueError::new_err("auction requires a turned card"))?;
    let declaration = declaration.as_ref().map(|(c, d, p)| (c.as_str(), *d, *p));
    let mut state =
        AuctionState::new(dealer, card, &[], declaration).map_err(PyValueError::new_err)?;
    let fixed = fixed_hands.is_some();
    if let Some(raw) = fixed_hands {
        known = review_hands(raw, known, [Hand::default(); 4]).map_err(PyValueError::new_err)?;
    }
    state.contract_ranks = contract_ranks && !fixed;
    let mut work = auction::AuctionWork::default();
    if ordered {
        work.belief = Some(Belief::ordered(plan.seed, fixed));
    }
    let mut history = Vec::new();
    for (seat, action, joins, trump) in bids {
        let prefix = state;
        let bid = state
            .replay(seat, &action, joins, trump.as_deref())
            .map_err(PyValueError::new_err)?;
        // Replay every action for legality. No likelihood weighting when
        // the outer deal is known, even if an earlier choice was surprising.
        if let Some(model) = &mut work.belief {
            model.bid(prefix, seat, bid);
        } else if seat != 0 && !fixed {
            history.push((prefix, seat, bid));
        }
    }
    if alone {
        if let Some(model) = &mut work.belief {
            model.accepted(0, state);
        }
    }
    let results = py
        .detach(|| {
            auction::evaluate(
                state,
                known,
                declaration,
                &history,
                alone,
                plan,
                &mut work,
                None,
            )
        })
        .map_err(PyValueError::new_err)?;

    results
        .into_iter()
        .map(|r| {
            let st = r.stats;
            let played = r.played;
            let positive = st.wins_w / st.sum_w;
            let row = estimate(
                py,
                st.mean(),
                positive,
                st.n as usize,
                st.effective_n(),
                Some(st.standard_error()),
            )?;
            row.set_item(
                "action",
                if alone {
                    "Vraag alleen"
                } else {
                    r.bid.action.label()
                },
            )?;
            row.set_item("trump", r.bid.trump.map(|s| s.symbol().to_string()))?;
            row.set_item("success_probability", positive)?;
            row.set_item(
                "stands_probability",
                (r.bid.action != BidAction::Pass || auction::pass_on_declaration(state, r.bid))
                    .then_some(played.sum_w / st.sum_w),
            )?;
            row.set_item(
                "contract_probability",
                (played.n > 0).then_some(played.wins_w / played.sum_w),
            )?;
            row.set_item(
                "contract_expected_score",
                (played.n > 0).then_some(played.mean()),
            )?;
            row.set_item("contract_samples", played.n)?;
            row.set_item("initial_score", r.initial)?;
            row.set_item("initial_samples", r.initial_count)?;
            row.set_item("confirmed", r.finalist)?;
            row.set_item(
                "evaluated_samples",
                st.n as usize
                    + if r.finalist == Some(true) {
                        r.initial_count
                    } else {
                        0
                    },
            )?;
            Ok(row.unbind())
        })
        .collect()
}

fn cards(
    py: Python<'_>,
    observation: Observation,
    state: PlayState,
    config: SearchConfig,
    plan: budget::Plan<'_>,
    ordered: bool,
) -> PyResult<Rows> {
    let Observation {
        hand,
        dealer,
        turned_card,
        bids,
        declaration,
        ..
    } = observation;
    let PlayState {
        seat,
        played_records,
        trump,
        voids,
        contract,
        target,
        declarer,
        partner,
        miserie_players,
        open_hands,
        exchange,
        refused,
    } = state;
    let SearchConfig {
        min_samples,
        contract_ranks,
        fixed_hands,
        ..
    } = config;
    let contract = contract.as_str();
    let trump = trump.as_deref();
    let turned_card = turned_card.as_deref();
    let seat = PlayerId::try_from(seat).map_err(PyValueError::new_err)?;
    let declarer = PlayerId::try_from(declarer).map_err(PyValueError::new_err)?;
    let partner = partner
        .map(PlayerId::try_from)
        .transpose()
        .map_err(PyValueError::new_err)?;
    let trump = parse_trump(trump).map_err(PyValueError::new_err)?;
    let mut known = [Hand::default(); 4];
    for text in hand {
        known[seat.0 as usize]
            .insert(Card::parse(&text).map_err(PyValueError::new_err)?)
            .map_err(PyValueError::new_err)?;
    }
    let dealer = dealer
        .map(PlayerId::try_from)
        .transpose()
        .map_err(PyValueError::new_err)?;
    let turned_card = turned_card
        .map(Card::parse)
        .transpose()
        .map_err(PyValueError::new_err)?;
    let records: Vec<(u8, Card)> = played_records
        .into_iter()
        .map(|(p, s)| {
            PlayerId::try_from(p).map_err(PyValueError::new_err)?;
            Ok((p, Card::parse(&s).map_err(PyValueError::new_err)?))
        })
        .collect::<PyResult<_>>()?;
    if records.len() > 52
        || records.iter().map(|(_, c)| c).collect::<HashSet<_>>().len() != records.len()
    {
        return Err(PyValueError::new_err("invalid or duplicate played cards"));
    }
    let mut void_mask = [0u8; 4];
    for (p, suits) in voids {
        let player = PlayerId::try_from(p).map_err(PyValueError::new_err)?;
        for text in suits {
            let mut chars = text.chars();
            let c = chars
                .next()
                .ok_or_else(|| PyValueError::new_err("empty void suit"))?;
            if chars.next().is_some() {
                return Err(PyValueError::new_err("invalid void suit"));
            }
            let suit = Suit::parse(c).ok_or_else(|| PyValueError::new_err("invalid void suit"))?;
            void_mask[player.0 as usize] |= 1 << (suit as u8);
        }
    }
    let kind = ContractKind::parse(contract).map_err(PyValueError::new_err)?;
    kind.validate_partner(declarer, partner)
        .map_err(PyValueError::new_err)?;
    kind.validate_target(contract, target)
        .map_err(PyValueError::new_err)?;
    if known[seat.0 as usize].len() as usize + records.iter().filter(|(p, _)| *p == seat.0).count()
        != 13
    {
        return Err(PyValueError::new_err("incomplete acting hand"));
    }
    let independent =
        declarer_mask(kind, declarer, miserie_players.as_deref()).map_err(PyValueError::new_err)?;
    let multi = independent.iter().filter(|v| **v).count() > 1;
    // Build the public evidence without seeding it with the root's private hand.
    let actor = seat.0 as usize;
    let private = known[actor];
    if kind != ContractKind::MiserieOnTable || !independent[actor] {
        known[actor] = Hand::default();
    }
    let swap = play_evidence(
        &mut known,
        &records,
        seat,
        kind,
        independent,
        dealer,
        turned_card,
        open_hands,
        exchange,
        refused,
    )
    .map_err(PyValueError::new_err)?;
    if known[actor].0 & !private.0 != 0 {
        return Err(PyValueError::new_err("actor is missing a public card"));
    }
    let public = known;
    known[actor] = private;
    let played_by = play_history(&records, &mut void_mask);
    let mut declared = declaration.as_ref().map(|(c, d, p)| (c.as_str(), *d, *p));
    let mut opening = None;
    let mut trump = trump;
    if let Some(label) = kind.declaration() {
        let p = partner.expect("validated partnership");
        let expected = (label, declarer.0, Some(p.0));
        if declared.is_some_and(|d| d != expected) {
            return Err(PyValueError::new_err("inconsistent declaration"));
        }
        declared = Some(expected);
        let (first, card) = if let Some(&play) = records.first() {
            play
        } else {
            let forced = private
                .cards()
                .filter(|c| {
                    if label == "Troel" {
                        c.rank == Rank::Ace
                    } else {
                        c.suit == Suit::Hearts
                    }
                })
                .max_by_key(|c| c.rank)
                .ok_or_else(|| PyValueError::new_err("missing forced opening card"))?;
            (seat.0, forced)
        };
        if first != p.0 || trump.is_some_and(|s| s != card.suit) {
            return Err(PyValueError::new_err("inconsistent Troel/Troela opening"));
        }
        trump = Some(card.suit);
        opening = Some(card);
    } else if declared.is_some_and(|(_, _, p)| p.is_some()) {
        return Err(PyValueError::new_err(
            "overcalled declaration must not disclose a partner",
        ));
    }
    kind.validate_trump(trump).map_err(PyValueError::new_err)?;
    let fixed = fixed_hands.is_some();
    if let Some(raw) = fixed_hands {
        known = review_hands(raw, known, played_by).map_err(PyValueError::new_err)?;
    }
    let complete = fixed || turned_card.is_some();
    let sampler = DealSampler::with_exchange(
        known, &records, void_mask, declared, opening, complete, swap,
    )
    .map_err(PyValueError::new_err)?;
    let leader = records.first().map_or(seat, |&(p, _)| PlayerId(p));
    let mut spec = ContractSpec::new(
        declarer.0,
        partner.map(|p| p.0),
        contract,
        target,
        trump,
        leader.0,
    )
    .map_err(PyValueError::new_err)?;
    spec.independent = independent;
    if let Some(card) = opening {
        spec = spec.with_forced_lead(card).map_err(PyValueError::new_err)?;
    }
    // Replay the ordered prefix through the same transitions used by the table.
    let mut position = search::Position::new(spec, [0; 4], &Trick::default());
    for &(p, card) in &records {
        if position.next != p {
            return Err(PyValueError::new_err("wrong player in play history"));
        }
        position.play(card);
    }
    if position.next != seat.0 {
        return Err(PyValueError::new_err("acting player is not next in trick"));
    }
    let legal = position.legal(private);
    if legal.len() == 0 {
        return Ok(Vec::new());
    }
    let settled = position.settled();
    let belief = if ordered && !bids.is_empty() {
        let dealer =
            dealer.ok_or_else(|| PyValueError::new_err("auction history requires dealer"))?;
        let turned = turned_card
            .ok_or_else(|| PyValueError::new_err("auction history requires turned card"))?;
        let anonymous = declared.map(|(kind, caller, _)| (kind, caller, None));
        let mut state =
            AuctionState::new(dealer, turned, &[], anonymous).map_err(PyValueError::new_err)?;
        let mut model = Belief::ordered(plan.seed, fixed);
        for (seat, action, joins, trump) in bids {
            let prefix = state;
            let bid = state
                .replay(seat, &action, joins, trump.as_deref())
                .map_err(PyValueError::new_err)?;
            model.bid(prefix, seat, bid);
        }
        if state.next_bidder().is_some() {
            return Err(PyValueError::new_err("incomplete auction before card play"));
        }
        if kind == ContractKind::VraagAlone {
            model.accepted(declarer.0, state);
        }
        Some(model)
    } else {
        for (p, label, _, suit) in bids {
            PlayerId::try_from(p).map_err(PyValueError::new_err)?;
            BidAction::parse(&label).map_err(PyValueError::new_err)?;
            parse_trump(suit.as_deref()).map_err(PyValueError::new_err)?;
        }
        None
    };
    let evidence = search::Evidence {
        belief: belief.as_ref(),
        contract_ranks: contract_ranks && !fixed && !settled,
        public,
        played: played_by,
        voids: void_mask,
        declaration: declared,
        opening,
        complete,
        swap,
    };
    let declaring = seat == declarer || Some(seat) == partner;
    // Group only the real review decision. The public prefix is identical
    // for player-view and actual-deal review. Profilers need all actions.
    let history =
        (plan.review && plan.profile.is_none() && plan.fixed == 0).then_some(records.as_slice());
    let choices = decision::CardChoices::new(legal, &evidence, history);
    let results = if settled {
        let points = score_for_seat(position.won, spec, seat.0).map_err(PyValueError::new_err)?;
        choices.expand(
            choices
                .kept
                .cards()
                .map(|card| decision::CardResult::exact(card, points))
                .collect(),
        )
    } else {
        py.detach(|| {
            decision::cards(
                position,
                evidence,
                &sampler,
                choices,
                min_samples,
                plan,
                None,
            )
        })
        .map_err(PyValueError::new_err)?
    };
    results
        .into_iter()
        .map(|r| {
            let row = estimate(
                py,
                r.points,
                r.positive,
                r.samples,
                r.effective,
                r.standard_error,
            )?;
            row.set_item("card", r.card.text())?;
            row.set_item(
                "success_probability",
                if declaring || multi {
                    r.positive
                } else {
                    1. - r.positive
                },
            )?;
            row.set_item("attempts", r.attempts)?;
            row.set_item("pruned_early", r.pruned)?;
            row.set_item(
                "evaluated_samples",
                if r.alias.is_some() { 0 } else { r.samples },
            )?;
            row.set_item("representative", r.alias.unwrap_or(r.card).text())?;
            Ok(row.unbind())
        })
        .collect()
}

#[pyfunction]
pub(super) fn contract_utility_fast(
    contract: &str,
    target: u8,
    side_tricks: u8,
    declarer_tricks: u8,
) -> PyResult<i32> {
    let kind = ContractKind::parse(contract).map_err(PyValueError::new_err)?;
    kind.validate_target(contract, target)
        .map_err(PyValueError::new_err)?;
    if side_tricks > 13
        || declarer_tricks > side_tricks
        || (!kind.is_partnership() && side_tricks != declarer_tricks)
    {
        return Err(PyValueError::new_err("inconsistent trick totals"));
    }
    contract_utility_value(kind, target, side_tricks, declarer_tricks)
        .map_err(PyValueError::new_err)
}

#[pyfunction]
#[pyo3(signature = (contract, target, tricks_won, declarer, partner=None, miserie_players=None))]
pub(super) fn score_game_fast(
    contract: &str,
    target: u8,
    tricks_won: Vec<u8>,
    declarer: u8,
    partner: Option<u8>,
    miserie_players: Option<Vec<u8>>,
) -> PyResult<(Option<i32>, Vec<i32>)> {
    let declarer = PlayerId::try_from(declarer).map_err(PyValueError::new_err)?;
    let partner = partner
        .map(PlayerId::try_from)
        .transpose()
        .map_err(PyValueError::new_err)?;
    if tricks_won.len() != 4 || tricks_won.iter().map(|v| *v as usize).sum::<usize>() > 13 {
        return Err(PyValueError::new_err(
            "scoring requires four trick totals summing to at most 13",
        ));
    }
    let won: [u8; 4] = tricks_won
        .try_into()
        .map_err(|_| PyValueError::new_err("four trick totals required"))?;
    let contract = if contract == "Vraag" && partner.is_none() {
        "Vraag alleen"
    } else {
        contract
    };
    let kind = ContractKind::parse(contract).map_err(PyValueError::new_err)?;
    kind.validate_partner(declarer, partner)
        .map_err(PyValueError::new_err)?;
    kind.validate_target(contract, target)
        .map_err(PyValueError::new_err)?;
    let mask =
        declarer_mask(kind, declarer, miserie_players.as_deref()).map_err(PyValueError::new_err)?;
    if !scoring::payouts_fixed(
        kind,
        target,
        declarer.0,
        mask,
        won,
        13 - won.iter().sum::<u8>(),
    ) {
        return Err(PyValueError::new_err(
            "remaining tricks can change settlement",
        ));
    }
    let (utility, changes) = scoring::settle(won, kind, target, declarer, partner, mask)
        .map_err(PyValueError::new_err)?;
    debug_assert_eq!(changes.iter().sum::<i32>(), 0);
    Ok((utility, changes.to_vec()))
}
