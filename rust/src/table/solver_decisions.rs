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

pub(super) fn run(relead: bool) -> Result<(), String> {
    let (base, target) = if relead {
        (0xebe3_0000_0000_0000u64, 768)
    } else {
        (0xebe2_0000_0000_0000u64, 1536)
    };
    let mut n = 0;
    for seed in base..base + 32768 {
        // Balance the twelve depth/turn cells and cycle through partners.
        let depth = 4 + n % 3;
        let turn = if relead { 3 } else { (n / 3) % 4 };
        let partner = if relead { (n / 3) % 3 } else { (n / 12) % 3 };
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
            let k = (i + n + n / 12) % 2;
            rows[k] = Some(if k == 1 {
                estimate(&g, key, 20, Mode::Fast)?
            } else if relead {
                let (r, s, b) = common(&g, key)?;
                shadow = s;
                gap = b;
                r
            } else {
                private(&g, key, 20)?
            });
        }
        let [a, b] = rows.map(Option::unwrap);
        let pick = |r: &ResultRow| r.pick.unwrap_or(cards[0].index() as usize);
        let (control, trial) = if relead { (&b, &a) } else { (&a, &b) };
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
