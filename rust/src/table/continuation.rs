//! Test-only paired intervention. Keep all sampled holdings inside Rust.
use super::{
    baseline,
    game::{bid_id, Game, Phase},
    player::Policy,
};
use crate::{
    budget,
    ordered::{self, Action, Price, Settings, VisitCap},
    score_for_seat, search, AuctionState, Bid, BidAction, ContractKind, ContractSpec, Hand,
    OnlineStats, SeedableRng, StdRng,
};
use std::fmt::Write;

const DRAWS: usize = 16;

#[derive(PartialEq)]
pub(crate) struct Draw {
    pub hands: [Hand; 4],
    pub sweep_seed: u64,
    pub play_seed: u64,
    pub spec: ContractSpec,
    pub stands: bool,
}

struct Standing {
    points: f64,
    same: bool,
    reused: bool,
    visits: u64,
}

#[derive(Default)]
pub(crate) struct Comparison {
    draws: Vec<Draw>,
    shadow: Option<Vec<Standing>>,
}

pub(crate) fn observe(
    draw: Draw,
    mut state: AuctionState,
    bid: Bid,
    declaration: Option<(&str, u8, Option<u8>)>,
    outcomes: &[(ContractSpec, [u8; 4])],
) -> Result<(), String> {
    let mut enabled = false;
    ordered::trace(|t| enabled = t.comparison.as_ref().is_some_and(|c| c.shadow.is_some()));
    let standing = if enabled {
        state.advance(0, bid);
        let spec = state
            .standing_contract(&draw.hands)?
            .ok_or("missing partnership")?;
        if spec.kind != ContractKind::VraagWithPartner {
            return Err("wrong standing contract".into());
        }
        let start = budget::last_tree_visits();
        // These are plain A and U sweeps, with the same dealer, public
        // ownership, play seed and no conditional play model on every root.
        let cached = outcomes.iter().find(|r| r.0 == spec);
        let won = if let Some((_, won)) = cached {
            *won
        } else {
            search::play_contract(
                draw.hands,
                spec,
                state.dealer,
                state.turned,
                declaration,
                &mut StdRng::seed_from_u64(draw.play_seed),
                state.ranks.strict,
                None,
            )?
        };
        Some(Standing {
            points: score_for_seat(won, spec, 0)?,
            same: spec == draw.spec,
            reused: cached.is_some(),
            visits: budget::last_tree_visits() - start,
        })
    } else {
        None
    };
    ordered::trace(|t| {
        if let Some(c) = &mut t.comparison {
            c.draws.push(draw);
            if let Some(s) = standing {
                c.shadow.as_mut().unwrap().push(s);
            }
        }
    });
    Ok(())
}

struct Run {
    visits: u64,
    bank: Comparison,
    samples: Vec<ordered::Sample>,
    review: baseline::Review,
}

fn run(g: &Game, seed: u64, uniform: bool, shadow: bool) -> Result<Run, String> {
    let mut work = Policy::RustA.work();
    work.uniform = uniform;
    let mut plan = budget::Plan::timed(std::time::Instant::now(), 1, seed);
    plan.review = true;
    plan.fixed = DRAWS;
    let mut review = baseline::Review::default();
    let (result, mut trace) = ordered::collect(4, || {
        ordered::trace(|t| {
            t.comparison = Some(Comparison {
                draws: Vec::with_capacity(DRAWS),
                shadow: shadow.then(Vec::new),
            })
        });
        baseline::select(g, plan, &mut work, Some(&mut review))
    });
    result?;
    let bank = trace.comparison.take().unwrap();
    if bank.draws.len() != DRAWS
        || work.auction.confirmations != 0
        || work.auction.draws != DRAWS as u64
        || trace.samples.len() != DRAWS * g.legal().len()
    {
        return Err("incomplete opportunity".into());
    }
    Ok(Run {
        visits: budget::last_tree_visits(),
        bank,
        samples: trace.samples,
        review,
    })
}

pub(super) fn compare(
    g: &Game,
    seed: u64,
    settings: Settings,
    cap: &mut VisitCap,
) -> Result<String, String> {
    settings.validate()?;
    if g.phase != Phase::Auction
        || (
            settings.worlds,
            settings.width,
            settings.scale,
            settings.mixture,
            settings.exponent,
        ) != (16, 2, 2., 0.05, 0.5)
    {
        return Err("expected volunteer comparison settings".into());
    }
    let legal = g.auction.legal_bids();
    let join = legal
        .iter()
        .position(|b| b.action == BidAction::Meegaan)
        .ok_or("missing Meegaan")?;
    let ids: Vec<_> = legal.iter().copied().map(bid_id).collect();
    if ids != g.legal() {
        return Err("unexpected legal order".into());
    }
    let a = cap.call(|| run(g, seed, false, false))?;
    let u = cap.call(|| run(g, seed, true, false))?;
    let paired = cap.call(|| run(g, seed, false, true))?;
    let shadow = paired.bank.shadow.as_ref().unwrap();
    let extra: u64 = shadow.iter().map(|s| s.visits).sum();
    if a.bank.draws != u.bank.draws
        || a.bank.draws != paired.bank.draws
        || shadow.len() != DRAWS
        || a.visits + extra != paired.visits
    {
        return Err("unmatched proposals, seeds, contracts or work".into());
    }
    let mut out = String::new();
    let displaced = a.bank.draws.iter().filter(|d| !d.stands).count();
    let changed = shadow.iter().filter(|s| !s.same).count();
    let reused = shadow.iter().filter(|s| s.reused).count();
    writeln!(
        out,
        "continuation {} {DRAWS} {} {} {} {extra} {displaced} {changed} {reused} {}",
        g.actor().unwrap(),
        a.visits,
        u.visits,
        paired.visits,
        DRAWS - reused
    )
    .unwrap();
    let n = legal.len();
    let mut stats = vec![[OnlineStats::default(); 4]; n];
    for (i, s) in shadow.iter().enumerate() {
        let start = i * n;
        let weight = a.samples[start].weight;
        if !weight.is_finite() || weight <= 0. {
            return Err("invalid mass".into());
        }
        for (j, acc) in stats.iter_mut().enumerate() {
            let row = &a.samples[start + j];
            for (control, w) in [(&a, weight), (&u, 1.), (&paired, weight)] {
                let r = &control.samples[start + j];
                if r.index != j
                    || r.confirm
                    || r.points != row.points
                    || r.stands != row.stands
                    || r.weight != w
                {
                    return Err("continuation changed the ordinary sweep".into());
                }
            }
            let p = row.points;
            let q = if j == join { s.points } else { p };
            for (sum, (v, w)) in acc
                .iter_mut()
                .zip([(p, weight), (q, weight), (p, 1.), (q, 1.)])
            {
                sum.add(v, v > 0., w);
            }
        }
        let row = &a.samples[start + join];
        if row.stands != a.bank.draws[i].stands
            || (row.stands && !s.same)
            || (s.same && (!s.reused || s.points != row.points))
            || (s.reused && s.visits != 0)
        {
            return Err("standing identity or play mismatch".into());
        }
        writeln!(
            out,
            "join {i} {weight} {} {} {} {} {} {}",
            u8::from(row.stands),
            u8::from(s.same),
            u8::from(s.reused),
            row.points,
            s.points,
            s.visits
        )
        .unwrap();
    }
    for (k, (arm, branch)) in [
        ("A", "continue"),
        ("A", "stand"),
        ("U", "continue"),
        ("U", "stand"),
    ]
    .into_iter()
    .enumerate()
    {
        let mut menu: Vec<_> = legal
            .iter()
            .zip(&stats)
            .map(|(&bid, s)| Price::new(Action::Bid(bid), s[k].mean()))
            .collect();
        settings.normalize(&mut menu);
        let ess = stats[join][k].effective_n();
        for (j, r) in menu.iter().enumerate() {
            let id = ids[j];
            if branch == "continue" {
                let review = if k == 0 { &a.review } else { &u.review };
                if !review.actions.iter().any(|&(action, ev, count, _)| {
                    action == id && count == DRAWS && ev.to_bits() == r.points.to_bits()
                }) {
                    return Err("all-action review mismatch".into());
                }
            }
            writeln!(
                out,
                "forecast {arm} {branch} {ess} {id} {} {}",
                r.points, r.probability
            )
            .unwrap();
        }
    }
    Ok(out)
}

#[test]
fn unchanged_and_displaced_volunteers_keep_every_rival() {
    let mut changed = false;
    let mut same = false;
    for prefix in ["53", "53,52", "53,52,52"] {
        let mut out = Vec::new();
        super::ordered_probe::ordered_rows(
            &format!(
                "0 {prefix} continuation 16 501 {} 16 2 2 0.05 0.5",
                501u64 ^ 0x2fee8749d38d86b4
            ),
            &mut out,
        )
        .unwrap();
        let data = String::from_utf8(out).unwrap();
        let rows: Vec<_> = data
            .lines()
            .map(|s| s.split_whitespace().collect::<Vec<_>>())
            .collect();
        assert_eq!(rows[1][0], "continuation");
        assert_eq!(rows.iter().filter(|r| r[0] == "join").count(), DRAWS);
        changed |= rows[1][8] != "0";
        same |= rows[1][8] != "16";
        for arm in ["A", "U"] {
            let menu = |branch: &str| {
                rows.iter()
                    .filter(|r| r[0] == "forecast" && r[1] == arm && r[2] == branch)
                    .collect::<Vec<_>>()
            };
            let c = menu("continue");
            let s = menu("stand");
            assert_eq!(c.len(), 27);
            assert_eq!(s.len(), c.len());
            for (x, y) in c.iter().zip(&s) {
                assert_eq!(x[4], y[4]);
                if x[4] != "54" {
                    assert_eq!(x[5], y[5]);
                }
                if rows[1][8] == "0" {
                    assert_eq!(x[6], y[6]);
                }
            }
            for m in [c, s] {
                assert!(
                    (m.iter().map(|r| r[6].parse::<f64>().unwrap()).sum::<f64>() - 1.).abs()
                        < 1e-12
                );
            }
        }
    }
    assert!(same && changed);
}
