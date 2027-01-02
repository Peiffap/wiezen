//! Matched opening benchmark on auctions frozen by the live bidder.
use super::*;
use crate::{
    budget::Plan,
    table::{
        game::{Game, Phase},
        ordered_fixtures::fixed,
        player::Policy,
        positions,
    },
};
use std::time::Instant;

#[derive(Clone, Copy, PartialEq, Eq)]
enum Variant {
    Packed,
    Cash,
}

type Measurement = (Option<i32>, u64, u128);

fn measure(
    g: &Game,
    seat: usize,
    variant: Option<Variant>,
    milliseconds: u64,
) -> Result<Measurement, String> {
    let start = Instant::now();
    let clock = Plan::timed(start, milliseconds, 0).budget();
    let position = g.position();
    let mut search = Search::new(position);
    match variant {
        Some(Variant::Packed) => search.packed = packed::Owners::new(g.hands),
        Some(Variant::Cash) => search.cash_across_suits = true,
        None => (),
    }
    let outcome = clock.run(|| search.continuation(position, g.hands))?;
    Ok((
        outcome.map(|v| v[seat]),
        search.nodes,
        start.elapsed().as_micros(),
    ))
}

fn private(mut g: Game, actor: usize, seed: u64) -> Result<(i32, u128), String> {
    let start = Instant::now();
    let policy = Policy::RustA;
    let mut work = policy.work();
    while g.phase == Phase::Play {
        let legal = g.legal();
        let card = if let [only] = legal.as_slice() {
            *only
        } else {
            let stream = (seed ^ 0x8ebe_d34f_5c07_21a6).wrapping_add(g.records.len() as u64);
            let chosen = fixed(&g, stream, 8, &mut work)?;
            policy.execute(&g, &legal, chosen, stream)
        };
        g.step(card)?;
    }
    Ok((g.scores()?[actor] as i32, start.elapsed().as_micros()))
}

pub(super) fn number<T: std::str::FromStr>(field: &str) -> Result<T, String> {
    field
        .parse()
        .map_err(|_| format!("invalid frozen field: {field}"))
}

pub(super) fn opening(row: &str) -> Result<(&str, u64, usize, Game), String> {
    let fields: Vec<_> = row.split_whitespace().collect();
    if fields.len() < 7 {
        return Err("incomplete terminal branch".into());
    }
    let seed = number(fields[1])?;
    let seat = number(fields[2])?;
    let mut game = Game::deal(seed);
    for action in &fields[6..] {
        if matches!(game.phase, Phase::Play | Phase::Done) {
            return Err("record extends past the auction".into());
        }
        game.step(number(action)?)?;
    }
    let matches_state = match game.phase {
        Phase::Done => game.spec.is_none() && fields[5] == "redeal",
        Phase::Play => positions::fingerprint(&game) == fields[5],
        _ => false,
    };
    if seat >= 4 || !matches_state {
        return Err(format!("different terminal deal: {}", fields[0]));
    }
    Ok((fields[0], seed, seat, game))
}

#[test]
fn terminal_replay_validates_redeal_marker() {
    let row = "redeal 15769143809907048452 2 52 2 redeal 52 52 52 52";
    let (_, _, _, game) = opening(row).unwrap();
    assert_eq!(game.scores().unwrap(), [0.; 4]);
    assert!(opening(&row.replace(" redeal ", " 0000000000000000 ")).is_err());
}

#[test]
#[ignore = "matched terminal clock test on a sealed synthetic auction bank"]
fn matched_openings() -> Result<(), Box<dyn std::error::Error>> {
    let variant = match std::env::var("WIEZEN_DD_VARIANT").as_deref() {
        Ok("cash") => Variant::Cash,
        _ if packed::Owners::available() => Variant::Packed,
        _ => return Err("packed key benchmark requires BMI2".into()),
    };
    if rayon::current_num_threads() != 1 {
        return Err("benchmark requires one worker".into());
    }
    let requests = std::fs::read_to_string(std::env::var("WIEZEN_TERMINAL_INPUT")?)?;
    let mut count = 0;
    for row in requests.lines() {
        let (id, seed, seat, game) = opening(row)?;
        if game.spec.is_none_or(|s| {
            !matches!(
                s.kind,
                ContractKind::VraagWithPartner | ContractKind::VraagAlone
            )
        }) {
            continue;
        }
        if game.phase != Phase::Play {
            return Err("Vraag auction did not reach play".into());
        }
        let reverse = count % 2 == 1;
        let first = measure(&game, seat, reverse.then_some(variant), 1000)?;
        let second = measure(&game, seat, (!reverse).then_some(variant), 1000)?;
        let (control, candidate) = if reverse {
            (second, first)
        } else {
            (first, second)
        };
        if let (Some(a), Some(b)) = (control.0, candidate.0) {
            assert_eq!(a, b, "{id}");
            if variant == Variant::Packed {
                assert_eq!(control.1, candidate.1, "{id}");
            }
        }
        let (cheap, private_us) = private(game, seat, seed)?;
        let optional = |v: Option<i32>| v.map_or_else(|| "-".into(), |x| x.to_string());
        println!(
            "bench {id} {} {} {} {} {} {} {cheap} {private_us}",
            optional(control.0),
            control.1,
            control.2,
            optional(candidate.0),
            candidate.1,
            candidate.2
        );
        count += 1;
    }
    println!("benchmark_complete {count}");
    Ok(())
}
