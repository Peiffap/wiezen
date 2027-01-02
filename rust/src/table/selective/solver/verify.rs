use super::*;
use crate::{ContractSpec, Suit, Trick};
use rand::{rngs::StdRng, seq::SliceRandom, SeedableRng};

fn case(n: usize, d: u8, i: usize, rng: &mut StdRng) -> (Position, [Hand; 4]) {
    use ContractKind::*;
    let kind = [
        VraagWithPartner,
        VraagAlone,
        Troel,
        Troela,
        Abondance,
        Solo,
        SoloSlim,
        Piccolo,
        Miserie,
        MiserieOnTable,
    ][n];
    let partner = kind.is_partnership().then_some(1 + (i % 3) as u8);
    let trump = match kind {
        Piccolo | Miserie | MiserieOnTable => None,
        Solo if i % 2 == 0 => None,
        Troela => Some(Suit::Hearts),
        _ => Some([Suit::Hearts, Suit::Clubs, Suit::Diamonds, Suit::Spades][i % 4]),
    };
    let target = match kind {
        VraagWithPartner | Troel => 8,
        Troela => 9,
        VraagAlone => 5,
        Abondance => 9 + (i % 4) as u8,
        Piccolo => 1,
        Miserie | MiserieOnTable => 0,
        _ => 13,
    };
    let mut spec =
        ContractSpec::from_bid(0, partner, (kind, target), trump, partner.unwrap_or(0)).unwrap();
    let mut won = [0; 4];
    if kind.independent() {
        spec.independent[..=i % 3].fill(true);
        if kind == Piccolo {
            won[0] = (i / 2 % 2) as u8;
        }
    } else {
        won[0] = (13 - d).min(target.saturating_sub(1 + (i % 2) as u8));
    }
    won[if partner == Some(3) { 2 } else { 3 }] = 13 - d - won[0];
    let mut p = Position::new(spec, won, &Trick::default());
    p.next = (i % 4) as u8;
    let mut deck = std::array::from_fn::<_, 52, _>(|i| i);
    deck.shuffle(rng);
    let mut h = [Hand(0); 4];
    for (j, &k) in deck.iter().take(4 * d as usize).enumerate() {
        h[j % 4].0 |= 1 << k;
    }
    p.spent = ((1 << 52) - 1) ^ h.iter().fold(0, |m, h| m | h.0);
    for _ in 0..i / 4 % 4 {
        (p, h) = after(p, h, p.legal(h[p.next as usize]).cards().next().unwrap());
    }
    (p, h)
}

// Exhaust every legal move, even after settlement, with no pruning or caching.
fn brute(p: Position, h: [Hand; 4]) -> [i32; 4] {
    if p.left == 0 {
        return p.spec.scores(p.won).unwrap();
    }
    p.legal(h[p.next as usize])
        .cards()
        .map(|c| {
            let (q, r) = after(p, h, c);
            brute(q, r)
        })
        .max_by_key(|s| std::array::from_fn::<_, 4, _>(|i| s[(i + p.next as usize) % 4]))
        .unwrap()
}

#[test]
fn every_contract_matches_full_legal_play() {
    prepare();
    let mut rng = StdRng::seed_from_u64(0xef21_0000_0000_0000);
    for n in 0..10 {
        for d in 1..=3 {
            for i in 0..48 {
                let (p, h) = case(n, d, i, &mut rng);
                let mut s = Search::configured(p, 3);
                s.opening_bounds = true;
                s.packed = packed::Owners::new(h);
                s.cash_across_suits = true;
                let expected = brute(p, h);
                assert_eq!(s.continuation(p, h).unwrap(), expected, "{n} {d} {i}");
                let cards = p.legal(h[p.next as usize]).cards().collect::<Vec<_>>();
                let values = s.values(p, h, &cards).unwrap();
                for (j, &c) in cards.iter().enumerate() {
                    let (q, r) = after(p, h, c);
                    assert_eq!(values[j], brute(q, r)[p.next as usize], "{n} {d} {i}");
                }
            }
        }
    }
}

#[test]
#[ignore = "matched proof cost by contract and table depth"]
fn tables() {
    use std::time::Instant;
    let t = Instant::now();
    prepare();
    println!("build_us {}", t.elapsed().as_micros());
    let mut rng = StdRng::seed_from_u64(0xef22_0000_0000_0000);
    for d in 2..=6 {
        for n in 0..10 {
            let k = [384, 192, 64, 16, 8][d as usize - 2];
            let cases: Vec<_> = (0..k).map(|i| case(n, d, i, &mut rng)).collect();
            let mut reference = vec![];
            for j in [0, 1, 2, 2, 1, 0] {
                let depth = [0, 2, 3][(j + n + d as usize) % 3];
                let mut rows = Vec::with_capacity(k);
                let (mut nodes, mut hits, mut looks) = (0, 0, 0);
                let start = Instant::now();
                for &(p, h) in &cases {
                    let mut s = Search::configured(p, depth);
                    rows.push(s.continuation(p, h).unwrap());
                    nodes += s.nodes;
                    hits += s.hits;
                    looks += s.lookups;
                }
                let us = start.elapsed().as_nanos();
                if reference.is_empty() {
                    reference = rows;
                } else {
                    assert_eq!(reference, rows, "{n} {d} {depth}");
                }
                println!(
                    "table {:?} {d} {depth} {k} {nodes} {hits} {looks} {us}",
                    cases[0].0.spec.kind
                );
            }
        }
    }
}
