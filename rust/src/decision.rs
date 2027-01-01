//! Typed decision search shared by the external advice API and native games.
//! Scores and errors are always expressed in the acting seat's points.
use super::*;
use search::{Evidence, Position};

#[derive(Clone, Copy)]
pub(super) struct CardResult {
    pub card: Card,
    pub points: f64,
    pub positive: f64,
    pub samples: usize,
    pub effective: f64,
    pub standard_error: Option<f64>,
    pub attempts: usize,
    pub pruned: bool,
    pub alias: Option<Card>,
    pub gap: Gap,
}

impl CardResult {
    pub(super) fn exact(card: Card, points: f64) -> Self {
        Self {
            card,
            points,
            positive: if points > 0. { 1. } else { 0. },
            samples: 0,
            effective: 0.,
            standard_error: Some(0.),
            attempts: 0,
            pruned: false,
            alias: None,
            gap: Gap::exact(0.),
        }
    }
}

/// Keep every legal card selectable, but charge only one search per run.
#[derive(Clone, Copy)]
pub(super) struct CardChoices {
    legal: Hand,
    pub kept: Hand,
}

impl CardChoices {
    pub(super) fn new(legal: Hand, ranks: search::Ranks, spent: u64) -> Self {
        Self {
            legal,
            kept: ranks.choices(legal, spent),
        }
    }

    pub(super) fn separate_run(&mut self, card: Card) {
        self.kept.0 |= self.members(card).0;
    }

    // Each kept card starts a contiguous group in legal card order.
    fn starts_through(self, card: Card) -> u64 {
        debug_assert!(self.legal.contains(card));
        self.kept.0 & ((2u64 << card.index()) - 1)
    }

    pub(super) fn representative(self, card: Card) -> usize {
        self.starts_through(card).ilog2() as usize
    }

    #[cfg(any(test, feature = "rl"))]
    pub(super) fn representatives(self) -> Vec<usize> {
        self.legal.cards().map(|c| self.representative(c)).collect()
    }

    fn members(self, card: Card) -> Hand {
        let through = self.starts_through(card);
        let first = through.isolate_highest_one();
        let next = self.kept.0 & !through;
        let end = next.isolate_lowest_one().wrapping_sub(1);
        Hand(self.legal.0 & !(first - 1) & end)
    }

    pub(super) fn physical_seed(seed: u64) -> u64 {
        seed ^ 0x7261_6e6b_706c_6179
    }

    /// Only a played card needs a physical identity. Keep search seeds,
    /// future decisions and the outer deal stream independent of this draw.
    pub(super) fn execute(self, selected: Card, seed: u64) -> Card {
        debug_assert!(self.legal.contains(selected));
        if self.legal == self.kept {
            return selected;
        }
        // The neural model can also select a non-representative directly.
        let members = self.members(selected);
        if members.len() == 1 {
            return selected;
        }
        let mut rng = StdRng::seed_from_u64(Self::physical_seed(seed));
        let i = seeded::ticket32(&mut rng, members.len());
        members.cards().nth(i as usize).unwrap()
    }

    pub(super) fn expand(self, rows: Vec<CardResult>) -> Vec<CardResult> {
        if self.legal == self.kept {
            return rows;
        }
        let mut output = Vec::with_capacity(self.legal.len() as usize);
        for r in rows {
            for card in self.members(r.card).cards() {
                output.push(CardResult {
                    card,
                    alias: (card != r.card).then_some(r.card),
                    ..r
                });
            }
        }
        output
    }
}

/// Prove a single actor payout without assuming any policy for later players.
/// A forced card now does not imply a forced outcome later in the game.
fn invariant_points(
    pos: Position,
    hands: [Hand; 4],
    actor: u8,
    remaining: &mut usize,
    ranks: search::Ranks,
) -> Result<Option<f64>, String> {
    if *remaining == 0 {
        return Ok(None);
    }
    *remaining -= 1;
    if *remaining % 64 == 0 {
        search::check_time()?;
    }
    if pos.settled() {
        return score_for_seat(pos.won, pos.spec, actor).map(Some);
    }
    let p = pos.next as usize;
    let legal = ranks.choices(pos.legal(hands[p]), pos.spent);
    // Outside the last three tricks only follow compulsory replies.
    if pos.left > 12 && legal.len() > 1 {
        return Ok(None);
    }
    let mut value = None;
    for card in legal.cards() {
        let mut next = pos;
        let mut rest = hands;
        rest[p].remove(card);
        next.play(card);
        let Some(points) = invariant_points(next, rest, actor, remaining, ranks)? else {
            return Ok(None);
        };
        if value.is_some_and(|v| v != points) {
            return Ok(None);
        }
        value = Some(points);
    }
    Ok(value)
}

/// Keep each proof even when another representative still needs search.
/// Immediate settlement does not depend on enumerating the hidden hands.
fn exact_cards(
    pos: Position,
    sampler: &DealSampler,
    candidates: &[Card],
    ranks: search::Ranks,
    known: &mut [Option<f64>],
) -> Result<Option<Vec<CardResult>>, String> {
    let mut remaining = 16_384;
    let limit = if pos.left <= 8 { 90 } else { 1 };
    'candidate: for (i, &card) in candidates.iter().enumerate() {
        let mut next = pos;
        next.play(card);
        if next.settled() {
            known[i] = Some(score_for_seat(next.won, pos.spec, pos.next)?);
            continue;
        }
        let Some(deals) = sampler.enumerate(limit) else {
            continue;
        };
        let mut value = None;
        for deal in deals {
            search::check_time()?;
            let mut hands = deal?;
            hands[pos.next as usize].remove(card);
            let Some(points) = invariant_points(next, hands, pos.next, &mut remaining, ranks)?
            else {
                continue 'candidate;
            };
            if value.is_some_and(|v| v != points) {
                continue 'candidate;
            }
            value = Some(points);
        }
        known[i] = Some(value.ok_or("no compatible deals")?);
    }
    let Some(mut results) = candidates
        .iter()
        .enumerate()
        .map(|(i, &card)| known[i].map(|points| CardResult::exact(card, points)))
        .collect::<Option<Vec<_>>>()
    else {
        return Ok(None);
    };
    results.sort_by(|a, b| b.points.total_cmp(&a.points));
    let best = results[0].points;
    for r in &mut results {
        r.gap = Gap::exact(best - r.points);
    }
    Ok(Some(results))
}

pub(super) fn cards(
    position: Position,
    evidence: Evidence<'_>,
    sampler: &DealSampler,
    choices: CardChoices,
    min_samples: usize,
    plan: budget::Plan,
    adaptive: bool,
) -> Result<Vec<CardResult>, String> {
    let mut pairs = Comparison::default();
    let mut budget = plan.budget();
    let timed = plan.fixed == 0 && plan.profile.is_none();
    let candidates: Vec<_> = choices.kept.cards().collect();
    let mut known = [None; 13];
    if timed && !evidence.contract_ranks {
        if let Some(Some(results)) = budget
            .run(|| exact_cards(position, sampler, &candidates, evidence.ranks(), &mut known))?
        {
            return Ok(choices.expand(results));
        }
    }
    // One zero baseline suffices for every known payout. Translating a
    // sampled value by a constant leaves its paired uncertainty unchanged.
    let baseline = candidates.len();
    let mixed = known.iter().any(Option::is_some);
    let gap =
        |pairs: &Comparison, best: usize, other: usize, swing| match (known[best], known[other]) {
            (Some(a), Some(b)) => Gap::exact(a - b),
            (Some(a), None) => pairs.shifted_gap(baseline, other, "play", swing, a),
            (None, Some(b)) => pairs.shifted_gap(best, baseline, "play", swing, -b),
            (None, None) => pairs.gap(best, other, "play", swing),
        };
    let batch_size = plan.width();
    if let Some(profile) = plan.profile {
        profile.begin(choices.legal.cards().map(|c| c.text()))?;
    }
    let profile_frame = |stats: &[OnlineStats], boundary| {
        if let Some(profile) = plan.profile {
            let expanded: Vec<_> = choices
                .legal
                .cards()
                .map(|c| stats[choices.starts_through(c).count_ones() as usize - 1])
                .collect();
            profile.record(plan, &expanded, false, boundary);
        }
    };
    let mut estimates = vec![search::CardEstimate::default(); candidates.len()];
    for (i, estimate) in estimates.iter_mut().enumerate() {
        if let Some(points) = known[i] {
            *estimate = search::CardEstimate::exact(points);
        }
    }
    let mut scale = belief::LikelihoodScale::default();
    let mut stats = vec![OnlineStats::default(); candidates.len()];
    let mut pruned = vec![false; candidates.len()];
    let swing = position.spec.seat_swing(position.next)?;
    let mut attempts = 0usize;
    let mut accepted = 0u64;

    while budget.available() {
        let width = if accepted == 0 {
            min_samples.clamp(1, batch_size)
        } else {
            batch_size
        };
        let evaluated: Vec<(Vec<CardSample>, f64)> = budget.batch(
            sampler,
            plan.seed,
            attempts as u64,
            width,
            |deal, stream| {
                let weight = match evidence.belief {
                    Some(Belief {
                        joint: Some(history),
                        ..
                    }) => auction::play_weight(
                        history,
                        ordered::Proposal {
                            hands: deal,
                            played: &evidence.played,
                            swap: evidence.swap,
                            observer: position.next,
                            fixed_outer: false,
                        },
                        stream,
                    )?,
                    Some(b) => b.proposal_weight(
                        deal,
                        position.next,
                        true,
                        &evidence.played,
                        evidence.swap,
                    )?,
                    None => 1.,
                };
                let mut rows = Vec::with_capacity(candidates.len());
                for (i, candidate) in candidates.iter().enumerate() {
                    if pruned[i] || known[i].is_some() {
                        continue;
                    }
                    search::check_time()?;
                    let _timer = plan.profile.map(|profile| {
                        profile.time(
                            (choices.legal.0 & ((1 << candidate.index()) - 1)).count_ones()
                                as usize,
                        )
                    });
                    let totals = evidence.play(
                        position,
                        *deal,
                        Some(*candidate),
                        &mut StdRng::seed_from_u64(stream),
                        true,
                    )?;
                    rows.push((i, totals));
                }
                Ok((rows, weight))
            },
        )?;
        attempts += width;
        accepted += evaluated.len() as u64;
        for (row, weight) in evaluated {
            // Only completed sweeps enter the scale, in sampler order.
            let weight = if evidence.belief.is_some() {
                scale.relative(weight)
            } else {
                weight
            };
            let mut values = [(0, 0., false); 13];
            let mut count = row.len();
            for (k, (i, totals)) in row.into_iter().enumerate() {
                let points = estimates[i].record(position, totals, weight)?;
                #[cfg(all(test, feature = "rl"))]
                ordered::trace(|t| {
                    t.samples.push(ordered::Sample {
                        confirm: false,
                        index: i,
                        points,
                        weight,
                        stands: false,
                        joined: ordered::Joined::from_play(position.spec, totals),
                    })
                });
                values[k] = (i, points, false);
                stats[i].add(points, points > 0., weight);
            }
            if mixed {
                // At least one of the 13 slots was proved and skipped above.
                values[count] = (baseline, 0., false);
                count += 1;
            }
            pairs.record(stats.len() + usize::from(mixed), &values[..count], weight);
        }
        profile_frame(&stats, false);
        if adaptive && !plan.review && accepted > 0 && stats.len() > 1 {
            let best = (0..stats.len())
                .filter(|&i| !pruned[i])
                .min_by(|&a, &b| estimates[a].order(estimates[b]))
                .unwrap();
            for (i, dropped) in pruned.iter_mut().enumerate() {
                if !*dropped && i != best && !gap(&pairs, best, i, swing).contender {
                    *dropped = true;
                }
            }
        } else if !plan.review && accepted >= 120 && stats.len() > 1 {
            let bounds = |i: usize| known[i].map_or_else(|| stats[i].card_bounds(), |v| (v, v));
            let best_lower = (0..stats.len())
                .filter(|&i| !pruned[i] && (known[i].is_some() || stats[i].n > 0))
                .map(|i| bounds(i).0)
                .fold(f64::NEG_INFINITY, f64::max);
            for i in 0..stats.len() {
                if !pruned[i] && (known[i].is_some() || stats[i].n > 0) && bounds(i).1 < best_lower
                {
                    pruned[i] = true;
                }
            }
            if pruned.iter().all(|v| *v) {
                let best = stats
                    .iter()
                    .enumerate()
                    .max_by(|a, b| {
                        a.1.mean()
                            .partial_cmp(&b.1.mean())
                            .unwrap_or(std::cmp::Ordering::Equal)
                    })
                    .map(|(i, _)| i)
                    .unwrap();
                pruned[best] = false;
            }
        }
        if mixed && (0..stats.len()).all(|i| pruned[i] || known[i].is_some()) {
            break;
        }
        // Review estimates the played action even when it was compulsory.
        // Future actors still draw private samples on each continuation.
        if !plan.review
            && plan.focus.is_none()
            && candidates.len() == 1
            && accepted > 0
            && (plan.fixed == 0 || choices.legal.len() == 1)
        {
            break;
        }
    }
    profile_frame(&stats, true);
    if accepted == 0 {
        return Err("card budget expired before a complete comparison".into());
    }

    let mut order: Vec<_> = (0..candidates.len())
        .filter(|&i| known[i].is_some() || stats[i].n > 0)
        .collect();
    order.sort_by(|&a, &b| {
        (adaptive && pruned[a])
            .cmp(&(adaptive && pruned[b]))
            .then_with(|| estimates[a].order(estimates[b]))
    });
    let best = order[0];
    let rows = order
        .into_iter()
        .map(|i| {
            let gap = gap(&pairs, best, i, swing);
            if let Some(points) = known[i] {
                return CardResult {
                    gap,
                    ..CardResult::exact(candidates[i], points)
                };
            }
            let st = stats[i];
            let error = st.standard_error();
            CardResult {
                card: candidates[i],
                points: estimates[i].mean(),
                positive: st.wins_w / st.sum_w,
                samples: st.n as usize,
                effective: st.effective_n(),
                standard_error: error.is_finite().then_some(error),
                attempts,
                pruned: pruned[i],
                gap,
                alias: None,
            }
        })
        .collect();
    Ok(choices.expand(rows))
}

#[test]
fn compulsory_card_is_exact_but_fixed_work_still_runs_every_review_sweep() {
    let records: Vec<_> = (0..12)
        .flat_map(|r| {
            (0..4).map(move |offset| {
                let p = (offset + u8::from(r == 0)) % 4;
                (p, Card::from_index(13 * p + r))
            })
        })
        .collect();
    let remaining = std::array::from_fn(|p| Hand(1 << (13 * p + 12)));
    let turns = [remaining[0], Hand(0), Hand(0), Hand(0)];
    let mut voids = [0; 4];
    let played = play_history(&records, &mut voids).unwrap();
    let sampler = DealSampler::new(remaining, &records, voids, None, None, true).unwrap();
    let evidence = Evidence {
        belief: None,
        contract_ranks: false,
        public: turns,
        played,
        voids,
        declaration: None,
        opening: None,
        complete: true,
        swap: None,
    };
    let spec = ContractSpec::new(1, None, "Vraag alleen", 5, Some(Suit::Hearts), 0).unwrap();
    let pos = Position::new(spec, [12, 0, 0, 0], &Trick::default());
    for (review, fixed, n) in [(false, 4, 1), (true, 4, 4), (true, 0, 0), (false, 0, 0)] {
        let mut plan = budget::Plan::timed(std::time::Instant::now(), 100, 34);
        plan.fixed = fixed;
        plan.review = review;
        let results = cards(
            pos,
            evidence,
            &sampler,
            CardChoices::new(remaining[0], evidence.ranks(), pos.spent),
            1,
            plan,
            false,
        )
        .unwrap();
        assert_eq!(results.len(), 1);
        let result = &results[0];
        assert_eq!((result.attempts, result.samples), (n, n));
        assert_eq!((result.points, result.positive), (12., 1.));
        assert_eq!(result.standard_error, if n == 1 { None } else { Some(0.) });
        assert_eq!(budget::last_tree_visits(), 0);
    }
}

#[test]
fn compulsory_last_lead_still_needs_sampling_if_the_owner_of_a_trump_matters() {
    // Seat three has taken twelve tricks and has only SA. The unknown
    // holder of HA takes the final trick. Seat zero is the lone declarer.
    let records: Vec<_> = (0..4)
        .flat_map(|s| (0..12).map(move |i| ((i + 3) % 4, Card::from_index(13 * s + (i ^ 3)))))
        .collect();
    let spec = ContractSpec::new(0, None, "Vraag alleen", 5, Some(Suit::Hearts), 3).unwrap();
    let pos = Position::new(spec, [0, 0, 0, 12], &Trick::default());
    let mut hands = std::array::from_fn(|p| Hand(1 << (13 * p + 12)));
    let check = |known| {
        let sampler = DealSampler::new(known, &records, [0; 4], None, None, true).unwrap();
        exact_cards(
            pos,
            &sampler,
            &[Card::parse("SA").unwrap()],
            Default::default(),
            &mut [None; 13],
        )
        .unwrap()
    };
    assert!(check([Hand(0), Hand(0), Hand(0), hands[3]]).is_none());
    assert_eq!(check(hands).unwrap()[0].points, 10.);
    hands.swap(0, 1);
    assert_eq!(check(hands).unwrap()[0].points, 12.);
}

#[test]
fn prove_all_choices_only_when_every_legal_continuation_agrees() {
    // Eleven tricks taken by the opener. Everyone has two clubs left.
    let mut records: Vec<_> = [0, 26, 39]
        .into_iter()
        .flat_map(|base| (0..12).map(move |i| (i % 4, Card::from_index(base + (i ^ 3)))))
        .collect();
    for row in [["CK", "CQ", "CJ", "C10"], ["HA", "DA", "SA", "CA"]] {
        records.extend(
            row.into_iter()
                .enumerate()
                .map(|(i, card)| (i as u8, Card::parse(card).unwrap())),
        );
    }
    let spec = ContractSpec::new(0, None, "Vraag alleen", 5, Some(Suit::Hearts), 0).unwrap();
    let pos = Position::new(spec, [11, 0, 0, 0], &Trick::default());
    let check = |cards: [[u8; 2]; 4], reveal| {
        let mut hands = cards.map(|pair| Hand((1 << (pair[0] + 11)) | (1 << (pair[1] + 11))));
        let legal: Vec<_> = hands[0].cards().collect();
        if !reveal {
            hands[1..].fill(Hand(0));
        }
        let sampler = DealSampler::new(hands, &records, [0; 4], None, None, true).unwrap();
        exact_cards(pos, &sampler, &legal, Default::default(), &mut [None; 13]).unwrap()
    };
    for reveal in [true, false] {
        let rows = check([[2, 3], [4, 5], [6, 7], [8, 9]], reveal).unwrap();
        assert_eq!(rows.len(), 2);
        assert!(rows.iter().all(|r| r.points == 24. && r.samples == 0));
        // Now each opponent can duck the opening club or beat it.
        assert!(check([[5, 6], [2, 7], [3, 8], [4, 9]], reveal).is_none());
    }
}

/// Paired ratio-of-means error. The difference moments use w², while
/// the estimated gap and the denominator use the original weights.
pub(super) fn paired_error(st: OnlineStats, gap: f64, weight: f64) -> Option<f64> {
    if st.n < 2 {
        return None;
    }
    let delta = st.mean() - gap;
    let ss = st.m2 + st.sum_w * delta * delta;
    Some((ss.max(0.) * st.n as f64 / (st.n - 1) as f64).sqrt() / weight)
}

/// Every pair keeps its own denominator and weighted difference. Neither
/// member's standalone mean is necessarily on this common prefix.
#[derive(Clone, Copy, Default)]
struct Difference {
    weight: f64,
    total: f64,
    squared: OnlineStats,
}

#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub(super) struct Gap {
    pub points: Option<f64>,
    pub se: Option<f64>,
    pub samples: u64,
    pub stage: &'static str,
    pub contender: bool,
}

impl Gap {
    pub fn exact(points: f64) -> Self {
        Self {
            points: Some(points),
            se: Some(0.),
            samples: 0,
            stage: "exact",
            contender: points <= 0.,
        }
    }

    /// Exact alternatives need no draws. Aliases compare a move with itself.
    /// A standalone difference is descriptive only and never supports coaching.
    pub fn assess(mut self, same: bool, exact: bool) -> Assessment {
        if same {
            self.points = Some(0.);
            self.se = Some(0.);
            self.contender = true;
        }
        let paired = self.points.is_some() && (same || exact || self.samples > 0);
        Assessment {
            gap: self,
            paired,
            unresolved: !same && (!paired || self.contender || self.se.is_none()),
        }
    }

    pub fn margin(se: Option<f64>, ess: f64, swing: f64) -> f64 {
        // Stress with unseen mass p such that (1-p)^ESS is 1%. This
        // guards zero variance, without claiming simultaneous coverage.
        3.25 * se.unwrap_or(f64::INFINITY) + swing * (100f64.ln() / ess).exp_m1()
    }
}

pub(super) struct Assessment {
    pub gap: Gap,
    pub paired: bool,
    pub unresolved: bool,
}

pub(super) struct Review<'a> {
    pub best: &'a str,
    pub chosen: &'a str,
    pub equivalent: bool,
    pub actor: u8,
    pub forced: bool,
    pub fixed: bool,
    pub threshold: f64,
    pub previous: Option<&'a str>,
}

impl Review<'_> {
    pub fn grade(&self, gap: Gap, exact: bool) -> (Assessment, &'static str) {
        let top = self.best == self.chosen;
        let assessment = gap.assess(top || self.equivalent, exact);
        let clear = gap.points.is_some_and(|v| v >= self.threshold);
        let verdict = if self.forced {
            "forced"
        } else if self.previous.is_some_and(|best| best != self.best) {
            "changed"
        } else if top {
            "top"
        } else if self.equivalent {
            "equivalent"
        } else if assessment.unresolved {
            "unresolved"
        } else if self.actor != 0 || self.fixed || !clear {
            "alternative"
        } else if self.previous.is_none() {
            "recheck"
        } else {
            "revisit"
        };
        (assessment, verdict)
    }
}

#[test]
fn confirmation_requires_supported_agreement_in_player_view() {
    let mut review = Review {
        best: "Vraag",
        chosen: "Pass",
        equivalent: false,
        actor: 0,
        forced: false,
        fixed: false,
        threshold: 0.5,
        previous: None,
    };
    let mut gap = Gap::exact(0.5);
    assert_eq!(review.grade(gap, false).1, "unresolved");
    assert_eq!(review.grade(gap, true).1, "recheck");
    gap.samples = 32;
    review.previous = Some("Piccolo");
    assert_eq!(review.grade(gap, false).1, "changed");
    review.previous = Some("Vraag");
    assert_eq!(review.grade(gap, false).1, "revisit");
    gap.contender = true;
    assert_eq!(review.grade(gap, false).1, "unresolved");
    review.previous = None;
    review.equivalent = true;
    let (a, verdict) = review.grade(gap, false);
    assert_eq!(verdict, "equivalent");
    assert_eq!(a.gap.points, Some(0.));
    assert!(!a.unresolved);
}

#[derive(Default)]
pub(super) struct Comparison {
    pairs: Vec<Difference>,
    n: usize,
}

impl Comparison {
    pub fn record(&mut self, n: usize, row: &[(usize, f64, bool)], weight: f64) {
        if self.pairs.is_empty() {
            self.pairs.resize(n * n, Difference::default());
            self.n = n;
        }
        for (k, &(i, a, _)) in row.iter().enumerate() {
            for &(j, b, _) in &row[k..] {
                debug_assert!(i <= j);
                let d = &mut self.pairs[i * n + j];
                d.weight += weight;
                d.total += weight * (a - b);
                d.squared.add(a - b, false, weight * weight);
            }
        }
    }

    pub fn gap(&self, best: usize, other: usize, stage: &'static str, swing: f64) -> Gap {
        self.shifted_gap(best, other, stage, swing, 0.)
    }

    fn shifted_gap(
        &self,
        best: usize,
        other: usize,
        stage: &'static str,
        swing: f64,
        offset: f64,
    ) -> Gap {
        let missing = Gap {
            contender: true,
            stage: "unpaired",
            ..Gap::default()
        };
        if self.n == 0 {
            return missing;
        }
        let (i, j) = (best.min(other), best.max(other));
        let d = self.pairs[i * self.n + j];
        if d.weight <= 0. {
            return missing;
        }
        let mean = d.total / d.weight;
        let points = if best == i { mean } else { -mean } + offset;
        let se = if i == j {
            Some(0.)
        } else {
            paired_error(d.squared, mean, d.weight)
        };
        let ess = d.weight * d.weight / d.squared.sum_w;
        Gap {
            points: Some(points),
            se,
            samples: d.squared.n,
            stage,
            contender: ess < 16. || points <= Gap::margin(se, ess, swing),
        }
    }
}

#[test]
fn paired_gap_tracks_the_winner_on_the_actual_weighted_overlap() {
    let mut pairs = Comparison::default();
    pairs.record(3, &[(0, 0., false), (1, 3., false), (2, 5., false)], 1.);
    pairs.record(3, &[(0, 4., false), (1, 7., false), (2, 5., false)], 1.);
    let gap = pairs.gap(2, 0, "screen", 180.);
    assert_eq!((gap.points, gap.se, gap.samples), (Some(3.), Some(2.), 2));
    assert_eq!(pairs.gap(1, 0, "screen", 180.).se, Some(0.));
    pairs.record(3, &[(1, 25., false), (2, -15., false)], 2.);
    assert_eq!(pairs.gap(2, 0, "screen", 180.), gap);
    let g = pairs.gap(1, 2, "screen", 180.);
    assert_eq!((g.points, g.samples), (Some(20.), 3));
    let expected = ((22f64.powi(2) + 18f64.powi(2) + 40f64.powi(2)) * 1.5).sqrt() / 4.;
    assert!((g.se.unwrap() - expected).abs() < 1e-12);
    assert!(g.contender);
}

#[test]
fn expanded_prices_and_play_use_the_same_groups_in_any_result_order() {
    // Two gaps, a public singleton and the end of the last suit.
    let legal = Hand(0b110101 | (1 << 49) | (1 << 51));
    let choices = CardChoices::new(
        legal,
        search::Ranks::new(false, 1 << 4, false),
        2 | (1 << 50),
    );
    assert_eq!(choices.representatives(), [0, 0, 4, 5, 49, 49]);
    let rows = choices.expand(
        [49, 4, 0, 5]
            .map(|i| CardResult::exact(Card::from_index(i), f64::from(i)))
            .into(),
    );
    assert_eq!(
        rows.iter().map(|r| r.card.index()).collect::<Vec<_>>(),
        [49, 51, 4, 0, 2, 5]
    );
    for r in rows {
        let representative = r.alias.unwrap_or(r.card);
        assert_eq!(r.points, f64::from(representative.index()));
        assert_eq!(
            choices.representative(r.card),
            representative.index() as usize
        );
        assert_eq!(
            choices.execute(r.card, 7),
            choices.execute(representative, 7)
        );
    }
}

#[test]
fn execution_is_uniform_inside_one_private_class_and_keeps_public_cards() {
    // H2, H4, H5 share a class. H3 is spent, H6 public, H7 private.
    let choices = CardChoices::new(Hand(0b111101), search::Ranks::new(false, 1 << 4, false), 2);
    let mut counts = [0; 6];
    for seed in 0..3000 {
        let played = choices.execute(Card::from_index(0), seed);
        assert_eq!(played, choices.execute(Card::from_index(3), seed));
        assert_eq!(played, choices.execute(Card::from_index(0), seed));
        counts[played.index() as usize] += 1;
        for card in [4, 5].map(Card::from_index) {
            assert_eq!(choices.execute(card, seed), card);
        }
    }
    assert_eq!([counts[1], counts[4], counts[5]], [0; 3]);
    for i in [0, 2, 3] {
        assert!((850..1150).contains(&counts[i]));
    }
}
