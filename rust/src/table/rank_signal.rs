//! Test one public card. The next player must infer what else was available.
use super::*;
use crate::search::Evidence;

fn even(hand: Hand, card: Card) -> bool {
    hand.following(card.suit).len().is_multiple_of(2)
}

// Four times the likelihood ratio against uniform rank selection. The
// underlying decision to play this group is deliberately left unmodelled.
fn weights(hand: Hand, group: Hand, card: Card) -> [i64; 3] {
    let high = group.0.isolate_highest_one();
    let low = group.0.isolate_lowest_one();
    let [a, b] = if even(hand, card) {
        [high, low]
    } else {
        [low, high]
    };
    let mass = |x| {
        if x == 1u64 << card.index() {
            1 + 3 * i64::from(group.len())
        } else {
            1
        }
    };
    [4, mass(a), mass(b)]
}

#[derive(Debug, PartialEq, Default)]
struct Reading {
    total: i64,
    even: i64,
    values: [i64; 6],
    action: usize,
}

// 'before' carries public information only. Infer the sender's previous
// group from each new sample, never from their actual remaining cards.
fn read(
    before: Position,
    evidence: Evidence<'_>,
    c: Card,
    g: &Game,
    key: u64,
) -> Result<[Reading; 3], String> {
    let pos = g.position();
    let cards: Vec<_> = baseline::card_choices(g, false).kept.cards().collect();
    let bank = sampler(g)?;
    let mut left = bank.layouts();
    let mut swaps = HashMap::new();
    let mut rng = StdRng::seed_from_u64(key);
    let mut rows: [Reading; 3] = Default::default();
    for _ in 0..left.min(128) {
        let hands = unique(&bank, &mut rng, &mut swaps, &mut left)?;
        let mut prior = hands[before.next as usize];
        prior.insert(c)?;
        let legal = before.legal(prior);
        if !legal.contains(c) {
            return Err("illegal reconstructed sender card".into());
        }
        let group = evidence.choices(before, legal).members(c);
        let points = if cards.len() > 1 {
            fast::values(pos, hands, &cards)?
        } else {
            [0; 6]
        };
        for (row, w) in rows.iter_mut().zip(weights(prior, group, c)) {
            row.total += w;
            if even(prior, c) {
                row.even += w;
            }
            for (sum, p) in row.values.iter_mut().zip(points) {
                *sum += w * i64::from(p);
            }
        }
    }
    for row in &mut rows {
        assert!(row.total > 0);
        row.action = cards[best(&row.values[..cards.len()])].index() as usize;
    }
    Ok(rows)
}

fn case(i: usize) -> Result<String, String> {
    let seed = 0xec13_0000_0000_0000u64 + i as u64;
    let depth = 4 + i % 3;
    let turn = (i / 3) % 3;
    let Some(g) = joined(seed, (i / 9) % 3, 4 * depth - turn)? else {
        return Ok(format!("rank {seed} skip"));
    };
    let pos = g.position();
    let choices = baseline::card_choices(&g, false);
    let mut plan = Plan::timed(Instant::now(), 1, seed ^ 0x5ca7);
    plan.fixed = 32;
    let action = if choices.kept.len() == 1 {
        choices.kept.0.trailing_zeros() as usize
    } else {
        baseline::select(&g, plan, &mut Policy::RustA.work(), None)?
    };
    let group = choices.members(Card::from_index(action as u8));
    let context = situation(&g, &choices.kept.cards().collect::<Vec<_>>());
    let sender = g.hands[pos.next as usize];
    let mut line = String::new();
    // Integrate over every possible physical rank after one group search.
    for c in group.cards() {
        let mut next = g.clone();
        next.step(c.index() as usize)?;
        assert!(next.phase == Phase::Play);
        let readings = read(pos, baseline::evidence(&g), c, &next, seed ^ 0x675a)?;
        let allies = side(pos, pos.next) == side(pos, next.position().next);
        let [_, hi, lo] = weights(sender, group, c);
        let mut row = format!(
            "alias {seed} {depth} {turn} {context} {} {} {} {} {hi} {lo} {}",
            u8::from(allies),
            group.len(),
            c.index(),
            u8::from(even(sender, c)),
            baseline::card_choices(&next, false).kept.len()
        );
        let mut scores = HashMap::new();
        // The contribution of identical actions to a paired gap is zero.
        let same = readings.iter().all(|x| x.action == readings[0].action);
        for r in readings {
            let score = if same {
                0
            } else if let Some(&v) = scores.get(&r.action) {
                v
            } else {
                let v = settle(next.clone(), r.action, seed ^ 0x4ca3)?;
                scores.insert(r.action, v);
                v
            };
            row.push_str(&format!(" {} {} {} {score}", r.total, r.even, r.action));
        }
        line.push_str(&row);
        line.push('\n');
    }
    Ok(format!("{line}rank {seed} done"))
}

#[test]
fn sender_mass_and_private_reply() {
    let mut checked = 0;
    for i in 0..72 {
        let seed = 0xec14_0000_0000_0000 + i;
        let Some(g) = joined(seed, (i % 3) as usize, 16 - (i as usize / 3) % 3).unwrap() else {
            continue;
        };
        let pos = g.position();
        let hand = g.hands[pos.next as usize];
        let choices = baseline::card_choices(&g, false);
        for kept in choices.kept.cards() {
            let group = choices.members(kept);
            let mut sum = [0; 3];
            for c in group.cards() {
                for (s, w) in sum.iter_mut().zip(weights(hand, group, c)) {
                    *s += w;
                }
            }
            assert_eq!(sum, [4 * i64::from(group.len()); 3]);
        }
        let c = choices.kept.cards().next().unwrap();
        let mut next = g.clone();
        next.step(c.index() as usize).unwrap();
        let forecast = |x: &Game| read(pos, baseline::evidence(&g), c, x, seed).unwrap();
        let a = forecast(&next);
        let bank = sampler(&next).unwrap();
        let h = bank.indexed(0, &mut StdRng::seed_from_u64(seed)).unwrap();
        if h[pos.next as usize] == next.hands[pos.next as usize] {
            continue;
        }
        next.hands = h;
        assert_eq!(forecast(&next), a);
        checked += 1;
    }
    assert!(checked > 10);
}

#[test]
#[ignore = "fixed private card-reading panel"]
fn rank_reading() {
    use rayon::prelude::*;
    fast::prepare_endings();
    for block in 0..128 {
        let rows: Result<Vec<_>, String> = (32 * block..32 * (block + 1))
            .into_par_iter()
            .map(case)
            .collect();
        for row in rows.unwrap() {
            println!("{row}");
        }
    }
}
