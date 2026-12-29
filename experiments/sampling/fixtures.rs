//! Discovery only. Labels describe stress strata, never inputs to a decision.
use super::{
    baseline,
    game::{self, Game, Phase},
    positions,
};
use crate::{Bid, BidAction};
use std::io::Write;

const GROUPS: &[&str] = &[
    "ordinary_bid",
    "ordinary_play",
    "opening",
    "alone",
    "early",
    "late",
    "forced",
    "troel_holder",
    "troel_other",
    "troela_holder",
    "troela_other",
    "troel_lead",
    "troela_lead",
    "troel_overcalled",
    "troela_overcalled",
    "exchange",
    "swapped",
    "refused",
    "open",
    "new_void",
    "multi_void",
    "troel_void",
    "troela_void",
];
const LIMIT: u64 = 16384;

pub(super) fn groups(g: &Game) -> usize {
    if g.phase == Phase::Play {
        baseline::card_choices(g, false).kept.len() as usize
    } else {
        g.legal().len()
    }
}

fn eligible(g: &Game, picker: bool) -> bool {
    if picker {
        g.phase == Phase::Exchange || (g.phase == Phase::Play && g.actor() != Some(0))
    } else {
        g.bidding() || g.phase == Phase::Play
    }
}

fn declaration(seed: u64, name: &str, suffix: &str) -> Result<Vec<Vec<usize>>, String> {
    let mut g = Game::deal(seed);
    let Some((kind, caller, _)) = g.declaration else {
        return Ok(vec![]);
    };
    if !kind.eq_ignore_ascii_case(name) {
        return Ok(vec![]);
    };
    let mut prefix = vec![];
    if matches!(suffix, "holder" | "other") {
        let p = g.actor().unwrap();
        let partner = g
            .auction
            .standing_contract(&g.hands)?
            .unwrap()
            .partner
            .unwrap()
            .0;
        if p == caller || (p == partner) != (suffix == "holder") {
            return Ok(vec![]);
        };
        return Ok(vec![prefix]);
    }
    if suffix == "overcalled" {
        let id = game::bid_id(Bid {
            action: BidAction::MiserieOpTafel,
            trump: None,
        });
        g.step(id)?;
        prefix.push(id);
    }
    // End the auction by asking the table which seat is still up.
    while g.bidding() {
        let id = game::bid_id(Bid {
            action: BidAction::Pass,
            trump: None,
        });
        g.step(id)?;
        prefix.push(id);
    }
    if suffix == "overcalled" {
        return Ok(vec![prefix]);
    }
    let [only] = g.legal()[..] else {
        return Err("missing compulsory lead".into());
    };
    let before = prefix.clone();
    g.step(only)?;
    prefix.push(only);
    Ok(vec![before, prefix])
}

fn candidates(seed: u64, group: &str) -> Result<Vec<Vec<usize>>, String> {
    if let Some((name, suffix)) = group.split_once('_') {
        if matches!(name, "troel" | "troela") && suffix != "void" {
            return declaration(seed, name, suffix);
        }
    }
    let scenario = match group {
        "new_void" | "multi_void" => "void",
        "troel_void" => "troel",
        "troela_void" => "troela",
        other => other,
    };
    let Some((prefix, _, _, _, _, _, _)) = positions::generate(seed, scenario)? else {
        return Ok(vec![]);
    };
    let g = positions::replay(seed, &prefix)?;
    let constraints = g.voids.iter().map(|mask| mask.count_ones()).sum::<u32>();
    if group == "new_void" {
        let mut earlier = Game::deal(seed);
        for (i, &id) in prefix.iter().enumerate() {
            let previous = earlier.voids;
            earlier.step(id)?;
            if previous != earlier.voids {
                return Ok(vec![prefix[..i].to_vec(), prefix[..=i].to_vec()]);
            }
        }
        return Ok(vec![]);
    }
    let ok = match group {
        "multi_void" => constraints >= 2,
        "troel_void" | "troela_void" => constraints > 0,
        "forced" => g.records.len() >= 32,
        "early" => constraints == 0 && g.declaration.is_none(),
        "swapped" => g.exchange.is_some(),
        "refused" => !g.refused.is_empty(),
        _ => true,
    };
    Ok(if ok { vec![prefix] } else { vec![] })
}

pub(super) fn csv<T: ToString>(xs: &[T]) -> String {
    if xs.is_empty() {
        return "-".into();
    }
    xs.iter()
        .map(ToString::to_string)
        .collect::<Vec<_>>()
        .join(",")
}

pub(super) fn describe(id: u64, group: &str, seed: u64, prefix: &[usize], g: &Game) -> String {
    let (kind, caller, partner) = g
        .declaration
        .map_or(("-", 4, 4), |(k, c, p)| (k, c, p.unwrap_or(4)));
    format!(
        "view {id} {group} {seed} {} {} {:?} {} {} {} {} {} {} {kind} {caller} {partner} {} {} {}",
        csv(prefix),
        g.actor().unwrap(),
        g.phase,
        positions::fingerprint(g),
        g.records.len(),
        groups(g),
        csv(&g.legal()),
        csv(&g.voids),
        csv(&g.public.map(|h| h.len())),
        g.contract().replace(' ', "_"),
        g.exchange.is_some() as u8,
        g.refused.len()
    )
}

pub(super) fn discover(
    out: &mut impl Write,
    picker: bool,
    target: usize,
) -> Result<(), Box<dyn std::error::Error>> {
    for (i, &group) in GROUPS.iter().enumerate() {
        let mut n = 0;
        let mut tried = 0;
        let applicable = if picker {
            !matches!(group, "opening" | "alone" | "ordinary_bid")
                && !group.ends_with("_holder")
                && !group.ends_with("_other")
        } else {
            group != "exchange"
        };
        if applicable {
            for j in 0..LIMIT {
                tried += 1;
                let seed = (0xdc40u64 << 48) + ((i as u64) << 16) + j;
                let prefixes = candidates(seed, group)?;
                if prefixes.is_empty() {
                    continue;
                }
                let games = prefixes
                    .iter()
                    .map(|ids| positions::replay(seed, ids))
                    .collect::<Result<Vec<_>, _>>()?;
                if !games.iter().all(|g| eligible(g, picker)) {
                    continue;
                }
                for (offset, (g, ids)) in games.iter().zip(&prefixes).enumerate() {
                    let id = (i * 32 + 2 * n + offset) as u64;
                    writeln!(out, "{}", describe(id, group, seed, ids, g))?;
                }
                n += 1;
                if n == target {
                    break;
                }
            }
        }
        writeln!(out, "support {group} {n} {tried}")?;
    }
    Ok(())
}
