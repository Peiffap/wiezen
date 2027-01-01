//! Auction continuations and conditional contract outcomes for seat zero.
use super::*;
#[cfg(all(test, feature = "rl"))]
use crate::table::aware;

pub(crate) mod convention;
#[cfg(all(test, feature = "rl"))]
mod nested_pass;
mod opening;
mod partnership;

pub(super) type Declaration<'a> = Option<(&'a str, u8, Option<u8>)>;
type Standing = (Bid, Option<u8>, [bool; 4]);
/// Keep separate play histories for distinct resolved contracts. In particular,
/// two samples of the same anonymous Troel bid may expose different partners.
#[derive(Default)]
struct Trials(
    Vec<(ContractSpec, [Hand; 4], search::Tree)>,
    #[cfg(all(test, feature = "rl"))] usize,
);
fn exposed_hands(spec: ContractSpec, hands: [Hand; 4]) -> [Hand; 4] {
    std::array::from_fn(|p| {
        if spec.kind == ContractKind::MiserieOnTable && spec.independent[p] {
            hands[p]
        } else {
            Hand::default()
        }
    })
}

impl Trials {
    fn points(&mut self, seat: u8, state: AuctionState, hands: [Hand; 4]) -> Result<f64, String> {
        // Offline price convergence can use more worlds than a single
        // bounded tree supports. Keep reuse capped, not the sample size.
        #[cfg(all(test, feature = "rl"))]
        {
            if self.1 == budget::MAX_EFFORT {
                self.0.clear();
                self.1 = 0;
            }
            self.1 += 1;
        }
        let spec = state
            .standing_contract(&hands)?
            .ok_or("missing standing contract")?;
        let exposed = exposed_hands(spec, hands);
        let index = self
            .0
            .iter()
            .position(|(s, v, _)| *s == spec && *v == exposed)
            .unwrap_or_else(|| {
                let ranks = state
                    .ranks
                    .exposed(&exposed, spec.forced_opening.map(|p| p.card));
                self.0.push((spec, exposed, search::Tree::new(ranks)));
                self.0.len() - 1
            });
        #[cfg(all(test, feature = "rl"))]
        ordered::meter::add(1, 1);
        let won = self.0[index].2.contract(hands, spec)?;
        let points = score_for_seat(won, spec, seat)?;
        #[cfg(all(test, feature = "rl"))]
        ordered::meter::result(points);
        Ok(points)
    }
}

/// Each actor redraws the other hands even inside a simulated reply. Seed
/// streams are assigned before sampling, independent of the hidden cards.
#[cfg_attr(all(test, feature = "rl"), derive(Clone))]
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

enum Price {
    Exact(f64),
    Paused(Box<Prefix>),
}

enum Invitations {
    Offer,
    Stop,
    #[cfg(all(test, feature = "rl"))]
    AfterPass,
}

fn prefers_join(join: f64, pass: f64) -> bool {
    join > pass
}

/// Private UCT depends on earlier draws. Resume with the same trees and
/// weighted accumulator, never an approximate score or a fresh tree.
#[derive(Default)]
struct Prefix {
    trials: Trials,
    used: usize,
    sum: f64,
    upper: f64,
}

/// One reply policy per actor and outer deal. All alternatives see the same
/// private draws. A score cache never crosses an actor or outer deal.
pub(crate) struct Bidder {
    seat: u8,
    worlds: Vec<World>,
    #[cfg(all(test, feature = "rl"))]
    heard: Option<Box<Belief>>,
    scores: Vec<(Standing, Price)>,
    reusable: bool,
    model_invites: bool,
    bounded: bool,
}

impl Bidder {
    pub(crate) fn condition(&mut self, belief: &Belief) -> Result<(), String> {
        #[cfg(all(test, feature = "rl"))]
        if aware::active() {
            self.heard = Some(Box::new(belief.clone()));
        }
        // The same seat may respond to different hypothetical prefixes.
        // Retain its private samples but discard their previous prices.
        self.scores.clear();
        let mut sum = 0.;
        for w in &mut self.worlds {
            w.weight = belief.proposal_weight(&w.hands, self.seat, false, &[Hand(0); 4], None)?;
            sum += w.weight;
        }
        self.normalize(sum);
        Ok(())
    }

    fn normalize(&mut self, sum: f64) {
        // All draws are available here. Avoid a rounded reciprocal
        // for a constant likelihood, keeping informative prices intact.
        let first = self.worlds[0].weight;
        let constant = self.worlds.iter().all(|w| w.weight == first);
        let scale = self.worlds.len() as f64 / sum;
        for w in &mut self.worlds {
            w.weight = if constant { 1. } else { w.weight * scale };
        }
    }

    fn new(
        seat: u8,
        hand: Hand,
        state: AuctionState,
        declaration: Declaration<'_>,
        seed: u64,
    ) -> Result<Self, String> {
        let mut bidder = Self::sample(seat, hand, state, declaration, seed, search::effort())?;
        bidder.reusable = true;
        Ok(bidder)
    }

    /// One actor menu or one nested Vraag decision. Only Replies keeps a
    /// bidder across candidate roots, where the same contract can recur.
    pub(crate) fn sample(
        seat: u8,
        hand: Hand,
        state: AuctionState,
        declaration: Declaration<'_>,
        seed: u64,
        count: usize,
    ) -> Result<Self, String> {
        #[cfg(all(test, feature = "rl"))]
        crate::ordered::count_worlds(count);
        let mut public = [Hand::default(); 4];
        public[seat as usize] = hand;
        if seat != state.dealer {
            public[state.dealer as usize].insert(state.turned)?;
        }
        let mut seeds = StdRng::seed_from_u64(seed);
        let mut worlds = Vec::with_capacity(count);
        let draws = sampling::PrivateDraws::new(
            public,
            [Hand::default(); 4],
            [0; 4],
            declaration,
            None,
            true,
            None,
        )?;
        for _ in 0..count {
            search::check_time()?;
            let ticket = seeds.random();
            #[cfg(all(test, feature = "rl"))]
            ordered::meter::ticket(ticket);
            let mut rng = StdRng::seed_from_u64(ticket);
            let hands = draws.draw(&mut rng)?;
            worlds.push(World {
                weight: 1.,
                hands,
                seeds: {
                    let a: [u64; 4] = seeds.random();
                    #[cfg(all(test, feature = "rl"))]
                    for v in a {
                        ordered::meter::ticket(v);
                    }
                    a
                },
            });
        }
        Ok(Self::from_worlds(seat, worlds))
    }

    fn from_worlds(seat: u8, worlds: Vec<World>) -> Self {
        Self {
            seat,
            worlds,
            #[cfg(all(test, feature = "rl"))]
            heard: None,
            scores: Vec::new(),
            reusable: false,
            model_invites: false,
            bounded: false,
        }
    }

    /// The value of actually playing the standing contract. The unjoined
    /// asker's choice to decline is evaluated separately, on their own view.
    pub(crate) fn standing_value(&mut self, state: AuctionState) -> Result<f64, String> {
        Ok(self
            .price_until(state, None)?
            .expect("exact price requested"))
    }

    /// None proves the standing contract cannot beat the incumbent.
    /// Exact lookups and weaker incumbents resume a saved prefix.
    fn price_until(
        &mut self,
        state: AuctionState,
        incumbent: Option<f64>,
    ) -> Result<Option<f64>, String> {
        if state.primary.is_none() {
            return Ok(Some(0.));
        }
        let key = (state.bid, state.primary, state.standing);
        let mut prefix = Prefix::default();
        if let Some(i) = self.scores.iter().position(|(k, _)| *k == key) {
            match &self.scores[i].1 {
                Price::Exact(v) => {
                    #[cfg(all(test, feature = "rl"))]
                    ordered::meter::add(2, 1);
                    return Ok(Some(*v));
                }
                Price::Paused(p) if incumbent.is_some_and(|c| p.upper <= c) => return Ok(None),
                Price::Paused(_) => {
                    let (_, Price::Paused(saved)) = self.scores.swap_remove(i) else {
                        unreachable!()
                    };
                    prefix = *saved;
                }
            }
        }
        let n = self.worlds.len();
        // An anonymous partner can differ between draws. Never bound
        // their role using the first resolved contract.
        let cutoff =
            incumbent.filter(|_| !matches!(state.bid.action, BidAction::Troel | BidAction::Troela));
        let mut ceiling = None;
        for (i, world) in self.worlds.iter().enumerate().skip(prefix.used) {
            search::check_time()?;
            prefix.sum += world.weight * prefix.trials.points(self.seat, state, world.hands)?;
            if let Some(cut) = cutoff.filter(|_| i + 1 < n) {
                let max = match ceiling {
                    Some(v) => v,
                    None => {
                        let spec = prefix.trials.0[0].0;
                        let v =
                            spec.standing_ceiling(self.seat, world.hands[self.seat as usize])?;
                        ceiling = Some(v);
                        v
                    }
                };
                // Match exact addition order and division, including
                // informative positive weights. At most 32 private draws.
                let upper = self.worlds[i + 1..]
                    .iter()
                    .fold(prefix.sum, |sum, w| sum + w.weight * max)
                    / n as f64;
                if upper <= cut {
                    if self.bounded && self.reusable {
                        prefix.used = i + 1;
                        prefix.upper = upper;
                        self.scores.push((key, Price::Paused(Box::new(prefix))));
                    }
                    return Ok(None);
                }
            }
        }
        let value = prefix.sum / n as f64;
        if self.reusable {
            self.scores.push((key, Price::Exact(value)));
        }
        Ok(Some(value))
    }

    /// At the extra bidding layer, compare joining with letting the asker
    /// decide. Do not count a declined solo as income for the defender.
    fn joins(&mut self, state: AuctionState, width: usize, bounded: bool) -> Result<bool, String> {
        let mut joined = state;
        joined.advance(
            self.seat,
            Bid {
                action: BidAction::Meegaan,
                trump: None,
            },
        );
        if !bounded {
            let join = self.standing_value(joined)?;
            let pass = self.vraag_value(state, width, Invitations::Stop, false)?;
            #[cfg(all(test, feature = "rl"))]
            nested_pass::observe(self, state, width, join, pass);
            return Ok(prefers_join(join, pass));
        }
        let pass = self.vraag_value(state, width, Invitations::Stop, true)?;
        Ok(self
            .price_until(joined, Some(pass))?
            .is_some_and(|v| prefers_join(v, pass)))
    }

    /// A Vraag can still receive a partner after this action. Model the
    /// remaining invitations clockwise, then the private solo decision.
    /// The outer auction, including overcalls and re-entry, continues in full.
    fn vraag_value(
        &mut self,
        state: AuctionState,
        width: usize,
        invitations: Invitations,
        bounded: bool,
    ) -> Result<f64, String> {
        let invite = matches!(invitations, Invitations::Offer);
        let asker = state.primary.ok_or("unjoined Vraag has no asker")?;
        // Never allow an asker to accept only the favourable hidden deals.
        let accept = if self.seat == asker {
            let value = self.standing_value(state)?;
            if !invite || state.next_bidder().is_none() {
                return Ok(value.max(0.0));
            }
            Some(accepts_alone(value))
        } else {
            None
        };

        let mut trials = Trials::default();
        let mut total = 0.0;
        for world in &self.worlds {
            search::check_time()?;
            let mut next = state;
            #[cfg(all(test, feature = "rl"))]
            if matches!(invitations, Invitations::AfterPass) {
                next = nested_pass::after_pass(self.seat, state, world)?;
            }
            #[cfg(all(test, feature = "rl"))]
            let mut path = self.heard.clone();
            #[cfg(all(test, feature = "rl"))]
            if !invite {
                if let Some(b) = &mut path {
                    // The private join/pass test only models the asker's opt-out after passing.
                    b.bid(
                        state,
                        self.seat,
                        Bid {
                            action: BidAction::Pass,
                            trump: None,
                        },
                    );
                }
            }
            if invite {
                while let Some(p) = next.next_bidder() {
                    search::check_time()?;
                    #[cfg(all(test, feature = "rl"))]
                    let start = ordered::meter::tick();
                    let join = if self.model_invites {
                        convention::nested_join(
                            p,
                            next,
                            world.hands[p as usize],
                            world.seeds[p as usize],
                        )?
                    } else {
                        let mut invited = world.vraag_actor(p, next, width)?;
                        #[cfg(all(test, feature = "rl"))]
                        if let Some(b) = &path {
                            aware::condition(&mut invited, b, false)?;
                        }
                        invited.joins(next, width, bounded)?
                    };
                    #[cfg(all(test, feature = "rl"))]
                    ordered::meter::charge_nested(false, start);
                    let action = Bid {
                        action: if join {
                            BidAction::Meegaan
                        } else {
                            BidAction::Pass
                        },
                        trump: None,
                    };
                    #[cfg(all(test, feature = "rl"))]
                    if let Some(b) = &mut path {
                        b.bid(next, p, action);
                    }
                    next.advance(p, action);
                    if join {
                        break;
                    }
                }
            }
            if next.bid.action == BidAction::Vraag {
                let play = match accept {
                    Some(choice) => choice,
                    None => {
                        #[cfg(all(test, feature = "rl"))]
                        let start = ordered::meter::tick();
                        let mut acceptor = world.vraag_actor(asker, next, width)?;
                        #[cfg(all(test, feature = "rl"))]
                        if let Some(b) = &path {
                            aware::condition(&mut acceptor, b, true)?;
                        }
                        let accept = acceptor
                            .price_until(next, bounded.then_some(0.))?
                            .is_some_and(accepts_alone);
                        #[cfg(all(test, feature = "rl"))]
                        ordered::meter::charge_nested(true, start);
                        accept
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

    pub(super) fn price(
        &mut self,
        mut state: AuctionState,
        bid: Bid,
        width: usize,
    ) -> Result<f64, String> {
        search::check_time()?;

        #[cfg(all(test, feature = "rl"))]
        let previous = state;
        state.advance(self.seat, bid);
        if state.bid.action == BidAction::Vraag {
            #[cfg(all(test, feature = "rl"))]
            if let Some(b) = self.heard.as_mut() {
                b.bid(previous, self.seat, bid);
            }
            let price = self.vraag_value(state, width, Invitations::Offer, self.bounded);
            #[cfg(all(test, feature = "rl"))]
            if let Some(b) = self.heard.as_mut() {
                b.ordered.as_mut().unwrap().history.0.pop().unwrap();
            }
            price
        } else {
            self.standing_value(state)
        }
    }

    fn width(&self) -> usize {
        (self.worlds.len() as f64).sqrt().ceil() as usize
    }

    fn rank(&mut self, state: AuctionState, observed: Option<Bid>) -> Result<(Bid, f64), String> {
        let (best, _, regret) = self.rank_menu(state, state.legal_bids(), observed)?;
        Ok((best, regret.unwrap_or_default()))
    }

    fn rank_menu(
        &mut self,
        state: AuctionState,
        mut menu: Vec<Bid>,
        observed: Option<Bid>,
    ) -> Result<(Bid, f64, Option<f64>), String> {
        let mut observed_value = f64::NEG_INFINITY;
        // Bound the extra invitation and opt-out layers to roughly quadratic
        // cost in private effort, instead of cubic search at every question.
        let width = self.width();
        let mut best = Bid {
            action: BidAction::Pass,
            trump: None,
        };
        let mut value = f64::NEG_INFINITY;
        if self.bounded {
            // Pass wins ties. Price it first, keeping the relative order
            // of every other alternative. Always price evidence exactly.
            debug_assert_eq!(menu.last(), Some(&best));
            menu.rotate_right(1);
        }
        for bid in menu {
            let candidate = if self.bounded
                && observed != Some(bid)
                && !matches!(bid.action, BidAction::Pass | BidAction::Vraag)
            {
                search::check_time()?;
                let mut next = state;
                next.advance(self.seat, bid);
                let Some(v) = self.price_until(next, Some(value))? else {
                    continue;
                };
                v
            } else {
                self.price(state, bid, width)?
            };
            if observed == Some(bid) {
                observed_value = candidate;
            }
            if candidate > value || (candidate == value && bid.action == BidAction::Pass) {
                best = bid;
                value = candidate;
            }
        }
        Ok((best, value, observed.map(|_| value - observed_value)))
    }
}

type Observation = (AuctionState, u8, Bid);

pub(super) fn evidence_seed(sweep_seed: u64) -> u64 {
    sweep_seed ^ 0x3f122b82
}

// A committed bid is one observation even if the remaining seats pass.
// Passes are less specific and correlated. Other terms retain their own scale.
fn observed_log_weight(pass: bool, log: f64, n: usize) -> f64 {
    if pass {
        log.max(-4.) / n as f64
    } else {
        log
    }
}

#[test]
fn commitments_keep_their_weight_after_passes() {
    for n in 1..=4 {
        assert!((observed_log_weight(false, 0.2_f64.ln(), n).exp() - 0.2).abs() < 1e-14);
        assert_eq!(observed_log_weight(false, -8., n), -8.);
        assert_eq!(observed_log_weight(true, -5., n), -4. / n as f64);
    }
}

pub(super) fn evidence_weight(
    history: &[Observation],
    deal: &[Hand; 4],
    declaration: Declaration<'_>,
    seed: u64,
    bounded: bool,
    fitted: bool,
) -> Result<f64, String> {
    let events = history.iter().map(|&(prefix, actor, bid)| ordered::Event {
        prefix,
        actor,
        observed: ordered::Action::Bid(bid),
    });
    weight_events(events, deal, declaration, seed, bounded, fitted)
}

// Replay the auction as originally seen by the current observer. Recover
// the pre-exchange hands and never give a bidder later cards or disclosures.
pub(super) fn play_weight(
    history: &ordered::History,
    proposal: ordered::Proposal<'_>,
    seed: u64,
) -> Result<f64, String> {
    if proposal.fixed_outer || history.0.is_empty() {
        return Ok(1.);
    }
    let observer = proposal.observer;
    let mut hands = proposal.original()?;
    hands.rotate_left(observer as usize);
    let events = history
        .0
        .iter()
        .filter(|e| e.actor != observer)
        .map(|e| ordered::Event {
            prefix: e.prefix.relative_to(observer),
            actor: (e.actor + 4 - observer) % 4,
            observed: e.observed,
        });
    weight_events(
        events,
        &hands,
        history.declaration(observer)?,
        seed,
        false,
        true,
    )
}

// A fixed loss can make every sample equally unlikely. When pricing
// cannot separate them, allow a noisy estimate of how many tricks the
// bidder could take. Only the surprise component uses this estimate.
// It never changes a settlement, a prospective bid or a card's payoff.
fn surprise_log_weight(
    actor: &Bidder,
    mut state: AuctionState,
    bid: Bid,
    log: f64,
) -> Result<f64, String> {
    use BidAction::*;
    let target = match bid.action {
        Abondance(_) | Solo | SoloSlim | Piccolo | Miserie | MiserieOpTafel => {
            bid.action.contract().unwrap().1
        }
        _ => return Ok(log.max(-4.)),
    };
    // Small private searches can put too much weight on a few deals.
    // Apply the same tempering before and after the auction.
    if log >= -4. {
        return Ok(0.5 * log);
    }
    state.advance(actor.seat, bid);
    // One trick is the provisional error scale. A legal action always
    // retains positive support, even if all four private trials fail.
    let mut support = 0.;
    let mut total = 0.;
    for world in &actor.worlds {
        let hands = world.hands;
        let spec = state.standing_contract(&hands)?.ok_or("missing contract")?;
        let exposed = exposed_hands(spec, hands);
        let mut tree = search::Tree::new(state.ranks.exposed(&exposed, None));
        let pos = search::Position::new(spec, [0; 4], &Trick::default());
        let won = tree.trial(pos, hands, None, false)?[actor.seat as usize];
        let miss = if bid.action == Piccolo || target == 0 {
            won.abs_diff(target)
        } else {
            target.saturating_sub(won)
        };
        support += world.weight * (-f64::from(miss)).exp();
        total += world.weight;
    }
    Ok(0.5 * log.max(-4. + (support / total).ln()))
}

fn weight_events(
    events: impl Iterator<Item = ordered::Event> + Clone,
    deal: &[Hand; 4],
    declaration: Declaration<'_>,
    seed: u64,
    bounded: bool,
    fitted: bool,
) -> Result<f64, String> {
    let n = events.clone().count();
    if n == 0 {
        return Ok(1.);
    }
    #[cfg(all(test, feature = "rl"))]
    let start = ordered::snapshot();
    let mut rng = StdRng::seed_from_u64(evidence_seed(seed));
    let mut log_weight = 0.;
    for ordered::Event {
        prefix,
        actor: p,
        observed,
    } in events
    {
        budget::check_time()?;
        let hand = deal[p as usize];
        let mut actor = Bidder::sample(p, hand, prefix, declaration, rng.random(), 4)?;
        actor.bounded = bounded;
        use ordered::Action::*;
        let (pass, log) = match observed {
            Bid(bid) => {
                let score =
                    if fitted && matches!(prefix.bid.action, BidAction::Pass | BidAction::Vraag) {
                        let prediction = convention::predict(&mut actor, hand, prefix, Some(bid))?;
                        prediction.likelihood(bid, prefix, p, hand).ln()
                    } else {
                        let (_, regret) = actor.rank(prefix, Some(bid))?;
                        -regret / 2.
                    };
                let score = if fitted {
                    surprise_log_weight(&actor, prefix, bid, score)?
                } else {
                    score
                };
                (bid.action == BidAction::Pass, score)
            }
            Accept | Decline => {
                let value = actor.standing_value(prefix)?;
                let margin = if observed == Accept { value } else { -value };
                (false, (margin.min(0.) / 2.).max(-4.))
            }
        };
        log_weight += if fitted {
            observed_log_weight(pass, log, n)
        } else {
            log.max(-4.)
        };
    }
    #[cfg(all(test, feature = "rl"))]
    ordered::charge(start, true, n as u64);
    Ok(if fitted {
        log_weight
    } else {
        log_weight / n as f64
    }
    .exp())
}

/// Counters cover accepted sweeps only.
#[derive(Default)]
pub(crate) struct AuctionWork {
    pub fitted_replies: bool,
    pub convention: convention::Profile,
    pub belief: Option<Belief>,
    pub adaptive: bool,
    pub bounded: bool,
    pub eliminated: u64,
    #[cfg(feature = "rl")]
    pub trace: Option<Vec<BidTrace>>,
    pub full: u64,
    pub draws: u64,
    pub confirmations: u64,
}

#[cfg(feature = "rl")]
type Gap = (Bid, f64, Option<f64>, f64);

#[cfg(feature = "rl")]
pub(crate) struct BidTrace {
    pub bid: Bid,
    pub screen: OnlineStats,
    pub confirmation: OnlineStats,
    pub comparison: Option<Gap>,
    pub reason: &'static str,
}

/// Only active bids share every draw. Keep both sides of each gap on
/// precisely that paired prefix, even after the leading bid changes.
struct Screen {
    pairs: decision::Comparison,
    pass: usize,
    #[cfg(feature = "rl")]
    comparisons: Vec<Option<Gap>>,
}

impl Screen {
    fn new(roots: &[Bid]) -> Self {
        Self {
            pairs: decision::Comparison::default(),
            pass: roots
                .iter()
                .position(|b| b.action == BidAction::Pass)
                .unwrap(),
            #[cfg(feature = "rl")]
            comparisons: vec![None; roots.len()],
        }
    }

    fn error(&self, a: usize, b: usize) -> Option<f64> {
        self.pairs.gap(a, b, "screen", 180.).se
    }

    fn narrow(
        &mut self,
        active: &mut Vec<usize>,
        stats: &[OnlineStats],
        _roots: &[Bid],
        prune: bool,
    ) {
        let pass = self.pass;
        let best = active.iter().copied().fold(pass, |i, j| {
            if stats[j].mean() > stats[i].mean() {
                j
            } else {
                i
            }
        });
        let ess = stats[pass].effective_n();
        // Keep Pass as the witness until a challenger also clears a
        // paired noise margin against it. Never cut the incumbent Pass.
        let margin = |se: Option<f64>| 3.25 * se.unwrap_or(f64::INFINITY);
        let witness = if stats[best].mean() - stats[pass].mean() > margin(self.error(best, pass)) {
            best
        } else {
            pass
        };
        active.retain(|&i| {
            let gap = stats[witness].mean() - stats[i].mean();
            let se = self.error(witness, i);
            let limit = decision::Gap::margin(se, ess, 180.);
            #[cfg(feature = "rl")]
            {
                self.comparisons[i] = Some((_roots[witness], gap, se, limit));
            }
            !prune || i == pass || ess < 16. || gap <= limit
        });
    }
}

/// The shortlist is fixed before sampling any confirmation worlds.
fn finalists(roots: &[Bid], stats: &[OnlineStats], survivors: &[usize]) -> Vec<usize> {
    let mut ids: Vec<_> = survivors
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
    expect_signal: bool,
    fitted: bool,
    belief: Option<Belief>,
    declaration: Declaration<'a>,
    seeds: [u64; 4],
    bidders: [Option<Bidder>; 4],
    bounded: bool,
}

impl<'a> Replies<'a> {
    fn new(declaration: Declaration<'a>, rng: &mut StdRng) -> Self {
        Self::seeded(declaration, rng.random())
    }

    fn seeded(declaration: Declaration<'a>, seeds: [u64; 4]) -> Self {
        Self {
            declaration,
            seeds,
            belief: None,
            bidders: std::array::from_fn(|_| None),
            expect_signal: false,
            fitted: false,
            bounded: false,
        }
    }

    fn respond(&mut self, seat: u8, hand: Hand, state: AuctionState) -> Result<Bid, String> {
        if (self.fitted && matches!(state.bid.action, BidAction::Pass | BidAction::Vraag))
            || (self.expect_signal
                && state.bid.action == BidAction::Vraag
                && state.primary == Some(0))
        {
            return convention::response(self, seat, hand, state);
        }
        self.bidder(seat, hand, state)?.choose(state)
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
        bidder.bounded = self.bounded;
        if let Some(belief) = &self.belief {
            bidder.condition(belief)?;
        }
        Ok(bidder)
    }
}

pub(super) fn pass_on_declaration(state: AuctionState, bid: Bid) -> bool {
    bid.action == BidAction::Pass
        && state.primary == Some(0)
        && matches!(state.bid.action, BidAction::Troel | BidAction::Troela)
}

fn remaining_bids(
    deal: &[Hand; 4],
    mut state: AuctionState,
    replies: &mut Replies<'_>,
) -> Result<(AuctionState, bool), String> {
    let mut stands = state.standing[0];
    // Each non-pass raises the bid, improves an Abondance to the turned
    // suit or adds one declarer. Each level invites every eligible seat at most once.
    while let Some(p) = state.next_bidder() {
        let hand = deal[p as usize];
        search::check_time()?;
        let bid = replies.respond(p, hand, state)?;
        if let Some(b) = &mut replies.belief {
            b.bid(state, p, bid);
        }
        state.advance(p, bid);
        // Seat zero may bid again after an overcall. Its new contract does
        // not count as having played the original one.
        stands &= state.standing[0];
    }
    Ok((state, stands))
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
    #[cfg(all(test, feature = "rl"))]
    let _scope = nested_pass::root(root, replies);
    let (state, mut stands) = remaining_bids(deal, state, replies)?;
    if state.bid.action == BidAction::Vraag {
        let p = state.primary.ok_or("unjoined Vraag has no asker")?;
        if !accepts_alone(
            replies
                .bidder(p, deal[p as usize], state)?
                .standing_value(state)?,
        ) {
            return Ok((None, false));
        }
        if let Some(b) = &mut replies.belief {
            b.accepted(p, state);
        }
    }
    stands |= declared && pass_on_declaration(state, root);
    Ok((state.resolve(deal)?, stands))
}

pub(super) fn label(bid: Bid, alone: bool) -> String {
    if alone {
        return "Vraag alleen".to_string();
    }
    let name = bid.action.label();
    match bid.action {
        BidAction::Abondance(_) | BidAction::Solo => format!(
            "{name} {}",
            bid.trump.map_or("NT".into(), |s| s.symbol().to_string())
        ),
        _ => name.to_owned(),
    }
}

// The outside option settles at zero. Decline wins an exact tie.
pub(super) fn accepts_alone(points: f64) -> bool {
    points > 0.
}

#[derive(Clone, Copy)]
pub(super) struct Redeal {
    pub first: bool,
    pub gap: decision::Gap,
}

pub(super) struct BidResult {
    pub bid: Bid,
    pub stats: OnlineStats,
    pub played: OnlineStats,
    pub initial: Option<f64>,
    pub initial_count: usize,
    pub finalist: Option<bool>,
    pub gap: decision::Gap,
    pub redeal: Option<Redeal>,
    pub confirmed_count: usize,
    index: usize,
}

/// The outer deal may be fixed in hindsight. Each bidder still receives
/// only its own hand and the public evidence at its decision.
#[allow(clippy::too_many_arguments)]
pub(super) fn evaluate(
    state: AuctionState,
    known: [Hand; 4],
    declaration: Declaration<'_>,
    history: &[Observation],
    alone: bool,
    plan: budget::Plan,
    work: &mut AuctionWork,
) -> Result<Vec<BidResult>, String> {
    let contract_ranks = state.ranks.strict;
    let seed = plan.seed;
    let roots = state.roots(alone)?;
    // Passes do not close Vraag. Weight the open offer on top of all prior
    // opponent bids, including passes. Hindsight omits that history entirely.
    let listen = !work.fitted_replies
        && work.convention.listen
        && !history.is_empty()
        && roots.iter().any(|b| b.action == BidAction::Meegaan);
    let sampler = DealSampler::new(known, &[], [0; 4], declaration, None, true)?;
    let belief = work.belief.as_ref();
    let continuation = belief.and_then(Belief::continuation);
    let mut scale = belief::LikelihoodScale::default();
    let mut budget = plan.budget();
    let mut stats = vec![OnlineStats::default(); roots.len()];
    let mut standing = vec![OnlineStats::default(); roots.len()];
    let mut active: Vec<usize> = (0..roots.len()).collect();
    // Preserve common deals across all opening alternatives.
    let opening =
        work.fitted_replies && !alone && roots.iter().any(|b| b.action == BidAction::Vraag);
    let adaptive = work.adaptive && !alone && !plan.review && !opening;
    #[cfg(feature = "rl")]
    let tracing = work.trace.is_some() && !alone;
    #[cfg(not(feature = "rl"))]
    let tracing = false;
    let mut screen = (!alone).then(|| Screen::new(&roots));
    let mut fresh = decision::Comparison::default();
    let mut survivors = Vec::new();
    let mut shortlist = Vec::new();
    let mut extra = None;
    let mut sample_index = 0u64;
    let batch_size = plan.width();
    if let Some(profile) = plan.profile {
        profile.begin(roots.iter().map(|&bid| label(bid, alone)))?;
    }
    let mut confirmation = None;
    while budget.available() {
        if !alone
            && !opening
            && !plan.review
            && confirmation.is_none()
            && stats[active[0]].n >= 8
            && plan.halfway(stats[active[0]].n)
        {
            if let Some(profile) = plan.profile {
                profile.record(plan, &stats, false, true);
            }
            survivors.clone_from(&active);
            shortlist = finalists(&roots, &stats, &survivors);
            // Review can measure a rank exclusion alongside finalists. It
            // never buys a fifth ticket to win the independent recheck.
            extra = plan
                .focus
                .filter(|i| active.contains(i) && !shortlist.contains(i));
            active.clone_from(&shortlist);
            if let Some(i) = extra {
                active.push(i);
                active.sort_unstable();
            }
            scale = belief::LikelihoodScale::default();
            confirmation = Some((
                vec![OnlineStats::default(); roots.len()],
                vec![OnlineStats::default(); roots.len()],
            ));
            // Even a sole remaining Pass needs a deeper, independent
            // estimate of its settlement, including defensive outcomes.
            budget.deepen(sample_index);
        }
        let batch_results = budget.batch(
            &sampler,
            seed,
            sample_index,
            batch_size,
            |deal, sweep_seed| {
                let mut rows = Vec::with_capacity(active.len());
                // Identical terminal contracts share the full trajectory,
                // never the private information used to reach the bid.
                let mut outcomes = Vec::new();
                let weight = match belief {
                    Some(b) => b.proposal_weight(deal, 0, true, &[Hand(0); 4], None)?,
                    None => evidence_weight(
                        history,
                        deal,
                        declaration,
                        sweep_seed,
                        work.bounded,
                        work.fitted_replies,
                    )?,
                };
                let weight = if listen {
                    weight * convention::signal(0, state, deal)?
                } else {
                    weight
                };
                let mut streams = StdRng::seed_from_u64(sweep_seed);
                let mut replies = (!alone).then(|| Replies::new(declaration, &mut streams));
                let play_seed = streams.random();

                for &i in &active {
                    search::check_time()?;
                    let _timer = plan.profile.map(|profile| profile.time(i));
                    // Reset common random numbers for every root, including
                    // the full game after the auction has resolved.
                    let mut rng = StdRng::seed_from_u64(play_seed);
                    let (spec, stands) = if let Some(reply) = &mut replies {
                        reply.fitted = work.fitted_replies;
                        reply.expect_signal = !reply.fitted
                            && work.convention.anticipate
                            && roots[i].action == BidAction::Vraag;
                        reply.bounded = work.bounded;
                        reply.belief = continuation.cloned();
                        #[cfg(all(test, feature = "rl"))]
                        if aware::active() {
                            reply.belief = Some(aware::reply_prior(belief.unwrap()));
                        }
                        auction_terminal(deal, state, roots[i], reply)?
                    } else {
                        (state.resolve(deal)?, true)
                    };
                    #[cfg(all(test, feature = "rl"))]
                    if !alone && roots[i].action == BidAction::Vraag {
                        ordered::trace(|t| {
                            let branch = match spec.map(|s| s.kind) {
                                Some(ContractKind::VraagWithPartner) => 0,
                                Some(ContractKind::VraagAlone) => 1,
                                None => 2,
                                _ => 3,
                            };
                            t.vraag[usize::from(confirmation.is_some())][branch] += 1;
                        });
                    }
                    if let Some(spec) = spec {
                        let won = if let Some((_, won)) = outcomes
                            .iter()
                            .find(|(contract, _)| *contract == spec && continuation.is_none())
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
                                replies
                                    .as_ref()
                                    .and_then(|r| r.belief.as_ref())
                                    .filter(|_| continuation.is_some())
                                    .or(continuation),
                            )?;
                            outcomes.push((spec, won));
                            won
                        };
                        #[cfg(all(test, feature = "rl"))]
                        ordered::trace(|t| t.pending[i] = ordered::Joined::from_play(spec, won));
                        let value = score_for_seat(won, spec, 0)?;
                        rows.push((i, value, stands));
                    } else {
                        rows.push((i, 0.0, false));
                    }
                }
                Ok((rows, weight))
            },
        )?;
        for (result, weight) in batch_results {
            // Rust A's regret weights retain their original arithmetic.
            let weight = if belief.is_some() {
                scale.relative(weight)
            } else {
                weight
            };
            work.full += result.len() as u64;
            if alone {
                // Declining settles exactly at zero on every proposal.
                fresh.record(2, &[result[0], (1, 0., false)], weight);
            } else if confirmation.is_some() {
                fresh.record(roots.len(), &result, weight);
            } else if let Some(screen) = &mut screen {
                screen.pairs.record(roots.len(), &result, weight);
            }
            if confirmation.is_some() {
                work.confirmations += 1;
            } else {
                work.draws += 1;
            }
            for (i, value, stands) in result {
                #[cfg(all(test, feature = "rl"))]
                ordered::trace(|t| {
                    t.samples.push(ordered::Sample {
                        confirm: confirmation.is_some(),
                        index: i,
                        points: value,
                        weight,
                        stands,
                        joined: t.pending[i].take(),
                    })
                });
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
        if let Some((confirmed, _)) = &confirmation {
            if let Some(i) = extra {
                let best = *shortlist
                    .iter()
                    .max_by(|&&a, &&b| confirmed[a].mean().total_cmp(&confirmed[b].mean()))
                    .unwrap();
                if !fresh.gap(best, i, "confirm", 180.).contender {
                    active.retain(|&j| j != i);
                    extra = None;
                }
            }
        } else if adaptive || tracing {
            if let Some(screen) = &mut screen {
                let previous = active.len();
                screen.narrow(&mut active, &stats, &roots, adaptive);
                work.eliminated += (previous - active.len()) as u64;
            }
        }
        sample_index += batch_size as u64;
        if let Some(profile) = plan.profile {
            let current = confirmation.as_ref().map_or(&stats, |(s, _)| s);
            profile.record(plan, current, confirmation.is_some(), false);
        }
    }
    if let Some(profile) = plan.profile {
        let current = confirmation.as_ref().map_or(&stats, |(s, _)| s);
        profile.record(plan, current, confirmation.is_some(), true);
    }
    if stats.iter().all(|stat| stat.n == 0) {
        return Err("bid budget expired before a complete comparison".into());
    }
    let mut output = Vec::new();
    let checked = confirmation.as_ref().filter(|(s, _)| s[shortlist[0]].n > 0);
    // Membership, never a count comparison: a cut can coincide with
    // the last completed batch. Work counters also span multiple turns.
    let retained = if confirmation.is_some() {
        &survivors
    } else {
        &active
    };
    for (i, root) in roots.iter().enumerate() {
        let removed = adaptive && !retained.contains(&i);
        let confirmed_count = checked.map_or(0, |(s, _)| s[i].n as usize);
        let finalist = if removed {
            Some(false)
        } else {
            checked.map(|_| shortlist.contains(&i))
        };
        #[cfg(feature = "rl")]
        if let Some(trace) = work.trace.as_mut() {
            let confirmed = checked.map(|(s, _)| s[i]).unwrap_or_default();
            trace.push(BidTrace {
                bid: *root,
                screen: stats[i],
                confirmation: confirmed,
                comparison: screen.as_ref().and_then(|s| s.comparisons[i]),
                reason: if removed {
                    "gap"
                } else if confirmed.n > 0 && finalist == Some(false) {
                    "focus"
                } else if confirmed.n > 0 {
                    "confirmed"
                } else if checked.is_some() {
                    "rank"
                } else {
                    "screen"
                },
            });
        }
        let (st, played) = match checked {
            Some((s, t)) if s[i].n > 0 => (s[i], t[i]),
            _ => (stats[i], standing[i]),
        };
        if st.n == 0 {
            continue;
        }
        output.push(BidResult {
            bid: *root,
            index: i,
            gap: decision::Gap::default(),
            redeal: None,
            confirmed_count,
            stats: st,
            played,
            initial: checked.map(|_| stats[i].mean()),
            initial_count: stats[i].n as usize,
            finalist,
        });
    }
    output.sort_by(|left, right| {
        let promoted = (right.finalist != Some(false)).cmp(&(left.finalist != Some(false)));
        if !promoted.is_eq() {
            return promoted;
        }
        if left.stats.mean() == 0. && right.stats.mean() == 0. {
            (right.bid.action == BidAction::Pass).cmp(&(left.bid.action == BidAction::Pass))
        } else {
            right.stats.mean().total_cmp(&left.stats.mean())
        }
    });
    let best = output[0].index;
    for r in &mut output {
        if alone {
            let first = !accepts_alone(r.stats.mean());
            let winner = usize::from(first);
            r.gap = fresh.gap(winner, 0, "screen", 180.);
            r.redeal = Some(Redeal {
                first,
                gap: fresh.gap(winner, 1, "screen", 180.),
            });
        } else if r.confirmed_count > 0 {
            r.gap = fresh.gap(best, r.index, "confirm", 180.);
        } else if let Some(screen) = &screen {
            r.gap = screen.pairs.gap(best, r.index, "screen", 180.);
        }
    }
    Ok(output)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn unjoined_vraag_needs_a_strict_gain() {
        assert!(!accepts_alone(-1.));
        assert!(!accepts_alone(-0.));
        assert!(!accepts_alone(0.));
        assert!(accepts_alone(f64::EPSILON));
    }

    pub(super) fn suit(suit: Suit) -> Hand {
        let mut hand = Hand::default();
        for r in 0..13 {
            hand.insert(Card::new(suit, Rank::from_index(r))).unwrap();
        }
        hand
    }

    #[test]
    fn abondance_evidence_survives_play_without_seeing_the_real_deal() {
        let prefix = AuctionState::new(PlayerId(0), Card::parse("HA").unwrap(), &[], None).unwrap();
        let mut after = prefix;
        let bid = after.replay(1, "Abondance 10", None, Some("C")).unwrap();
        let mut model = Belief::from_auction();
        model.bid(prefix, 1, bid);
        let history = model.joint.as_ref().unwrap();
        let mut hands = [
            suit(Suit::Hearts),
            suit(Suit::Clubs),
            suit(Suit::Diamonds),
            suit(Suit::Spades),
        ];
        for label in ["2", "3", "4"] {
            let c = Card::parse(&format!("C{label}")).unwrap();
            let d = Card::parse(&format!("D{label}")).unwrap();
            for index in [1, 2] {
                hands[index].0 ^= (1 << c.index()) | (1 << d.index());
            }
        }
        let mut weak = hands;
        weak.swap(1, 2);
        let mut sum = [0.; 2];
        for (i, deal) in [hands, weak].into_iter().enumerate() {
            let mut left = deal;
            let mut played = [Hand::default(); 4];
            for (p, h) in left.iter_mut().enumerate() {
                let card = h.cards().next().unwrap();
                h.0 ^= 1 << card.index();
                played[p].insert(card).unwrap();
            }
            let proposal = ordered::Proposal {
                hands: &left,
                played: &played,
                swap: None,
                observer: 0,
                fixed_outer: false,
            };
            for seed in 0..4 {
                let auction =
                    evidence_weight(&[(prefix, 1, bid)], &deal, None, seed, false, true).unwrap();
                assert_eq!(play_weight(history, proposal, seed).unwrap(), auction);
                assert!(auction > 0. && auction <= 1.);
                sum[i] += auction;
            }
            assert_eq!(
                play_weight(
                    history,
                    ordered::Proposal {
                        observer: 1,
                        ..proposal
                    },
                    1
                )
                .unwrap(),
                1.
            );
            assert_eq!(
                play_weight(
                    history,
                    ordered::Proposal {
                        fixed_outer: true,
                        ..proposal
                    },
                    1
                )
                .unwrap(),
                1.
            );
        }
        assert!(sum[0] > sum[1], "{sum:?}");
    }

    #[test]
    fn unlikely_bids_still_distinguish_hands_with_equal_point_losses() {
        let prefix = AuctionState::new(PlayerId(0), Card::parse("HA").unwrap(), &[], None).unwrap();
        let mut start = prefix;
        let bid = start.replay(1, "Abondance 10", None, Some("C")).unwrap();
        let mut support = [0.; 2];
        for (i, cards) in [
            "CA CK CQ CJ C10 C9 C8 D2 D3 D4 S2 H2 H3",
            "C2 C3 C4 D2 D3 D4 D5 S2 S3 S4 H2 H3 H4",
        ]
        .into_iter()
        .enumerate()
        {
            let mut hand = Hand::default();
            for label in cards.split_whitespace() {
                hand.insert(Card::parse(label).unwrap()).unwrap();
            }
            let bidder = Bidder::sample(1, hand, prefix, None, 3, 4).unwrap();
            assert_eq!(
                surprise_log_weight(&bidder, prefix, bid, -1.).unwrap(),
                -0.5
            );
            support[i] = surprise_log_weight(&bidder, prefix, bid, -20.).unwrap();
        }
        assert!(support[0] > support[1] && support[1] > -20., "{support:?}");
    }

    #[test]
    fn fixed_deal_review_scores_all_bids_on_every_sweep() {
        // The dealer can overcall a club Solo with Solo slim in hearts.
        // Each declarer holds every card in their respective trump suit.
        let hands = [
            suit(Suit::Hearts),
            suit(Suit::Clubs),
            suit(Suit::Diamonds),
            suit(Suit::Spades),
        ];
        let mut state =
            AuctionState::new(PlayerId(0), Card::parse("HA").unwrap(), &[], None).unwrap();
        let mut model = Belief::default();
        let prefix = state;
        let bid = state.replay(1, "Solo", None, Some("C")).unwrap();
        model.bid(prefix, 1, bid);
        state.replay(2, "Pass", None, None).unwrap();
        state.replay(3, "Pass", None, None).unwrap();
        let mut plan = budget::Plan::timed(std::time::Instant::now(), 1, 21);
        plan.fixed = 10;
        plan.review = true;
        let mut work = AuctionWork::default();
        let rows = evaluate(state, hands, None, &[], false, plan, &mut work).unwrap();
        assert_eq!(rows.len(), 2);
        assert_eq!((work.draws, work.full, work.confirmations), (10, 20, 0));
        assert_eq!(rows[0].bid.action, BidAction::SoloSlim);
        assert_eq!(rows[0].stats.mean(), 90.);
        assert_eq!(rows[1].bid.action, BidAction::Pass);
        assert_eq!(rows[1].stats.mean(), -25.);
        assert!(rows
            .iter()
            .all(|r| r.finalist.is_none() && r.stats.sum_w == 10.));

        // A fixed deal has a constant non-unit likelihood. Both the
        // screen and its independent confirmation must count unit draws.
        assert_ne!(model.weight(&hands, 0), 1.);
        plan.fixed = 16;
        plan.review = false;
        let mut work = AuctionWork {
            belief: Some(model),
            ..Default::default()
        };
        let confirmed = evaluate(state, hands, None, &[], false, plan, &mut work).unwrap();
        assert_eq!((work.draws, work.confirmations), (8, 8));
        for (r, expected) in confirmed.iter().zip(rows) {
            assert_eq!(r.initial, Some(expected.stats.mean()));
            assert_eq!(r.stats.mean(), expected.stats.mean());
            assert_eq!(r.stats.sum_w, 8.);
        }
    }

    #[test]
    fn private_bidders_reset_constant_weights_then_use_new_evidence() {
        let state = AuctionState::new(PlayerId(0), Card::parse("HA").unwrap(), &[], None).unwrap();
        let mut replies = Replies::new(None, &mut StdRng::seed_from_u64(42));
        let mut model = Belief::default();
        // The actor knows their own hand. Identical factors on all the
        // other seats are constant across compatible private draws.
        let pass = Bid {
            action: BidAction::Pass,
            trump: None,
        };
        for p in 1..4 {
            model.bid(state, p, pass);
        }
        replies.belief = Some(model.clone());
        let hand = suit(Suit::Hearts);
        let bidder = replies.bidder(0, hand, state).unwrap();
        assert_ne!(model.weight(&bidder.worlds[0].hands, 0), 1.);
        assert!(bidder.worlds.iter().all(|w| w.weight == 1.));

        model.bid(
            state,
            1,
            Bid {
                action: BidAction::Piccolo,
                trump: None,
            },
        );
        replies.belief = Some(model.clone());
        let worlds = &replies.bidder(0, hand, state).unwrap().worlds;
        assert!(worlds.iter().any(|w| w.weight != worlds[0].weight));
        let sum: f64 = worlds.iter().map(|w| model.weight(&w.hands, 0)).sum();
        for w in worlds {
            let expected = model.weight(&w.hands, 0) * worlds.len() as f64 / sum;
            assert!((w.weight - expected).abs() < 1e-12);
        }
    }

    #[test]
    fn screen_requires_support_and_guards_against_rare_reversals() {
        let state = AuctionState::new(PlayerId(3), Card::parse("S2").unwrap(), &[], None).unwrap();
        let all = state.legal_bids();
        let roots = [all[0], all[1], all[2], *all.last().unwrap()];
        assert_eq!(roots[3].action, BidAction::Pass);
        let run = |n: usize, spike: f64| {
            let mut active = vec![0, 1, 2, 3];
            let mut screen = Screen::new(&roots);
            let mut stats = [OnlineStats::default(); 4];
            for j in 0..n {
                let row = [
                    (0, -75., true),
                    (1, -14., true),
                    (2, if j % 2 == 0 { 90. } else { -90. }, true),
                    (3, 0., false),
                ];
                let w = if j == 0 { spike } else { 1. };
                screen.pairs.record(4, &row, w);
                for (i, p, _) in row {
                    stats[i].add(p, p > 0., w);
                }
            }
            screen.narrow(&mut active, &stats, &roots, true);
            active
        };
        assert_eq!(run(15, 1.), [0, 1, 2, 3]);
        assert_eq!(run(16, 1.), [1, 2, 3]);
        assert_eq!(run(32, 1000.), [0, 1, 2, 3]);
        assert_eq!(run(80, 1.), [2, 3]);
    }

    #[test]
    fn shared_noise_cancels_but_a_volatile_leader_cannot_displace_pass() {
        let state = AuctionState::new(PlayerId(3), Card::parse("S2").unwrap(), &[], None).unwrap();
        let menu = state.legal_bids();
        let roots = [menu[0], menu[1], menu[2], *menu.last().unwrap()];
        let mut screen = Screen::new(&roots);
        let mut stats = [OnlineStats::default(); 4];
        let mut active = vec![0, 1, 2, 3];
        for i in 0..64 {
            let base = if i % 2 == 0 { 40. } else { -40. };
            let row = [
                (0, 20. - base, false),
                (1, base - 15., false),
                (2, base - 1., false),
                (3, base, false),
            ];
            screen.pairs.record(4, &row, 1.);
            for (i, v, _) in row {
                stats[i].add(v, v > 0., 1.);
            }
        }
        assert_eq!(screen.error(1, 3), Some(0.));
        assert!(screen.error(0, 3).unwrap() > 10.);
        screen.narrow(&mut active, &stats, &roots, true);
        assert_eq!(active, [0, 2, 3]);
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
        assert_eq!(
            finalists(&roots, &stats, &[1, roots.len() - 1]),
            [1, roots.len() - 1]
        );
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
        assert_eq!(
            evidence_weight(&[], &deal, None, 17, false, false).unwrap(),
            1.
        );
        let weight = evidence_weight(&history, &deal, None, 17, false, false).unwrap();
        assert!(weight > 0. && weight < 1.);
        deal.swap(2, 3);
        assert_eq!(
            evidence_weight(&history, &deal, None, 17, false, false).unwrap(),
            weight
        );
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
        assert!(
            strong
                .vraag_value(state, 2, Invitations::Offer, false)
                .unwrap()
                > 0.0
        );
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
            #[cfg(all(test, feature = "rl"))]
            heard: None,
            scores: vec![],
            reusable: false,
            model_invites: false,
            bounded: false,
        };
        assert_eq!(responder.standing_value(state).unwrap(), 12.0);
        assert_eq!(
            responder
                .vraag_value(state, 2, Invitations::Offer, false)
                .unwrap(),
            0.0
        );
        let mut asker = Bidder::new(1, hands[1], state, None, 7).unwrap();
        assert_eq!(
            asker
                .vraag_value(state, 2, Invitations::Offer, false)
                .unwrap(),
            0.0
        );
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
        trials.points(0, state, hands).unwrap();
        let ranks = trials.0.last().unwrap().2.ranks;
        assert_eq!(ranks.choices(hands[1], 0), hands[1]); // exposed hand
        let king_ace = Hand(3 << 11);
        assert_eq!(ranks.choices(king_ace, 0), king_ace); // displaced declaration
    }

    #[test]
    fn trump_ace_bound_requires_the_lone_declarers_full_hand() {
        let hearts = suit(Suit::Hearts);
        let spades = suit(Suit::Spades);
        let trump = Some(Suit::Spades);
        let alone = ContractSpec::new(0, None, "Vraag alleen", 5, trump, 1).unwrap();
        assert_eq!(alone.standing_ceiling(0, hearts).unwrap(), 27.);
        assert_eq!(alone.standing_ceiling(0, spades).unwrap(), 60.);
        assert_eq!(alone.standing_ceiling(1, hearts).unwrap(), 12.);
        let mut late = hearts;
        late.remove(Card::parse("H2").unwrap());
        assert_eq!(alone.standing_ceiling(0, late).unwrap(), 60.);
        let joined = ContractSpec::new(0, Some(2), "Vraag + meegaan", 8, trump, 1).unwrap();
        assert_eq!(joined.standing_ceiling(0, hearts).unwrap(), 14.);
        for (name, target, suit, max) in [
            ("Solo", 13, None, 75.),
            ("Solo", 13, trump, -75.),
            ("Solo slim", 13, trump, -90.),
            ("Abondance 12", 12, trump, 27.),
        ] {
            let spec = ContractSpec::new(0, None, name, target, suit, 0).unwrap();
            assert_eq!(spec.standing_ceiling(0, hearts).unwrap(), max);
        }
    }

    #[test]
    fn one_menu_needs_no_price_storage_even_with_bounded_replies() {
        let mut state =
            AuctionState::new(PlayerId(3), Card::parse("S2").unwrap(), &[], None).unwrap();
        state.replay(0, "Vraag", None, None).unwrap();
        let join = state
            .legal_bids()
            .into_iter()
            .find(|b| b.action == BidAction::Meegaan)
            .unwrap();
        let hand = suit(Suit::Hearts);
        for bounded in [false, true] {
            let mut once = Bidder::sample(1, hand, state, None, 123, search::effort()).unwrap();
            let mut shared = Bidder::new(1, hand, state, None, 123).unwrap();
            once.bounded = bounded;
            shared.bounded = bounded;
            let expected = shared.rank(state, Some(join)).unwrap();
            assert_eq!(once.rank(state, Some(join)).unwrap(), expected);
            assert_eq!(once.scores.capacity(), 0);
            assert!(!shared.scores.is_empty());
        }
    }

    #[test]
    fn unjoined_acceptance_can_stop_after_one_loss_without_trump_ace() {
        let mut state =
            AuctionState::new(PlayerId(3), Card::parse("S2").unwrap(), &[], None).unwrap();
        state.replay(0, "Pass", None, None).unwrap();
        state.replay(1, "Vraag", None, None).unwrap();
        for p in [2, 3, 0] {
            state.replay(p, "Pass", None, None).unwrap();
        }
        // Seat zero leads. No opponent can ever lead a heart.
        let mut asker = Bidder::sample(1, suit(Suit::Hearts), state, None, 123, 2).unwrap();
        asker.reusable = true;
        asker.bounded = true;
        assert_eq!(asker.price_until(state, Some(0.)).unwrap(), None);
        assert!(matches!(&asker.scores[0].1, Price::Paused(p) if p.upper == -4.5 && p.used == 1));
        assert_eq!(asker.standing_value(state).unwrap(), -36.);
    }

    #[test]
    fn bounded_cache_never_substitutes_for_an_observed_price() {
        let state = AuctionState::new(PlayerId(3), Card::parse("S2").unwrap(), &[], None).unwrap();
        let mut hand = suit(Suit::Hearts);
        hand.remove(Card::parse("HA").unwrap());
        hand.insert(Card::parse("SA").unwrap()).unwrap();
        let mut bidder = Bidder::sample(0, hand, state, None, 123, 8).unwrap();
        bidder.reusable = true;
        bidder.bounded = true;
        let bid = state.legal_bids()[0];
        assert_eq!(bid.action, BidAction::SoloSlim);
        let mut next = state;
        next.advance(0, bid);
        // A lone trump ace. Four lost worlds suffice to rule out beating a redeal.
        assert_eq!(bidder.price_until(next, Some(0.)).unwrap(), None);
        assert!(matches!(&bidder.scores[0].1, Price::Paused(p) if p.upper == 0. && p.used == 4));
        assert_eq!(bidder.price_until(next, Some(5.)).unwrap(), None);
        assert_eq!(bidder.price_until(next, Some(-30.)).unwrap(), None);
        assert!(matches!(&bidder.scores[0].1, Price::Paused(p) if p.upper == -45. && p.used == 6));
        let expected = Bidder::sample(0, hand, state, None, 123, 8)
            .unwrap()
            .rank(state, Some(bid))
            .unwrap();
        assert_eq!(bidder.rank(state, Some(bid)).unwrap(), expected);
        assert_eq!(bidder.standing_value(next).unwrap(), -90.);
        assert!(bidder
            .scores
            .iter()
            .any(|(key, v)| key.0 == bid && matches!(v, Price::Exact(-90.))));
    }

    #[test]
    fn a_changed_private_view_invalidates_partial_prices_too() {
        let state = AuctionState::new(PlayerId(3), Card::parse("S2").unwrap(), &[], None).unwrap();
        let hand = suit(Suit::Hearts);
        let mut replies = Replies::new(None, &mut StdRng::seed_from_u64(42));
        replies.bounded = true;
        let mut next = state;
        next.advance(0, state.legal_bids()[0]);
        let bidder = replies.bidder(0, hand, state).unwrap();
        assert_eq!(bidder.price_until(next, Some(0.)).unwrap(), None);
        assert!(!bidder.scores.is_empty());
        replies.belief = Some(Belief::default());
        let again = replies.bidder(0, hand, state).unwrap();
        assert!(again.scores.is_empty());
        assert_eq!(again.standing_value(next).unwrap(), -90.);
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
