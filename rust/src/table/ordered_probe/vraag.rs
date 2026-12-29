//! Paired synthetic controls for docs/VRAAG_ASSESSMENT.md.
//! The pilot emits work only. Neither driver reads or emits owner labels.
use super::*;
use crate::{ordered::VisitCap, seeded, Bid, BidAction, ACES};
use std::cell::RefCell;

#[derive(Default, Debug, PartialEq, Eq)]
struct Trace {
    target: Option<usize>,
    word: Option<u8>,
    direct: bool,
    seeds: Vec<u64>,
    tickets: Vec<u64>,
    raw: Vec<u64>,
    base: Vec<[Hand; 4]>,
    menu: Vec<Vec<(usize, u64)>>,
    unequal: u8,
    high: u8,
    flips: u8,
    visits: u64,
    worlds: u64,
    nested: [u64; 2],
    attempts: u64,
    fallbacks: u64,
    nested_digest: u64,
    path: u64,
    log: u64,
}

thread_local! {
    static TRACE: RefCell<Option<Trace>> = const { RefCell::new(None) };
}

fn record(f: impl FnOnce(&mut Trace)) {
    TRACE.with_borrow_mut(|state| {
        if let Some(t) = state {
            f(t);
        }
    });
}

pub(crate) fn active() -> bool {
    TRACE.with_borrow(Option::is_some)
}

// Only the historical call enters this scope. Once the ordered base worlds
// and child seeds are complete, invitation and opt-out draws can diverge.
pub(crate) fn root(seed: u64) {
    record(|t| {
        assert!(!t.direct);
        t.direct = true;
        t.seeds.push(seed);
        t.menu.push(Vec::new());
    });
}

pub(crate) fn ticket(word: u64) {
    record(|t| {
        if t.direct {
            t.tickets.push(word);
        } else {
            t.nested_digest = mix(t.nested_digest, word);
        }
    });
}

pub(crate) fn raw(width: u32, count: u128, word: u128, accepted: bool) {
    record(|t| {
        for n in [
            u64::from(width) + u64::from(accepted),
            count as u64,
            (count >> 64) as u64,
            word as u64,
            (word >> 64) as u64,
        ] {
            if t.direct {
                t.raw.push(n);
            } else {
                t.nested_digest = mix(t.nested_digest, n);
            }
        }
    });
}

pub(crate) fn attempt(fallback: bool) {
    record(|t| {
        t.fallbacks += u64::from(fallback);
        t.attempts += u64::from(!fallback);
    });
}

pub(crate) fn step(actor: u8, card: u8) {
    record(|t| t.path = mix(t.path, u64::from(actor) * 64 + u64::from(card)));
}

pub(crate) fn nested(accept: bool, visits: u64) {
    record(|t| t.nested[usize::from(accept)] += visits);
}

pub(crate) fn price(bid: Bid, points: f64) {
    record(|t| {
        t.menu
            .last_mut()
            .unwrap()
            .push((bid_id(bid), points.to_bits()))
    });
}

// Before a voluntary response the only fixed facts are the acting hand,
// turned card and absence of compulsory declarations. Keep every ace fixed.
fn reverse(hands: [Hand; 4], actor: u8, turned: crate::Card) -> [Hand; 4] {
    let fixed = hands[actor as usize].0 | ACES | (1 << turned.index());
    let mut reversed = hands;
    for suit in 0..4 {
        let mut free = (0x1fffu64 << (13 * suit)) & !fixed;
        while free.count_ones() > 1 {
            let pair = (1u64 << free.trailing_zeros()) | (1u64 << (63 - free.leading_zeros()));
            for h in &mut reversed {
                if (h.0 & pair).count_ones() == 1 {
                    h.0 ^= pair;
                }
            }
            free ^= pair;
        }
    }
    reversed
}

pub(crate) fn prepared<'a>(
    state: AuctionState,
    actor: u8,
    hands: impl Iterator<Item = &'a mut [Hand; 4]>,
) {
    record(|t| {
        if !t.direct {
            return;
        }
        t.direct = false;
        for (i, deal) in hands.enumerate() {
            t.base.push(*deal);
            if t.target != Some(t.seeds.len() - 1) {
                continue;
            }
            assert_eq!(state.bid.action, BidAction::Vraag);
            let asker = state.primary.unwrap() as usize;
            let high = |d: &[Hand; 4]| mechanism::strength(d[asker], state.turned.suit).1;
            let other = reverse(*deal, actor, state.turned);
            let (a, b) = (high(deal), high(&other));
            if a != b {
                let bit = 1 << i;
                t.unequal |= bit;
                if a > b {
                    t.high |= bit;
                }
                if t.word.is_some_and(|word| (word ^ t.high) & bit != 0) {
                    t.flips |= bit;
                    *deal = other;
                }
            }
        }
    });
}

fn measure(
    cap: &mut VisitCap,
    target: Option<usize>,
    word: Option<u8>,
    price: impl FnOnce() -> Result<f64, String>,
) -> Result<Trace, String> {
    let start = ordered::worlds();
    ordered::meter::init();
    budget::reset_visits();
    assert!(TRACE
        .replace(Some(Trace {
            target,
            word,
            ..Trace::default()
        }))
        .is_none());
    let result = cap.call(price);
    let mut t = TRACE.take().unwrap();
    t.log = result?.to_bits();
    t.visits = budget::last_tree_visits();
    t.worlds = ordered::worlds() - start;
    if t.direct
        || t.base.len() != 4 * t.seeds.len()
        || t.tickets.len() != 5 * t.base.len()
        || t.nested.iter().sum::<u64>() > t.visits
    {
        return Err("incomplete bidder trace".into());
    }
    Ok(t)
}

impl Trace {
    fn check(&mut self, a: &Self) -> Result<(), String> {
        if self.seeds != a.seeds
            || self.tickets != a.tickets
            || self.raw != a.raw
            || self.base != a.base
            || self.unequal != a.unequal
            || self.high != a.high
            || self.flips != (self.word.take().unwrap() ^ a.high) & a.unequal
        {
            return Err("changed private draws, tickets or orientation".into());
        }
        for (k, prices) in self.menu.iter().enumerate() {
            if Some(k) != self.target && prices != &a.menu[k] {
                return Err("changed unselected event".into());
            }
        }
        if self.flips == 0 && self != a {
            return Err("changed price or path without a flip".into());
        }
        Ok(())
    }

    fn emit(&self, out: &mut String, case: usize, i: usize, arm: &str) {
        let direct = self
            .seeds
            .iter()
            .chain(&self.tickets)
            .chain(&self.raw)
            .copied()
            .chain(self.base.iter().flatten().map(|h| h.0))
            .fold(0, mix);
        let menu = self.menu.iter().flatten().map(|p| p.0 as u64).fold(0, mix);
        writeln!(
            out,
            "arm {case} {i} {arm} {} {} {} {} {} {} {} {direct:016x} {:016x} {:016x} {menu:016x}",
            self.flips,
            self.visits,
            self.worlds,
            self.nested[0],
            self.nested[1],
            self.attempts,
            self.fallbacks,
            self.nested_digest,
            self.path
        )
        .unwrap();
    }
}

struct Block {
    balanced: [u8; 16],
    iid: [u8; 16],
}

fn block(perm: u64, index: u64) -> Block {
    let mut balanced = std::array::from_fn(|i| i as u8);
    seeded::shuffle(&mut balanced, &mut StdRng::seed_from_u64(perm));
    let mut rng = StdRng::seed_from_u64(index);
    let iid = std::array::from_fn(|_| balanced[seeded::ticket32(&mut rng, 16) as usize]);
    Block { balanced, iid }
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Output {
    Cost,
    Assessment,
}

pub(super) struct Case<'a> {
    index: usize,
    output: Output,
    cap: &'a mut VisitCap,
    blocks: Vec<Block>,
    total: u64,
    keys: Vec<u64>,
}

fn included(h: &History, observer: u8) -> impl Iterator<Item = (usize, &Event)> {
    h.0.iter()
        .enumerate()
        .filter(move |(_, e)| e.actor != observer)
}

fn target(h: &History, observer: u8) -> Option<(usize, usize)> {
    included(h, observer).enumerate().find_map(|(k, (j, e))| {
        (e.prefix.bid.action == BidAction::Vraag
            && e.prefix
                .legal_bids()
                .iter()
                .any(|b| b.action == BidAction::Meegaan))
        .then_some((j, k))
    })
}

impl Case<'_> {
    fn events(&mut self, out: &mut String, h: &History, observer: u8, seeds: &[u64]) {
        self.keys.extend_from_slice(seeds);
        let mut k = 0;
        for (j, e) in h.0.iter().enumerate() {
            write!(out, "event {j} ").unwrap();
            let actor = e.actor;
            let action = id(e.observed);
            if actor == observer {
                write!(out, "- {actor} {action} own -").unwrap();
            } else {
                write!(out, "{k} {actor} {action} include {}", seeds[k]).unwrap();
                k += 1;
            }
            for b in e.prefix.legal_bids() {
                write!(out, " {}", bid_id(b)).unwrap();
            }
            out.push('\n');
        }
    }

    pub(super) fn row(
        &mut self,
        i: usize,
        h: &History,
        p: Proposal<'_>,
        settings: Settings,
        price_a: impl Fn() -> Result<f64, String>,
        out: &mut String,
    ) -> Result<Option<[f64; 4]>, String> {
        let case = self.index;
        let obs = p.observer;
        let k = target(h, obs).map(|(_, k)| k);
        let block = &self.blocks[i / 16];
        let (c, r) = (block.balanced[i % 16], block.iid[i % 16]);
        let mut run = |arm: &str, word, price: &dyn Fn() -> Result<f64, String>| {
            measure(self.cap, if arm == "B" { None } else { k }, word, price).map_err(|e| {
                format!(
                    "case {case} ordinal {i} arm {arm} used {} {e}",
                    self.cap.used
                )
            })
        };
        let a = run("A", None, &price_a)?;
        let mut iid = run("I", Some(r), &price_a)?;
        let mut balanced = run("C", Some(c), &price_a)?;
        let b = run("B", None, &|| {
            h.log_weight(p, settings, |_, _, _, menu, _| {
                for item in menu {
                    let Action::Bid(bid) = item.action else {
                        unreachable!()
                    };
                    price(bid, item.points);
                }
            })
        })?;
        iid.check(&a)?;
        balanced.check(&a)?;
        if iid.flips == balanced.flips && iid != balanced {
            return Err("changed price or path with equal orientation".into());
        }
        let arms = [("A", &a), ("I", &iid), ("C", &balanced), ("B", &b)];
        let mut actors = 0;
        let n = included(h, obs).count();
        for (_, t) in arms {
            if t.seeds.len() != n || t.menu.len() != n || !f64::from_bits(t.log).is_finite() {
                return Err("missing or invalid historical call".into());
            }
        }
        for (k, (j, e)) in included(h, obs).enumerate() {
            actors = mix(actors, view(h, j, p.hands[e.actor as usize]));
            let legal = e.prefix.legal_bids();
            for (_, t) in arms {
                if !t.menu[k]
                    .iter()
                    .map(|p| p.0)
                    .eq(legal.iter().copied().map(bid_id))
                {
                    return Err("changed historical price menu".into());
                }
            }
        }
        if i == 0 {
            self.events(out, h, obs, &b.seeds);
        } else if b.seeds != self.keys {
            return Err("v2 key changed across proposals".into());
        }
        let deal = p.hands.iter().fold(0, |acc, h| mix(acc, h.0));
        writeln!(
            out,
            "row {case} {i} {deal:016x} {c} {r} {} {} {actors:016x}",
            a.unequal, a.high
        )
        .unwrap();
        for (name, t) in arms {
            self.total += t.visits;
            t.emit(out, case, i, name);
        }
        if self.output == Output::Cost {
            return Ok(None);
        }
        let logs = arms.map(|(_, t)| f64::from_bits(t.log));
        let [a, iid, c, b] = logs;
        writeln!(out, "weight {case} {i} {a} {iid} {c} {b}").unwrap();
        Ok(Some(logs))
    }
}

fn rows(
    text: &str,
    out: &mut impl std::io::Write,
    cap: &mut VisitCap,
    output: Output,
) -> Result<(), Box<dyn std::error::Error>> {
    for (index, line) in text.lines().enumerate() {
        let fields: Vec<_> = line.split_whitespace().collect();
        let [token, path, count, bank, pricing, perm, iid] = fields[..] else {
            return Err("invalid request".into());
        };
        let fixture = Fixture::parse(token)?.ok_or("expected matched observer")?;
        let ids = if path == "-" {
            vec![]
        } else {
            path.split(',')
                .map(str::parse)
                .collect::<Result<Vec<usize>, _>>()?
        };
        let g = fixture.replay(&ids)?;
        let count = count.parse::<usize>()?;
        let bank = bank.parse::<u64>()?;
        let pricing = pricing.parse::<u64>()?;
        let perm = perm.parse::<u64>()?;
        let iid = iid.parse::<u64>()?;
        let mut keys = std::collections::HashSet::new();
        // A singleton aggregate would disclose the entire sampled proposal.
        if (output == Output::Assessment && count < 2)
            || ids.len() > 256
            || !(1..=128).contains(&count)
            || g.phase != Phase::Auction
            || g.exchange.is_some()
            || perm.checked_add(7).is_none()
            || iid.checked_add(7).is_none()
            || [bank, pricing]
                .into_iter()
                .chain(perm..=perm + 7)
                .chain(iid..=iid + 7)
                .any(|s| fixture.uses(s) || !keys.insert(s))
        {
            return Err("invalid phase, count or repeated stream".into());
        }
        let observer = fixture.observer;
        let h = history(&g)?;
        let n = included(&h, observer).count();
        let pos = target(&h, observer).map_or_else(|| "- -".into(), |(j, k)| format!("{j} {k}"));
        writeln!(
            out,
            "case {index} Auction {} {observer} {n} {pos}",
            positions::fingerprint(&g)
        )?;
        let blocks = (0..count.div_ceil(16) as u64)
            .map(|b| block(perm + b, iid + b))
            .collect();
        let mut case = Case {
            index,
            output,
            cap,
            blocks,
            total: 0,
            keys: vec![],
        };
        let settings = Settings {
            seed: pricing,
            ..ordered::Config::candidate(0, false).outer
        };
        let rows = bank_work(
            &g,
            Scope::Outer,
            count,
            bank,
            settings,
            true,
            Some(&mut case),
        )?;
        writeln!(out, "{rows}end {index} {count} {}", case.total)?;
    }
    Ok(())
}

#[test]
#[ignore = "explicit cost-only controls in docs/VRAAG_COUPLING.md"]
fn cost() -> Result<(), Box<dyn std::error::Error>> {
    run(Output::Cost)
}

#[test]
#[ignore = "explicit synthetic forecasts in docs/VRAAG_ASSESSMENT.md"]
fn assessment() -> Result<(), Box<dyn std::error::Error>> {
    run(Output::Assessment)
}

fn run(output: Output) -> Result<(), Box<dyn std::error::Error>> {
    use std::{env, fs, io::Write};
    let text = fs::read_to_string(env::var("WIEZEN_ORDERED_INPUT")?)?;
    let mut out = fs::File::create_new(env::var("WIEZEN_ORDERED_OUTPUT")?)?;
    let mut cap = VisitCap::read()?;
    rows(&text, &mut out, &mut cap, output)?;
    out.flush()?;
    cap.finish();
    Ok(())
}

// Reuse the sampler's constrained eight-rejection fixture. No reversal
// is allowed on this post-auction view.
pub(crate) fn check_fallback(draw: impl Fn() -> [Hand; 4], expected: [Hand; 4]) {
    let inspect = || {
        TRACE.set(Some(Trace {
            direct: true,
            ..Trace::default()
        }));
        assert_eq!(draw(), expected);
        TRACE.take().unwrap()
    };
    let t = inspect();
    assert_eq!((t.attempts, t.fallbacks), (8, 1));
    assert!(!t.raw.is_empty());
    assert_eq!(inspect(), t);
}

#[test]
fn first_public_response_ignores_action_and_skips_own() {
    for reply in [52, 54, 55] {
        let h = history(&table(&[53, reply])).unwrap();
        assert_eq!(target(&h, 2), Some((1, 1)));
        assert_eq!(target(&h, 1), None);
        assert_eq!(target(&h, 0), Some((1, 0)));
    }
    assert_eq!(target(&history(&table(&[53])).unwrap(), 1), None);
    let reopened = history(&table(&[52, 53, 52, 52])).unwrap();
    assert_eq!(target(&reopened, 0), Some((2, 1)));
    assert_eq!(target(&reopened, 2), Some((3, 2)));
}

#[test]
fn legal_pairs_fix_known_cards_suits_and_aces() {
    for seed in 0..64 {
        let g = Game::deal(seed);
        if g.declaration.is_some() {
            continue;
        }
        for actor in 0..4 {
            let other = reverse(g.hands, actor, g.auction.turned);
            assert_eq!(reverse(other, actor, g.auction.turned), g.hands);
            assert_eq!(other[actor as usize], g.hands[actor as usize]);
            assert!(other[g.auction.dealer as usize].contains(g.auction.turned));
            for (a, b) in other.into_iter().zip(g.hands) {
                assert_eq!(a.0 & ACES, b.0 & ACES);
                for s in 0..4 {
                    let mask = 0x1fffu64 << (13 * s);
                    assert_eq!((a.0 & mask).count_ones(), (b.0 & mask).count_ones());
                }
            }
        }
    }
}

#[test]
fn matched_rotations_keep_direct_tickets_and_no_flip_prices() {
    let g = table(&[]);
    let inspect = |r: usize, word| {
        let mut hands = g.hands;
        hands.rotate_right(r);
        let mut game = Game::start(hands, (3 + r as u8) % 4, g.auction.turned);
        for id in [52, 53, 52, 52] {
            game.step(id).unwrap();
        }
        let obs = game.actor().unwrap();
        let h = history(&game).unwrap();
        let reference = a_history(&h, obs, obs);
        hands.rotate_left(obs as usize);
        let price = || auction::evidence_weight(&reference, &hands, None, 611, false);
        let t = measure(&mut VisitCap::default(), Some(1), word, price).unwrap();
        if word.is_none() {
            budget::reset_visits();
            assert_eq!(price().unwrap().to_bits(), t.log);
            assert_eq!(budget::last_tree_visits(), t.visits);
        }
        t
    };
    let a = inspect(0, None);
    assert_ne!(a.unequal, 0);
    for word in [a.high, 15 ^ a.high] {
        let mut expected = inspect(0, Some(word));
        for r in 1..4 {
            assert_eq!(inspect(r, Some(word)), expected);
        }
        expected.check(&a).unwrap();
    }
}

#[test]
fn balanced_words_ties_and_partial_prefixes() {
    let (mut tied, mut different) = (0, 0);
    for i in 0..64 {
        let mut g = Game::deal_at(i, Some(3));
        if g.declaration.is_some() {
            continue;
        }
        g.step(53).unwrap();
        let actor = g.actor().unwrap();
        let base = g.hands;
        let mut seen = [0u16; 4];
        for word in 0..16 {
            let mut deals = [base; 4];
            TRACE.set(Some(Trace {
                target: Some(0),
                word: Some(word),
                ..Trace::default()
            }));
            root(1);
            prepared(g.auction, actor, deals.iter_mut());
            let t = TRACE.take().unwrap();
            assert_eq!(t.flips, (word ^ t.high) & t.unequal);
            for (slot, deal) in deals.into_iter().enumerate() {
                if deal != base {
                    seen[slot] += 1;
                }
            }
        }
        match seen {
            [0, 0, 0, 0] => tied += 1,
            [8, 8, 8, 8] => different += 1,
            _ => panic!("unequal orientation mass"),
        }
    }
    assert!(tied > 0 && different > 0);
    let b = block(71, 81);
    let mut sorted = b.balanced;
    sorted.sort();
    assert_eq!(sorted, std::array::from_fn(|i| i as u8));
    let g = table(&[]);
    let run = |n| {
        let mut c = Case {
            index: 0,
            output: Output::Cost,
            cap: &mut VisitCap::default(),
            blocks: vec![block(71, 81)],
            total: 0,
            keys: vec![],
        };
        bank_work(&g, Scope::Outer, n, 501, settings(), true, Some(&mut c)).unwrap()
    };
    assert!(run(16).starts_with(&run(7)));
}

fn ordinary_two_proposals() -> String {
    let g = Fixture::parse("0@4@171")
        .unwrap()
        .unwrap()
        .replay(&[53, 52])
        .unwrap();
    bank(
        &g,
        Scope::Outer,
        2,
        502,
        Settings {
            seed: 602,
            ..ordered::Config::candidate(0, false).outer
        },
        true,
    )
    .unwrap()
}

#[test]
fn plain_exact_and_short_debits_match_shared_bank() {
    let input = "0@6@171 53 1 501 601 701 801\n0@4@171 53,52 2 502 602 711 811";
    let mut plain = Vec::new();
    rows(input, &mut plain, &mut VisitCap::default(), Output::Cost).unwrap();
    let text = std::str::from_utf8(&plain).unwrap();
    let visits = text
        .lines()
        .filter(|s| s.starts_with("arm "))
        .map(|s| s.split_whitespace().nth(5).unwrap().parse::<u64>().unwrap())
        .sum::<u64>();
    assert!(visits > 1);
    let regular = ordinary_two_proposals();
    let lines = |s: &str| {
        s.lines()
            .map(|l| l.split_whitespace().map(str::to_owned).collect::<Vec<_>>())
            .collect::<Vec<_>>()
    };
    let check = lines(text);
    for w in lines(&regular).into_iter().filter(|v| v[0] == "world") {
        let get = |tag: &str, arm: &str| {
            check
                .iter()
                .find(|r| {
                    r[0] == tag && r[1] == "1" && r[2] == w[1] && (tag == "row" || r[3] == arm)
                })
                .unwrap()
        };
        assert_eq!(get("row", "")[3], w[2]);
        for (arm, k) in [("A", 5), ("B", 7)] {
            let r = get("arm", arm);
            assert_eq!(
                (r[6].as_str(), r[5].as_str()),
                (w[k].as_str(), w[k + 1].as_str())
            );
        }
    }
    for limit in [visits, visits - 1] {
        let mut cap = VisitCap {
            limit: Some(limit),
            used: 0,
        };
        let mut out = Vec::new();
        let result = rows(input, &mut out, &mut cap, Output::Cost);
        assert_eq!(cap.used, visits);
        if limit == visits {
            result.unwrap();
            assert_eq!(out, plain);
        } else {
            assert!(result.unwrap_err().to_string().contains("arm B used"));
        }
    }
    assert!(!active());
}

#[test]
fn assessment_matches_ordinary_forecasts_and_pilot_work() {
    let input = "0@4@171 53,52 2 502 602 711 811";
    let mut pilot = Vec::new();
    rows(input, &mut pilot, &mut VisitCap::default(), Output::Cost).unwrap();
    let pilot = String::from_utf8(pilot).unwrap();
    let visits = pilot
        .split_whitespace()
        .next_back()
        .unwrap()
        .parse::<u64>()
        .unwrap();
    let mut forecast = Vec::new();
    let mut cap = VisitCap {
        limit: Some(visits),
        used: 0,
    };
    rows(input, &mut forecast, &mut cap, Output::Assessment).unwrap();
    assert_eq!(cap.used, visits);
    let text = String::from_utf8(forecast).unwrap();
    let work = text.lines().filter(|line| {
        matches!(
            line.split_whitespace().next(),
            Some("case" | "event" | "row" | "arm" | "end")
        )
    });
    assert!(work.eq(pilot.lines()));

    let ordinary = ordinary_two_proposals();
    let mut weights = text.lines().filter(|s| s.starts_with("weight "));
    for world in ordinary.lines().filter(|s| s.starts_with("world ")) {
        let w: Vec<_> = world.split_whitespace().collect();
        let row: Vec<_> = weights.next().unwrap().split_whitespace().collect();
        assert_eq!((row[2], row[3], row[6]), (w[1], w[3], w[4]));
    }
    assert!(weights.next().is_none());
    for arm in ["A", "B", "U"] {
        assert_eq!(summary(&text, arm), summary(&ordinary, arm));
    }
    cap.limit = Some(visits - 1);
    cap.used = 0;
    let mut short = Vec::new();
    assert!(rows(input, &mut short, &mut cap, Output::Assessment).is_err());
    assert_eq!(cap.used, visits);
    assert!(!String::from_utf8(short).unwrap().contains("mass "));
}

fn summary<'a>(text: &'a str, arm: &str) -> Vec<(&'a str, &'a str)> {
    text.lines()
        .filter_map(|line| {
            let (tag, rest) = line.split_once(' ')?;
            let (name, data) = rest.split_once(' ')?;
            (matches!(tag, "mass" | "owner" | "forecast") && name == arm).then_some((tag, data))
        })
        .collect()
}

#[test]
fn assessment_keeps_no_target_and_hidden_redraw_identities() {
    let forecast = |token, count| {
        let mut buf = Vec::new();
        rows(
            &format!("{token} 53 {count} 501 601 701 801"),
            &mut buf,
            &mut VisitCap::default(),
            Output::Assessment,
        )?;
        Ok::<_, Box<dyn std::error::Error>>(String::from_utf8(buf)?)
    };
    assert!(forecast("0@6@171", 1).is_err());
    let text = forecast("0@6@171", 2).unwrap();
    assert_eq!(text, forecast("0@6@171@199", 2).unwrap());
    let a = summary(&text, "A");
    for arm in ["I", "C"] {
        assert_eq!(a, summary(&text, arm));
    }
    for line in text.lines().filter(|s| s.starts_with("weight ")) {
        let w: Vec<_> = line.split_whitespace().collect();
        assert_eq!((w[3], w[3]), (w[4], w[5]));
    }
    for arm in ["A", "I", "C", "B", "U"] {
        let block = summary(&text, arm);
        // Seat 1's hand and the dealer's turned card are known. With two
        // proposals at least one of the other three seats has zero mass.
        let owners = block.iter().filter(|s| s.0 == "owner");
        assert_eq!(owners.clone().count(), 38);
        for (_, line) in owners {
            let p: Vec<f64> = line
                .split_whitespace()
                .skip(1)
                .map(|p| p.parse().unwrap())
                .collect();
            assert_eq!(p.len(), 4);
            assert_eq!(p[1], 0.);
            assert!(p.iter().filter(|&&x| x == 0.).count() >= 2);
            assert!((p.iter().sum::<f64>() - 1.).abs() < 1e-12);
        }
        assert_eq!(block.iter().filter(|s| s.0 == "forecast").count(), 6);
    }
}
