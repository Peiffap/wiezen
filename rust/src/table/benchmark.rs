//! Time one private decision. Reconstruct the table outside the measured
//! interval. Only the harness sees the original deal seed or the future.
use super::{
    baseline,
    game::{self, Phase},
    player::Policy,
    positions,
};
use crate::budget::{self, Plan};
use pyo3::{exceptions::PyValueError, prelude::*, types::PyDict};
use std::time::Instant;

#[pyfunction]
#[pyo3(signature=(seed,prefix,observation,engine,ms,search_seed,fixed=0,profile=None,*,trace_bids=false,comparisons=false,focus=None))]
#[allow(clippy::too_many_arguments)]
pub(super) fn position_search<'py>(
    py: Python<'py>,
    seed: u64,
    prefix: Vec<usize>,
    observation: &str,
    engine: &str,
    ms: u64,
    search_seed: u64,
    fixed: usize,
    profile: Option<&crate::profile::SearchProfile>,
    trace_bids: bool,
    comparisons: bool,
    focus: Option<usize>,
) -> PyResult<Bound<'py, PyDict>> {
    let g = positions::replay(seed, &prefix).map_err(PyValueError::new_err)?;
    if positions::fingerprint(&g) != observation || search_seed == seed {
        return Err(PyValueError::new_err(
            "changed position or reused deal seed",
        ));
    }
    let legal = g.legal();
    let review = matches!(engine, "review" | "ordered_review" | "signal_only_review");
    let details_requested = ((review && legal.len() > 1) || comparisons || focus.is_some())
        && g.phase != Phase::Exchange;
    let focus = focus
        .map(|a| {
            legal
                .iter()
                .position(|&id| id == a)
                .filter(|_| g.phase != Phase::Exchange)
                .ok_or_else(|| PyValueError::new_err("illegal focus action"))
        })
        .transpose()?;
    let stratified = matches!(engine, "stratified" | "stratified_ranks");
    let policy = match engine {
        "ordered_review" => Policy::named("ordered").map_err(PyValueError::new_err)?,
        "review" | "bounded_replies" | "signal_only" | "signal_only_review" => Policy::RustA,
        "stratified" => Policy::FixedShortlist,
        "stratified_ranks" => Policy::ContractRanks,
        name => Policy::named(name).map_err(PyValueError::new_err)?,
    };
    if fixed > 4096 || !(1..=if g.bidding() { 120000 } else { 30000 }).contains(&ms) {
        return Err(PyValueError::new_err("unsupported clock or fixed work"));
    }
    let mut counters = policy.work();
    counters.auction.fitted_replies &= !matches!(engine, "signal_only" | "signal_only_review");
    counters.auction.bounded = engine == "bounded_replies";
    if trace_bids {
        counters.auction.trace = Some(Vec::new());
    }
    let mut visits = 0;
    let mut details = baseline::Review::default();
    let (choice, elapsed) = py
        .detach(|| -> Result<_, String> {
            let start = Instant::now();
            let choice = if legal.len() == 1 && !details_requested {
                legal[0]
            } else if details_requested || fixed > 0 || stratified || profile.is_some() {
                let plan = Plan {
                    cancel: None,
                    started: start,
                    millis: ms,
                    seed: search_seed,
                    fixed,
                    review,
                    focus,
                    stratified,
                    profile,
                };
                baseline::select(
                    &g,
                    plan,
                    &mut counters,
                    details_requested.then_some(&mut details),
                )?
            } else {
                baseline::choose(&g, ms, search_seed, &mut counters)?
            };
            if (legal.len() > 1 || details_requested) && g.phase != Phase::Exchange {
                visits = budget::last_tree_visits();
            }
            Ok((choice, start.elapsed().as_secs_f64() * 1000.))
        })
        .map_err(PyValueError::new_err)?;
    let out = PyDict::new(py);
    if matches!(engine, "ordered" | "ordered_review") {
        out.set_item("policy", crate::ordered::ID)?;
    }
    if profile.is_some() {
        let hand = g.hands[g.actor().unwrap() as usize];
        out.set_item("hand", hand.cards().map(|c| c.text()).collect::<Vec<_>>())?;
        out.set_item("turned", g.auction.turned.text())?;
        out.set_item("dealer", g.auction.dealer)?;
        out.set_item(
            "declaration",
            g.declaration.map(|(name, caller, _)| (name, caller)),
        )?;
    }
    if g.phase == Phase::Play {
        out.set_item(
            "representatives",
            baseline::card_choices(&g, counters.contract_ranks).representatives(),
        )?;
    }
    out.set_item("choice", choice)?;
    out.set_item("value", counters.estimate)?;
    out.set_item("positive", counters.positive)?;
    out.set_item("elapsed_ms", elapsed)?;
    out.set_item("visits", visits)?;
    out.set_item(
        "draws",
        counters.draws + counters.auction.draws + counters.auction.confirmations,
    )?;
    out.set_item("confirmations", counters.auction.confirmations)?;
    out.set_item("full", counters.full + counters.auction.full)?;
    out.set_item("grouped", counters.grouped_cards)?;
    out.set_item(
        "eliminated",
        counters.eliminated + counters.auction.eliminated,
    )?;
    if let Some(trace) = counters.auction.trace {
        let mut rows = Vec::new();
        for entry in trace {
            let row = PyDict::new(py);
            row.set_item(
                "action",
                if g.phase == Phase::Alone {
                    game::ACCEPT
                } else {
                    game::bid_id(entry.bid)
                },
            )?;
            row.set_item("reason", entry.reason)?;
            for (name, st) in [("screen", entry.screen), ("confirm", entry.confirmation)] {
                row.set_item(format!("{name}_n"), st.n)?;
                row.set_item(format!("{name}_ess"), st.effective_n())?;
                row.set_item(format!("{name}_ev"), (st.n > 0).then(|| st.mean()))?;
            }
            row.set_item("witness", entry.comparison.map(|c| game::bid_id(c.0)))?;
            row.set_item("gap", entry.comparison.map(|c| c.1))?;
            row.set_item("gap_se", entry.comparison.and_then(|c| c.2))?;
            row.set_item(
                "threshold",
                entry.comparison.map(|c| c.3).filter(|x| x.is_finite()),
            )?;
            rows.push(row);
        }
        out.set_item("bid_trace", rows)?;
    }
    if details_requested {
        let indices = legal
            .iter()
            .map(|id| {
                details
                    .actions
                    .iter()
                    .position(|r| r.0 == *id)
                    .ok_or_else(|| PyValueError::new_err("comparison missed a legal action"))
            })
            .collect::<PyResult<Vec<_>>>()?;
        let actions: Vec<_> = indices.iter().map(|&i| details.actions[i]).collect();
        let gaps: Vec<_> = indices.iter().map(|&i| details.gaps[i]).collect();
        out.set_item("gap_se", gaps.iter().map(|g| g.se).collect::<Vec<_>>())?;
        if comparisons || focus.is_some() {
            out.set_item(
                "allocation",
                if review || (counters.auction.fitted_replies && g.bidding() && legal.contains(&53))
                {
                    "exhaustive"
                } else if counters.auction.adaptive {
                    "paired"
                } else {
                    "original"
                },
            )?;
            let rows = gaps
                .iter()
                .map(|g| {
                    let row = PyDict::new(py);
                    crate::bindings::comparison(&row, *g)?;
                    Ok(row)
                })
                .collect::<PyResult<Vec<_>>>()?;
            out.set_item("comparisons", rows)?;
        }
        out.set_item("effective", details.effective)?;
        out.set_item(
            "positive_actions",
            actions.iter().map(|r| r.3).collect::<Vec<_>>(),
        )?;
        out.set_item(
            "actions",
            actions.iter().map(|r| (r.0, r.1, r.2)).collect::<Vec<_>>(),
        )?;
    } else {
        out.set_item("actions", Vec::<usize>::new())?;
    }
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;
    use rand::{rngs::StdRng, SeedableRng};

    #[test]
    fn identical_pass_evidence_preserves_every_card_price_and_trajectory() {
        // Four passes over Troel give every seat the same likelihood row.
        // The compulsory diamond ace supplies no voluntary card evidence.
        let g = positions::replay((87 << 56) + 12, &[52, 52, 52, 52, 38]).unwrap();
        let run = |name| {
            let mut work = Policy::named(name).unwrap().work();
            let mut review = baseline::Review::default();
            let mut plan = Plan::timed(Instant::now(), 1, (88 << 56) + 3);
            plan.fixed = 12;
            plan.review = true;
            let choice = baseline::select(&g, plan, &mut work, Some(&mut review)).unwrap();
            assert_eq!(review.effective, 12.);
            (choice, review.actions, budget::last_tree_visits())
        };
        assert_eq!(run("inference"), run("uniform"));
    }

    #[test]
    fn constant_bid_factors_leave_the_contract_continuation_unchanged() {
        let seed = (87 << 56) + 12;
        let g = positions::replay(seed, &[52; 4]).unwrap();
        let mut state = positions::replay(seed, &[]).unwrap().auction;
        let mut model = crate::Belief::default();
        for &(seat, bid) in &g.bids {
            model.bid(state, seat, bid);
            state.advance(seat, bid);
        }
        let run = |belief| {
            budget::reset_visits();
            let won = crate::search::play_contract(
                g.hands,
                g.spec.unwrap(),
                state.dealer,
                state.turned,
                g.declaration,
                &mut StdRng::seed_from_u64(331),
                false,
                belief,
            )
            .unwrap();
            (won, budget::last_tree_visits())
        };
        assert_eq!(run(Some(&model)), run(None));
    }

    #[test]
    fn fixed_search_ignores_actual_opponent_cards() {
        for scenario in [
            "opening", "reopened", "alone", "swapped", "multi", "late", "troel", "open",
        ] {
            let (seed, prefix) = (0..200)
                .find_map(|s| positions::generate(s, scenario).unwrap().map(|r| (s, r.0)))
                .unwrap();
            let g = positions::replay(seed, &prefix).unwrap();
            let other = g.sample(&mut StdRng::seed_from_u64(31)).unwrap();
            let run = |game, stratified, inference| {
                let mut work = baseline::Work {
                    inference,
                    ..Default::default()
                };
                let mut review = baseline::Review::default();
                let plan = Plan {
                    cancel: None,
                    started: Instant::now(),
                    millis: 1,
                    seed: 54321,
                    fixed: 3,
                    profile: None,
                    review: true,
                    focus: None,
                    stratified,
                };
                let id = baseline::select(game, plan, &mut work, Some(&mut review)).unwrap();
                assert_eq!(review.actions.len(), g.legal().len());
                assert!(review.actions.iter().all(|row| row.2 == 3));
                (id, review.actions, budget::last_tree_visits())
            };
            for (stratified, inference) in [
                (false, None),
                (true, None),
                (false, Some(baseline::Inference::Pairwise)),
                (false, Some(baseline::Inference::FollowCount)),
                (false, Some(baseline::Inference::Ordered)),
            ] {
                assert_eq!(
                    run(&g, stratified, inference),
                    run(&other, stratified, inference),
                    "{scenario}"
                );
            }
        }
    }
    #[test]
    fn two_observer_choices_survive_a_hidden_swap_until_disclosure() {
        // Same Piccolo as the live/replay test. Swap S5 and S4 before the
        // auction so even the initial hands belong to different deals.
        let mut a = game::Game::deal(13);
        let mut hands = a.hands;
        let x = crate::Card::parse("S5").unwrap();
        let y = crate::Card::parse("S4").unwrap();
        for (seat, from, to) in [(1, x, y), (2, y, x)] {
            assert!(hands[seat].remove(from));
            hands[seat].insert(to).unwrap();
        }
        let mut b = game::Game::start(hands, a.auction.dealer, a.auction.turned);
        let observe = |g: &game::Game| {
            let mut work = Policy::RustA.work();
            let mut prices = baseline::Review::default();
            let mut plan = Plan::timed(Instant::now(), 1, 4);
            plan.fixed = 1;
            let choice = baseline::select(g, plan, &mut work, Some(&mut prices)).unwrap();
            assert_eq!(prices.actions.len(), g.legal().len());
            assert!(prices.actions.iter().all(|row| row.2 == 1));
            (choice, prices.actions, budget::last_tree_visits())
        };
        // Seat 0 follows H9, then leads after HK, H10 and H2.
        for prefix in [&[55, 52, 52, 52, 7][..], &[11, 8, 0]] {
            a = positions::replay_from(a, prefix).unwrap();
            b = positions::replay_from(b, prefix).unwrap();
            assert_eq!((a.actor(), b.actor()), (Some(0), Some(0)));
            assert_ne!(a.hands, b.hands);
            assert_eq!(a.hands[0], b.hands[0]);
            assert_eq!(positions::fingerprint(&a), positions::fingerprint(&b));
            assert_eq!(a.legal(), b.legal());
            assert_eq!(
                baseline::card_choices(&a, false).representatives(),
                baseline::card_choices(&b, false).representatives()
            );
            assert_eq!(observe(&a), observe(&b));
        }
        // SA, the two swapped replies and S2. The remaining hands now
        // coincide but seat 0 has observed different owners of the two cards.
        a = positions::replay_from(a, &[51, 42, 41, 39]).unwrap();
        b = positions::replay_from(b, &[51, 41, 42, 39]).unwrap();
        assert_eq!((a.actor(), b.actor()), (Some(0), Some(0)));
        assert_eq!(a.hands, b.hands);
        assert_ne!(positions::fingerprint(&a), positions::fingerprint(&b));
    }

    #[test]
    fn follow_weights_match_reconstructed_legal_choices() {
        let mut rng = StdRng::seed_from_u64(7842);
        for scenario in [
            "ordinary_play",
            "swapped",
            "refused",
            "open",
            "troel",
            "void",
        ] {
            let (seed, prefix) = (0..4096)
                .find_map(|s| positions::generate(s, scenario).unwrap().map(|r| (s, r.0)))
                .unwrap();
            let g = positions::replay(seed, &prefix).unwrap();
            let spec = g.spec.unwrap();
            let mut model = baseline::Inference::FollowCount.prior(0);
            model.plays(spec, &g.records);
            for _ in 0..8 {
                let mut sample = g.sample(&mut rng).unwrap();
                let mut updated = model.clone();
                for _ in 0..8 {
                    if sample.phase == Phase::Done {
                        break;
                    }
                    // Restore each post-exchange holding and replay forwards.
                    // Count legal cards directly, without using the bit masks.
                    let mut hands = sample.hands;
                    for &(p, c) in &sample.records {
                        hands[p as usize].insert(c).unwrap();
                    }
                    let mut pos =
                        crate::search::Position::new(spec, [0; 4], &crate::Trick::default());
                    let mut counts = [1f64; 4];
                    for (i, &(p, c)) in sample.records.iter().enumerate() {
                        let hand = &mut hands[p as usize];
                        let legal = pos.legal(*hand);
                        assert_eq!(pos.next, p);
                        assert!(legal.contains(c));
                        if i % 4 != 0 && c.suit == sample.records[i - i % 4].1.suit {
                            counts[p as usize] *= f64::from(legal.len());
                        }
                        hand.remove(c);
                        pos.play(c);
                    }
                    for observer in 0..4 {
                        let product = counts
                            .iter()
                            .enumerate()
                            .filter(|(p, _)| *p != observer)
                            .map(|(_, n)| n)
                            .product::<f64>();
                        let actual = updated.weight(&sample.hands, observer as u8);
                        assert!((actual * product.sqrt() - 1.).abs() < 1e-12, "{scenario}");
                    }
                    let actor = sample.actor().unwrap();
                    let action = sample.legal()[0];
                    updated.follows.as_mut().unwrap().record(
                        actor,
                        sample.trick.lead_suit(),
                        crate::Card::from_index(action as u8),
                    );
                    sample.step(action).unwrap();
                }
            }
        }
    }
}
