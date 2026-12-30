//! Private card choice experiments on scripted joined Vraag endings.
use super::*;

fn keeps_lead(mut pos: Position, c: Card) -> bool {
    let actor = pos.next;
    pos.play(c);
    pos.next == actor
}

// Fourth hand winning the trick immediately plays again. The same remaining
// cards in the same order are available in every layout. Force one common
// next lead there. A losing card has no extra decision to constrain.
fn lines(pos: Position, h: [Hand; 4], cards: &[Card]) -> Result<[[i32; 5]; 6], String> {
    let mut values = [[0; 5]; 6];
    let mut others = Vec::new();
    for (j, &card) in cards.iter().enumerate() {
        let (next, hands) = after(pos, h, card);
        if next.next == pos.next {
            let leads: Vec<_> = hands[next.next as usize].cards().collect();
            let x = fast::values(next, hands, &leads)?;
            values[j][..leads.len()].copy_from_slice(&x[..leads.len()]);
        } else {
            others.push(card);
        }
    }
    if !others.is_empty() {
        let scores = fast::values(pos, h, &others)?;
        for (c, v) in others.into_iter().zip(scores) {
            let j = cards.iter().position(|&a| a == c).unwrap();
            values[j] = [v; 5];
        }
    }
    Ok(values)
}

fn best(values: &[i64]) -> usize {
    (0..values.len()).min_by_key(|&j| -values[j]).unwrap()
}

// Compare max of sums with sum of maxima on exactly the same layouts.
fn common(g: &Game, key: u64) -> Result<(ResultRow, usize, i64), String> {
    let start = Instant::now();
    let clock = Plan::timed(start, 20, key).budget();
    let pos = g.position();
    assert!(matches!(pos.left, 13 | 17 | 21));
    let cols = pos.left as usize / 4;
    let cards: Vec<_> = baseline::card_choices(g, false).kept.cards().collect();
    let bank = sampler(g)?;
    let mut left = bank.layouts();
    let mut rng = StdRng::seed_from_u64(key);
    let mut swaps = HashMap::new();
    let mut counts = [[0i64; 5]; 6];
    let mut free = [0i64; 6];
    let mut draws = 0;
    while left > 0 && clock.available() {
        let Some(row) = clock.run(|| {
            let h = unique(&bank, &mut rng, &mut swaps, &mut left)?;
            let x = lines(pos, h, &cards)?;
            budget::check_time()?;
            Ok(x)
        })?
        else {
            break;
        };
        for j in 0..cards.len() {
            for k in 0..cols {
                counts[j][k] += i64::from(row[j][k]);
            }
            free[j] += i64::from(*row[j][..cols].iter().max().unwrap());
        }
        draws += 1;
    }
    let fixed = counts.map(|v| *v[..cols].iter().max().unwrap());
    let f = best(&free[..cards.len()]);
    let j = best(&fixed[..cards.len()]);
    let gap = free[f] - fixed[j];
    assert!(gap >= 0);
    drop(swaps);
    drop(bank);
    Ok((
        ResultRow {
            pick: (draws > 0).then_some(cards[j].index() as usize),
            draws,
            common: 0,
            micros: start.elapsed().as_micros(),
        },
        cards[f].index() as usize,
        gap,
    ))
}

fn situation(g: &Game, cards: &[Card]) -> &'static str {
    let Some(lead) = g.trick.lead_suit() else {
        return "lead";
    };
    if cards[0].suit == lead {
        "follow"
    } else if cards
        .iter()
        .any(|c| Some(c.suit) == g.position().spec.trump)
    {
        "void_trump"
    } else {
        "discard"
    }
}

pub(super) fn run(study: &str) -> Result<(), String> {
    let shortcut = study == "shortcut";
    let relead = study == "relead";
    let second = matches!(study, "second" | "second_long");
    let ms = if shortcut || study == "second_long" {
        100
    } else {
        20
    };
    let (base, target) = if shortcut {
        (0xebfe_0000_0000_0000u64, 2592)
    } else if second {
        (0xebfc_0000_0000_0000u64, 864)
    } else if relead {
        (0xebe3_0000_0000_0000u64, 768)
    } else {
        (0xebe2_0000_0000_0000u64, 1536)
    };
    let mut n = 0;
    for seed in base..base + 32768 {
        // Balance the twelve depth/turn cells and cycle through partners.
        let depth = 4 + n % 3;
        let turn = if second {
            1
        } else if relead {
            3
        } else {
            (n / 3) % 4
        };
        let partner = if relead || second {
            (n / 3) % 3
        } else {
            (n / 12) % 3
        };
        let Some(g) = joined(seed, partner, 4 * depth - turn)? else {
            continue;
        };
        let pos = g.position();
        let cards: Vec<_> = baseline::card_choices(&g, false).kept.cards().collect();
        if cards.len() < 2 || (relead && !cards.iter().any(|&c| keeps_lead(pos, c))) {
            continue;
        }
        let key = seed ^ 0x4ab5_270b_4b06_a79d;
        let mut rows = [const { None }; 2];
        let mut shadow = 0;
        let mut gap = 0;
        for i in 0..2 {
            // Every nine consecutive second-hand choices cover all depths
            // and partner offsets. Reverse order again on the longer clock.
            let k = if second {
                (i + n + usize::from(ms == 100)) % 2
            } else {
                (i + n + n / 12) % 2
            };
            rows[k] = Some(if k == 1 {
                estimate(
                    &g,
                    key,
                    ms,
                    if shortcut { Mode::Shortcut } else { Mode::Fast },
                )?
            } else if relead {
                let (r, s, b) = common(&g, key)?;
                shadow = s;
                gap = b;
                r
            } else {
                private(&g, key, ms)?
            });
        }
        let [a, b] = rows.map(Option::unwrap);
        let pick = |r: &ResultRow| r.pick.unwrap_or(cards[0].index() as usize);
        let (control, trial) = if relead { (&b, &a) } else { (&a, &b) };
        if shortcut {
            gap = trial.common as i64;
        }
        if !relead {
            shadow = pick(control);
        }
        let mut scores = HashMap::new();
        let actor = seats(pos).iter().position(|&p| p == pos.next).unwrap();
        let mut line = format!(
            "{seed} {depth} {turn} {actor} {} {} {gap}",
            situation(&g, &cards),
            cards.len()
        );
        // Lock all choices before settling on the synthetic deal.
        for r in [control, trial] {
            line.push_str(&format!(
                " {} {} {}",
                r.micros,
                r.draws,
                u8::from(r.pick.is_none())
            ));
        }
        for id in [pick(control), pick(trial), shadow] {
            if let std::collections::hash_map::Entry::Vacant(slot) = scores.entry(id) {
                slot.insert(settle(g.clone(), id, seed ^ 0xfaca_41de_a9ae_d725)?);
            }
            line.push_str(&format!(" {id} {}", scores[&id]));
        }
        println!("{line}");
        n += 1;
        if n == target {
            break;
        }
    }
    assert_eq!(n, target);
    Ok(())
}

#[test]
fn free_relead_recovers_solver_for_every_card() {
    let mut cases = [0; 2];
    for i in 0..96 {
        let Some(g) = joined(
            0xebe4_0000_0000_0000 + i,
            i as usize % 3,
            13 + 4 * ((i / 3) % 3) as usize,
        )
        .unwrap() else {
            continue;
        };
        let pos = g.position();
        let cards: Vec<_> = pos.legal(g.hands[pos.next as usize]).cards().collect();
        let direct = fast::values(pos, g.hands, &cards).unwrap();
        let paths = lines(pos, g.hands, &cards).unwrap();
        for (j, &c) in cards.iter().enumerate() {
            cases[usize::from(keeps_lead(pos, c))] += 1;
            assert_eq!(
                direct[j],
                *paths[j][..pos.left as usize / 4].iter().max().unwrap()
            );
        }
    }
    assert!(cases.iter().all(|&n| n > 0));
}

// One Rayon task per independent board. The actual decision streams have
// fixed width one. No deadline or shared tree can depend on worker order.
pub(super) fn parallel(study: &str) -> Result<(), String> {
    use rayon::prelude::*;
    let (base, blocks) = match study {
        "consensus" => (0xebfd_0000_0000_0000u64, 384),
        "fixed_cards" => (0xebe5_0000_0000_0000u64, 384),
        "signals" => (0xebe6_0000_0000_0000, 384),
        "roles" => (0xebe8_0000_0000_0000, 64),
        "mixed_roles" => (0xebe9_0000_0000_0000, 64),
        _ => unreachable!(),
    };
    for block in 0..blocks {
        let start = block * 64;
        let rows: Result<Vec<_>, String> = (start..start + 64usize)
            .into_par_iter()
            .map(|i| {
                if study.ends_with("roles") {
                    roles(base + i as u64, i, study == "mixed_roles")
                } else {
                    board(base, i, study)
                }
            })
            .collect();
        for row in rows? {
            println!("{row}");
        }
    }
    Ok(())
}

fn board(base: u64, i: usize, study: &str) -> Result<String, String> {
    let signals = study == "signals";
    let seed = base + i as u64;
    let depth = 4 + i % 3;
    let turn = (i / 3) % 4;
    let Some(g) = joined(seed, (i / 12) % 3, depth * 4 - turn)? else {
        return Ok(format!("{seed} skip"));
    };
    let choices = baseline::card_choices(&g, false);
    let cards: Vec<_> = choices.kept.cards().collect();
    if (!signals && cards.len() < 2) || (signals && g.legal().len() == cards.len()) {
        return Ok(format!("{seed} forced"));
    }
    let pos = g.position();
    let role = seats(pos).iter().position(|&a| a == pos.next).unwrap();
    let header = format!("{seed} {depth} {turn} {role} {}", situation(&g, &cards));
    let key = seed ^ 0x4ab5_270b_4b06_a79d;
    let mut plan = Plan::timed(Instant::now(), 1, key);
    plan.fixed = 32;
    let pick = baseline::select(&g, plan, &mut Policy::RustA.work(), None)?;
    let follow = seed ^ 0xfaca_41de_a9ae_d725;
    if signals {
        let group = choices.members(Card::from_index(pick as u8));
        if group.len() == 1 {
            return Ok(format!("{seed} singleton"));
        }
        let mut line = header;
        let partner = (0..4)
            .find(|&p| p != pos.next && side(pos, p) == side(pos, pos.next))
            .unwrap();
        for c in [group.cards().next().unwrap(), group.cards().last().unwrap()] {
            // Physical identity is the intervention. Do not randomize it again.
            let mut clone = g.clone();
            clone.step(c.index() as usize)?;
            let end = continue_play(clone, &mut StdRng::seed_from_u64(follow))?;
            let reply = end
                .records
                .iter()
                .skip(g.records.len() + 1)
                .take(3 - turn)
                .find(|(p, _)| *p == partner)
                .map_or(99, |(_, c)| c.index());
            let value = end.scores()?[pos.next as usize] as i32;
            line.push_str(&format!(" {} {value} {reply}", c.index()));
        }
        return Ok(line);
    }
    let (n, [low, high], stable) = fixed_solver(&g, key, &cards, 256)?;
    let ids = [pick, low, high];
    let mut line = header;
    line.push_str(&format!(" {n}"));
    let mut points = HashMap::new();
    for id in ids {
        if let std::collections::hash_map::Entry::Vacant(slot) = points.entry(id) {
            slot.insert(settle(g.clone(), id, follow)?);
        }
        line.push_str(&format!(" {id} {}", points[&id]));
    }
    if study == "consensus" {
        line.push_str(&format!(" {}", u8::from(stable)));
    }
    Ok(line)
}

#[test]
fn parallel_boards_match_serial() {
    use rayon::prelude::*;
    let pool = rayon::ThreadPoolBuilder::new()
        .num_threads(3)
        .build()
        .unwrap();
    for signals in [false, true] {
        let one = |i| {
            board(
                0xebe7_0000_0000_0000,
                i,
                if signals { "signals" } else { "consensus" },
            )
            .unwrap()
        };
        let serial: Vec<_> = (0..24).map(one).collect();
        assert!(serial.iter().any(|r| r.split_whitespace().count() > 2));
        let parallel: Vec<_> = pool.install(|| (0..24).into_par_iter().map(one).collect());
        assert_eq!(serial, parallel);
    }
}

// Both disjoint groups must strictly prefer the pooled winner.
pub(super) fn consensus(first: &[i64], total: &[i64]) -> bool {
    let b = best(total);
    (0..total.len())
        .all(|i| i == b || (first[b] > first[i] && total[b] - first[b] > total[i] - first[i]))
}

#[test]
fn ties_and_disagreement_defer_to_private_search() {
    assert!(consensus(&[-1, 0, -1], &[-4, -2, -5]));
    assert!(!consensus(&[0, 0], &[1, 0]));
    assert!(!consensus(&[1, 0], &[1, 0]));
    assert!(!consensus(&[2, 0], &[1, 0]));
    assert!(!consensus(&[0, 2], &[0, 0]));
}

pub(in crate::table) fn fixed_solver(
    g: &Game,
    key: u64,
    cards: &[Card],
    limit: usize,
) -> Result<(usize, [usize; 2], bool), String> {
    let pos = g.position();
    let bank = sampler(g)?;
    let mut left = bank.layouts();
    let mut rng = StdRng::seed_from_u64(key);
    let mut swaps = HashMap::new();
    let mut totals = [0i64; 6];

    let mut n = 0;
    let mut ids = [0; 2];
    let mut first = [0i64; 6];
    let mut stable = false;
    for (id, limit) in ids.iter_mut().zip([32, limit]) {
        while n < limit && left > 0 {
            let h = unique(&bank, &mut rng, &mut swaps, &mut left)?;
            let scores = fast::values(pos, h, cards)?;
            for (sum, x) in totals.iter_mut().zip(scores) {
                *sum += i64::from(x)
            }
            n += 1;
            if n == 16 {
                first = totals;
            }
            if n == 32 {
                stable = consensus(&first[..cards.len()], &totals[..cards.len()]);
            }
        }
        *id = cards[best(&totals[..cards.len()])].index() as usize;
    }

    Ok((n, ids, stable))
}

// Absolute public play index pairs the streams even after divergence.
// First run is all private. Then change just one player at a time.
fn roles(seed: u64, i: usize, mixed: bool) -> Result<String, String> {
    let (g, mask, status) = prefix(seed, i, mixed)?;
    let mut line = format!("{seed} {mask} {status}");
    if status != "joined" {
        return Ok(line);
    }
    let order = seats(g.position());
    for seat in order {
        line.push_str(&format!(" {seat}"))
    }
    for target in [
        None,
        Some(order[0]),
        Some(order[1]),
        Some(order[2]),
        Some(order[3]),
    ] {
        let mut table = g.clone();
        let mut calls = 0;
        let mut samples = 0;
        while table.phase == Phase::Play {
            let cards = baseline::card_choices(&table, false).kept;
            let (key, alias) =
                budget::sweep_seeds(seed ^ 0xad12_b7aa_b201_005e, table.records.len() as u64);
            let id = if cards.len() == 1 {
                cards.cards().next().unwrap().index() as usize
            } else if Some(table.position().next) == target {
                let (n, [_, id], _) =
                    fixed_solver(&table, key, &cards.cards().collect::<Vec<_>>(), 256)?;
                calls += 1;
                samples += n;
                id
            } else {
                let mut plan = Plan::timed(Instant::now(), 1, key);
                plan.fixed = 32;
                baseline::select(&table, plan, &mut Policy::RustA.work(), None)?
            };
            let physical = Policy::RustA.execute(&table, &table.legal(), id, alias);
            table.step(physical)?;
        }
        let score = table.scores()?[order[0] as usize] as i32;
        line.push_str(&format!(" {score} {calls} {samples}"));
    }
    Ok(line)
}

#[test]
fn role_control_uses_real_auction() {
    let seed = 0xebea_0000_0000_0000;
    for i in 0..48 {
        let row = roles(seed + i, i as usize, false).unwrap();
        let v: Vec<_> = row.split_whitespace().collect();
        if v[2] == "joined" {
            assert_eq!(v.len(), 22);
            assert_eq!(&v[8..10], ["0", "0"]);
            assert_eq!(row, roles(seed + i, i as usize, false).unwrap());
            return;
        }
    }
    panic!("expected at least one joined Vraag")
}

#[cfg(test)]
#[path = "rank_signal.rs"]
mod rank_signal;
