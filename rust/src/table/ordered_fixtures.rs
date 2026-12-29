//! Offline synthetic replays. Only the labels test inspects other hands.
//! The teacher writes actions, never labels, and never opens a label file.
use super::{
    baseline,
    game::{bid_id, Game, Phase},
    player::Policy,
    positions,
};
use crate::{budget, Card, DealSampler, Hand};
use std::{env, fs, io::Write};

fn seat(id: Option<u8>) -> String {
    id.map_or_else(|| "-".into(), |x| x.to_string())
}

fn feasible(g: &Game, known: [Hand; 4], card: Card) -> u8 {
    // Constrain the candidate owner, then ask for any legal completion.
    // Includes voids, capacity, overcalled declarations and pre-swap limits.
    let mut mask = 0;
    for p in 0..4 {
        let mut fixed = known;
        fixed[p].insert(card).unwrap();
        if DealSampler::from_history(
            fixed,
            g.played,
            g.voids,
            g.declaration,
            g.spec.and_then(|s| s.forced_opening).map(|p| p.card),
            true,
            g.exchange,
        )
        .is_ok()
        {
            mask |= 1 << p;
        }
    }
    mask
}

fn labels(out: &mut impl Write, i: usize, g: &Game) -> Result<(), Box<dyn std::error::Error>> {
    let actor = g.actor().ok_or("finished replay")?;
    let mut known = g.public;
    known[actor as usize] = g.hands[actor as usize];
    let (label, caller) = g
        .declaration
        .map_or(("-", None), |(name, p, _)| (name, Some(p)));
    writeln!(out, "case {i} {:?} {}", g.phase, positions::fingerprint(g))?;
    writeln!(
        out,
        "public {actor} {} {} {label} {} {} {}",
        g.auction.dealer,
        g.auction.turned.index(),
        seat(caller),
        seat(g.spec.map(|s| s.declarer.0)),
        seat(g.spec.and_then(|s| s.partner).map(|p| p.0))
    )?;
    let [a, b, c, d] = g.voids;
    writeln!(out, "voids {a} {b} {c} {d}")?;
    write!(out, "legal")?;
    for a in g.legal() {
        write!(out, " {a}")?;
    }
    write!(out, "\nbids")?;
    for &(p, b) in &g.bids {
        write!(out, " {p}:{}", bid_id(b))?;
    }
    write!(out, "\nknown")?;
    let mut unseen = (1u64 << 52) - 1;
    for (p, h) in known.iter().enumerate() {
        unseen &= !(h.0 | g.played[p].0);
        for c in h.cards() {
            write!(out, " {}:{p}", c.index())?;
        }
    }
    write!(out, "\nfeasible")?;
    let mut truth = Vec::new();
    for c in Hand(unseen).cards() {
        let mask = feasible(g, known, c);
        write!(out, " {}:{mask}", c.index())?;
        let owner = g
            .hands
            .iter()
            .position(|h| h.contains(c))
            .ok_or("missing synthetic owner")?;
        if mask & (1 << owner) == 0 || mask & (1 << actor) != 0 {
            return Err("invalid support".into());
        }
        truth.push((c.index(), owner));
    }
    write!(out, "\ntruth")?;
    for (card, owner) in truth {
        write!(out, " {card}:{owner}")?;
    }
    writeln!(out)?;
    Ok(())
}

#[test]
#[ignore = "separate synthetic scoring labels only"]
fn ordered_labels() -> Result<(), Box<dyn std::error::Error>> {
    let cases = fs::read_to_string(env::var("WIEZEN_LABEL_INPUT")?)?;
    let mut out = fs::File::create_new(env::var("WIEZEN_LABEL_OUTPUT")?)?;
    for (i, line) in cases.lines().enumerate() {
        let (deal, ids) = line.split_once(' ').ok_or("expected seed and prefix")?;
        let prefix = if ids == "-" {
            Vec::new()
        } else {
            ids.split(',').map(str::parse).collect::<Result<_, _>>()?
        };
        labels(&mut out, i, &positions::replay(deal.parse()?, &prefix)?)?;
    }
    Ok(())
}

fn teach(
    out: &mut impl Write,
    i: usize,
    params: [u64; 5],
) -> Result<(), Box<dyn std::error::Error>> {
    let [deal, stream, bids, cards, limit] = params;
    if !(1..=4096).contains(&bids)
        || cards > 4096
        || limit == 0
        || stream.checked_add(limit).is_none()
        || (stream..stream + limit).contains(&deal)
    {
        return Err("invalid teacher settings or reused seed".into());
    }
    let mut game = Game::deal(deal);
    let policy = Policy::RustA;
    for turn in 0..limit {
        let Some(actor) = game.actor() else {
            break;
        };
        if game.phase == Phase::Play && cards == 0 {
            break;
        }
        let legal = game.legal();
        let groups = if game.phase == Phase::Play {
            baseline::card_choices(&game, false).kept.len() as usize
        } else {
            legal.len()
        };
        let mut work = policy.work();
        let mut seed = "-".to_owned();
        budget::reset_visits();
        let action = if let [only] = legal.as_slice() {
            *only
        } else {
            let key = stream + turn;
            seed = key.to_string();
            let mut plan = budget::Plan::timed(std::time::Instant::now(), 1, key);
            plan.fixed = if game.bidding() { bids } else { cards } as usize;
            let chosen = baseline::select(&game, plan, &mut work, None)?;
            policy.execute(&game, &legal, chosen, key)
        };
        let draws = work.draws + work.auction.draws + work.auction.confirmations;
        let menu = legal
            .iter()
            .map(usize::to_string)
            .collect::<Vec<_>>()
            .join(",");
        writeln!(
            out,
            "step {i} {turn} {:?} {} {actor} {} {seed} {action} {} {draws} {} {} {menu} {groups}",
            game.phase,
            positions::fingerprint(&game),
            legal.len(),
            budget::last_tree_visits(),
            game.records.len(),
            game.contract().replace(' ', "_")
        )?;
        game.step(action)?;
    }
    writeln!(out, "end {i} {:?}", game.phase)?;
    Ok(())
}

#[test]
#[ignore = "explicit synthetic teacher trajectories only"]
fn ordered_teacher() -> Result<(), Box<dyn std::error::Error>> {
    let cases = fs::read_to_string(env::var("WIEZEN_TEACHER_INPUT")?)?;
    let mut out = fs::File::create_new(env::var("WIEZEN_TEACHER_OUTPUT")?)?;
    for (i, line) in cases.lines().enumerate() {
        let fields = line
            .split_whitespace()
            .map(str::parse)
            .collect::<Result<Vec<u64>, _>>()?;
        teach(
            &mut out,
            i,
            fields
                .try_into()
                .map_err(|_| "expected five teacher fields")?,
        )?;
    }
    Ok(())
}

#[test]
fn ordered_labels_only_cover_remaining_unknowns_and_teacher_steps_replay() {
    let mut log = Vec::new();
    teach(&mut log, 0, [0, 810, 1, 1, 64]).unwrap();
    let mut g = Game::deal(0);
    for line in std::str::from_utf8(&log)
        .unwrap()
        .lines()
        .filter(|l| l.starts_with("step "))
    {
        let fields: Vec<_> = line.split_whitespace().collect();
        assert_eq!(fields[4], positions::fingerprint(&g));
        assert_eq!(fields[6], g.legal().len().to_string());
        assert_eq!(fields[7] == "-", g.legal().len() == 1);
        assert!(fields[13]
            .split(',')
            .eq(g.legal().iter().map(usize::to_string)));
        let groups = fields[14].parse::<usize>().unwrap();
        assert!((1..=g.legal().len()).contains(&groups));
        if g.phase != Phase::Play {
            assert_eq!(groups, g.legal().len());
        }
        g.step(fields[8].parse().unwrap()).unwrap();
    }
    for ids in [&[][..], &[53, 54, 52, 52], &[79, 30]] {
        let seed = if ids == [79, 30] { 15 } else { 0 };
        let g = positions::replay(seed, ids).unwrap();
        let mut rows = Vec::new();
        labels(&mut rows, 0, &g).unwrap();
        let rows = std::str::from_utf8(&rows).unwrap();
        let counts: Vec<_> = rows
            .lines()
            .skip(5)
            .map(|s| s.split_whitespace().count() - 1)
            .collect();
        assert_eq!(counts[1], counts[2]);
        assert_eq!(counts[0] + counts[1] + g.records.len(), 52);
    }
}

#[test]
fn ordered_support_survives_voids_disclosures_and_swaps() {
    for scenario in ["swapped", "refused", "open", "troel", "troela", "void"] {
        let (deal, prefix) = (0..4096)
            .find_map(|s| positions::generate(s, scenario).unwrap().map(|v| (s, v.0)))
            .unwrap();
        let g = positions::replay(deal, &prefix).unwrap();
        let mut rows = Vec::new();
        labels(&mut rows, 0, &g).unwrap();
        let mut other = Vec::new();
        use rand::SeedableRng;
        let redraw = g
            .sample(&mut rand::rngs::StdRng::seed_from_u64(923))
            .unwrap();
        labels(&mut other, 0, &redraw).unwrap();
        let metadata = |s: Vec<u8>| {
            String::from_utf8(s)
                .unwrap()
                .split_once("\ntruth")
                .unwrap()
                .0
                .to_owned()
        };
        assert_eq!(metadata(rows), metadata(other));
    }
}
