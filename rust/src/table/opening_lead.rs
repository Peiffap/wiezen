//! Synthetic only. See docs/LEAD_ONE_SWEEP.md.
//! Pair generation, forecasts and truth are separate ignored tests.
use super::{
    baseline,
    game::{Game, Phase},
    mechanism, ordered_fixtures,
    ordered_probe::{self, mix},
    player::Policy,
    positions,
};
use crate::{
    budget,
    ordered::{self, Proposal, VisitCap},
    seeded, Card, Hand,
};
use rand::{rngs::StdRng, SeedableRng};
use std::{env, fmt::Write, fs, io::Write as _, time::Instant};

const TEACHER_SWEEPS: usize = 12;
const BANK_SIZE: usize = 64;

enum Search {
    Teacher,
    Proposal { groups: usize },
}

fn redacted(mut g: Game) -> Game {
    for p in 0..4 {
        if g.actor() != Some(p as u8) {
            g.hands[p] = g.public[p];
        }
    }
    g
}

#[derive(Default)]
struct Cost {
    visits: u64,
    draws: u64,
    private: u64,
    calls: u64,
    keys: u64,
}

impl Cost {
    fn choose(
        &mut self,
        g: &Game,
        seed: u64,
        search: Search,
        cap: &mut VisitCap,
    ) -> Result<usize, String> {
        let mut work = Policy::RustA.work();
        let mut plan = budget::Plan::timed(Instant::now(), 1, seed);
        plan.fixed = match search {
            Search::Teacher => TEACHER_SWEEPS,
            Search::Proposal { .. } => 1,
        };
        let draws = plan.fixed as u64;
        let (choice, trace) = ordered::collect(4, || {
            cap.call(|| baseline::select(g, plan, &mut work, None))
        });
        let selected = choice?;
        if work.draws != draws || work.full != trace.samples.len() as u64 {
            return Err("incomplete lead search".into());
        }
        // The one draw must price every representative, in legal order.
        let indices = trace.samples.iter().map(|s| s.index);
        if matches!(search, Search::Proposal { groups } if indices.ne(0..groups)) {
            return Err("incomplete representative sweep".into());
        }
        self.visits += budget::last_tree_visits();
        self.draws += work.draws;
        self.private += trace.card_draws;
        self.calls += 1;
        self.keys = mix(self.keys, seed);
        Ok(selected)
    }
}

fn forced(g: &Game) -> bool {
    g.spec.is_some_and(|s| s.forced_opening.is_some())
}

fn pair(
    i: usize,
    g: &Game,
    teacher: u64,
    uniform: u64,
    cap: &mut VisitCap,
) -> Result<String, String> {
    if g.phase != Phase::Play || !g.records.is_empty() || teacher == uniform {
        return Err("expected a fresh opening with independent seeds".into());
    }
    let legal = g.legal();
    let mut cost = Cost::default();
    let (a, u) = if let [only] = legal.as_slice() {
        (*only, *only)
    } else {
        let view = redacted(g.clone());
        let chosen = cost.choose(&view, teacher, Search::Teacher, cap)?;
        let card = Policy::RustA.execute(&view, &legal, chosen, teacher);
        let other = *seeded::pick(&legal, &mut StdRng::seed_from_u64(uniform))
            .ok_or("empty physical menu")?;
        (card, other)
    };
    let mut first = g.clone();
    let mut second = g.clone();
    first.step(a)?;
    second.step(u)?;
    if first.actor() != second.actor()
        || first.spec != second.spec
        || forced(g) != (legal.len() == 1)
    {
        return Err("inconsistent branches".into());
    }
    Ok(format!(
        "pair {i} {} {} {} {} {} {a} {} {u} {} {} {} {} {}\n",
        positions::fingerprint(g),
        g.leader,
        g.contract().replace(' ', "_"),
        u8::from(forced(g)),
        legal.len(),
        positions::fingerprint(&first),
        positions::fingerprint(&second),
        first.actor().ok_or("no next seat")?,
        cost.draws,
        cost.visits,
        cost.private
    ))
}

fn observed(g: &Game) -> Result<Card, String> {
    match g.records.as_slice() {
        [(p, c)] if g.phase == Phase::Play && *p == g.leader => Ok(*c),
        _ => Err("expected exactly one opening lead".into()),
    }
}

// Undo the proposed world's exchange for replay, then let Game apply every
// public action, including the original exchange request or refusal.
fn leader_view(g: &Game, prefix: &[usize], hands: &[Hand; 4], card: Card) -> Result<Game, String> {
    let observer = g.actor().ok_or("missing observer")?;
    let initial = Proposal {
        hands,
        played: &g.played,
        swap: g.exchange,
        observer,
        fixed_outer: false,
    }
    .original()?;
    let start = Game::start(initial, g.auction.dealer, g.auction.turned);
    let mut leader = positions::replay_from(start, prefix)?;
    if leader.phase != Phase::Play
        || !leader.records.is_empty()
        || leader.leader != g.leader
        || leader.spec != g.spec
        || leader.declaration != g.declaration
        || leader.refused != g.refused
        || !leader.hands[g.leader as usize].contains(card)
    {
        return Err("changed opening".into());
    }
    let view = redacted(leader.clone());
    leader.step(card.index() as usize)?;
    if leader.hands != *hands
        || leader.public != g.public
        || leader.played != g.played
        || leader.voids != g.voids
        || leader.actor() != Some(observer)
        || positions::fingerprint(&leader) != positions::fingerprint(g)
    {
        return Err("changed post-lead observation".into());
    }
    Ok(view)
}

fn factors(hit: bool, size: usize, legal: usize) -> [f64; 2] {
    let uniform = 1. / legal as f64;
    let raw = if hit { 1. / size as f64 } else { 0. };
    [(raw + uniform) / 2., raw]
}

struct Vote {
    legal: usize,
    size: usize,
    groups: usize,
    hit: Option<bool>,
    factors: [f64; 2],
}

fn vote(
    view: &Game,
    card: Card,
    observer: u8,
    seed: u64,
    cost: &mut Cost,
    cap: &mut VisitCap,
) -> Result<Vote, String> {
    let cards = view.position().legal(view.hands[view.leader as usize]);
    if !cards.contains(card) {
        return Err("illegal observed card".into());
    }
    let legal = cards.len() as usize;
    let choices = baseline::card_choices(view, false);
    let groups = choices.kept.len() as usize;
    let size = choices.members(card).len() as usize;
    if forced(view) || observer == view.leader {
        return Ok(Vote {
            legal,
            size,
            groups,
            hit: None,
            factors: [1.; 2],
        });
    }
    let hit = if groups == 1 {
        true
    } else {
        let selected = cost.choose(view, seed, Search::Proposal { groups }, cap)?;
        if !choices.kept.contains(Card::from_index(selected as u8)) {
            return Err("selected a physical alias before execution".into());
        }
        selected == choices.representative(card)
    };
    Ok(Vote {
        legal,
        size,
        groups,
        hit: Some(hit),
        factors: factors(hit, size, legal),
    })
}

// Never perturb an unchanged bank by subtracting an extra common constant.
fn combine(logs: &[f64], weights: &[f64]) -> Result<(Vec<f64>, bool), String> {
    if logs.is_empty()
        || logs.len() != weights.len()
        || logs.iter().any(|x| !x.is_finite())
        || weights.iter().any(|w| !(0.0..=1.0).contains(w))
    {
        return Err("invalid support".into());
    }
    if weights.iter().all(|w| *w == weights[0]) {
        return Ok((logs.to_vec(), weights[0] == 0.));
    }
    Ok((
        logs.iter().zip(weights).map(|(x, w)| x + w.ln()).collect(),
        false,
    ))
}

fn forecast(
    g: &Game,
    prefix: &[usize],
    count: usize,
    [bank, pricing, calls]: [u64; 3],
    cap: &mut VisitCap,
) -> Result<String, String> {
    let card = observed(g)?;
    let observer = g.actor().ok_or("missing observer")?;
    let end = calls.checked_add(count as u64).ok_or("lead key overflow")?;
    let settings = ordered::Config::candidate(pricing, false).outer;
    if !(2..=BANK_SIZE).contains(&count)
        || bank == pricing
        || [bank, pricing, settings.seed]
            .iter()
            .any(|s| (calls..end).contains(s))
    {
        return Err("invalid lead bank or reused key".into());
    }
    let start = ordered::worlds();
    let b = ordered_probe::opening_bank(g, count, bank, pricing, cap)?;
    let worlds = ordered::worlds() - start;
    let mut out = b.out;
    let mut cost = Cost::default();
    let mut smooth = Vec::with_capacity(count);
    let mut raw = Vec::with_capacity(count);
    let mut uniform = Vec::with_capacity(count);
    for (j, hands) in b.deals.iter().enumerate() {
        let view = leader_view(g, prefix, hands, card)?;
        let before = (cost.calls, cost.draws, cost.visits);
        let v = vote(&view, card, observer, calls + j as u64, &mut cost, cap)?;
        let [s, r] = v.factors;
        writeln!(
            out,
            "vote {j} {} {} {} {} {} {} {} {} {s} {r}",
            positions::fingerprint(&view),
            v.legal,
            v.size,
            v.groups,
            match v.hit {
                None => "-",
                Some(true) => "1",
                Some(false) => "0",
            },
            cost.calls - before.0,
            cost.draws - before.1,
            cost.visits - before.2
        )
        .unwrap();
        smooth.push(s);
        raw.push(r);
        uniform.push(1. / v.legal as f64);
    }
    let (check, unsupported) = combine(&b.logs, &uniform)?;
    if unsupported || check != b.logs {
        return Err("uniform physical lead changed baseline".into());
    }
    let (s, invalid) = combine(&b.logs, &smooth)?;
    let (r, fallback) = combine(&b.logs, &raw)?;
    if invalid {
        return Err("unsupported smoothed arm".into());
    }
    writeln!(
        out,
        "lead {} {} {} {}",
        g.leader,
        card.index(),
        u8::from(forced(g)),
        u8::from(fallback)
    )
    .unwrap();
    for (arm, log) in [("S", s), ("R", r)] {
        let w = ordered_probe::summarize(&mut out, arm, &b.deals, &b.known, &log);
        mechanism::forecasts(&mut out, arm, observer, &b.facts, &w);
    }
    writeln!(
        out,
        "cost {} {} {} 0 {worlds} {} {} {} {:016x} {:016x} {:016x} {}",
        b.visits + cost.visits,
        b.visits,
        cost.visits,
        cost.calls,
        cost.draws,
        cost.private,
        b.tickets,
        b.pricing,
        cost.keys,
        raw.iter().filter(|&&w| w == 0.).count()
    )
    .unwrap();
    Ok(out)
}

type ResultFile = Result<(), Box<dyn std::error::Error>>;

fn rows<const M: usize>(
    mut row: impl FnMut(&mut fs::File, usize, Game, &[usize], [u64; M], &mut VisitCap) -> ResultFile,
) -> ResultFile {
    let inputs = fs::read_to_string(env::var("WIEZEN_LEAD_INPUT")?)?;
    if inputs.is_empty() {
        return Err("missing lead requests".into());
    }
    let mut out = fs::File::create_new(env::var("WIEZEN_LEAD_OUTPUT")?)?;
    let mut cap = VisitCap::read()?;
    for (i, line) in inputs.lines().enumerate() {
        let mut fields = line.split_whitespace();
        let deal = fields.next().ok_or("missing deal")?.parse::<u64>()?;
        let prefix = fields
            .next()
            .ok_or("missing prefix")?
            .split(',')
            .map(str::parse)
            .collect::<Result<Vec<usize>, _>>()?;
        let params: [u64; M] = fields
            .map(str::parse)
            .collect::<Result<Vec<_>, _>>()?
            .try_into()
            .map_err(|_| "wrong number of lead keys")?;
        if params.contains(&deal) {
            return Err("reused deal key".into());
        }
        let game = positions::replay(deal, &prefix)?;
        row(&mut out, i, game, &prefix, params, &mut cap)?;
    }
    out.flush()?;
    cap.finish();
    Ok(())
}

#[test]
#[ignore = "synthetic teacher and uniform physical openings"]
fn lead_pair() -> ResultFile {
    rows::<2>(|out, i, g, _, [teacher, uniform], cap| {
        write!(out, "{}", pair(i, &g, teacher, uniform, cap)?)?;
        Ok(())
    })
}

#[test]
#[ignore = "paired post-lead proposal bank without labels"]
fn lead_bank() -> ResultFile {
    rows::<3>(|out, i, g, ids, keys, cap| {
        let g = redacted(g);
        let prefix = &ids[..ids.len() - 1];
        writeln!(out, "case {i} Play {}", positions::fingerprint(&g))?;
        write!(out, "{}", forecast(&g, prefix, BANK_SIZE, keys, cap)?)?;
        Ok(())
    })
}

#[test]
#[ignore = "separately approved synthetic labels after forecast seal only"]
fn lead_truth() -> ResultFile {
    rows::<0>(|out, i, g, ids, [], _| {
        let card = observed(&g)?;
        let before = leader_view(&g, &ids[..ids.len() - 1], &g.hands, card)?;
        let choices = baseline::card_choices(&before, false);
        ordered_fixtures::labels(out, i, &g)?;
        writeln!(
            out,
            "actual {} {} {}",
            g.leader,
            choices.kept.len(),
            choices.members(card).len()
        )?;
        for (seat, (t, h)) in mechanism::facts(&g, &g.hands)?.into_iter().enumerate() {
            writeln!(out, "facts {seat} {t} {h}")?;
        }
        Ok(())
    })
}

#[test]
fn physical_mass_and_support() {
    for selected_size in 1..13 {
        let a = factors(true, selected_size, 13);
        let b = factors(false, 13 - selected_size, 13);
        for arm in 0..2 {
            let total = selected_size as f64 * a[arm] + (13 - selected_size) as f64 * b[arm];
            assert!((total - 1.).abs() < 1e-14);
        }
    }
    assert_eq!(factors(true, 13, 13), [1. / 13.; 2]);
    assert_eq!(factors(false, 3, 13), [1. / 26., 0.]);
    let logs = [-1., -2.];
    assert_eq!(combine(&logs, &[0., 0.]).unwrap(), (logs.to_vec(), true));
    assert_eq!(
        combine(&logs, &[1. / 13.; 2]).unwrap(),
        (logs.to_vec(), false)
    );
    let (shifted, unsupported) = combine(&logs, &[0., 0.5]).unwrap();
    assert!(!unsupported);
    assert_eq!(shifted[0], f64::NEG_INFINITY);
    assert!(combine(&logs, &[f64::NAN, 0.]).is_err());
}

#[test]
fn one_sweep_charges_the_complete_bank_once() {
    let g = redacted(positions::replay(15, &[79, 30]).unwrap());
    let run = |cap: &mut VisitCap| forecast(&g, &[79], 4, [800, 900, 1000], cap);
    let standard = run(&mut VisitCap::default()).unwrap();
    let mut keys = 0;
    let mut visits = 0u64;
    let mut calls = 0;
    for row in standard.lines().filter(|l| l.starts_with("vote ")) {
        let fields: Vec<_> = row.split_whitespace().collect();
        let proposal = fields[1].parse::<u64>().unwrap();
        let singleton = fields[5] == "1";
        assert_eq!(fields[7], if singleton { "0" } else { "1" });
        assert_eq!(fields[8], fields[7]);
        visits += fields[9].parse::<u64>().unwrap();
        if !singleton {
            keys = mix(keys, 1000 + proposal);
            calls += 1;
        }
    }
    let cost: Vec<_> = standard
        .lines()
        .next_back()
        .unwrap()
        .split_whitespace()
        .collect();
    assert_eq!(cost[0], "cost");
    let total = cost[1].parse::<u64>().unwrap();
    assert_eq!(total, cost[2].parse::<u64>().unwrap() + visits);
    assert_eq!(cost[3], visits.to_string());
    assert_eq!(cost[6], calls.to_string());
    assert_eq!(cost[7], cost[6]);
    assert_eq!(cost[11], format!("{keys:016x}"));
    assert!(calls > 0 && visits > 0);

    let mut exact = VisitCap::limited(total);
    assert_eq!(run(&mut exact).unwrap(), standard);
    assert!(exact.call::<()>(|| panic!("unspent visits")).is_err());
    assert!(run(&mut VisitCap::limited(total - 1)).is_err());
}

#[test]
fn replay_preserves_disclosure_and_forced_identity() {
    for name in ["swapped", "refused", "open", "troel", "troela"] {
        let (deal, mut path) = (0..4096)
            .find_map(|s| positions::generate(s, name).unwrap().map(|v| (s, v.0)))
            .unwrap();
        let played = positions::replay(deal, &path).unwrap().records.len();
        path.truncate(path.len() - played);
        let before = positions::replay(deal, &path).unwrap();
        let mut g = before.clone();
        let id = before.legal()[0];
        g.step(id).unwrap();
        let card = observed(&g).unwrap();
        let actor = g.actor().unwrap();
        let (_, sampler) = mechanism::proposals(&g, actor).unwrap();
        let hands = sampler.draw(&mut StdRng::seed_from_u64(991)).unwrap();
        let leader = leader_view(&redacted(g.clone()), &path, &hands, card).unwrap();
        assert_eq!(leader.public, before.public);
        assert_eq!(leader.hands[before.leader as usize].len(), 13);
        assert!(leader.records.is_empty());
        let mut cost = Cost::default();
        for observer in [leader.leader, actor] {
            if forced(&leader) || observer == leader.leader {
                let v = vote(
                    &leader,
                    card,
                    observer,
                    1000,
                    &mut cost,
                    &mut VisitCap::default(),
                )
                .unwrap();
                assert_eq!(v.factors, [1.; 2]);
                assert_eq!(v.hit, None);
            }
        }
        assert_eq!(cost.calls, 0);
        if forced(&leader) {
            let data = forecast(
                &redacted(g),
                &path,
                2,
                [800, 900, 1000],
                &mut VisitCap::default(),
            )
            .unwrap();
            assert_eq!(
                data.lines()
                    .filter(|l| l.starts_with("vote ") && l.ends_with(" - 0 0 0 1 1"))
                    .count(),
                2
            );
        }
    }
}

#[test]
fn paired_leads_use_only_the_pre_action_view() {
    let path = [53, 54, 52, 52];
    let g = positions::replay(0, &path).unwrap();
    let mut cap = VisitCap::default();
    let row = pair(0, &g, 700, 701, &mut cap).unwrap();
    let mut other = g.sample(&mut StdRng::seed_from_u64(982)).unwrap();
    assert_ne!(g.hands, other.hands);
    let a = row.split_whitespace().collect::<Vec<_>>();
    let second = pair(0, &other, 700, 701, &mut cap).unwrap();
    let b = second.split_whitespace().collect::<Vec<_>>();
    // Next seat can change private cards, the leader cannot.
    for j in [2, 3, 4, 5, 6, 7, 9, 11, 12, 13, 14] {
        assert_eq!(a[j], b[j]);
    }
    let mut plan = budget::Plan::timed(Instant::now(), 1, 700);
    plan.fixed = TEACHER_SWEEPS;
    let selected = baseline::select(&g, plan, &mut Policy::RustA.work(), None).unwrap();
    let physical = Policy::RustA.execute(&g, &g.legal(), selected, 700);
    assert_eq!(physical.to_string(), a[7]);
    assert_eq!(budget::last_tree_visits().to_string(), a[13]);
    other.step(physical).unwrap();
    let data = forecast(
        &redacted(other.clone()),
        &path,
        2,
        [800, 900, 1000],
        &mut cap,
    )
    .unwrap();
    assert!(!data.contains("truth"));
    assert_eq!(
        data,
        forecast(&other, &path, 2, [800, 900, 1000], &mut cap).unwrap()
    );
    assert_eq!(data.lines().filter(|l| l.starts_with("vote ")).count(), 2);
    assert!(forecast(&other, &path, 2, [800, 900, 899], &mut cap).is_err());
}

#[test]
fn grouping_is_physical_and_a_singleton_needs_no_search() {
    let path = [53, 54, 52, 52];
    let mut g = positions::replay(0, &path).unwrap();
    // A leader with all thirteen consecutive ranks in one private suit.
    g.public = [Hand::default(); 4];
    g.hands[g.leader as usize] = Hand(0x1fff);
    let mut cost = Cost::default();
    let mut cap = VisitCap::default();
    let v = vote(
        &g,
        Card::from_index(7),
        (g.leader + 1) % 4,
        452,
        &mut cost,
        &mut cap,
    )
    .unwrap();
    assert_eq!(
        (v.groups, v.size, v.hit, cost.calls),
        (1, 13, Some(true), 0)
    );
    assert_eq!(v.factors, [1. / 13.; 2]);
    // Distinct physical members must map to the same representative.
    let actual = positions::replay(15, &[79, 30]).unwrap();
    let choices = baseline::card_choices(&actual, false);
    let a = Card::from_index(33);
    let b = Card::from_index(34);
    assert_eq!(choices.members(a), choices.members(b));
    assert!(choices.members(a).contains(b));
    assert_eq!(choices.representative(b), 33);
}
