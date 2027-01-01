//! A validated Game already contains typed facts. Only pass the actor's
//! private hand and the public history to the shared decision kernels.
use super::game::{self, Game, Phase};
use crate::{
    auction,
    budget::Plan,
    decision::{self, Gap},
    search::Evidence,
    AuctionState, Belief, DealSampler, Hand, PlayerId,
};
use rand::{rngs::StdRng, SeedableRng};
use std::time::Instant;

#[derive(Clone, Copy)]
pub(super) enum Inference {
    Pairwise,
    FollowCount,
    Ordered,
    #[cfg(test)]
    Probe(crate::ordered::Config),
}

impl Inference {
    pub(super) fn prior(self, seed: u64) -> Belief {
        let mut belief = Belief::default();
        if matches!(self, Self::Ordered) {
            return Belief::ordered(crate::ordered::Config::candidate(seed, false));
        }
        #[cfg(test)]
        if let Self::Probe(config) = self {
            return Belief::ordered(config);
        }
        if matches!(self, Self::FollowCount) {
            belief.follows = Some(Default::default());
        }
        belief
    }
}

/// Only practice keeps the completed estimates. Move the existing rows
/// after successful selection without engaging the review search path.
#[derive(Default)]
pub(super) enum Capture {
    #[default]
    Off,
    Requested,
    Bids(AuctionState, Vec<auction::BidResult>),
    Cards(crate::ContractSpec, Vec<decision::CardResult>),
}

#[derive(Default)]
pub(super) struct Work {
    pub capture: Capture,
    pub inference: Option<Inference>,
    pub uniform: bool,
    #[cfg(test)]
    pub fixed_outer: bool,
    pub contract_ranks: bool,
    pub grouped_cards: u64,
    pub estimate: Option<f64>,
    pub positive: Option<f64>,
    pub auction: crate::auction::AuctionWork,
    pub bids: u64,
    pub bid_us: u64,
    pub bid_visits: u64,
    pub plays: u64,
    pub play_us: u64,
    pub play_visits: u64,
    pub draws: u64,
    pub full: u64,
    pub eliminated: u64,
}

pub(super) fn evidence(g: &Game) -> Evidence<'_> {
    Evidence {
        belief: None,
        contract_ranks: false,
        public: g.public,
        played: g.played,
        voids: g.voids,
        declaration: g.declaration,
        opening: g.spec.and_then(|s| s.forced_opening).map(|p| p.card),
        complete: true,
        swap: g.exchange,
    }
}

pub(super) fn card_choices(g: &Game, strict: bool) -> decision::CardChoices {
    let pos = g.position();
    let mut ev = evidence(g);
    ev.contract_ranks = strict;
    ev.choices(pos, pos.legal(g.hands[pos.next as usize]))
}

#[derive(Default)]
pub(super) struct Review {
    pub gaps: Vec<Gap>,
    pub actions: Vec<(usize, f64, usize, f64)>,
    pub effective: f64,
}

fn auction(
    g: &Game,
    actor: u8,
    plan: Plan,
    work: &mut Work,
    review: Option<&mut Review>,
) -> Result<usize, String> {
    // The shared auction kernel uses relative seats. Keep the same rotation
    // and order of hidden draws as live advice for a nonzero seat.
    let rotate = |p: u8| (p + 4 - actor) % 4;
    let dealer = rotate(g.auction.dealer);
    let declaration = g.declaration.map(|(label, p, _)| (label, rotate(p), None));
    let mut state = AuctionState::new(PlayerId(dealer), g.auction.turned, &[], declaration)?;
    state.ranks.strict = work.contract_ranks;
    work.auction.belief = work.inference.map(|m| m.prior(plan.seed));
    let mut history = Vec::with_capacity(g.bids.len());
    for &(seat, bid) in &g.bids {
        let p = rotate(seat);
        if let Some(b) = &mut work.auction.belief {
            b.bid(state, p, bid);
        }
        if p != 0 && !work.uniform && work.inference.is_none() {
            history.push((state, p, bid));
        }
        state.advance(p, bid);
    }
    let mut known = [Hand::default(); 4];
    known[dealer as usize].insert(state.turned)?;
    known[0] = g.hands[actor as usize];
    #[cfg(test)]
    if work.fixed_outer {
        for p in 0..4 {
            known[rotate(p) as usize] = g.hands[p as usize];
        }
        history.clear();
        work.auction.fitted_replies = false;
    }
    let alone = g.phase == Phase::Alone;
    if alone {
        // Only acceptance leads to card play. The actor never weights
        // their own action, other simulated seats can observe it.
        if let Some(b) = &mut work.auction.belief {
            b.accepted(0, state);
        }
    }
    let results = auction::evaluate(
        state,
        known,
        declaration,
        &history,
        alone,
        plan,
        &mut work.auction,
    )?;
    let best = results.first().ok_or("missing bid")?;
    let points = best.stats.mean();
    let positive = best.stats.wins_w / best.stats.sum_w;
    let decline = best.redeal.is_some_and(|r| r.first);
    work.positive = Some(if decline { 0. } else { positive });
    if let Some(review) = review {
        review.effective = best.stats.effective_n();
        if let Some(redeal) = best.redeal {
            let n = best.stats.n as usize;
            review.gaps = vec![best.gap, redeal.gap];
            review.actions = vec![
                (game::ACCEPT, points, n, positive),
                (game::DECLINE, 0., n, 0.),
            ];
        } else {
            review.gaps = results.iter().map(|r| r.gap).collect();
            review.actions = results
                .iter()
                .map(|r| {
                    (
                        game::bid_id(r.bid),
                        r.stats.mean(),
                        r.stats.n as usize,
                        r.stats.wins_w / r.stats.sum_w,
                    )
                })
                .collect();
        }
    }
    work.estimate = Some(if decline { 0. } else { points });
    let action = if alone {
        if decline {
            game::DECLINE
        } else {
            game::ACCEPT
        }
    } else {
        game::bid_id(best.bid)
    };
    if matches!(work.capture, Capture::Requested) {
        work.capture = Capture::Bids(state, results);
    }
    Ok(action)
}

pub(super) fn observe_play(
    g: &Game,
    spec: crate::ContractSpec,
    b: &mut Belief,
) -> Result<(), String> {
    let declaration = g.declaration.map(|(kind, p, _)| (kind, p, None));
    let mut prefix = AuctionState::new(
        PlayerId(g.auction.dealer),
        g.auction.turned,
        &[],
        declaration,
    )?;
    for &(seat, bid) in &g.bids {
        b.bid(prefix, seat, bid);
        prefix.advance(seat, bid);
    }
    if spec.kind == crate::ContractKind::VraagAlone {
        b.accepted(spec.declarer.0, prefix);
    }
    b.plays(spec, &g.records);
    Ok(())
}

pub(super) fn play(
    g: &Game,
    actor: u8,
    plan: Plan,
    work: &mut Work,
    review: Option<&mut Review>,
) -> Result<usize, String> {
    let pos = g.position();
    let mut ev = evidence(g);
    ev.contract_ranks = work.contract_ranks;
    let mut belief = work.inference.map(|m| m.prior(plan.seed));
    if work.auction.fitted_replies && belief.is_none() && !work.uniform && !g.bids.is_empty() {
        belief = Some(Belief::from_auction());
    }
    #[cfg(test)]
    if work.fixed_outer && belief.as_ref().is_some_and(|b| b.joint.is_some()) {
        belief = None;
    }
    if let Some(b) = &mut belief {
        observe_play(g, pos.spec, b)?;
    }
    ev.belief = belief.as_ref();
    let mut known = g.public;
    known[actor as usize] = g.hands[actor as usize];
    #[cfg(test)]
    if work.fixed_outer {
        known = g.hands;
    }
    let sampler = DealSampler::with_exchange(
        known,
        &g.records,
        g.voids,
        g.declaration,
        ev.opening,
        true,
        g.exchange,
    )?;
    let cards = ev.choices(pos, pos.legal(known[actor as usize]));
    let rows = decision::cards(pos, ev, &sampler, cards, 1, plan, work.auction.adaptive)?;
    let best = rows.first().ok_or("missing card")?;
    work.estimate = Some(best.points);
    work.positive = Some(best.positive);
    if let Some(review) = review {
        review.effective = best.effective;
        review.gaps = rows.iter().map(|r| r.gap).collect();
        review.actions = rows
            .iter()
            .map(|r| (r.card.index() as usize, r.points, r.samples, r.positive))
            .collect();
    }
    let mut draws = 0;
    for row in &rows {
        if row.alias.is_some() {
            work.grouped_cards += 1;
            continue;
        }
        draws = draws.max(row.samples as u64);
        work.full += row.samples as u64;
        work.eliminated += u64::from(row.pruned);
    }
    work.draws += draws;
    let action = best.card.index() as usize;
    if matches!(work.capture, Capture::Requested) {
        work.capture = Capture::Cards(pos.spec, rows);
    }
    Ok(action)
}

pub(super) fn select(
    g: &Game,
    plan: Plan,
    work: &mut Work,
    review: Option<&mut Review>,
) -> Result<usize, String> {
    let actor = g.actor().ok_or("cannot advise a finished deal")?;
    let legal = g.legal();
    if let [only] = legal.as_slice() {
        if review.is_none() || g.phase == Phase::Exchange {
            return Ok(*only);
        }
    }
    let choice = match g.phase {
        Phase::Auction | Phase::Alone => auction(g, actor, plan, work, review)?,
        Phase::Play => play(g, actor, plan, work, review)?,
        Phase::Exchange => crate::search::request(
            g.hands[actor as usize],
            actor,
            g.auction.turned,
            g.spec.ok_or("exchange requires a contract")?,
            crate::search::Ranks {
                strict: work.contract_ranks,
                ..g.auction.ranks
            },
            &mut StdRng::seed_from_u64(plan.seed),
        )?
        .map_or(game::KEEP, |c| c.index() as usize),
        Phase::Done => return Err("cannot advise a finished deal".into()),
    };
    if !legal.contains(&choice) {
        return Err(format!("illegal search action {choice} for seat {actor}"));
    }
    Ok(choice)
}

pub(super) fn choose(g: &Game, millis: u64, seed: u64, work: &mut Work) -> Result<usize, String> {
    let ms = millis.clamp(1, if g.bidding() { 120_000 } else { 30_000 });
    let mut run = || select(g, Plan::timed(Instant::now(), ms, seed), work, None);
    // Retry an interrupted first sweep once, as in live tournaments.
    match run() {
        Err(e)
            if matches!(
                e.as_str(),
                "card budget expired before a complete comparison"
                    | "bid budget expired before a complete comparison"
            ) =>
        {
            run()
        }
        result => result,
    }
}

#[test]
fn expanded_cards_do_not_duplicate_rollouts_or_eliminations() {
    let mut g = (0..)
        .map(Game::deal)
        .find(|g| g.declaration.is_none())
        .unwrap();
    for a in [53, 54, 52, 52] {
        g.step(a).unwrap();
    }
    let mut w = Work {
        contract_ranks: true,
        ..Default::default()
    };
    let mut plan = Plan::timed(Instant::now(), 1000, 1234);
    plan.fixed = 2;
    select(&g, plan, &mut w, None).unwrap();
    assert!(w.grouped_cards > 0);
    assert!((0.0..=1.0).contains(&w.positive.unwrap()));
    assert_eq!(w.full, (13 - w.grouped_cards) * w.draws);
    assert_eq!(w.eliminated, 0);
}
