//! Synthetic file driver for the existing match loop. See docs/FIXED_DUPLICATE_WIRE.md.
use super::{ordered, validate, Budget, Call, Decision, Game, Ledger, Rotation};
use crate::{
    auction, budget,
    decision::CardChoices,
    table::{table_root, tournament::paid_keys},
};
use std::{
    collections::{HashMap, HashSet},
    env,
    fmt::{Display, Write as _},
    fs,
    io::{self, Write},
};

type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;
type Request = (u64, u64, u64, u64, [u8; 4]);

fn csv(values: impl IntoIterator<Item = impl Display>) -> String {
    let mut field = String::new();
    for value in values {
        if !field.is_empty() {
            field.push(',');
        }
        write!(field, "{value}").unwrap();
    }
    field
}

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
            let menu = csv(&call.legal);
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
fn requests(input: &str, max_sweeps: u64) -> Result<Vec<Request>> {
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
        if !(1..=max_sweeps).contains(&bids)
            || !(1..=max_sweeps).contains(&cards)
            || !tiers.insert((id, bids, cards))
            || *boards.entry(id).or_insert((seed, masks)) != (seed, masks)
            || *seeds.entry(seed).or_insert(id) != id
        {
            return Err("invalid duplicate settings or reused board".into());
        }
        requests.push((id, seed, bids, cards, masks));
    }
    if requests.is_empty() {
        return Err("expected duplicate requests".into());
    }
    Ok(requests)
}

fn rows(input: &str, out: &mut impl Write, status: &mut impl Write, limit: u64) -> Result<()> {
    if limit == 0 {
        return Err("expected positive visit limit".into());
    }
    let mut cost = Budget {
        bids: 0,
        cards: 0,
        ledger: Ledger {
            limit: Some(limit),
            used: 0,
        },
    };
    for (i, (id, seed, bids, cards, masks)) in requests(input, 4096)?.into_iter().enumerate() {
        cost.bids = bids;
        cost.cards = cards;
        board(&mut cost, id, seed, masks, i, out, drop)?;
    }
    let used = cost.ledger.used;
    writeln!(status, "charged {used} {}", limit - used)?;
    Ok(())
}

// Expand deterministic parents only. No game, deal sampling or inference.
// The same paid ordinal can have different phases on diverging paths.
const SLOTS: usize = 128;
const SWEEPS: usize = 32;

fn keys(input: &str, out: &mut impl Write) -> Result<()> {
    let mut seen = HashSet::new();
    for (id, seed, ..) in requests(input, SWEEPS as u64)? {
        if !seen.insert(id) {
            continue;
        }
        writeln!(out, "root {id} {seed} {}", table_root(seed))?;
        let mut next_key = paid_keys(seed);
        for j in 0..SLOTS {
            let k = next_key();
            let alias = CardChoices::physical_seed(k);
            writeln!(out, "key {id} {j} {k} {alias}")?;
            let sweeps = std::array::from_fn::<_, SWEEPS, _>(|i| budget::sweep_seeds(k, i as u64));
            let deals = csv(sweeps.map(|s| s.0));
            let rolls = csv(sweeps.map(|s| s.1));
            let parents = csv(sweeps.map(|s| auction::evidence_seed(s.1)));
            writeln!(out, "sweeps {id} {j} {deals} {rolls} {parents}")?;
            let settings = ordered::Config::candidate(k, false).outer;
            let events = csv((0..SLOTS).map(|h| settings.event_seed(h)));
            writeln!(out, "events {id} {j} {} {events}", settings.seed)?;
        }
    }
    out.flush()?;
    Ok(())
}

#[test]
#[ignore = "deterministic reservations only, see docs/FIXED_DUPLICATE_WIRE.md"]
fn duplicate_keys() -> Result<()> {
    let input = fs::read_to_string(env::var("WIEZEN_DUPLICATE_INPUT")?)?;
    let mut out = io::BufWriter::new(fs::File::create_new(env::var("WIEZEN_DUPLICATE_OUTPUT")?)?);
    keys(&input, &mut out)
}

// Historical traces can omit forced steps or even the entire legal menu.
// Reserve the whole paid prefix once per deal, without constructing a Game.
fn prefixes(input: &str, out: &mut impl Write) -> Result<usize> {
    let mut previous = None;
    let mut rows = 0;
    for line in input.lines() {
        let seed = line.parse::<u64>()?;
        if seed.to_string() != line || previous.is_some_and(|p| p >= seed) {
            return Err("expected strictly increasing decimal deal seeds".into());
        }
        previous = Some(seed);
        let mut next = paid_keys(seed);
        out.write_all(&seed.to_le_bytes())?;
        out.write_all(&table_root(seed).to_le_bytes())?;
        for _ in 0..SLOTS {
            out.write_all(&next().to_le_bytes())?;
        }
        rows += 1;
    }
    if rows == 0 {
        return Err("empty tournament seed list".into());
    }
    out.flush()?;
    Ok(rows)
}

#[test]
#[ignore = "raw tournament stream audit only, see experiments/legacy_paid/README.md"]
fn historical_keys() -> Result<()> {
    let input = fs::read_to_string(env::var("WIEZEN_HISTORY_SEEDS")?)?;
    let file = fs::File::create_new(env::var("WIEZEN_HISTORY_KEYS")?)?;
    let rows = prefixes(&input, &mut io::BufWriter::new(&file))?;
    let bytes = file.metadata()?.len();
    assert_eq!(bytes, (rows * (2 + SLOTS) * 8) as u64);
    println!("exported {rows} {bytes}");
    Ok(())
}

#[test]
fn reject_ambiguous_tournament_inputs() {
    for input in ["", "01", "+1", "1\n1", "2\n0", "0\n\n1", FIRST] {
        assert!(prefixes(input, &mut io::sink()).is_err());
    }
    assert!(prefixes("0", &mut &mut [0_u8; 8][..]).is_err());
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

// Compare the preflight with the actual paid calls in the synthetic file.
// The original match checks also reconstruct the historical RNG independently.
fn check_keys(input: &str, trace: &str) {
    let mut out = Vec::new();
    keys(input, &mut out).unwrap();
    let mut records = std::str::from_utf8(&out).unwrap().lines();
    let root = 0x9d8f8c7c40e_u64;
    assert_eq!(records.next().unwrap(), format!("root 0 0 {root}"));
    let mut reserved = HashSet::from([0, root]);
    let mut paid = Vec::new();
    for j in 0..128 {
        let mut read = |tag: &str| {
            let line = records.next().unwrap();
            line.strip_prefix(&format!("{tag} 0 {j} "))
                .unwrap()
                .split_whitespace()
                .map(|column| {
                    column
                        .split(',')
                        .map(|x| x.parse::<u64>().unwrap())
                        .collect::<Vec<_>>()
                })
                .collect::<Vec<_>>()
        };
        let key = read("key");
        let sweeps = read("sweeps");
        let events = read("events");
        assert_eq!(key.iter().map(Vec::len).collect::<Vec<_>>(), [1, 1]);
        assert_eq!(
            sweeps.iter().map(Vec::len).collect::<Vec<_>>(),
            [32, 32, 32]
        );
        assert_eq!(events.iter().map(Vec::len).collect::<Vec<_>>(), [1, 128]);
        let k = key[0][0];
        paid.push(k);
        assert_eq!(key[1][0], k ^ 0x7261_6e6b_706c_6179);
        // Historical mappings on both sides of the L and H confirmation
        // boundaries. Neither the sweep nor the event ordinal restarts.
        for i in [0, 1, 7, 8, 15, 16, 31] {
            let offset = (i as u64).wrapping_mul(0x9e37_79b9_7f4a_7c15);
            let rollout = k ^ (i as u64 + 1).wrapping_mul(0xd6e8_feb8_6659_fd93);
            assert_eq!(sweeps[0][i], k.wrapping_add(offset));
            assert_eq!(sweeps[1][i], rollout);
            assert_eq!(sweeps[2][i], rollout ^ 0x3f122b82);
            assert_eq!(events[1][i], events[0][0] ^ 0xc653_48ef_0125_9b71 ^ offset);
        }
        assert_eq!(events[0][0], k ^ 0x2fee_8749_d38d_86b4);
        reserved.insert(key[1][0]);
        reserved.extend(sweeps.into_iter().chain(events).flatten());
    }
    assert!(records.next().is_none());
    assert_eq!(reserved.len(), 2 + 128 * 226);
    let mut raw = Vec::new();
    assert_eq!(prefixes("0\n", &mut raw).unwrap(), 1);
    assert_eq!(raw.len(), 130 * 8);
    for (bytes, word) in raw.chunks_exact(8).zip([0, root].iter().chain(&paid)) {
        assert_eq!(bytes, word.to_le_bytes());
    }
    // Recorded keys from the original #237 board-zero smoke.
    assert_eq!(
        paid[..2],
        [11_877_717_561_565_109_580_u64, 2_661_984_223_068_816_875]
    );
    let mut ordinal = 0;
    for line in trace.lines() {
        let mut fields = line.split_whitespace();
        match fields.next() {
            Some("game") => ordinal = 0,
            Some("call") => {
                assert_eq!(fields.nth(4).unwrap(), paid[ordinal].to_string());
                ordinal += 1;
            }
            _ => {}
        }
    }
}

#[test]
fn reject_invalid_schedules_and_tier_collisions_before_search() {
    let mut out = Vec::new();
    assert!(keys(&format!("{FIRST}0 0 33 1 3 6 12 9"), &mut out).is_err());
    assert!(out.is_empty());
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
    check_keys(&both, &full);
    let (result, partial, status) = run(&both, used);
    let why = result.unwrap_err().to_string();
    assert!(why.starts_with("stopped 1 0 0 ") && why.ends_with(&format!(" 0 {used} 0 exhausted")));
    assert!(partial.starts_with(&full) && partial.ends_with(&format!("{why}\n")));
    assert!(status.is_empty());
}
