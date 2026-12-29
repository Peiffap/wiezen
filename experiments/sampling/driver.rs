//! Copied into the archived table module for the exact ignored test only.
use super::{
    baseline,
    game::{Game, Phase},
    positions, sampler_adapter as adapter, sampler_fixtures as fixtures,
};
use crate::{budget, Hand};
use rand::{rngs::StdRng, Rng, SeedableRng};
use std::{
    env,
    fs::{self, File},
    hint::black_box,
    io::Write,
    time::Instant,
};

#[cfg(sampler_heap)]
mod heap {
    include!("heap_meter.rs");

    pub(super) fn start() {
        assert!(ACTIVE.replace(Some(Meter::default())).is_none());
    }
    pub(super) fn mark() {
        edit(|m| {
            m.high = m.high.max(m.current);
            m.parks += 1;
        });
    }
    pub(super) fn finish() -> String {
        let m = ACTIVE.take().unwrap();
        format!(
            "{} {} {} {} {} {} {}",
            m.peak, m.current, m.total, m.requests, m.reallocs, m.high, m.parks
        )
    }
}

#[inline(always)]
#[allow(dead_code)]
pub(super) fn retained() {
    #[cfg(sampler_heap)]
    heap::mark();
}

#[cfg(sampler_counted)]
#[derive(Default)]
pub(super) struct Counts {
    pub(super) plans: u64,
    pub(super) draws: u64,
    pub(super) attempts: u64,
    pub(super) splits: u64,
    pub(super) tickets: u64,
    pub(super) ticket_hash: u64,
    pub(super) deals: u64,
    pub(super) deal_hash: u64,
    pub(super) steps: u64,
    pub(super) path_hash: u64,
    pub(super) capacity: u64,
}

// Measure the native loop only. No clocks in counted or allocation builds.
fn measure(f: impl FnOnce() -> Result<(), String>) -> Result<String, String> {
    #[cfg(sampler_counted)]
    {
        let c = adapter::count(f)?;
        Ok(format!(
            "count {} {} {} {} {} {} {} {} {} {} {}",
            c.plans,
            c.draws,
            c.attempts,
            c.splits,
            c.tickets,
            c.ticket_hash,
            c.deals,
            c.deal_hash,
            c.steps,
            c.path_hash,
            c.capacity
        ))
    }
    #[cfg(sampler_heap)]
    {
        heap::start();
        f()?;
        Ok(format!("heap {}", heap::finish()))
    }
    #[cfg(not(any(sampler_counted, sampler_heap)))]
    {
        let start = Instant::now();
        f()?;
        let ns = start.elapsed().as_nanos();
        Ok(format!("clock {ns}"))
    }
}

fn search(g: &Game, seed: u64) -> Result<(String, String), String> {
    let mut work = baseline::Work::default();
    work.auction.adaptive = true;
    let mut review = baseline::Review::default();
    let mut action = None;
    let measurement = measure(|| {
        let mut plan = budget::Plan::timed(Instant::now(), 1, seed);
        plan.fixed = 96;
        let trace = if cfg!(sampler_counted) {
            Some(&mut review)
        } else {
            None
        };
        action = Some(baseline::select(g, plan, &mut work, trace)?);
        Ok(())
    })?;
    let choice = action.unwrap();
    let draws = work.auction.draws + work.draws;
    let confirmations = work.auction.confirmations;
    assert_eq!(draws + confirmations, 96);
    assert!(g.legal().contains(&choice));
    let full = work.full + work.auction.full;
    let cut = work.eliminated + work.auction.eliminated;
    let mut row = format!(
        "{} {} {} {} {} {} {} {} {}",
        choice,
        work.estimate.unwrap().to_bits(),
        work.positive.unwrap().to_bits(),
        draws,
        confirmations,
        full,
        cut,
        work.grouped_cards,
        budget::last_tree_visits()
    );
    if cfg!(sampler_counted) {
        use std::fmt::Write as _;
        let legal = g.legal();
        assert_eq!(review.actions.len(), legal.len());
        assert_eq!(review.actions.len(), review.gaps.len());
        write!(row, " {}", review.effective.to_bits()).unwrap();
        for id in legal {
            let i = review.actions.iter().position(|a| a.0 == id).unwrap();
            let (_, points, n, p) = review.actions[i];
            let gap = &review.gaps[i];
            write!(
                row,
                " {id}:{}:{n}:{}:{:?}:{:?}:{}:{}:{}",
                points.to_bits(),
                p.to_bits(),
                gap.points.map(f64::to_bits),
                gap.se.map(f64::to_bits),
                gap.samples,
                gap.stage,
                gap.contender
            )
            .unwrap();
        }
    }
    Ok((row, measurement))
}

#[cfg(sampler_counted)]
fn check_draw(g: &Game, actor: u8, mut hands: [Hand; 4]) -> Result<(), String> {
    assert_eq!(hands[actor as usize], g.hands[actor as usize]);
    for (p, h) in hands.iter_mut().enumerate() {
        assert_eq!(h.0 & g.public[p].0, g.public[p].0);
        assert!(h.cards().all(|c| g.voids[p] & (1 << c.suit as u8) == 0));
        for card in g.played[p].cards() {
            h.insert(card)?;
        }
    }
    crate::validate_deal(hands)?;
    if let Some(swap) = g.exchange {
        swap.restore(&mut hands)?;
    }
    if let Some((kind, caller, known)) = g.declaration {
        let mut partners = (0..4).filter_map(|p| {
            crate::bidding::troel_forced_card(&hands, kind, caller, p).map(|card| (p, card))
        });
        let (p, lead) = partners.next().ok_or("missing forced partner")?;
        assert!(partners.next().is_none());
        if let Some(seat) = known {
            assert_eq!(p, seat);
            assert_eq!(Some(lead), super::baseline::evidence(g).opening);
        }
    } else {
        assert!(hands.iter().all(|h| h.declaration().is_none()));
    }
    Ok(())
}

fn batch(
    g: &Game,
    mode: &str,
    seed: u64,
    n: usize,
    draws: usize,
) -> Result<(String, String), String> {
    let mut rng = StdRng::seed_from_u64(seed);
    let mut last = [Hand::default(); 4];
    let mut emitted = 0usize;
    let mut digest = 0u64;
    let measurement = measure(|| {
        adapter::micro(g, mode, &mut rng, n, draws, &mut |hands| {
            #[cfg(sampler_counted)]
            if mode != "validate" {
                check_draw(g, g.actor().unwrap(), hands).expect("draw violated actor evidence");
            }
            last = black_box(hands);
            emitted += 1;
            if cfg!(sampler_counted) {
                for hand in hands {
                    digest = (digest ^ hand.0).wrapping_mul(0x100000001b3);
                }
            }
        })
    })?;
    assert_eq!(emitted, if mode == "validate" { n } else { n * draws });
    // Only the aggregate fingerprint and next RNG word leave the process.
    let mut end = 0u64;
    for h in last {
        end = (end ^ h.0).wrapping_mul(0x100000001b3);
    }
    Ok((
        format!(
            "{} {end} {} {digest} {}",
            emitted,
            rng.next_u64(),
            if mode == "validate" {
                fixtures::csv(&last.map(|h| h.0))
            } else {
                "-".into()
            }
        ),
        measurement,
    ))
}

fn parse(line: &str) -> Result<(u64, Game), String> {
    let v: Vec<_> = line.split_whitespace().collect();
    let id = v[1].parse().unwrap();
    let seed = v[3].parse().unwrap();
    let prefix = if v[4] == "-" {
        vec![]
    } else {
        v[4].split(',')
            .map(|s| s.parse::<usize>().unwrap())
            .collect()
    };
    let g = positions::replay(seed, &prefix)?;
    assert_eq!(fixtures::describe(id, v[2], seed, &prefix, &g), line);
    Ok((id, g))
}

#[test]
#[ignore]
fn panel() -> Result<(), Box<dyn std::error::Error>> {
    assert_eq!(env::var("RAYON_NUM_THREADS")?, "1");
    let mut out = File::create_new(env::var("SAMPLER_OUTPUT")?)?;
    let suite = env::var("SAMPLER_SUITE")?;
    let picker = adapter::MODES == ["validate"];
    if matches!(suite.as_str(), "discover" | "smoke") {
        fixtures::discover(&mut out, picker, if suite == "smoke" { 1 } else { 12 })?;
        writeln!(out, "verified discovery")?;
        return Ok(());
    }
    assert!(matches!(suite.as_str(), "micro" | "search"));
    assert!(!picker || suite == "micro");
    let input = fs::read_to_string(env::var("SAMPLER_INPUT")?)?;
    assert!(input.ends_with("verified discovery\n"));
    let mut n = 0;
    #[cfg(sampler_counted)]
    writeln!(out, "counters {}", fixtures::csv(adapter::COUNTERS))?;
    for line in input.lines().filter(|s| s.starts_with("view ")) {
        let (id, g) = parse(line)?;
        if suite == "search" {
            if !(g.bidding() || g.phase == Phase::Play) || fixtures::groups(&g) < 2 {
                continue;
            }
            let seed = (0xdc42u64 << 48) + id;
            let (summary, metric) = search(&g, seed)?;
            writeln!(out, "row {id} search 96 1 {seed} {metric} {summary}")?;
            n += 1;
            continue;
        }
        for &mode in adapter::MODES {
            let sizes: &[usize] = match mode {
                "private" => &[1, 32],
                "regular" | "stratified" => &[0, 1, 32],
                "validate" => &[0],
                _ => panic!("unsupported mode"),
            };
            for &draws in sizes {
                let seed = (0xdc41u64 << 48) + id;
                let repeats = if cfg!(sampler_heap) {
                    1
                } else if picker {
                    16
                } else if draws == 32 {
                    32
                } else {
                    256
                };
                let (summary, metric) = batch(&g, mode, seed, repeats, draws)?;
                writeln!(
                    out,
                    "row {id} {mode} {draws} {repeats} {seed} {metric} {summary}"
                )?;
                n += 1;
            }
        }
    }
    assert!(n > 0);
    writeln!(out, "verified {n}")?;
    Ok(())
}
