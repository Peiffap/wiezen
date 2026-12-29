//! Synthetic file driver for the existing match loop. See docs/FIXED_DUPLICATE_WIRE.md.
use super::{ordered, validate, Budget, Call, Decision, Game, Ledger, Rotation};
use std::{
    collections::{HashMap, HashSet},
    env, fs,
    io::{self, Write},
};

type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;

fn steps(
    out: &mut impl Write,
    i: usize,
    r: usize,
    trace: &[Decision],
    calls: &[Call],
) -> Result<()> {
    let optional = |x: Option<f64>| x.map_or_else(|| "-".into(), |v| v.to_string());
    let mut calls = calls.iter();
    for (t, &(actor, action, n, _, visits, ev, phase, positive)) in trace.iter().enumerate() {
        writeln!(
            out,
            "step {i} {r} {t} {phase} {actor} {n} {action} {visits} {} {}",
            optional(ev),
            optional(positive)
        )?;
        if n > 1 {
            let call = calls.next().ok_or("missing paid call")?;
            let menu = call
                .legal
                .iter()
                .map(usize::to_string)
                .collect::<Vec<_>>()
                .join(",");
            writeln!(
                out,
                "call {i} {r} {t} {} {} {} {menu} {} {} {}",
                call.policy,
                call.key,
                call.observation,
                call.selected,
                call.draws,
                call.confirmations
            )?;
        }
    }
    assert!(calls.next().is_none());
    Ok(())
}

fn finish(out: &mut impl Write, i: usize, r: usize, game: &Rotation) -> Result<()> {
    steps(out, i, r, &game.trace, &game.calls)?;
    let [a, b, c, d] = game.scores;
    let [v, w, x, y] = game.visits;
    writeln!(
        out,
        "end {i} {r} {} {a} {b} {c} {d} {v} {w} {x} {y}",
        game.contract.replace(' ', "_")
    )?;
    for (p, counters) in game.counters.iter().enumerate() {
        write!(out, "seat {i} {r} {p}")?;
        for key in [
            "bids",
            "bid_visits",
            "bid_draws",
            "bid_confirmations",
            "bid_full",
            "plays",
            "play_visits",
            "draws",
            "grouped_cards",
            "full",
            "eliminated",
        ] {
            write!(out, " {}", counters[key])?;
        }
        writeln!(out)?;
    }
    out.flush()?;
    Ok(())
}

pub(super) fn board(
    cost: &mut Budget,
    id: u64,
    seed: u64,
    masks: [u8; 4],
    i: usize,
    out: &mut impl Write,
    mut observe: impl FnMut(Rotation),
) -> Result<()> {
    let before = cost.ledger.used;
    let game = Game::deal(seed);
    let [a, b, c, d] = masks;
    let (name, caller) = game
        .declaration
        .map_or(("-", "-".into()), |(n, p, _)| (n, p.to_string()));
    let dealer = game.auction.dealer;
    let turned = game.auction.turned.index();
    writeln!(
        out,
        "board {i} {id} {seed} {} {} {a} {b} {c} {d} {dealer} {turned} {name} {caller} {} rust_a",
        cost.bids,
        cost.cards,
        ordered::ID
    )?;
    for (r, mask) in masks.into_iter().enumerate() {
        writeln!(out, "game {i} {r} {mask}")?;
        match cost.rotation(game.clone(), seed, mask) {
            Ok(done) => {
                finish(out, i, r, &done)?;
                observe(done);
            }
            Err(stop) => {
                steps(out, i, r, &stop.trace, &stop.calls)?;
                let error = format!("stopped {i} {r} {} {}", stop.trace.len(), stop.reason);
                writeln!(out, "{error}")?;
                out.flush()?;
                return Err(error.into());
            }
        }
    }
    let used = cost.ledger.used;
    writeln!(out, "total {i} {} {used}", used - before)?;
    out.flush()?;
    Ok(())
}

// Check every request before consuming any visits. Absolute board-to-order
// binding is checked independently by the scheduler against rl.rotations.
fn rows(input: &str, out: &mut impl Write, status: &mut impl Write, limit: u64) -> Result<()> {
    let mut boards = HashMap::new();
    let mut seeds = HashMap::new();
    let mut tiers = HashSet::new();
    let mut requests = Vec::new();
    for line in input.lines() {
        let fields = line
            .split_whitespace()
            .map(str::parse)
            .collect::<std::result::Result<Vec<u64>, _>>()?;
        let [id, seed, bids, cards, a, b, c, d]: [u64; 8] = fields
            .try_into()
            .map_err(|_| "expected eight duplicate fields")?;
        let masks = [a.try_into()?, b.try_into()?, c.try_into()?, d.try_into()?];
        validate(masks)?;
        if !(1..=4096).contains(&bids)
            || !(1..=4096).contains(&cards)
            || !tiers.insert((id, bids, cards))
            || *boards.entry(id).or_insert((seed, masks)) != (seed, masks)
            || *seeds.entry(seed).or_insert(id) != id
        {
            return Err("invalid duplicate settings or reused board".into());
        }
        requests.push((id, seed, bids, cards, masks));
    }
    if requests.is_empty() || limit == 0 {
        return Err("expected duplicate requests and positive visit limit".into());
    }
    let mut cost = Budget {
        bids: 0,
        cards: 0,
        ledger: Ledger {
            limit: Some(limit),
            used: 0,
        },
    };
    for (i, (id, seed, bids, cards, masks)) in requests.into_iter().enumerate() {
        cost.bids = bids;
        cost.cards = cards;
        board(&mut cost, id, seed, masks, i, out, drop)?;
    }
    let used = cost.ledger.used;
    writeln!(status, "charged {used} {}", limit - used)?;
    Ok(())
}

#[test]
#[ignore = "explicit synthetic duplicates only, see docs/FIXED_DUPLICATE_WIRE.md"]
fn fixed_duplicate() -> Result<()> {
    let input = fs::read_to_string(env::var("WIEZEN_DUPLICATE_INPUT")?)?;
    let limit = env::var("WIEZEN_VISIT_CAP")?.parse()?;
    let mut out = io::BufWriter::new(fs::File::create_new(env::var("WIEZEN_DUPLICATE_OUTPUT")?)?);
    rows(&input, &mut out, &mut io::stdout(), limit)
}

const FIRST: &str = "0 0 2 1 3 6 12 9\n";

#[test]
fn reject_invalid_schedules_and_tier_collisions_before_search() {
    for second in [
        FIRST,
        "1 0 2 1 3 6 12 9",
        "0 1 1 1 3 6 12 9",
        "0 0 1 1 9 12 6 3",
        "1 1 1 1 3 6 12 265",
        "1 1 0 1 3 6 12 9",
        "1 1 1 4097 3 6 12 9",
        "1 1 1 1 3 12 6 9",
        "1 1 1 1 3 6 12",
        "\n",
    ] {
        let mut out = Vec::new();
        let mut status = Vec::new();
        assert!(rows(&format!("{FIRST}{second}"), &mut out, &mut status, 1).is_err());
        assert!(out.is_empty() && status.is_empty());
    }
}

#[test]
fn charge_one_file_and_preserve_the_complete_and_partial_records() {
    let run = |input: &str, limit| {
        let mut out = Vec::new();
        let mut status = Vec::new();
        let result = rows(input, &mut out, &mut status, limit);
        (
            result,
            String::from_utf8(out).unwrap(),
            String::from_utf8(status).unwrap(),
        )
    };
    let (result, full, status) = run(FIRST, u64::MAX);
    result.unwrap();
    let used = status
        .split_whitespace()
        .nth(1)
        .unwrap()
        .parse::<u64>()
        .unwrap();
    let deal = Game::deal(0);
    assert!(full.starts_with(&format!(
        "board 0 0 0 2 1 3 6 12 9 {} {} - - ordered_outer_v2 rust_a\ngame 0 0 3\n",
        deal.auction.dealer,
        deal.auction.turned.index()
    )));
    assert!(full.ends_with(&format!("total 0 {used} {used}\n")));
    assert_eq!(full.matches("\nend ").count(), 4);
    assert_eq!(full.matches("\nseat ").count(), 16);
    let (result, exact, status) = run(FIRST, used);
    result.unwrap();
    assert_eq!(exact, full);
    assert_eq!(status, format!("charged {used} 0\n"));
    let (result, partial, status) = run(FIRST, used - 1);
    let why = result.unwrap_err().to_string();
    assert!(why.starts_with("stopped 0 3 ") && why.ends_with(&format!(" {used} 1 overrun")));
    let prefix = partial.strip_suffix(&format!("{why}\n")).unwrap();
    assert!(full.starts_with(prefix) && prefix.contains("\ngame 0 3 9\n"));
    assert!(status.is_empty());
    let both = format!("{FIRST}0 0 1 1 3 6 12 9\n");
    let (result, partial, status) = run(&both, used);
    let why = result.unwrap_err().to_string();
    assert!(why.starts_with("stopped 1 0 0 ") && why.ends_with(&format!(" 0 {used} 0 exhausted")));
    assert!(partial.starts_with(&full) && partial.ends_with(&format!("{why}\n")));
    assert!(status.is_empty());
}
