//! One advisory boundary. Observation contains only the actor's information.
//! A known outer deal for postgame analysis is a separate search setting.
use super::*;
use evidence::{play_evidence, review_hands};
use pyo3::{exceptions::PyValueError, types::PyDict};

type Hands = HashMap<PlayerId, Hand>;
pub(super) type Rows = Vec<Py<PyDict>>;
use public_auction::Action;

#[derive(FromPyObject)]
pub(super) struct Observation {
    hand: Hand,
    dealer: Option<u8>,
    turned_card: Option<Card>,
    bids: Vec<Action>,
    declaration: Option<(String, u8, Option<u8>)>,
    phase: String,
    play: Option<PlayState>,
}

#[derive(FromPyObject)]
struct PlayState {
    seat: PlayerId,
    played_records: Vec<(PlayerId, Card)>,
    trump: Option<String>,
    voids: HashMap<u8, Vec<String>>,
    contract: String,
    target: u8,
    declarer: u8,
    partner: Option<u8>,
    miserie_players: Option<Vec<u8>>,
    open_hands: Hands,
    exchange: Option<(Card, Card, u8)>,
    refused: Vec<(Card, u8)>,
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

impl PlayState {
    fn spec(&self, leader: PlayerId, hand: Hand) -> PyResult<ContractSpec> {
        let declarer = PlayerId::try_from(self.declarer).map_err(PyValueError::new_err)?;
        let partner = self
            .partner
            .map(PlayerId::try_from)
            .transpose()
            .map_err(PyValueError::new_err)?;
        let trump = parse_trump(self.trump.as_deref()).map_err(PyValueError::new_err)?;
        ContractSpec::from_prefix(
            declarer,
            partner,
            ContractKind::resolve(&self.contract, Some(self.target), partner.is_some())
                .map_err(PyValueError::new_err)?,
            trump,
            leader,
            self.played_records.first().map(|p| p.1),
            (leader == self.seat).then_some(hand),
            self.miserie_players.as_deref(),
        )
        .map_err(PyValueError::new_err)
    }
}

/// No search settings or hidden hands cross the replay boundary.
#[pyclass]
pub(super) struct PublicCursor(search::Cursor<'static>);

#[derive(IntoPyObject)]
struct Frame {
    hand: u64,
    played: u64,
    public: [u64; 4],
    won: [u32; 4],
    groups: Vec<(u8, usize)>,
    follows: Option<bool>,
}

#[pymethods]
impl PublicCursor {
    #[staticmethod]
    fn coordinates(
        bids: Vec<PlayerId>,
        alone: Option<PlayerId>,
        plays: Vec<PlayerId>,
    ) -> search::Coordinates {
        search::Cursor::coordinates(&bids, alone, &plays)
    }

    #[new]
    fn new(observation: Observation, leader: PlayerId) -> PyResult<Self> {
        let state = observation
            .play
            .ok_or_else(|| PyValueError::new_err("missing play state"))?;
        if state.seat.0 != 0 || !state.played_records.is_empty() {
            return Err(PyValueError::new_err(
                "start replay before play at seat zero",
            ));
        }
        let spec = state.spec(leader, observation.hand)?;
        let dealer = observation
            .dealer
            .map(PlayerId::try_from)
            .transpose()
            .map_err(PyValueError::new_err)?;
        if state
            .open_hands
            .keys()
            .any(|p| spec.kind != ContractKind::MiserieOnTable || !spec.independent[p.0 as usize])
        {
            return Err(PyValueError::new_err(
                "only open Miserie declarers expose their hands",
            ));
        }
        let mut public = evidence::seat_map(state.open_hands);
        if spec.kind == ContractKind::MiserieOnTable && spec.independent[0] {
            public[0] = observation.hand;
        }
        let swap = evidence::public_cards(
            &mut public,
            &[],
            spec.kind,
            spec.independent,
            dealer,
            observation.turned_card,
            state.exchange,
            state.refused,
        )
        .map_err(PyValueError::new_err)?;
        let declaration = spec
            .public_declaration(observation.declaration)
            .map_err(PyValueError::new_err)?;
        Ok(Self(search::Cursor {
            observer: state.seat,
            position: search::Position::new(spec, [0; 4], &Trick::default()),
            hand: observation.hand,
            evidence: search::Evidence {
                belief: None,
                contract_ranks: false,
                public,
                played: [Hand::default(); 4],
                voids: [0; 4],
                declaration,
                opening: spec.forced_opening.map(|x| x.card),
                complete: observation.turned_card.is_some(),
                swap,
            },
        }))
    }

    fn before(&mut self, prior: Vec<(PlayerId, Card)>, chosen: Option<Card>) -> PyResult<Frame> {
        // Commit only a fully valid step. The choice cannot alter its own view.
        let mut cursor = self.0;
        for (seat, card) in prior {
            cursor.advance(seat, card).map_err(PyValueError::new_err)?;
        }
        let (legal, choices, follows) = cursor.choices().map_err(PyValueError::new_err)?;
        let evidence = cursor.evidence;
        let frame = Frame {
            hand: cursor.hand.0,
            played: evidence.played.iter().fold(0, |bits, h| bits | h.0),
            public: evidence.public.map(|h| h.0),
            won: cursor.position.won.map(u32::from),
            groups: legal
                .cards()
                .map(|card| (card.index(), choices.representative(card)))
                .collect(),
            follows,
        };
        if let Some(card) = chosen {
            cursor
                .advance(cursor.observer, card)
                .map_err(PyValueError::new_err)?;
        }
        self.0 = cursor;
        Ok(frame)
    }
}

pyo3::import_exception!(concurrent.futures, CancelledError);

// A recorded move supplies a focus. Only these postgame searches can
// request longer clocks than the live sliders allow.
fn decision_clock(requested: u64, play: bool, focused: bool) -> u64 {
    let limit = if focused {
        u64::from(u32::MAX) * 1000
    } else if play {
        30_000
    } else {
        120_000
    };
    requested.min(limit)
}

#[test]
fn deeper_review_keeps_live_clocks_bounded() {
    for (play, limit, deeper) in [(true, 30_000, 40_000), (false, 120_000, 240_000)] {
        assert_eq!(decision_clock(deeper, play, false), limit);
        assert_eq!(decision_clock(deeper, play, true), deeper);
        assert_eq!(decision_clock(500, play, true), 500);
    }
}

#[pyfunction]
#[pyo3(signature = (observation, config, profile=None, *, cancel=None, adaptive_auction=true, focus=None, ordered_auction=false))]
#[allow(clippy::too_many_arguments)]
pub(super) fn evaluate(
    py: Python<'_>,
    mut observation: Observation,
    config: SearchConfig,
    profile: Option<&profile::SearchProfile>,
    cancel: Option<&budget::SearchCancelToken>,
    adaptive_auction: bool,
    focus: Option<&Bound<'_, PyAny>>,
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
    let millis = decision_clock(
        config.time_budget_ms,
        observation.play.is_some(),
        focus.is_some(),
    );
    let mut plan = budget::Plan::timed(started, millis, config.seed);
    plan.profile = profile;
    plan.cancel = cancel;
    plan.review = config.exhaust_candidates;
    let belief = ordered_auction.then(|| {
        Belief::ordered(ordered::Config::candidate(
            plan.seed,
            config.fixed_hands.is_some(),
        ))
    });
    let rows = match (observation.phase.as_str(), observation.play.take()) {
        ("play", Some(state)) => cards(
            py,
            observation,
            state,
            config,
            plan,
            adaptive_auction,
            focus.map(|x| x.extract()).transpose()?,
            belief,
        )
        .map(|rows| (rows, None)),
        ("auction" | "ask_alone", None) => bids(
            py,
            observation,
            config,
            plan,
            adaptive_auction,
            focus.map(|x| x.extract::<String>()).transpose()?.as_deref(),
            belief,
        ),
        _ => return Err(PyValueError::new_err("phase and play state disagree")),
    };
    // A worker may have finished, timed out or stopped mid-sweep. Once
    // cancelled, no result (including a forced move) can cross the boundary.
    check_cancel()?;
    finish_rows(
        py,
        rows?,
        started.elapsed().as_secs_f64(),
        budget::last_tree_visits(),
    )
}

pub(super) fn finish_rows(
    py: Python<'_>,
    (mut rows, redeal): (Rows, Option<auction::Redeal>),
    elapsed: f64,
    visits: u64,
) -> PyResult<Rows> {
    for row in &rows {
        row.bind(py).set_item("elapsed_seconds", elapsed)?;
        row.bind(py).set_item("elapsed_ms", elapsed * 1000.)?;
        row.bind(py).set_item("tree_visits", visits)?;
    }
    if let Some(redeal) = redeal {
        // This exact outside option shares every paired observation but
        // incurs no additional simulation, visits or elapsed time.
        let row = estimate(py, 0., 0., 0, 0., Some(0.))?;
        row.set_item("action", "Redeal")?;
        row.set_item("success_probability", 0.)?;
        for key in [
            "trump",
            "stands_probability",
            "contract_probability",
            "contract_expected_score",
            "initial_score",
            "confirmed",
        ] {
            row.set_item(key, py.None())?;
        }
        for key in [
            "evaluated_samples",
            "initial_samples",
            "confirmation_samples",
            "contract_samples",
            "tree_visits",
            "elapsed_seconds",
            "elapsed_ms",
        ] {
            row.set_item(key, 0)?;
        }
        review_comparison(&row, redeal.gap, redeal.first, true)?;
        rows.insert(usize::from(!redeal.first), row.unbind());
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

pub(super) fn comparison(row: &Bound<'_, PyDict>, gap: decision::Gap) -> PyResult<()> {
    row.set_item("paired_gap", gap.points)?;
    row.set_item("paired_se", gap.se)?;
    row.set_item("paired_samples", gap.samples)?;
    row.set_item("paired_stage", gap.stage)?;
    row.set_item("contender", gap.contender)
}

fn review_comparison(
    row: &Bound<'_, PyDict>,
    gap: decision::Gap,
    same: bool,
    exact: bool,
) -> PyResult<()> {
    let a = gap.assess(same, exact);
    comparison(row, a.gap)?;
    row.set_item("paired", a.paired)?;
    row.set_item("unresolved", a.unresolved)
}

#[derive(FromPyObject)]
#[pyo3(from_item_all)]
pub(super) struct ReviewRow {
    expected_score: f64,
    #[pyo3(default)]
    representative: Option<String>,
    #[pyo3(default)]
    paired_gap: Option<f64>,
    #[pyo3(default)]
    paired_se: Option<f64>,
    #[pyo3(default)]
    paired_samples: u64,
    #[pyo3(default)]
    paired_stage: Option<String>,
    #[pyo3(default)]
    exact: bool,
    #[pyo3(default = true)]
    contender: bool,
}

/// Only two rows cross back from the review worker. Labels are opaque action
/// identities, including the suit of a bid. No card or hand parsing here.
#[pyfunction]
#[pyo3(signature=(best, played, *, actor, forced, fixed, threshold, previous=None))]
#[allow(clippy::too_many_arguments)]
pub(super) fn grade_review<'py>(
    py: Python<'py>,
    best: (String, ReviewRow),
    played: (String, ReviewRow),
    actor: u8,
    forced: bool,
    fixed: bool,
    threshold: f64,
    previous: Option<&str>,
) -> PyResult<(Bound<'py, PyDict>, &'static str)> {
    let (best_name, top) = best;
    let (chosen, row) = played;
    let review = decision::Review {
        best: &best_name,
        chosen: &chosen,
        equivalent: row.representative.is_some() && row.representative == top.representative,
        actor,
        forced,
        fixed,
        threshold,
        previous,
    };
    let gap = decision::Gap {
        points: row.paired_gap,
        se: row.paired_se,
        samples: row.paired_samples,
        contender: row.contender,
        ..Default::default()
    };
    let (assessment, verdict) = review.grade(gap, row.exact);
    let result = PyDict::new(py);
    result.set_item("best", if review.equivalent { chosen } else { best_name })?;
    result.set_item("actual", row.expected_score)?;
    result.set_item("preferred", top.expected_score)?;
    result.set_item("initial", false)?;
    result.set_item("paired", assessment.paired)?;
    result.set_item("paired_samples", gap.samples)?;
    result.set_item("paired_stage", row.paired_stage)?;
    result.set_item("paired_se", assessment.gap.se)?;
    result.set_item("unresolved", assessment.unresolved)?;
    result.set_item(
        "gap",
        if assessment.paired {
            assessment.gap.points.unwrap()
        } else {
            top.expected_score - row.expected_score
        },
    )?;
    Ok((result, verdict))
}

fn bids(
    py: Python<'_>,
    observation: Observation,
    config: SearchConfig,
    mut plan: budget::Plan<'_>,
    adaptive_auction: bool,
    focus: Option<&str>,
    mut belief: Option<Belief>,
) -> PyResult<(Rows, Option<auction::Redeal>)> {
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
    let dealer = PlayerId::try_from(dealer).map_err(PyValueError::new_err)?;
    let mut known = [Hand::default(); 4];
    known[0] = hand;
    if known[0].len() != 13 {
        return Err(PyValueError::new_err(
            "auction analysis requires exactly 13 cards",
        ));
    }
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
    state.ranks.strict = contract_ranks;
    let mut history = Vec::new();
    for (seat, action, joins, trump) in bids {
        let prefix = state;
        let bid = state
            .replay(seat, &action, joins, trump.as_deref())
            .map_err(PyValueError::new_err)?;
        // Replay every action for legality. No likelihood weighting when
        // the outer deal is known, even if an earlier choice was surprising.
        if let Some(b) = &mut belief {
            b.bid(prefix, seat, bid);
        } else if seat != 0 && !fixed {
            history.push((prefix, seat, bid));
        }
    }
    if let (true, Some(b)) = (alone, &mut belief) {
        b.accepted(0, state);
    }
    if let Some(name) = focus {
        plan.focus = Some(if alone {
            match name {
                "Vraag alleen" => 0,
                "Redeal" => 1,
                _ => return Err(PyValueError::new_err("illegal focus bid")),
            }
        } else {
            state
                .legal_bids()
                .iter()
                .position(|&b| auction::label(b, false) == name)
                .ok_or_else(|| PyValueError::new_err("illegal focus bid"))?
        });
    }
    let joint_ask = !fixed && !alone && !contract_ranks && adaptive_auction && belief.is_none();
    let results = py
        .detach(|| {
            let mut rows = auction::evaluate(
                state,
                known,
                declaration,
                &history,
                alone,
                plan,
                &mut auction::AuctionWork {
                    joint_ask,
                    convention: if belief.is_none() {
                        auction::convention::Profile::REFERENCE
                    } else {
                        Default::default()
                    },
                    adaptive: adaptive_auction,
                    belief,
                    ..Default::default()
                },
            )?;
            // Player-view reviews keep the sampled recommendation separate from EV.
            if joint_ask {
                auction::convention::select(state, hand, plan.seed, &mut rows)?;
            }
            Ok::<_, String>(rows)
        })
        .map_err(PyValueError::new_err)?;

    bid_rows(py, state, &results)
}

pub(super) fn bid_rows(
    py: Python<'_>,
    state: AuctionState,
    results: &[auction::BidResult],
) -> PyResult<(Rows, Option<auction::Redeal>)> {
    let redeal = results.first().and_then(|r| r.redeal);
    let alone = redeal.is_some();
    let rows = results
        .iter()
        .enumerate()
        .map(|(i, r)| {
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
            if let Some(keep) = r.vraag_probability {
                row.set_item("vraag_probability", keep)?;
            }
            if let Some(join) = r.meegaan_probability {
                row.set_item("meegaan_probability", join)?;
            }
            row.set_item("initial_score", r.initial)?;
            row.set_item("initial_samples", r.initial_count)?;
            row.set_item("confirmed", r.finalist)?;
            row.set_item("confirmation_samples", r.confirmed_count)?;
            row.set_item("evaluated_samples", r.initial_count + r.confirmed_count)?;
            review_comparison(
                &row,
                r.gap,
                i == 0 && !redeal.is_some_and(|r| r.first),
                false,
            )?;
            Ok(row.unbind())
        })
        .collect::<PyResult<_>>()?;
    Ok((rows, redeal))
}

#[allow(clippy::too_many_arguments)]
fn cards(
    py: Python<'_>,
    observation: Observation,
    state: PlayState,
    config: SearchConfig,
    mut plan: budget::Plan<'_>,
    adaptive: bool,
    focus: Option<Card>,
    mut belief: Option<Belief>,
) -> PyResult<Rows> {
    let Observation {
        hand,
        dealer,
        turned_card,
        bids,
        declaration,
        ..
    } = observation;
    let leader = state.played_records.first().map_or(state.seat, |p| p.0);
    let spec = state.spec(leader, hand)?;
    let ContractSpec {
        kind, independent, ..
    } = spec;
    let PlayState {
        seat,
        played_records,
        voids,
        open_hands,
        exchange,
        refused,
        ..
    } = state;
    let SearchConfig {
        min_samples,
        contract_ranks,
        fixed_hands,
        ..
    } = config;
    let mut known = [Hand::default(); 4];
    known[seat.0 as usize] = hand;
    let dealer = dealer
        .map(PlayerId::try_from)
        .transpose()
        .map_err(PyValueError::new_err)?;
    let records = rules_api::parse_records(played_records)?;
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
    if known[seat.0 as usize].len() as usize + records.iter().filter(|(p, _)| *p == seat.0).count()
        != 13
    {
        return Err(PyValueError::new_err("incomplete acting hand"));
    }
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
    let played_by = play_history(&records, &mut void_mask).map_err(PyValueError::new_err)?;
    let declared = spec
        .public_declaration(declaration)
        .map_err(PyValueError::new_err)?;
    let opening = spec.forced_opening.map(|x| x.card);
    let fixed = fixed_hands.is_some();
    if let Some(raw) = fixed_hands {
        known = review_hands(raw, known, played_by).map_err(PyValueError::new_err)?;
    }
    let complete = fixed || turned_card.is_some();
    let sampler = DealSampler::from_history(
        known, played_by, void_mask, declared, opening, complete, swap,
    )
    .map_err(PyValueError::new_err)?;
    // Replay the ordered prefix through the same transitions used by the table.
    let position = search::Position::replay(spec, &records).map_err(PyValueError::new_err)?;
    if position.next != seat.0 {
        return Err(PyValueError::new_err("acting player is not next in trick"));
    }
    let legal = position.legal(private);
    if legal.len() == 0 {
        return Ok(Vec::new());
    }
    if let Some(card) = focus {
        plan.focus = Some(
            legal
                .cards()
                .position(|c| c == card)
                .ok_or_else(|| PyValueError::new_err("illegal focus card"))?,
        );
    }
    for (p, label, _, suit) in &bids {
        PlayerId::try_from(*p).map_err(PyValueError::new_err)?;
        BidAction::parse(label).map_err(PyValueError::new_err)?;
        parse_trump(suit.as_deref()).map_err(PyValueError::new_err)?;
    }
    if let (Some(b), Some(d), Some(card)) = (&mut belief, dealer, turned_card) {
        let anonymous = declared.map(|(label, p, _)| (label, p, None));
        let state = AuctionState::new(d, card, &[], anonymous).map_err(PyValueError::new_err)?;
        replay_card_bids(b, state, &bids, spec);
    }
    let settled = position.settled();
    let evidence = search::Evidence {
        belief: belief.as_ref(),
        contract_ranks,
        public,
        played: played_by,
        voids: void_mask,
        declaration: declared,
        opening,
        complete,
        swap,
    };
    let choices = evidence.choices(position, legal);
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
                adaptive,
            )
        })
        .map_err(PyValueError::new_err)?
    };
    card_rows(py, spec, seat, &results, Card::index)
}

pub(super) fn card_rows<'py, T: IntoPyObject<'py>>(
    py: Python<'py>,
    spec: ContractSpec,
    seat: PlayerId,
    results: &[decision::CardResult],
    card: fn(Card) -> T,
) -> PyResult<Rows> {
    let declaring = seat == spec.declarer || Some(seat) == spec.partner;
    let multi = spec.independent.iter().filter(|v| **v).count() > 1;
    results
        .iter()
        .map(|r| {
            let row = estimate(
                py,
                r.points,
                r.positive,
                r.samples,
                r.effective,
                r.standard_error,
            )?;
            row.set_item("card", card(r.card))?;
            row.set_item("expected_value", spec.export_value(seat, r.points))?;
            review_comparison(
                &row,
                r.gap,
                r.alias.unwrap_or(r.card) == results[0].card,
                r.samples == 0,
            )?;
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
            row.set_item("representative", card(r.alias.unwrap_or(r.card)))?;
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
    let (kind, _) =
        ContractKind::resolve(contract, Some(target), true).map_err(PyValueError::new_err)?;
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
    let won = rules_api::totals(tricks_won)?;
    let (kind, _) = ContractKind::resolve(contract, Some(target), partner.is_some())
        .map_err(PyValueError::new_err)?;
    kind.validate_partner(declarer, partner)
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

/// Legacy card observations can omit parts of the auction. Only a
/// contiguous prefix can establish what a bidder was choosing between.
/// A later partner disclosure never enters that actor's initial view.
fn replay_card_bids(
    belief: &mut Belief,
    mut state: AuctionState,
    bids: &[Action],
    spec: ContractSpec,
) {
    for (seat, label, joins, suit) in bids {
        let prefix = state;
        // Triple-only archives leave the asker implicit in a legal join.
        let joins = if label == "Meegaan" {
            joins.or(prefix.primary)
        } else {
            *joins
        };
        let Ok(bid) = state.replay(*seat, label, joins, suit.as_deref()) else {
            return;
        };
        belief.bid(prefix, *seat, bid);
    }
    if spec.kind == ContractKind::VraagAlone
        && state.bid.action == BidAction::Vraag
        && state.primary == Some(spec.declarer.0)
        && state.next_bidder().is_none()
    {
        belief.accepted(spec.declarer.0, state);
    }
}

#[test]
fn ordered_card_prefix_keeps_only_replayable_observations() {
    let state = AuctionState::new(PlayerId(3), Card::parse("S2").unwrap(), &[], None).unwrap();
    let spec = ContractSpec::new(0, None, "Vraag alleen", 5, Some(Suit::Spades), 0).unwrap();
    let collect = |bids: &[(u8, &str, Option<u8>)]| {
        let mut belief = Belief::ordered(ordered::Config::candidate(812, false));
        let actions: Vec<_> = bids
            .iter()
            .map(|&(p, name, asker)| (p, name.to_string(), asker, None))
            .collect();
        replay_card_bids(&mut belief, state, &actions, spec);
        belief.ordered.unwrap().history.0
    };
    let ask = (0, "Vraag", None);
    assert!(collect(&[(1, "Meegaan", None)]).is_empty());
    assert_eq!(
        collect(&[ask, (2, "Pass", None), (1, "Pass", None)]).len(),
        1
    );
    assert_eq!(collect(&[ask, (1, "Meegaan", Some(3))]).len(), 1);
    let joined = collect(&[ask, (1, "Meegaan", None)]);
    assert_eq!(joined.len(), 2);
    assert_eq!(joined[1].prefix.primary, Some(0));
    let events = collect(&[ask, (1, "Pass", None), (2, "Pass", None), (3, "Pass", None)]);
    assert_eq!(events.len(), 5);
    assert_eq!(events[4].observed, ordered::Action::Accept);
    assert_eq!(events[4].actor, 0);
}

/// One native call for the whole exchange menu. No hand from a later event
/// is accepted except through the distinct hindsight argument.
#[pyfunction]
#[pyo3(signature=(hand, dealer, turned, players, refused, pending, seed, millis, fixed_hands=None))]
#[allow(clippy::too_many_arguments)]
pub(super) fn review_exchange(
    py: Python<'_>,
    hand: Hand,
    dealer: PlayerId,
    turned: Card,
    players: Vec<u8>,
    refused: Vec<(PlayerId, Card)>,
    pending: Option<Card>,
    seed: u64,
    millis: u64,
    fixed_hands: Option<Hands>,
) -> PyResult<Rows> {
    let offer = exchange_review::Offer {
        hand,
        dealer,
        turned,
        players,
        refused,
        pending,
    };
    let start = std::time::Instant::now();
    let results = py
        .detach(|| exchange_review::evaluate(offer, fixed_hands, seed, millis))
        .map_err(PyValueError::new_err)?;
    let elapsed = start.elapsed().as_millis();
    results
        .into_iter()
        .enumerate()
        .map(|(i, r)| {
            let s = r.stats;
            let row = estimate(
                py,
                s.mean(),
                s.wins_w / s.sum_w,
                s.n as usize,
                s.effective_n(),
                Some(s.standard_error()),
            )?;
            row.set_item("action", r.label)?;
            row.set_item("elapsed_ms", elapsed)?;
            row.set_item("tree_visits", budget::last_tree_visits())?;
            review_comparison(&row, r.gap, i == 0, false)?;
            Ok(row.unbind())
        })
        .collect()
}
