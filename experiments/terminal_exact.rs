//! Bridge-style terminal labels from the archived exact solver.
use super::{fast, side, Plan, Solver};
use crate::{
    table::{
        game::{Game, Phase},
        positions,
    },
    ContractKind,
};
use std::collections::HashSet;
use std::time::Instant;

#[path = "terminal_wire.rs"]
mod terminal_wire;
use terminal_wire::Branch;

#[test]
#[ignore = "score the same frozen contracts with perfect information"]
fn exact_returns() -> Result<(), Box<dyn std::error::Error>> {
    let requests = std::fs::read_to_string(std::env::var("WIEZEN_TERMINAL_INPUT")?)?;
    let mut ids = HashSet::new();
    for row in requests.lines() {
        let r = Branch::parse(row)?;
        if !ids.insert(r.id.clone()) {
            return Err("duplicate terminal branch".into());
        }
        let mut game = Game::deal(r.seed);
        for &action in &r.path {
            if matches!(game.phase, Phase::Play | Phase::Done) {
                return Err("action after the frozen auction ended".into());
            }
            game.step(action)?;
        }
        let start = Instant::now();
        let kind = game.contract().replace(' ', "_");
        let (status, points, proof, nodes) = if game.phase == Phase::Done && game.spec.is_none() {
            if r.view != "redeal" {
                return Err("redeal not present in the frozen terminal".into());
            }
            ("redeal", Some(0), "-", 0)
        } else {
            if game.phase != Phase::Play
                || !game.records.is_empty()
                || positions::fingerprint(&game) != r.view
            {
                return Err("the archived solver reconstructed a different terminal".into());
            }
            let pos = game.position();
            let clock = Plan::timed(start, 1000, r.seed).budget();
            if matches!(
                pos.spec.kind,
                ContractKind::VraagWithPartner | ContractKind::VraagAlone
            ) {
                let solved =
                    clock.run(|| fast::opening::probe(pos, game.hands, 3, Some(10_000_000)))?;
                match solved {
                    None => ("clock", None, "-", 0),
                    Some([threshold, _, tricks, nodes]) => {
                        let proof = match threshold {
                            0 => "down",
                            1 => "made",
                            _ => "-",
                        };
                        if tricks == 99 {
                            ("nodes", None, proof, nodes)
                        } else {
                            let mut won = [0; 4];
                            won[pos.spec.declarer.0 as usize] = tricks as u8;
                            let defender = (0..4).find(|&p| !side(pos, p)).ok_or("no defender")?;
                            won[defender as usize] = 13 - tricks as u8;
                            ("exact", Some(pos.spec.scores(won)?[r.seat]), proof, nodes)
                        }
                    }
                }
            } else if pos.spec.independent.iter().filter(|&&b| b).count() > 1 {
                ("unsupported", None, "-", 0)
            } else {
                let mut solver = Solver::new(pos)?;
                solver.actor = r.seat as u8;
                let compact = Plan::timed(start, 250, r.seed).budget();
                let result = compact.run(|| solver.value(pos, game.hands, i32::MIN, i32::MAX))?;
                if let Some(points) = result {
                    ("exact", Some(points), "-", solver.nodes)
                } else {
                    ("clock", None, "-", solver.nodes)
                }
            }
        };
        println!(
            "dd {} {kind} {status} {} {proof} {nodes} {}",
            r.id,
            points.map_or("-".to_owned(), |p| p.to_string()),
            start.elapsed().as_micros()
        );
    }
    println!("dd_complete {}", ids.len());
    Ok(())
}
