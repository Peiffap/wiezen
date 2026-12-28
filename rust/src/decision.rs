//! Typed decision search shared by the external advice API and native games.
//! Keep seat points inside Rust. Only the legacy advisory boundary converts
//! a lone declarer's total back to units per opponent.
use super::*;
use search::{Evidence, Position};

pub(super) struct CardResult {
    pub card: Card,
    pub points: f64,
    pub positive: f64,
    pub samples: usize,
    pub effective: f64,
    pub attempts: usize,
    pub pruned: bool,
    pub alias: Option<Card>,
}

pub(super) fn multiplier(pos: Position) -> f64 {
    let spec = pos.spec;
    if spec.partner.is_none()
        && pos.next == spec.declarer.0
        && spec.independent.iter().filter(|&&b| b).count() <= 1
    {
        3.
    } else {
        1.
    }
}

pub(super) fn cards(
    position: Position,
    evidence: Evidence<'_>,
    sampler: &DealSampler,
    candidates: Vec<Card>,
    min_samples: usize,
    plan: budget::Plan,
    mut audit: Option<&mut Comparison>,
) -> Result<Vec<CardResult>, String> {
    debug_assert!(audit.is_none() || (plan.review && !evidence.contract_ranks));
    let multiplier = multiplier(position);
    let mut budget = plan.budget();
    let batch_size = plan.width();
    // Search one representative, then expand the original legal cards in
    // display order. Never merge across a public card or a suit boundary.
    let all = candidates;
    let visible = evidence.public.iter().fold(0, |mask, h| mask | h.0);
    let legal_bits = Hand(all.iter().fold(0, |mask, c| mask | (1 << c.index())));
    let kept = legal_bits.representatives(if evidence.contract_ranks { !visible } else { 0 });
    let candidates: Vec<_> = kept.cards().collect();
    if let Some(profile) = plan.profile {
        profile.begin(candidates.iter().map(|c| c.text()))?;
    }
    let mut estimates = vec![search::CardEstimate::default(); candidates.len()];
    let mut stats = vec![OnlineStats::default(); candidates.len()];
    let mut pruned = vec![false; candidates.len()];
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
                let mut rows = Vec::with_capacity(candidates.len());
                for (i, candidate) in candidates.iter().enumerate() {
                    if pruned[i] {
                        continue;
                    }
                    search::check_time()?;
                    let _timer = plan.profile.map(|profile| profile.time(i));
                    let totals = evidence.play(
                        position,
                        *deal,
                        Some(*candidate),
                        &mut StdRng::seed_from_u64(stream),
                        true,
                    )?;
                    rows.push((i, totals));
                }
                Ok((
                    rows,
                    evidence
                        .belief
                        .map_or(1., |b| b.weight(deal, position.next)),
                ))
            },
        )?;
        attempts += width;
        accepted += evaluated.len() as u64;
        for (row, weight) in evaluated {
            let mut values = [0.; 13];
            for (i, totals) in row {
                let points = estimates[i].record(position, totals, weight)?;
                values[i] = points;
                stats[i].add(points / multiplier, points > 0., weight);
            }
            if let Some(audit) = audit.as_deref_mut() {
                audit.record(&values[..stats.len()], weight);
            }
        }
        if let Some(profile) = plan.profile {
            profile.record(plan, &stats, multiplier, false, false);
        }
        if !plan.review && accepted >= 120 && stats.len() > 1 {
            let best_lower = stats
                .iter()
                .enumerate()
                .filter(|(i, s)| !pruned[*i] && s.n > 0)
                .map(|(_, s)| s.card_bounds().0)
                .fold(f64::NEG_INFINITY, f64::max);
            for i in 0..stats.len() {
                if !pruned[i] && stats[i].n > 0 && stats[i].card_bounds().1 < best_lower {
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
        // Review estimates the played action even when it was compulsory.
        // Future actors still draw private samples on each continuation.
        if !plan.review && candidates.len() == 1 && accepted > 0 {
            break;
        }
    }
    if let Some(profile) = plan.profile {
        profile.record(plan, &stats, multiplier, false, true);
    }
    if accepted == 0 {
        return Err("card budget expired before a complete comparison".into());
    }

    let mut order: Vec<_> = (0..candidates.len()).filter(|&i| stats[i].n > 0).collect();
    order.sort_by(|&a, &b| estimates[a].order(estimates[b]));
    let mut output = Vec::with_capacity(all.len());
    for i in order {
        let st = stats[i];
        let representative = candidates[i];
        for &card in all
            .iter()
            .skip_while(|&&c| c != representative)
            .take_while(|&&c| c == representative || !kept.contains(c))
        {
            output.push(CardResult {
                card,
                points: estimates[i].mean(),
                positive: st.wins_w / st.sum_w,
                samples: st.n as usize,
                effective: st.effective_n(),
                attempts,
                pruned: pruned[i],
                alias: (card != representative).then_some(representative),
            });
        }
    }
    Ok(output)
}

#[test]
fn compulsory_card_receives_all_review_sweeps() {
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
    let played = play_history(&records, &mut voids);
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
    for (review, n) in [(false, 1), (true, 4)] {
        let mut plan = budget::Plan::timed(std::time::Instant::now(), 1, 34);
        plan.fixed = 4;
        plan.review = review;
        let results = cards(
            pos,
            evidence,
            &sampler,
            vec![Card::parse("HA").unwrap()],
            1,
            plan,
            None,
        )
        .unwrap();
        assert_eq!(results.len(), 1);
        let result = &results[0];
        assert_eq!((result.attempts, result.samples), (n, n));
        assert_eq!((result.points, result.positive), (12., 1.));
    }
}

/// Review only. Accumulate common-deal differences so small margins can
/// be rechecked. Weight squared moments by w² for the ratio-of-means SE.
#[derive(Default)]
pub(super) struct Comparison {
    weight: f64,
    pairs: Vec<OnlineStats>,
}
impl Comparison {
    pub fn record(&mut self, values: &[f64], weight: f64) {
        let n = values.len();
        if self.pairs.is_empty() {
            self.pairs.resize(n * n, OnlineStats::default());
        }
        self.weight += weight;
        for i in 0..n {
            for j in i + 1..n {
                self.pairs[i * n + j].add(values[i] - values[j], false, weight * weight);
            }
        }
    }
    #[cfg(feature = "rl")]
    pub fn errors(&self, means: &[f64], best: usize) -> Vec<Option<f64>> {
        let n = means.len();
        (0..n)
            .map(|k| {
                if k == best {
                    return Some(0.);
                }
                let (i, j) = (best.min(k), best.max(k));
                let st = self.pairs[i * n + j];
                if st.n < 2 {
                    return None;
                }
                let delta = st.mean() - (means[i] - means[j]);
                let ss = st.m2 + st.sum_w * delta * delta;
                Some((ss.max(0.) * st.n as f64 / (st.n - 1) as f64).sqrt() / self.weight)
            })
            .collect()
    }
}
