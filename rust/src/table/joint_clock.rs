//! Frozen clocks, one decision per fresh deal. Every actor gets the same
//! observation in the paired arms until the first divergent action.
use super::*;

const UPDATED: Rule = Rule {
    center: 5.5,
    per_pass: 0.,
    price: 0.5,
};
const START: usize = 98304;
const N: usize = 1024;

#[derive(Default)]
struct Timing {
    calls: [usize; 2],
    micros: [u128; 2],
    late: [usize; 2],
    accepted: usize,
}

// One shared full menu, exactly as used by both fits. Soft choices
// are integrated after settlement rather than sampled once per policy.
fn opening(
    g: &Game,
    key: u64,
    prior: &BidLikelihood,
) -> Result<(usize, f64, f64, u128, usize), String> {
    let actor = g.actor().unwrap();
    let mut work = Policy::RustA.work();
    assert!(!work.fixed_outer);
    work.auction.likelihood = Some(prior.clone());
    work.auction.convention = Default::default();
    let start = Instant::now();
    let mut plan = Plan::timed(start, 250, key);
    plan.review = true;
    let mut review = baseline::Review::default();
    baseline::select(g, plan, &mut work, Some(&mut review))?;
    let t = potential(g.auction, actor, g.hands[actor as usize])?;
    let other = review.actions.iter().find(|r| r.0 != 53).unwrap();
    let ask = review.actions.iter().find(|r| r.0 == 53).unwrap();
    assert_eq!(review.actions.len(), g.legal().len());
    assert!(ask.2 > 0 && review.actions.iter().all(|r| r.2 == ask.2));
    Ok((
        other.0,
        t,
        ask.1 - other.1,
        start.elapsed().as_micros(),
        ask.2,
    ))
}

// All ordinary moves use the original fixed streams. Only the asker
// switches card method, once a partnership stands with <=6 tricks left.
fn offer_scores(
    offer: &Game,
    id: usize,
    seed: u64,
    a: usize,
    reverse: bool,
    cost: &mut Timing,
) -> Result<[[f64; 2]; 2], String> {
    let mut net = [[0.; 2]; 2];
    let mut reach = None;
    for k in if reverse { [1, 0] } else { [0, 1] } {
        let mut first = None;
        let (end, kind) = finish(offer.clone(), id, seed, |g, key| {
            if g.phase == Phase::Play
                && g.records.len() >= 28
                && g.actor() == Some(a as u8)
                && g.position().spec.kind == ContractKind::VraagWithPartner
                && baseline::card_choices(g, false).kept.len() > 1
            {
                first.get_or_insert((key, g.records.len(), g.hands[a], g.legal()));
                let (pick, us, accepted) =
                    crate::table::positions::double_dummy::clock::panel::partner_card(
                        g,
                        key,
                        k == 1,
                    )?;
                cost.calls[k] += 1;
                cost.micros[k] += us;
                cost.late[k] += usize::from(us > 100_000);
                cost.accepted += usize::from(accepted);
                return g.step(Policy::RustA.execute(g, &g.legal(), pick, key));
            }
            step(g, key)
        })?;
        let scores = end.scores()?;
        assert_eq!(scores.iter().sum::<f32>(), 0.);
        net[k] = [scores[a].into(), scores[(a + 1) % 4].into()];
        let Some(f) = first else {
            assert!(reach.is_none());
            return Ok([net[k]; 2]);
        };
        assert_eq!(kind, 1);
        assert!(reach.get_or_insert(f.clone()) == &f);
    }
    Ok(net)
}

fn paired(
    i: usize,
    seed: u64,
    g: &Game,
    rv: &View,
    prior: &BidLikelihood,
) -> Result<String, String> {
    let a = g.actor().unwrap() as usize;
    let mut offer = g.clone();
    offer.step(53)?;
    let (other, t, gap, us, draws) = opening(g, seed ^ 0xad40_b315_41cd_81d5, prior)?;
    let (end, _) = finish(g.clone(), other, seed, step)?;
    let outside = end.scores()?;
    let mut cost = Timing::default();
    let mut scores = Vec::new();
    for id in [54, rv.alternative, rv.reference] {
        if scores.iter().any(|(x, _)| *x == id) {
            continue;
        }
        let pair = offer_scores(&offer, id, seed, a, (i / 4) % 2 == 1, &mut cost)?;
        scores.push((id, pair));
    }
    let mut line = format!(
        "matched {i} {seed} {} {other} {t} {gap} {us} {draws} {}",
        g.bids.len(),
        cost.accepted
    );
    for k in 0..2 {
        line += &format!(" {} {} {}", cost.calls[k], cost.micros[k], cost.late[k]);
    }
    let result = |id| scores.iter().find(|(bid, _)| *bid == id).unwrap().1;
    for partner in [None, start(2.5), start(3.), start(3.5)] {
        let (r, alt) = partner.map_or((f64::from(rv.reference == 54), rv.reference), |p| {
            (p.rate(rv.t, rv.gap, g.bids.len()), rv.alternative)
        });
        for rule in [TRAINED, UPDATED] {
            let q = rule.rate(t, gap, g.bids.len());
            line += &format!(" {q} {r}");
            for k in 0..2 {
                for j in 0..2 {
                    let net = (1. - q) * f64::from(outside[(a + j) % 4])
                        + q * (r * result(54)[k][j] + (1. - r) * result(alt)[k][j]);
                    line += &format!(" {net}");
                }
            }
        }
    }
    Ok(line)
}

#[test]
#[ignore = "equal-clock final comparison on unseen deals"]
fn frozen_clocks() -> Result<(), Box<dyn std::error::Error>> {
    compare_clocks(START, N)
}

#[test]
#[ignore = "independent replication over four times as many new deals"]
fn replicate_clocks() -> Result<(), Box<dyn std::error::Error>> {
    compare_clocks(106_496, 4_096)
}

fn compare_clocks(start: usize, n: usize) -> Result<(), Box<dyn std::error::Error>> {
    let input = std::fs::read_to_string(std::env::var("WIEZEN_RANGE_INPUT")?)?;
    let prior = choice::conditional_pass(&input, invite)?;
    check_private(&prior);
    fast::prepare_endings();
    for i in start..start + n {
        let (seed, g) = prefix(i, 53)?;
        let mut offer = g.clone();
        offer.step(53)?;
        let rv = view(&offer, seed ^ 0x16ab_4730_801b_dd83, 54, &prior)?;
        println!("{}", paired(i, seed, &g, &rv, &prior)?);
    }
    Ok(())
}
