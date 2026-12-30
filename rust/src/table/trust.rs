//! Cross anticipated willingness to trust a Vraag with actual private
//! responses. The actor never receives the table's assigned type.
use super::*;
use crate::auction::convention::{
    learned::{self, Model},
    potential,
};
use rayon::prelude::*;

fn style<T>(slope: u8, f: impl FnOnce() -> T) -> T {
    if slope == 5 {
        learned::with(&Model::bounded_signal(), 1., f)
    } else if slope == 1 {
        f()
    } else {
        learned::with(&Model::slope(f64::from(slope)), 1., f)
    }
}

fn choose_root(g: &Game, key: u64, arm: u8) -> Result<(usize, f64), String> {
    choose_at(g, key, arm, 32)
}

fn choose_at(g: &Game, key: u64, arm: u8, draws: usize) -> Result<(usize, f64), String> {
    let (pick, review) = reviewed(g, key, arm, draws)?;
    let target = if g.legal().contains(&53) { 53 } else { 54 };
    let ev = review.actions.iter().find(|r| r.0 == target).unwrap().1;
    Ok((pick, ev))
}

fn reviewed(
    g: &Game,
    key: u64,
    arm: u8,
    draws: usize,
) -> Result<(usize, baseline::Review), String> {
    let mut plan = Plan::timed(Instant::now(), 1, key);
    plan.review = true;
    plan.fixed = draws;
    let mut review = baseline::Review::default();
    let mut work = Policy::RustA.work();
    assert!(!work.fixed_outer);
    work.auction.forecast = match arm {
        3 => Some(partnership::price::<false>),
        4 => Some(joined::<false>),
        _ => None,
    };
    let pick = style(if matches!(arm, 3 | 4) { 1 } else { arm }, || {
        baseline::select(g, plan, &mut work, Some(&mut review))
    })?;
    assert_eq!(review.actions.len(), g.legal().len());
    assert!(review.actions.iter().all(|r| r.2 == draws));
    Ok((pick, review))
}

fn offer(g: &Game, seed: u64, actual: u8) -> Result<(i32, u8, bool), String> {
    let asker = g.actor().unwrap();
    play_out(g.clone(), 53, seed, |game, key| {
        if game.phase == Phase::Auction
            && game.auction.primary == Some(asker)
            && game.legal().contains(&54)
        {
            style(actual, || step(game, key))
        } else {
            step(game, key)
        }
    })
}

fn row(i: usize) -> Result<String, String> {
    let (seed, g) = prefix(i, 53)?;
    let a = g.actor().unwrap();
    let t = potential(g.auction, a, g.hands[a as usize])?;
    let key = seed ^ 0xad40_b315_41cd_81d5;
    let mut picks = Vec::new();
    for arm in 0..4 {
        picks.push(choose_root(&g, key, arm)?);
    }
    // Intervene on every board to measure missed opportunities, even
    // when all four policies leave the invitation unopened.
    let mut line = format!("trust {i} {seed} {a} {} {t}", g.bids.len());
    for slope in 0..3 {
        let (points, kind, joined) = offer(&g, seed, slope)?;
        line += &format!(" {points} {kind} {}", u8::from(joined));
    }
    let mut other = HashMap::new();
    for (id, ev) in picks {
        let v = if id == 53 {
            0
        } else {
            if let std::collections::hash_map::Entry::Vacant(e) = other.entry(id) {
                e.insert(settle(g.clone(), id, seed)?.0);
            }
            other[&id]
        };
        line += &format!(" {id} {ev} {v}");
    }
    Ok(line)
}

#[test]
fn trust_is_local_and_reference_is_reproduced() {
    let (seed, g) = prefix(360, 53).unwrap();
    let mut alt = g.clone();
    let a = g.actor().unwrap();
    alt.hands
        .swap(((a + 1) % 4) as usize, ((a + 2) % 4) as usize);
    let mut reference = None;
    for arm in 0..4 {
        let pick = choose_root(&g, seed, arm).unwrap();
        assert_eq!(pick, choose_root(&alt, seed, arm).unwrap());
        if arm == 1 {
            reference = Some(pick)
        }
    }
    assert_eq!(
        reference.unwrap(),
        learned::with(&Model::slope(1.), 1., || choose_root(&g, seed, 1)).unwrap()
    );
    assert_eq!(
        offer(&g, seed, 1).unwrap(),
        play_out(g.clone(), 53, seed, step).unwrap()
    );
    let mut invitation = g;
    invitation.step(53).unwrap();
    let mut hidden = invitation.clone();
    hidden.hands.swap(a as usize, ((a + 2) % 4) as usize);
    for arm in 0..=5 {
        assert_eq!(
            choose_root(&invitation, seed, arm).unwrap(),
            choose_root(&hidden, seed, arm).unwrap()
        );
    }
    for slope in 0..3 {
        let respond = |mut view: Game| {
            style(slope, || step(&mut view, seed)).unwrap();
            view.bids
        };
        assert_eq!(respond(invitation.clone()), respond(hidden.clone()));
    }
}

#[test]
#[ignore = "fixed private cross-play on synthetic opening opportunities"]
fn cross() {
    panel_rows(480, row);
}

fn panel_rows(start: usize, f: impl Fn(usize) -> Result<String, String> + Sync) {
    for block in (start..start + 384).step_by(12) {
        let rows: Vec<_> = (block..block + 12)
            .into_par_iter()
            .map(|i| f(i).unwrap())
            .collect();
        for r in rows {
            println!("{r}");
        }
    }
}

// One common response to this information set. Source flags select
// opportunities only at analysis time and never reach the responder.
fn listen<const BOUNDED: bool>(i: usize) -> Result<String, String> {
    let (seed, mut g) = prefix(i, 53)?;
    let asker = g.actor().unwrap();
    let t = potential(g.auction, asker, g.hands[asker as usize])?;
    let mut line = format!("listen {i} {seed} {asker} {} {t}", g.bids.len());
    for arm in 0..3 {
        let (id, _) = choose_root(&g, seed ^ 0xad40_b315_41cd_81d5, arm)?;
        line += &format!(" {id}");
    }
    g.step(53)?;
    let mut picks = Vec::new();
    let arms: &[u8] = if BOUNDED {
        &[0, 1, 2, 5]
    } else {
        &[0, 1, 2, 3, 4]
    };
    for &arm in arms {
        picks.push(choose_root(&g, seed ^ 0x16ab_4730_801b_dd83, arm)?);
    }
    let mut outcomes = HashMap::new();
    for action in [52, 54].into_iter().chain(picks.iter().map(|p| p.0)) {
        if let std::collections::hash_map::Entry::Vacant(e) = outcomes.entry(action) {
            e.insert(settle(g.clone(), action, seed)?);
        }
    }
    for action in [52, 54] {
        let (score, kind) = outcomes[&action];
        line += &format!(" {score} {kind}");
    }
    for (id, ev) in picks {
        line += &format!(" {id} {ev} {}", outcomes[&id].0);
    }
    Ok(line)
}

#[test]
#[ignore = "first responder against independently selected private asks"]
fn listeners() {
    panel_rows(960, listen::<false>);
}

#[test]
#[ignore = "bounded response on new private asks"]
fn bounded_listeners() {
    panel_rows(1440, listen::<true>);
}

// Each responder sees identical hypothetical deals. Compute the private
// strength label for sampled hands only after the search has returned.
fn diagnose(i: usize) -> Result<String, String> {
    forecast_panel(i, None)
}

fn forecast_panel(i: usize, fitted: Option<&Model>) -> Result<String, String> {
    let (seed, mut g) = prefix(i, 53)?;
    let asker = g.actor().unwrap();
    let mut line = format!("diagnose {i} {seed} {asker} {}", g.bids.len());
    for arm in 0..3 {
        let (id, _) = choose_root(&g, seed ^ 0xad40_b315_41cd_81d5, arm)?;
        line += &format!(" {id}");
    }
    g.step(53)?;
    let state = g.auction.relative_to(g.actor().unwrap());
    assert_eq!(state.primary, Some(3));
    let mut actions = Vec::new();
    let mut proposals = Vec::new();
    let budgets: &[usize] = if fitted.is_some() { &[128] } else { &[32, 128] };
    let arms: &[u8] = if fitted.is_some() {
        &[0, 1, 5, 6]
    } else {
        &[0, 1, 5]
    };
    for &draws in budgets {
        for &arm in arms {
            let (choice, bank) = learned::samples::capture(|| {
                let choose = |a| choose_at(&g, seed ^ 0x16ab_4730_801b_dd83, a, draws);
                if arm == 6 {
                    learned::with(fitted.unwrap(), 1., || choose(1))
                } else {
                    choose(arm)
                }
            });
            let (id, ev) = choice?;
            assert_eq!(bank.len(), draws);
            let mut sum = 0.;
            let mut sq = 0.;
            let mut moment = 0.;
            for (j, (deal, w)) in bank.into_iter().enumerate() {
                if proposals.len() == j {
                    assert_eq!(arm, 0);
                    proposals.push((deal, potential(state, 3, deal[3])?, w));
                }
                let (expected, t, base) = proposals[j];
                assert_eq!(expected, deal);
                let x = t - 3.25;
                let signal = match arm {
                    0 => 1.,
                    1 => x.exp2(),
                    5 => 3. / (1. + 2. * (-1.5 * x).exp2()),
                    _ => fitted.unwrap().factor(t, 1.),
                };
                assert!((w / base - signal).abs() < 1e-10);
                sum += w;
                sq += w * w;
                moment += w * t;
            }
            line += &format!(" {id} {ev} {} {}", moment / sum, sum * sum / sq);
            actions.push(id);
        }
    }
    let label = potential(g.auction, asker, g.hands[asker as usize])?;
    line += &format!(" {label}");
    if fitted.is_some() {
        let mut outcomes = HashMap::new();
        for action in [52, 54].into_iter().chain(actions) {
            if let std::collections::hash_map::Entry::Vacant(e) = outcomes.entry(action) {
                e.insert(impact(&g, seed, action, 32, 1)?);
            }
            let v = outcomes[&action];
            line += &format!(" {} {} {}", v[0], v[1], v[4]);
        }
        return Ok(line);
    }
    let mut outcomes = HashMap::new();
    for action in [52, 54].into_iter().chain(actions) {
        if let std::collections::hash_map::Entry::Vacant(e) = outcomes.entry(action) {
            e.insert(settle(g.clone(), action, seed)?);
        }
        let (points, kind) = outcomes[&action];
        line += &format!(" {points} {kind}");
    }
    Ok(line)
}

#[test]
fn same_private_banks_across_signals_and_search_sizes() {
    // Existing synthetic control, outside the measurement panel.
    assert_eq!(diagnose(360).unwrap().split_whitespace().count(), 49);
}

#[test]
#[ignore = "development panel of paired asker and contract forecasts"]
fn signal_price() {
    for start in [1920, 2304, 2688, 3072] {
        panel_rows(start, diagnose);
    }
}

// Replay only disagreements. Equal decisions imply identical settlements
// in each matched continuation, but their absolute points are unknown.
fn impact(g: &Game, seed: u64, id: usize, cards: usize, later: u8) -> Result<[i32; 6], String> {
    seat_outcome(g, seed, id, [cards; 4], later)
}

fn seat_outcome(
    g: &Game,
    seed: u64,
    id: usize,
    draws: [usize; 4],
    later: u8,
) -> Result<[i32; 6], String> {
    seat_play(g, seed, id, later, 0, |_| draws)
}

fn seat_play(
    g: &Game,
    seed: u64,
    id: usize,
    later: u8,
    salt: u64,
    work: impl Fn(usize) -> [usize; 4],
) -> Result<[i32; 6], String> {
    let asker = g.auction.primary.unwrap();
    let (end, kind) = finish(g.clone(), id, seed, |game, key| {
        let seat = (game.actor().unwrap() + 4 - asker) % 4;
        let (key, cards) = if game.phase == Phase::Play {
            (key ^ salt, work(game.records.len() / 4)[seat as usize])
        } else {
            (key, work(0)[0])
        };
        if game.phase == Phase::Auction
            && game.auction.primary == Some(asker)
            && game.legal().contains(&54)
        {
            style(later, || step_at(game, key, cards))
        } else {
            step_at(game, key, cards)
        }
    })?;
    let joined = end.bids.iter().any(|b| b.1.action == BidAction::Meegaan);
    let mut scores = end.scores()?.map(|s| s as i32);
    assert_eq!(scores.iter().sum::<i32>(), 0);
    scores.rotate_left(asker as usize);
    Ok([
        scores[0],
        scores[1],
        scores[2],
        scores[3],
        kind.into(),
        joined.into(),
    ])
}

#[test]
fn paired_seats_recover_reference_and_later_listeners_cannot_change_a_join() {
    let (seed, mut g) = prefix(360, 53).unwrap();
    g.step(53).unwrap();
    for id in [52, 54, 55] {
        let v = impact(&g, seed, id, 8, 1).unwrap();
        assert_eq!((v[1], v[4] as u8), settle(g.clone(), id, seed).unwrap());
        if id == 54 {
            assert_eq!(v[5], 1);
            let seats = seat_outcome(&g, seed, id, [8, 8, 32, 32], 1).unwrap();
            assert_eq!(seats[4..], v[4..]);
            assert_eq!(v, impact(&g, seed, id, 8, 5).unwrap());
        }
    }
}

#[test]
#[ignore = "read only the completed synthetic signal_price panel"]
fn paired_seats() {
    replay_changed(Replay::Pair);
}

#[test]
#[ignore = "seat-specific card effort on the same recorded private decisions"]
fn card_effort() {
    replay_changed(Replay::Seats);
}

#[test]
#[ignore = "independent card streams on switched partnerships"]
fn play_repeats() {
    replay_changed(Replay::Repeats);
}

enum Replay {
    Pair,
    Seats,
    Repeats,
}

fn repeat_join(g: &Game, seed: u64, line: &mut String) {
    let low = [8; 4];
    let pair = [32, 32, 8, 8];
    // Exactly the same auction. Vary only the card-search stream, with
    // common random numbers for every budget within a repeat.
    for salt in [
        0x2094_b557_8ea8_26da,
        0x4467_7d2c_bef3_5da3,
        0x8870_13cd_6fe9_5a86,
    ] {
        for (early, late) in [
            (low, low),
            (pair, pair),
            ([8, 8, 32, 32], [8, 8, 32, 32]),
            ([32, 8, 8, 8], [32, 8, 8, 8]),
            ([8, 32, 8, 8], [8, 32, 8, 8]),
            ([32; 4], [32; 4]),
            (pair, low),
            (low, pair),
        ] {
            let v = seat_play(
                g,
                seed,
                54,
                1,
                salt,
                |trick| if trick < 6 { early } else { late },
            )
            .unwrap();
            if v[4] != 1 {
                assert_eq!(v[4], 3);
                return;
            }
            assert_eq!(v[0], v[1]);
            *line += &format!(" {}", v[1]);
        }
    }
}

fn replay_changed(mode: Replay) {
    let txt = std::fs::read_to_string(std::env::var("WIEZEN_SIGNAL_ROWS").unwrap()).unwrap();
    let mut cases = Vec::new();
    for (i, s) in txt
        .lines()
        .filter_map(|line| line.split_once("diagnose ").map(|p| p.1))
        .enumerate()
    {
        let r: Vec<_> = s.split_whitespace().collect();
        assert_eq!(r.len(), 48);
        let n = |k: usize| r[k].parse::<usize>().unwrap();
        let seed = r[1].parse::<u64>().unwrap();
        assert_eq!(n(0), i + 1920);
        assert_eq!(n(3), i % 4);
        assert_eq!(seed / 2048, (0xebed_u64 << 37) + n(0) as u64);
        if n(23) != n(27) {
            cases.push((n(0), seed, n(2), n(3), [n(23), n(27)]));
        }
    }
    assert_eq!(cases.len(), 300);
    if matches!(mode, Replay::Repeats) {
        cases.retain(|c| c.4 == [54, 52]);
        assert_eq!(cases.len(), 254);
    }
    for chunk in cases.chunks(16) {
        let rows: Vec<_> = chunk
            .par_iter()
            .map(|&(i, seed, asker, passes, ids)| {
                let mut g = Game::deal(seed);
                for _ in 0..passes {
                    g.step(52).unwrap();
                }
                assert_eq!(g.actor(), Some(asker as u8));
                g.step(53).unwrap();
                assert_eq!(g.actor(), Some(((asker + 1) % 4) as u8));
                let mut line = format!("impact {i} {seed}");
                if matches!(mode, Replay::Repeats) {
                    repeat_join(&g, seed, &mut line);
                    return line;
                }
                if matches!(mode, Replay::Seats) {
                    // Same physical root bids. The early partnership is public
                    // before asymmetric play budgets take effect.
                    for id in ids {
                        let outcome = impact(&g, seed, id, 128, 1).unwrap();
                        for v in outcome {
                            line += &format!(" {v}");
                        }
                        if ids == [54, 52] && id == 54 && outcome[4] == 1 {
                            for draws in
                                [[32, 32, 8, 8], [8, 8, 32, 32], [32, 8, 8, 8], [8, 32, 8, 8]]
                            {
                                let result = seat_outcome(&g, seed, id, draws, 1).unwrap();
                                assert_eq!(result[4..], [1, 1]);
                                line += &format!(" {}", result[1]);
                            }
                        }
                    }
                    return line;
                }
                for id in ids {
                    assert!(g.legal().contains(&id));
                    for cards in [8, 32] {
                        let ordinary = impact(&g, seed, id, cards, 1).unwrap();
                        let bounded = if id == 52 {
                            impact(&g, seed, id, cards, 5).unwrap()
                        } else {
                            ordinary
                        };
                        for v in ordinary.into_iter().chain(bounded) {
                            line += &format!(" {v}");
                        }
                    }
                }
                line
            })
            .collect();
        for r in rows {
            println!("{r}");
        }
    }
}

#[test]
fn equal_sender_profiles_recover_neutral_predictions() {
    let model = Model::fit(&[(1., [false; 2]), (6., [true; 2])]);
    let row = forecast_panel(360, Some(&model)).unwrap();
    let fields: Vec<_> = row.split_whitespace().skip(1).collect();
    assert_eq!(fields.len(), 42);
    assert_eq!(fields[7..11], fields[19..23]);
    assert_eq!(fields[30..33], fields[39..42]);
}

// A fixed approximation to the change in invitation likelihood from a
// neutral to a selective sender, conditional on preceding public passes.
// Neither observed play nor the new sender's identity enters this fit.
#[test]
#[ignore = "new synthetic first responses with a frozen profile"]
fn ask_profile() {
    let txt = std::fs::read_to_string(std::env::var("WIEZEN_SIGNAL_ROWS").unwrap()).unwrap();
    let mut groups: [Vec<_>; 4] = std::array::from_fn(|_| Vec::new());
    for (i, s) in txt
        .lines()
        .filter_map(|line| line.split_once("diagnose ").map(|p| p.1))
        .enumerate()
    {
        let r: Vec<_> = s.split_whitespace().collect();
        assert_eq!(r.len(), 48);
        assert_eq!(r[0].parse::<usize>().unwrap(), i + 1920);
        assert_eq!(r[3].parse::<usize>().unwrap(), i % 4);
        let t = r[31].parse::<f64>().unwrap();
        assert!((0. ..=13.).contains(&t));
        groups[i % 4].push((t, [r[4] == "53", r[6] == "53"]));
    }
    let models = groups.map(|data| {
        assert_eq!(data.len(), 384);
        Model::fit(&data)
    });
    for start in [3840, 4224, 4608] {
        panel_rows(start, |i| forecast_panel(i, Some(&models[i % 4])));
    }
}

// Replay the profile panel. The only intervention by the experimenter
// is the focal bid. The next player, like all others, can freely overcall.
fn alternative(i: usize) -> Result<String, String> {
    let (seed, g) = prefix(i, 53)?;
    let seat = g.actor().unwrap() as usize;
    let (pick, review) = reviewed(&g, seed ^ 0xad40_b315_41cd_81d5, 1, 32)?;
    let mut line = format!("alternative {i} {seed} {seat} {pick}");
    if pick != 53 {
        return Ok(line);
    }
    let top = &review.actions[..2];
    assert_eq!(top[0].0, pick);
    assert_ne!(top[1].0, pick);
    assert!(top[0].1 >= top[1].1);
    line += &format!(" {} {} {}", top[1].0, top[0].1, top[1].1);
    for listener in [1, 5, 0] {
        for &(id, ..) in top {
            let (end, kind) = finish(g.clone(), id, seed, |game, key| {
                if game.phase == Phase::Auction && game.legal().contains(&54) {
                    style(listener, || step_at(game, key, 32))
                } else {
                    step_at(game, key, 32)
                }
            })?;
            let points = end.scores()?;
            let partner = end.bids.iter().find(|b| b.1.action == BidAction::Meegaan);
            if kind == 1 {
                assert!(partner.is_some());
            }
            let offset = partner.map_or(0, |b| (4 + usize::from(b.0) - seat) % 4);
            line += &format!(" {} {kind} {offset}", points[seat]);
        }
    }
    Ok(line)
}

#[test]
#[ignore = "paired replay of voluntary Vraag and highest ranked alternative"]
fn ask_alternative() {
    for start in [3840, 4224, 4608] {
        panel_rows(start, alternative);
    }
}
