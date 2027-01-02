//! Equal-clock opening card decisions across every contract family.
use super::*;
use crate::{table::game::Phase, Hand};
use rand::seq::SliceRandom;
use std::collections::HashSet;

const CLOCK: u64 = 1_000;
const QUOTAS: [usize; 3] = [4, 2, 2];

struct Case {
    id: usize,
    start: Game,
    path: Vec<usize>,
    stage: usize,
    natural: bool,
}

impl Case {
    fn replay(&self, context: &mut signals::Context) -> Result<Game, String> {
        let mut game = self.start.clone();
        context.clear();
        for &action in &self.path {
            context.observe(&game, action);
            game.step(action)?;
        }
        Ok(game)
    }
}

fn stage(records: usize) -> Option<usize> {
    match records {
        0..=3 => Some(0),
        4..=11 => Some(1),
        20..=23 => Some(2),
        _ => None,
    }
}

fn forced_solo(slim: bool, stage: usize, k: usize) -> Result<Case, String> {
    let id = 10_000 + usize::from(slim) * 100 + 10 * stage + k;
    let mut rng = StdRng::seed_from_u64(0xeea0_0000_0000_0000 + id as u64);
    let mut hands = [Hand(0); 4];
    let turned = Card::from_index(0);
    hands[3].insert(turned)?;
    // Controlled high-card holdings keep the contract live for the
    // middle-depth tests. They are reported separately from natural deals.
    let mine = [12, 11, 10, 9, 8, 7, 6, 25, 24, 23, 37, 36, 50];
    for c in mine {
        hands[0].insert(Card::from_index(c))?;
    }
    let mut rest: Vec<_> = (1..52).filter(|c| !mine.contains(c)).collect();
    rest.shuffle(&mut rng);
    for (i, c) in rest.into_iter().enumerate() {
        hands[1 + i / 13].insert(Card::from_index(c))?;
    }
    let start = Game::start(hands, 3, turned);
    let mut game = start.clone();
    let mut path = vec![];
    let cards_played = [0, 4, 20][stage];
    while game.phase != Phase::Play || game.records.len() < cards_played {
        let action = if game.phase == Phase::Auction {
            if path.is_empty() {
                if slim {
                    79
                } else {
                    74
                }
            } else {
                52
            }
        } else if game.actor() == Some(0) {
            mine[game.records.len() / 4] as usize
        } else {
            game.legal()[0]
        };
        game.step(action)?;
        path.push(action);
    }
    assert!(baseline::card_choices(&game, false).kept.len() > 1);
    Ok(Case {
        id,
        start,
        path,
        stage,
        natural: false,
    })
}

fn panel(paths: &[Vec<usize>], excluded: &HashSet<usize>) -> Result<Vec<Case>, String> {
    let mut cases = Vec::new();
    let mut counts = [[0; 3]; 11];
    for i in 0..paths.len() {
        let id = (811 * i + 936) % paths.len();
        if excluded.contains(&id) {
            continue;
        }
        let start = Game::deal(BASE + 2048 + id as u64);
        let mut game = start.clone();
        for (i, &action) in paths[id].iter().enumerate() {
            if game.phase == Phase::Play {
                let kind = game.spec.unwrap().kind;
                let k = kind as usize;
                if let Some(depth) = stage(game.records.len()) {
                    if !matches!(kind, ContractKind::Solo | ContractKind::SoloSlim)
                        && counts[k][depth] < QUOTAS[depth]
                        && baseline::card_choices(&game, false).kept.len() > 1
                    {
                        counts[k][depth] += 1;
                        cases.push(Case {
                            id,
                            start,
                            path: paths[id][..i].to_vec(),
                            stage: depth,
                            natural: true,
                        });
                        break;
                    }
                }
            }
            game.step(action)?;
        }
        if cases.len() == 64 {
            break;
        }
    }
    if cases.len() != 64 {
        return Err(format!("missing natural positions {counts:?}"));
    }
    for slim in [false, true] {
        for (depth, quota) in QUOTAS.into_iter().enumerate() {
            for k in 0..quota {
                cases.push(forced_solo(slim, depth, k)?);
            }
        }
    }
    Ok(cases)
}

#[derive(Default)]
struct LayoutPick {
    pick: Pick,
    exact: u64,
    capped_tails: u64,
    nodes: u64,
}

fn solve_layouts(
    g: &Game,
    model: &Model,
    context: &signals::Context,
    key: u64,
    optimized: bool,
) -> Result<LayoutPick, String> {
    let start = Instant::now();
    let clock = Plan::timed(start, CLOCK, key).budget();
    let position = g.position();
    let posterior = context.prior(g, model);
    let bank = sampler(g)?;
    let choices = baseline::card_choices(g, false);
    let cards: Vec<_> = choices.kept.cards().collect();
    let mut search = solver::Search::at_opening(position, optimized);
    let mut left = bank.layouts();
    let mut swaps = HashMap::new();
    let mut rng = StdRng::seed_from_u64(key);
    let mut scores = [0.; 13];
    let mut out = LayoutPick::default();
    let (mut sum, mut squares) = (0., 0.);
    while left > 0 && clock.available() {
        let Some((weight, batch)) = clock.run(|| {
            let j = crate::seeded::ticket128(&mut rng, left);
            let index = swaps.remove(&j).unwrap_or(j);
            left -= 1;
            if j != left {
                let last = swaps.remove(&left).unwrap_or(left);
                swaps.insert(j, last);
            }
            let hands = bank.indexed(index, &mut rng)?;
            let weight =
                posterior.proposal_weight(&hands, position.next, true, &g.played, g.exchange)?;
            let result = solver::opening_values::price(&mut search, position, hands, &cards)?;
            budget::check_time()?;
            Ok((weight, result))
        })?
        else {
            break;
        };
        out.pick.draws += 1;
        out.exact += u64::from(batch.exact);
        out.capped_tails += batch.capped_tails;
        sum += weight;
        squares += weight * weight;
        for j in 1..cards.len() {
            scores[j] += weight * f64::from(batch.points[j] - batch.points[0]);
        }
    }
    let best = (1..cards.len()).fold(0, |i, j| if scores[j] > scores[i] { j } else { i });
    out.pick.id = cards[best].index() as usize;
    out.pick.fallback = out.pick.draws == 0;
    out.pick.effective = if squares > 0. {
        sum * sum / squares
    } else {
        0.
    };
    out.nodes = search.tried_nodes();
    out.pick.us = start.elapsed().as_micros();
    Ok(out)
}

#[test]
#[ignore = "all-contract equal-time card decisions and independent private play"]
fn compare() -> Result<(), Box<dyn std::error::Error>> {
    assert_eq!(rayon::current_num_threads(), 1);
    let (model, paths) = load()?;
    let mut context = signals::Context::fit()?;
    let raw = std::fs::read_to_string(std::env::var("WIEZEN_OPENING_PRIOR")?)?;
    let excluded = raw
        .split_whitespace()
        .map(str::parse)
        .collect::<Result<HashSet<_>, _>>()?;
    let cases = panel(&paths, &excluded)?;
    solver::prepare();
    let mut choices = Vec::with_capacity(cases.len());
    for (i, case) in cases.iter().enumerate() {
        let g = case.replay(&mut context)?;
        let key = 0xeea1_0000_0000_0000 + case.id as u64;
        let groups = baseline::card_choices(&g, false);
        let mut arms = std::array::from_fn::<_, 3, _>(|_| LayoutPick::default());
        for arm in ORDERS[i % 6] {
            arms[arm] = if arm == 0 {
                LayoutPick {
                    pick: private(&g, None, key, CLOCK)?,
                    ..Default::default()
                }
            } else {
                solve_layouts(&g, &model, &context, key, arm == 2)?
            };
        }
        let ids = arms.each_ref().map(|a| {
            groups
                .execute(Card::from_index(a.pick.id as u8), key)
                .index() as usize
        });
        assert!(ids.iter().all(|id| g.legal().contains(id)));
        let p = g.position();
        println!(
            "case {} {:?} {} {} {} {}",
            case.id,
            p.spec.kind,
            case.stage,
            u8::from(case.natural),
            g.records.len(),
            positions::fingerprint(&g)
        );
        for (arm, value) in arms.iter().enumerate() {
            let x = value.pick;
            println!(
                "pick {} {arm} {} {} {:.9} {} {} {} {} {}",
                case.id,
                ids[arm],
                x.draws,
                x.effective,
                x.us,
                value.exact,
                value.capped_tails,
                value.nodes,
                u8::from(x.fallback)
            );
        }
        choices.push((case.id, g, ids));
    }
    println!("choices_complete {}", choices.len());
    std::io::stdout().flush()?;
    let pool = rayon::ThreadPoolBuilder::new().num_threads(4).build()?;
    for chunk in choices.chunks(4) {
        let rows = pool.install(|| {
            chunk
                .par_iter()
                .map(|(id, g, ids)| {
                    let key = 0xeea3_0000_0000_0000 + *id as u64;
                    let (proved, nodes) = proof_check(g, key)?;
                    let seed = 0xeea2_0000_0000_0000 + ((*id as u64) << 18);
                    let [a, b] = paired_cards::screen(g, ids, seed, &model.posterior(g, true))?;
                    Ok::<_, String>(format!(
                        "grade {id} {} {} {} {} {} {} {} {}",
                        a.0, a.1, b.0, b.1, proved[0], proved[1], nodes[0], nodes[1]
                    ))
                })
                .collect::<Result<Vec<_>, _>>()
        })?;
        for row in rows {
            println!("{row}");
        }
    }
    println!("compare_complete {}", choices.len());
    Ok(())
}

fn proof_check(g: &Game, key: u64) -> Result<([u8; 2], [u64; 2]), String> {
    let p = g.position();
    let sampled = g.sample(&mut StdRng::seed_from_u64(key))?;
    let cards: Vec<_> = baseline::card_choices(g, false).kept.cards().collect();
    let mut answers = [None, None];
    let mut nodes = [0; 2];
    for arm in 0..2 {
        let mut solver = solver::Search::at_opening(p, arm == 1);
        solver.limit_next(250_000);
        match solver.values(p, sampled.hands, &cards) {
            Ok(scores) => answers[arm] = Some(scores),
            Err(e) if e == solver::NODE_CAP => {}
            Err(e) => return Err(e),
        }
        nodes[arm] = solver.tried_nodes();
    }
    if let [Some(a), Some(b)] = answers {
        assert_eq!(a, b, "full exact payout");
    }
    Ok((answers.map(|a| u8::from(a.is_some())), nodes))
}
