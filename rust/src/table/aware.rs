//! Offline frozen-generation auction test. No fitting in a search.
pub(crate) mod reuse;
use super::{
    baseline,
    game::{Game, Phase},
    ordered_probe::{history, id},
    positions,
};
use crate::{
    auction::Bidder,
    budget,
    ordered::{self, Action, Event, Price, Settings},
    Belief,
};
use std::cell::{Cell, RefCell};
use std::{fs, io::Write, path::Path};

#[derive(Clone, Debug)]
struct Example {
    worlds: usize,
    menu: Vec<usize>,
    raw: Vec<f64>,
    chosen: usize,
}
#[derive(Default, Clone)]
struct Frozen(Vec<Example>);
impl Frozen {
    fn predict(&self, n: usize, menu: &mut [Price]) -> (usize, f64) {
        if self.0.is_empty() {
            return (0, 0.);
        }
        let mut support = 0;
        let mut mass = 0.;
        let mut freq = [0.; super::game::DECLINE + 1];
        for e in &self.0 {
            if e.worlds != n
                || e.menu.len() != menu.len()
                || !menu.iter().map(|r| id(r.action)).eq(e.menu.iter().copied())
            {
                continue;
            }
            let overlap: f64 = menu
                .iter()
                .zip(&e.raw)
                .map(|(r, p)| r.probability * p)
                .sum();
            mass += overlap;
            support += 1;
            freq[e.chosen] += overlap;
        }
        for p in menu {
            p.probability = (p.probability + freq[id(p.action)]) / (1. + mass);
        }
        (support, mass)
    }
}
#[derive(Clone, Copy)]
struct Counts {
    invitations: u64,
    invitation_visits: u64,
    opt_outs: u64,
    opt_out_visits: u64,
    // Outer and inner event forecasts have different resolution.
    calls: [u64; 2],
    unsupported: [u64; 2],
}

impl Counts {
    const ZERO: Self = Self {
        invitations: 0,
        invitation_visits: 0,
        opt_outs: 0,
        opt_out_visits: 0,
        calls: [0; 2],
        unsupported: [0; 2],
    };
}

// Fixed-width sweeps run serially. Only the test driver installs a model.
// The likelihood proxy itself has no heard history and cannot recurse.
thread_local! {
    static MODEL: RefCell<Option<Frozen>> = const { RefCell::new(None) };
    static EXTRA: Cell<Counts> = const { Cell::new(Counts::ZERO) };
    static CAP: Cell<u64> = const { Cell::new(u64::MAX) };
}
pub(crate) fn active() -> bool {
    MODEL.with_borrow(Option::is_some)
}

pub(crate) fn check() -> Result<(), String> {
    if budget::last_tree_visits() >= CAP.get() {
        Err("aware probe visit cap".into())
    } else {
        Ok(())
    }
}

fn forecast_count(stage: usize, unsupported: bool) {
    let mut x = EXTRA.get();
    x.calls[stage] += 1;
    x.unsupported[stage] += u64::from(unsupported);
    EXTRA.set(x);
}
pub(crate) fn transform(s: Settings, menu: &mut [Price]) {
    MODEL.with_borrow(|m| {
        if let Some(m) = m {
            let (support, _) = m.predict(s.worlds, menu);
            forecast_count(usize::from(s.worlds == 1), support == 0);
        }
    });
}
pub(crate) fn reply_prior(b: &Belief) -> Belief {
    let mut copy = b.clone();
    let config = &mut copy.ordered.as_mut().unwrap().config;
    assert!(config.inner.is_none());
    config.inner = Some(Settings {
        worlds: 1,
        width: 1,
        seed: config.outer.seed ^ 0x94a2acd792ee0f74,
        ..config.outer
    });
    copy
}
pub(crate) fn condition(bidder: &mut Bidder, b: &Belief, alone: bool) -> Result<(), String> {
    let start = budget::last_tree_visits();
    bidder.condition(b)?;
    let mut x = EXTRA.get();
    let visits = budget::last_tree_visits() - start;
    if alone {
        x.opt_outs += 1;
        x.opt_out_visits += visits;
    } else {
        x.invitations += 1;
        x.invitation_visits += visits;
    }
    EXTRA.set(x);
    Ok(())
}

#[derive(Clone)]
struct Case {
    deal: u64,
    ids: Vec<usize>,
    stream: u64,
    draws: usize,
    effort: usize,
}
fn mask(g: &mut Game) {
    assert!(g.bidding());
    g.declaration = g.declaration.map(|(kind, caller, _)| (kind, caller, None));
    let actor = g.actor().unwrap() as usize;
    for (p, h) in g.hands.iter_mut().enumerate() {
        if p != actor {
            *h = g.public[p];
        }
    }
}

impl Case {
    fn settings(&self) -> (u64, usize, usize) {
        (self.stream, self.draws, self.effort)
    }
    fn game(&self) -> Game {
        let mut g = positions::replay(self.deal, &self.ids).unwrap();
        mask(&mut g);
        g
    }
    fn proxy(g: &Game, worlds: usize, seed: u64) -> Vec<Price> {
        let p = g.actor().unwrap();
        let mut h = history(g).unwrap();
        // Only the type of menu matters here. No observed choice is available.
        let observed = if g.phase == Phase::Alone {
            Action::Accept
        } else {
            Action::Bid(g.auction.legal_bids()[0])
        };
        h.0.push(Event {
            prefix: g.auction,
            actor: p,
            observed,
        });
        let mut settings = ordered::Config::candidate(seed, false).outer;
        settings.worlds = worlds;
        if worlds == 1 {
            settings.width = 1;
        }
        assert!(!active());
        h.prices(h.0.len() - 1, g.hands[p as usize], settings)
            .unwrap()
    }
}
struct Outcome {
    choice: usize,
    review: baseline::Review,
    trace: ordered::Trace,
    visits: u64,
    extra: Counts,
}
fn measure(
    g: &Game,
    (stream, draws, effort): (u64, usize, usize),
    model: Option<&Frozen>,
    worlds: usize,
    cap: u64,
) -> Result<Outcome, String> {
    assert!(!active());
    let mut config = ordered::Config::candidate(stream, false);
    config.outer.worlds = worlds;
    let mut work = super::player::Policy::RustA.work();
    work.auction.fitted_replies = false; // Frozen inference experiment.
    if worlds > 0 {
        work.inference = Some(baseline::Inference::Probe(config));
    }
    let mut plan = budget::Plan::timed(std::time::Instant::now(), 1, stream);
    plan.fixed = draws;
    plan.review = true;
    let mut review = baseline::Review::default();
    MODEL.set(model.cloned());
    EXTRA.set(Counts::ZERO);
    CAP.set(cap);
    let (result, trace) = ordered::collect(effort, || {
        baseline::select(g, plan, &mut work, Some(&mut review))
    });
    CAP.set(u64::MAX);
    MODEL.set(None);
    let choice = result?;
    let visits = budget::last_tree_visits();
    let extra = EXTRA.get();
    assert!(extra.invitation_visits + extra.opt_out_visits <= trace.inner.visits);
    assert!(trace.inner.visits + trace.outer.visits <= visits);
    if worlds > 0 {
        assert_eq!(trace.outer.calls, draws as u64);
    }
    assert_eq!(review.actions.len(), g.legal().len());
    assert_eq!(review.gaps.len(), review.actions.len());
    assert!(review.actions.iter().all(|r| r.2 == draws));
    if model.is_some() {
        assert_eq!(extra.calls, [trace.outer.events, trace.inner.events]);
    }
    Ok(Outcome {
        choice,
        review,
        trace,
        visits,
        extra,
    })
}
fn top(menu: &[Price]) -> usize {
    let mut best = &menu[0];
    for p in &menu[1..] {
        if p.points > best.points || (p.points == best.points && matches!(id(p.action), 52 | 81)) {
            best = p;
        }
    }
    id(best.action)
}

fn fit_from(raw: &[Price], worlds: usize, chosen: usize) -> Example {
    let menu: Vec<_> = raw.iter().map(|p| id(p.action)).collect();
    assert!(menu.contains(&chosen));
    Example {
        worlds,
        menu,
        raw: raw.iter().map(|p| p.probability).collect(),
        chosen,
    }
}

fn replay_fit(text: &str, arm: &str) -> (Frozen, Vec<u64>, Vec<u64>) {
    let parent = match arm {
        "G1" => "arm G0",
        "G2" => "arm G1",
        _ => panic!("invalid parent"),
    };
    assert_eq!(text.lines().next(), Some(parent));
    let mut table = Frozen::default();
    let mut deals = vec![];
    let mut streams = vec![];
    let mut completed = false;
    let mut expected = None;
    for line in text.lines().skip(1) {
        assert!(!completed);
        let mut parts = line.split_whitespace();
        match parts.next().unwrap() {
            "fit" => {
                let n = parts.next().unwrap().parse::<usize>().unwrap();
                assert_eq!(
                    n,
                    if table.0.len().is_multiple_of(2) {
                        4
                    } else {
                        1
                    }
                );
                let chosen = parts.next().unwrap().parse().unwrap();
                assert_eq!(Some(chosen), expected);
                let (menu, raw): (Vec<usize>, Vec<f64>) = parts
                    .map(|s| {
                        let (a, p) = s.split_once(':').unwrap();
                        (a.parse::<usize>().unwrap(), p.parse::<f64>().unwrap())
                    })
                    .unzip();
                assert!(menu.contains(&chosen) && (raw.iter().sum::<f64>() - 1.).abs() < 1e-10);
                assert!(raw.iter().all(|p| *p > 0. && *p <= 1.));
                table.0.push(Example {
                    worlds: n,
                    menu,
                    raw,
                    chosen,
                });
            }
            "case" => {
                let i: usize = parts.next().unwrap().parse().unwrap();
                assert_eq!(2 * i, table.0.len());
                expected = Some(parts.nth(3).unwrap().parse::<usize>().unwrap());
            }
            "source" => {
                deals.push(parts.next().unwrap().parse().unwrap());
                streams.extend(parts.map(|s| s.parse::<u64>().unwrap()));
            }
            "done" => {
                assert_eq!(
                    table.0.len(),
                    2 * parts.next().unwrap().parse::<usize>().unwrap()
                );
                completed = true;
            }
            _ => {}
        }
    }
    assert!(completed && !table.0.is_empty());
    assert_eq!(streams.len(), 2 * deals.len());
    assert!(deals.len() * 2 >= table.0.len());
    (table, deals, streams)
}

fn price_row(out: &mut impl Write, raw: &[Price], worlds: usize, chosen: usize, model: &Frozen) {
    let mut menu = raw.to_vec();
    let (count, total) = model.predict(worlds, &mut menu);
    assert!((menu.iter().map(|x| x.probability).sum::<f64>() - 1.).abs() < 1e-10);
    let e = fit_from(raw, worlds, chosen);
    write!(out, "fit {worlds} {chosen}").unwrap();
    for (a, p) in e.menu.iter().zip(&e.raw) {
        write!(out, " {a}:{p}").unwrap();
    }
    writeln!(out).unwrap();
    write!(out, "proxy {worlds} {} {count} {total}", top(raw)).unwrap();
    for (p, q) in raw.iter().zip(menu) {
        write!(
            out,
            " {}:{}:{}:{}",
            id(p.action),
            p.points,
            p.probability,
            q.probability
        )
        .unwrap();
    }
    writeln!(out).unwrap();
}
#[test]
#[ignore = "explicit frozen policy diagnostic"]
fn frozen_auction() {
    let path = |k: &str| std::env::var(format!("WIEZEN_AWARE_{k}")).unwrap();
    let parent = std::env::var_os("WIEZEN_AWARE_PARENT");
    run(
        &path("ARM"),
        Path::new(&path("INPUT")),
        Path::new(&path("OUTPUT")),
        parent.as_deref().map(Path::new),
        path("CAP").parse().unwrap(),
    );
}

fn outer_worlds(arm: &str) -> usize {
    match arm {
        "A" => 0,
        "G16" | "V16" => 16,
        "V2" | "G0" | "G1" | "G2" => 4,
        _ => panic!("unknown policy"),
    }
}
fn run(arm: &str, input: &Path, output: &Path, parent: Option<&Path>, mut left: u64) -> u64 {
    let worlds = outer_worlds(arm);
    let (model, seen, streams) = match arm {
        "G1" | "G2" => replay_fit(&fs::read_to_string(parent.unwrap()).unwrap(), arm),
        _ => {
            assert!(parent.is_none());
            (Frozen::default(), vec![], vec![])
        }
    };
    let mut out = fs::File::create_new(output).unwrap();
    writeln!(out, "arm {arm}").unwrap();
    for (deal, [stream, proxy]) in seen.iter().zip(streams.as_chunks::<2>().0) {
        writeln!(out, "source {deal} {stream} {proxy}").unwrap();
    }
    let input = fs::read_to_string(input).unwrap();
    assert!(!input.is_empty());
    let mut used = std::collections::HashSet::new();
    for (i, line) in input.lines().enumerate() {
        let fields: Vec<_> = line.split_whitespace().collect();
        assert_eq!(fields.len(), 6);
        let case = Case {
            deal: fields[0].parse().unwrap(),
            ids: if fields[1] == "-" {
                vec![]
            } else {
                fields[1].split(',').map(|s| s.parse().unwrap()).collect()
            },
            stream: fields[2].parse().unwrap(),
            draws: fields[4].parse().unwrap(),
            effort: fields[5].parse().unwrap(),
        };
        let proxy: u64 = fields[3].parse().unwrap();
        let Case {
            deal,
            stream,
            draws,
            effort,
            ..
        } = case;
        assert!((1..=4096).contains(&draws) && (1..=budget::MAX_EFFORT).contains(&effort));
        assert!(
            used.insert(stream) && used.insert(proxy),
            "repeated decision or proxy stream"
        );
        assert!(!seen.contains(&deal) && !streams.contains(&stream) && !streams.contains(&proxy));
        let g = case.game();
        let result = reuse::trial(i, || {
            measure(
                &g,
                case.settings(),
                arm.starts_with('G').then_some(&model),
                worlds,
                left,
            )
        })
        .unwrap();
        left = left.checked_sub(result.visits).unwrap();
        let a = result.choice;
        let x = result.extra;
        writeln!(out, "source {deal} {stream} {proxy}").unwrap();
        writeln!(
            out,
            "case {i} {} {} {} {a} {draws} {effort} {}",
            positions::fingerprint(&g),
            g.actor().unwrap(),
            fields[1],
            result.review.effective
        )
        .unwrap();
        for ((id, ev, n, pos), gap) in result.review.actions.iter().zip(&result.review.gaps) {
            writeln!(
                out,
                "price {id} {ev} {n} {pos} {} {} {}",
                gap.se.map_or_else(|| "-".into(), |x| x.to_string()),
                gap.points.map_or_else(|| "-".into(), |x| x.to_string()),
                gap.samples
            )
            .unwrap();
        }
        let trace = result.trace;
        let [joined, accepted, declined, displaced] = trace.vraag[0];
        writeln!(out, "vraag {joined} {accepted} {declined} {displaced}").unwrap();
        budget::reset_visits();
        CAP.set(left);
        for n in [if worlds == 0 { 4 } else { worlds }, 1] {
            let raw = Case::proxy(&g, n, proxy);
            price_row(&mut out, &raw, n, a, &model);
        }
        CAP.set(u64::MAX);
        let extra = budget::last_tree_visits();
        left = left.checked_sub(extra).unwrap();
        writeln!(
            out,
            "work {} {} {} {} {} {} {} {} {} {} {} {} {} {extra} {left}",
            result.visits,
            trace.outer.visits,
            trace.inner.visits,
            trace.outer.worlds,
            trace.inner.worlds,
            x.invitations,
            x.invitation_visits,
            x.opt_outs,
            x.opt_out_visits,
            x.calls[0],
            x.unsupported[0],
            x.calls[1],
            x.unsupported[1]
        )
        .unwrap();
    }
    writeln!(out, "done {} {left}", input.lines().count()).unwrap();
    left
}

#[test]
fn frozen_margin_transfer() {
    let case = Case {
        deal: 0,
        ids: vec![],
        stream: 993,
        draws: 2,
        effort: 2,
    };
    let raw = Case::proxy(&case.game(), 4, 995);
    let mut adjusted = raw.clone();
    let label = id(raw[1].action);
    let model = Frozen(vec![fit_from(&raw, 4, label)]);
    let (count, weight) = model.predict(4, &mut adjusted);
    assert_eq!(count, 1);
    assert!(weight > 0. && adjusted[1].probability > raw[1].probability);
    let mut reversed = raw.clone();
    reversed.reverse();
    assert_eq!(model.predict(4, &mut reversed), (0, 0.));
    reversed.reverse();
    assert_eq!(reversed, raw);
    assert_eq!(model.predict(1, &mut reversed), (0, 0.));
    let mut other = raw.clone();
    for x in &mut other {
        x.probability = (x.probability + 1. / raw.len() as f64) * 0.5;
    }
    assert_eq!(top(&other), top(&raw));
    model.predict(4, &mut other);
    assert!(other
        .iter()
        .zip(&adjusted)
        .any(|(x, y)| x.probability != y.probability));
    let mut data =
        format!("arm G0\nsource 0 993 995\ncase 0 synthetic 0 - {label} 2 2 2\n").into_bytes();
    for n in [4, 1] {
        price_row(
            &mut data,
            &Case::proxy(&case.game(), n, 995),
            n,
            label,
            &Frozen::default(),
        );
    }
    data.extend_from_slice(b"done 1 11\n");
    let (m, d, s) = replay_fit(std::str::from_utf8(&data).unwrap(), "G1");
    assert_eq!((d, s), (vec![0], vec![993, 995]));
    m.predict(4, &mut reversed);
    assert_eq!(reversed, adjusted);
}
#[test]
fn frozen_information() {
    let case = Case {
        deal: 0,
        ids: vec![53],
        stream: 8878,
        draws: 2,
        effort: 2,
    };
    let actual = positions::replay(case.deal, &case.ids).unwrap();
    let view = case.game();
    assert_eq!(
        positions::fingerprint(&actual),
        positions::fingerprint(&view)
    );
    let model = Frozen::default();
    let run = |g: &Game| measure(g, case.settings(), Some(&model), 4, 30_000_000).unwrap();
    let left = run(&actual);
    let right = run(&view);
    assert_eq!(left.choice, right.choice);
    assert_eq!(left.review.actions, right.review.actions);
    assert_eq!(left.visits, right.visits);
    assert!(left.trace.inner.visits > 0 && left.trace.outer.visits > 0);
    assert_eq!(left.extra.calls, left.extra.unsupported);
    assert_eq!(left.extra.calls[0], 2); // Only the opening Vraag in two sweeps.
    assert!(left.extra.invitations > 0 && left.extra.opt_outs > 0);
    assert!(measure(&view, case.settings(), Some(&model), 4, 1).is_err());
    assert!(!active());
    let v = measure(&view, case.settings(), None, 4, u64::MAX).unwrap();
    assert_eq!(v.trace.outer.visits, left.trace.outer.visits);
    assert_eq!(v.trace.inner.visits, 0);
    let mut work = super::player::Policy::named("ordered").unwrap().work();
    let mut plan = budget::Plan::timed(std::time::Instant::now(), 1, case.stream);
    plan.fixed = case.draws;
    plan.review = true;
    let mut review = baseline::Review::default();
    let (choice, _) = ordered::collect(2, || {
        baseline::select(&actual, plan, &mut work, Some(&mut review)).unwrap()
    });
    assert_eq!(v.choice, choice);
    assert_eq!(v.review.actions, review.actions);
    assert_eq!(v.visits, budget::last_tree_visits());

    // With no further auction and no previous-policy correction, both
    // models must see just the same three passes and skip the asker's bid.
    let unjoined = Case {
        ids: vec![53, 52, 52, 52],
        ..case
    };
    let view = unjoined.game();
    let plain = measure(&view, unjoined.settings(), None, 4, u64::MAX).unwrap();
    let aware = measure(&view, unjoined.settings(), Some(&model), 4, u64::MAX).unwrap();
    assert_eq!(aware.extra.calls, [6, 0]);
    assert_eq!(aware.review.actions[0].0, super::game::ACCEPT);
    assert_eq!(
        aware.review.actions[1],
        (super::game::DECLINE, 0., unjoined.draws, 0.)
    );
    let accept = crate::auction::accepts_alone(aware.review.actions[0].1);
    assert_eq!(aware.choice, aware.review.actions[usize::from(!accept)].0);
    assert_eq!(plain.review.actions, aware.review.actions);
    assert_eq!(plain.visits, aware.visits);
}
// Choose the low and high trump counts in the first sixteen deals with
// identical visible context. Selection never inspects a price or a label.
fn frozen_cases(dir: &Path) {
    for b in 0..3u64 {
        let mut out = fs::File::create_new(dir.join(format!("cases{b}.in"))).unwrap();
        let prefixes: &[&[usize]] = &[
            &[],
            &[53],
            &[52],
            &[53, 52],
            &[52, 53],
            &[52, 52],
            &[53, 52, 52, 52],
            &[72, 64],
        ];
        for (j, prefix) in prefixes.iter().enumerate().take(if b < 2 { 4 } else { 8 }) {
            let start = (0xdb30u64 << 48) + (b * 16 + j as u64) * 65536;
            let mut keys: Vec<_> = (start..start + 65536)
                .filter_map(|s| {
                    let g = Game::deal(s);
                    if g.declaration.is_some()
                        || g.auction.dealer != 3
                        || g.auction.turned.index() != 39
                    {
                        return None;
                    }
                    let g = positions::replay(s, prefix).unwrap();
                    let trump = g.auction.turned.suit;
                    let h = g.hands[g.actor().unwrap() as usize];
                    Some((h.cards().filter(|c| c.suit == trump).count(), s))
                })
                .take(16)
                .collect();
            assert_eq!(keys.len(), 16);
            keys.sort();
            let ids = if prefix.is_empty() {
                "-".to_owned()
            } else {
                prefix
                    .iter()
                    .map(|x| x.to_string())
                    .collect::<Vec<_>>()
                    .join(",")
            };
            for (q, (count, deal)) in [keys[0], keys[15]].into_iter().enumerate() {
                let index = (b * 16 + j as u64) * 16 + q as u64 * 4;
                println!("case {b} {j} {q} {deal} {count}");
                for r in 0..if b == 2 { 2 } else { 1 } {
                    writeln!(
                        out,
                        "{deal} {ids} {} {} 2 2",
                        (0xdb31u64 << 48) + index + r,
                        (0xdb32u64 << 48) + index + r
                    )
                    .unwrap();
                }
            }
        }
    }
}

#[test]
#[ignore = "scripted mechanism checks only"]
fn frozen_pilot() {
    let dir = std::path::PathBuf::from(std::env::var_os("WIEZEN_AWARE_DIR").unwrap());
    fs::create_dir(&dir).unwrap();
    let mut left = std::env::var("WIEZEN_AWARE_CAP").unwrap().parse().unwrap();
    frozen_cases(&dir);
    let g0 = dir.join("fit0.out");
    let g1 = dir.join("fit1.out");
    left = run("G0", &dir.join("cases0.in"), &g0, None, left);
    left = run("G1", &dir.join("cases1.in"), &g1, Some(&g0), left);
    for arm in ["A", "V2", "G0", "G1", "G2", "V16", "G16"] {
        let parent = match arm {
            "G1" => Some(g0.as_path()),
            "G2" => Some(g1.as_path()),
            _ => None,
        };
        let before = left;
        left = run(
            arm,
            &dir.join("cases2.in"),
            &dir.join(format!("{arm}.out")),
            parent,
            left,
        );
        println!("{arm} visits {} remaining {left}", before - left);
    }
}

// Use the same frozen policies for complete, independently seeded
// histories. The driver owns the full game. Only the acting view enters
// the decision, and all subsequent observations use the real action.
struct Parent {
    model: Frozen,
    deals: Vec<u64>,
    streams: Vec<u64>,
}
impl Parent {
    fn load(key: &str) -> Option<Self> {
        let path = std::env::var_os(format!("WIEZEN_MIXED_{key}"))?;
        let (model, deals, streams) = replay_fit(&fs::read_to_string(path).unwrap(), key);
        Some(Self {
            model,
            deals,
            streams,
        })
    }
}
pub(super) struct Mixed<'a> {
    arms: [&'a str; 4],
    teachers: &'a [Option<Parent>; 2],
    effort: usize,
    pub left: u64,
}
impl<'a> Mixed<'a> {
    pub fn bid(
        &self,
        g: &Game,
        stream: u64,
        draws: usize,
    ) -> Result<(usize, &'a str, f64), String> {
        let p = g.actor().ok_or("missing bidder")?;
        let arm = self.arms[p as usize];
        let raw = Frozen::default();
        let model = match arm {
            "A" | "V2" => None,
            "G0" => Some(&raw),
            "G1" | "G2" => Some(
                &self.teachers[usize::from(arm == "G2")]
                    .as_ref()
                    .ok_or("missing frozen teacher")?
                    .model,
            ),
            _ => return Err("unknown teacher".into()),
        };
        let mut view = g.clone();
        mask(&mut view);
        let result = measure(
            &view,
            (stream, draws, self.effort),
            model,
            outer_worlds(arm),
            self.left,
        )?;
        Ok((result.choice, arm, result.review.effective))
    }
    pub fn play<T>(&self, run: impl FnOnce() -> T) -> T {
        CAP.set(self.left);
        let result = ordered::collect(self.effort, run).0;
        CAP.set(u64::MAX);
        result
    }
}
#[test]
#[ignore = "explicit frozen bidder trajectories"]
fn frozen_mixed() -> Result<(), Box<dyn std::error::Error>> {
    let input = fs::read_to_string(std::env::var("WIEZEN_MIXED_INPUT")?)?;
    let mut out = fs::File::create_new(std::env::var("WIEZEN_MIXED_OUTPUT")?)?;
    let left = std::env::var("WIEZEN_AWARE_CAP")?.parse::<u64>()?;
    let parents = [Parent::load("G1"), Parent::load("G2")];
    generate(&input, &mut out, left, &parents)
}
fn generate(
    input: &str,
    out: &mut impl Write,
    mut left: u64,
    parents: &[Option<Parent>; 2],
) -> Result<(), Box<dyn std::error::Error>> {
    if input.trim().is_empty() {
        return Err("empty teacher input".into());
    }
    // Reserve all inherited labels, even on rows assigned exclusively to
    // comparison policies. A repeated deal can have independent streams.
    let mut seen: std::collections::HashSet<u64> = parents
        .iter()
        .flatten()
        .flat_map(|p| p.deals.iter().chain(&p.streams))
        .copied()
        .collect();
    let mut deals = std::collections::HashSet::new();
    for (i, line) in input.lines().enumerate() {
        let fields: Vec<_> = line.split_whitespace().collect();
        let [deal, stream, draws, effort, a, b, c, d] = fields.as_slice() else {
            return Err("expected eight mixed fields".into());
        };
        let deal = deal.parse::<u64>()?;
        let stream = stream.parse::<u64>()?;
        let draws = draws.parse::<u64>()?;
        let effort = effort.parse::<usize>()?;
        let arms = [*a, *b, *c, *d];
        if !(1..=budget::MAX_EFFORT).contains(&effort) || !(1..=4096).contains(&draws) {
            return Err("unsupported fixed budget".into());
        }
        let end = stream
            .checked_add(256)
            .ok_or("overflow in teacher stream")?;
        for &arm in &arms {
            match arm {
                "A" | "V2" | "G0" => (),
                "G1" | "G2" if parents[usize::from(arm == "G2")].is_some() => (),
                "G1" | "G2" => return Err("missing parent".into()),
                _ => return Err("unknown teacher".into()),
            }
        }
        deals.insert(deal);
        if seen.contains(&deal) || !(stream..end).all(|s| !deals.contains(&s) && seen.insert(s)) {
            return Err("overlapping teacher streams".into());
        }
        let mut mixed = Mixed {
            arms,
            teachers: parents,
            effort,
            left,
        };
        super::ordered_fixtures::teach(
            out,
            i,
            [deal, stream, draws, draws, 256],
            super::ordered_fixtures::Teacher::Frozen(&mut mixed),
        )?;
        left = mixed.left;
    }
    writeln!(out, "done {} {left}", input.lines().count())?;
    Ok(())
}

#[test]
fn frozen_mixed_actions_replay_and_match_separate_search() {
    let parents = [None, None];
    for arms in [["A", "V2", "G0", "A"], ["V2"; 4]] {
        let start = 50_000_000;
        let mut mixed = Mixed {
            arms,
            teachers: &parents,
            effort: 2,
            left: start,
        };
        let mut text = Vec::new();
        super::ordered_fixtures::teach(
            &mut text,
            0,
            [0, 1000, 2, 2, 256],
            super::ordered_fixtures::Teacher::Frozen(&mut mixed),
        )
        .unwrap();
        let mut g = Game::deal(0);
        let mut total = 0u64;
        let mut done = false;
        for row in std::str::from_utf8(&text).unwrap().lines() {
            let fields: Vec<_> = row.split_whitespace().collect();
            if fields[0] == "end" {
                assert_eq!(total, fields[4].parse::<u64>().unwrap());
                assert_eq!(total, start - mixed.left);
                assert!(g.records.len() == 1 || g.phase == Phase::Done);
                done = true;
                continue;
            }
            assert_eq!(fields[0], "step");
            assert_eq!(fields[4], positions::fingerprint(&g));
            let action = fields[8].parse().unwrap();
            let visits = fields[9].parse::<u64>().unwrap();
            total += visits;
            let turn = fields[2].parse::<u64>().unwrap();
            if fields[7] == "-" {
                assert_eq!(g.legal(), vec![action]);
                assert_eq!(visits, 0);
            } else if g.bidding() {
                let arm = arms[g.actor().unwrap() as usize];
                assert_eq!(fields[15], arm);
                let raw = Frozen::default();
                let result = measure(
                    &g,
                    (1000 + turn, 2, 2),
                    (arm == "G0").then_some(&raw),
                    outer_worlds(arm),
                    start,
                )
                .unwrap();
                assert_eq!((action, visits), (result.choice, result.visits));
                assert_eq!(fields[16], result.review.effective.to_string());
            } else {
                assert_eq!(&fields[15..], &["A", "-"]);
            }
            g.step(action).unwrap();
        }
        assert!(done);
    }
}

#[test]
fn frozen_mixed_requires_disjoint_complete_inputs() {
    let empty = [None, None];
    let example = "0 1000 2 2 A G1 G2 V2";
    let parent = || {
        Some(Parent {
            model: Frozen::default(),
            deals: vec![99],
            streams: vec![500, 501],
        })
    };
    let models = [parent(), parent()];
    let mut out = Vec::new();
    assert!(generate(example, &mut out, 50_000_000, &empty).is_err());
    for line in [
        "99 1000 2 2 G1 A A A",
        "0 250 2 2 A G2 A A",
        "0 245 2 2 A A A A",
        "501 1000 2 2 G0 G0 G0 G0",
        "0 1000 0 2 A A A A",
        "0 1000 1 1 missing A A A",
    ] {
        assert!(generate(line, &mut out, 50_000_000, &models).is_err());
    }
    assert!(out.is_empty());
    assert!(generate(example, &mut out, 1, &models).is_err());
    assert!(!String::from_utf8(out).unwrap().contains("done "));
    let mut out = Vec::new();
    let repeated = format!("{example}\n0 1256 2 2 A V2 V2 A");
    generate(&repeated, &mut out, 50_000_000, &models).unwrap();
    assert!(String::from_utf8(out)
        .unwrap()
        .lines()
        .last()
        .unwrap()
        .starts_with("done 2 "));
}
