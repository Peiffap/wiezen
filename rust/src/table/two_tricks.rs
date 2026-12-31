//! Two tricks, four seats, a fixed trump and two teams. The value is a
//! trick count for the side on lead, independent of the score so far.
use super::*;
use crate::{ContractSpec, Suit, Trick};
use std::sync::OnceLock;

const WORDS: usize = 2520; // 8! / (2!)^4
const SHAPES: usize = 41; // trump length and three sorted side lengths
pub(super) struct Table {
    word: Vec<u16>,
    shape: [u8; 729],
    totals: Vec<u8>,
}
pub(super) static DB: OnceLock<Table> = OnceLock::new();

// Exhaustive legal play, including physical equivalents. No shortcuts
// inherited from the solver under test.
fn enumerate(p: Position, h: [Hand; 4]) -> u8 {
    if p.left == 0 {
        return p.won[0] + p.won[p.spec.partner.unwrap().0 as usize];
    }
    let max = side(p, p.next);
    let mut value = if max { 0 } else { 2 };
    for c in p.legal(h[p.next as usize]).cards() {
        let (q, r) = after(p, h, c);
        let x = enumerate(q, r);
        value = if max { value.max(x) } else { value.min(x) };
    }
    value
}

// Every contested winner needs a lower live rank in the same suit.
// Cover all possible winners, even those off the optimal line. Include
// higher physical ranks that were removed on the path into the lookup.
pub(super) fn dependencies(live: u64) -> u64 {
    let mut deps = 0;
    for s in 0..4 {
        let suit = mask(s);
        let cards = live & suit;
        let above = cards & cards.wrapping_sub(1);
        deps |= suit & !above.isolate_lowest_one().wrapping_sub(1);
    }
    deps
}

#[test]
fn keep_ranks_above_possible_contests() {
    // A gap below the second live card can be skipped, a gap above cannot.
    assert_eq!(dependencies(0b1010001 | (1 << 14)), mask(0) & !15);
    assert_eq!(dependencies((1 << 51) | (1 << 50)), 1 << 51);
    assert_eq!(dependencies(0), 0);
}

impl Table {
    pub(super) fn build() -> Self {
        let mut word = vec![u16::MAX; 65536];
        let mut words = Vec::new();
        for (i, id) in word.iter_mut().enumerate() {
            let mut n = [0; 4];
            for j in 0..8 {
                n[(i >> (2 * j)) & 3] += 1;
            }
            if n == [2; 4] {
                *id = words.len() as u16;
                words.push(i);
            }
        }
        assert_eq!(words.len(), WORDS);
        let mut shape = [u8::MAX; 729];
        let mut totals = Vec::with_capacity(SHAPES * WORDS * 3);
        let starts = [1, 2, 3].map(|partner| {
            let s = ContractSpec::from_bid(
                0,
                Some(partner),
                (ContractKind::VraagWithPartner, 8),
                Some(Suit::Hearts),
                0,
            )
            .unwrap();
            let mut won = [0; 4];
            won[if partner == 1 { 2 } else { 1 }] = 11;
            Position::new(s, won, &Trick::default())
        });
        for a in 0..=8 {
            for b in a..=8 {
                for c in b..=8 {
                    if a + b + c > 8 {
                        break;
                    }
                    shape[81 * a + 9 * b + c] = (totals.len() / (3 * WORDS)) as u8;
                    let len = [8 - a - b - c, a, b, c];
                    for &w in &words {
                        let mut h = [Hand(0); 4];
                        let mut code = w;
                        for s in (0..4).rev() {
                            for i in (0..len[s]).rev() {
                                h[code & 3].0 |= 1 << (13 * s + i);
                                code >>= 2;
                            }
                        }
                        for mut pos in starts {
                            pos.spent = ((1 << 52) - 1) ^ h.iter().fold(0, |m, h| m | h.0);
                            totals.push(enumerate(pos, h));
                        }
                    }
                }
            }
        }
        assert_eq!(totals.len(), SHAPES * WORDS * 3);
        Self {
            word,
            shape,
            totals,
        }
    }

    pub(super) fn total(&self, k: [u64; 2], p: Position, team: u8) -> u8 {
        // Reuse the solver's relative ranks. Each suit has a high sentinel
        // followed by two bits per owner. The leader sits above the suits.
        let mut suits = [k[0], k[0] >> 28, k[1], k[1] >> 28].map(|x| (x & 0x0fff_ffff) as u32);
        suits.swap(0, p.spec.trump.unwrap() as usize);
        suits[1..].sort_unstable();
        let mut code = suits[0];
        let mut shape = 0;
        for &s in &suits[1..] {
            let bits = s.ilog2();
            shape = 9 * shape + bits as usize / 2;
            code = (code << bits) | (s ^ (1 << bits));
        }
        // Subtract the leader modulo four, independently in each 2-bit lane.
        let mut word = code as u16 ^ (u16::from(p.next) * 0x5555);
        if p.next & 1 != 0 {
            word ^= (word & 0x5555) << 1;
        }
        let on_lead = team & (1 << p.next) != 0;
        let allies = if on_lead { team } else { 15 ^ team };
        let other = (allies ^ (1 << p.next)).trailing_zeros();
        let partner = (other + 3 - u32::from(p.next)) & 3;
        let i = self.shape[shape] as usize * WORDS + self.word[word as usize] as usize;
        let tricks = self.totals[3 * i + partner as usize];
        if on_lead {
            tricks
        } else {
            2 - tricks
        }
    }
}

#[cfg(test)]
fn deals(depth: usize, n: usize) -> Vec<Game> {
    let mut games = Vec::new();
    let base = 0xebf1_0000_0000_0000 + ((depth as u64) << 32);
    for seed in base.. {
        let Some(mut g) = opening::opening(seed, games.len() % 3).unwrap() else {
            continue;
        };
        let mut rng = StdRng::seed_from_u64(seed ^ 0x2154_7316_b3ec_5aa9);
        while g.records.len() < 52 - 4 * depth {
            g.step(*crate::seeded::pick(&g.legal(), &mut rng).unwrap())
                .unwrap();
        }
        games.push(g);
        if games.len() == n {
            break;
        }
    }
    games
}

#[cfg(test)]
fn solve(g: &Game, db: Option<&'static Table>) -> (u8, u64) {
    let pos = g.position();
    let mut t = Search::new(pos);
    t.trial.cash = true;
    t.endings = db;
    let goal = pos
        .spec
        .target
        .saturating_sub(
            (0..4)
                .filter(|&p| t.ours(p))
                .map(|p| pos.won[p as usize])
                .sum(),
        )
        .clamp(1, pos.left / 4);
    let made = t.wins(pos, g.hands, goal).unwrap();
    (t.count(pos, g.hands, goal, made).unwrap(), t.nodes)
}

#[test]
fn lookup_matches_fresh_play() {
    let db = DB.get_or_init(Table::build);
    let mut covered = [[[false; 3]; 4]; 4];
    for g in deals(2, 4096) {
        let p = g.position();
        let mut plain = Search::new(p);
        plain.mode = 0;
        let key = plain.key(((1 << 52) - 1) ^ p.spent, g.hands, p.next);
        let n = db.total(key, p, plain.team);
        assert_eq!(n, solve(&g, Some(db)).0);
        for goal in 1..=2 {
            assert_eq!(n >= goal, plain.wins(p, g.hands, goal).unwrap());
        }
        let offset = (p.spec.partner.unwrap().0 + 3 - p.spec.declarer.0) % 4;
        covered[p.next as usize][p.spec.trump.unwrap() as usize][offset as usize] = true;
    }
    assert_eq!(covered, [[[true; 3]; 4]; 4]);
    for g in deals(5, 128) {
        assert_eq!(solve(&g, None).0, solve(&g, Some(db)).0);
    }
}

#[test]
#[ignore = "paired offline development timings, no bidding choices"]
fn ablation() {
    let start = Instant::now();
    let db = DB.get_or_init(Table::build);
    println!(
        "tablebuild {} {} {}",
        start.elapsed().as_micros(),
        db.totals.len(),
        db.word.len() * 2 + db.shape.len()
    );
    for depth in [4, 6, 7] {
        let games = deals(depth, 1024);
        for (block, chunk) in games.as_chunks::<32>().0.iter().enumerate() {
            let mut answers = [Vec::new(), Vec::new()];
            let mut ns = [0; 2];
            let mut nodes = [0; 2];
            for j in 0..2 {
                let arm = (block + j) % 2;
                let start = Instant::now();
                for g in chunk {
                    let (value, n) = solve(g, (arm == 1).then_some(db));
                    answers[arm].push(value);
                    nodes[arm] += n;
                }
                ns[arm] = start.elapsed().as_nanos();
            }
            assert_eq!(answers[0], answers[1]);
            println!(
                "tablepair {depth} {block} {} {} {} {}",
                nodes[0], nodes[1], ns[0], ns[1]
            );
        }
    }
}

#[test]
fn lookup_preserves_all_card_values_on_partial_tricks() {
    prepare_endings();
    let mut seen = [0; 4];
    for mut g in deals(4, 192) {
        for count in &mut seen {
            if g.phase != Phase::Play {
                break;
            }
            let p = g.position();
            let cards: Vec<_> = p.legal(g.hands[p.next as usize]).cards().collect();
            assert_eq!(
                values_with(p, g.hands, &cards, None).unwrap(),
                values(p, g.hands, &cards).unwrap()
            );
            *count += 1;
            g.step(cards[0].index() as usize).unwrap();
        }
    }
    assert!(seen.iter().all(|n| *n > 100));
}

#[test]
#[ignore = "paired all-action kernel timings on fresh partial tricks"]
fn action_cost() {
    compare_actions(false);
}

#[test]
#[ignore = "compare exact card values and elapsed time on the same deals"]
fn cache_cost() {
    compare_actions(true);
}

#[cfg(test)]
fn compare_actions(cache: bool) {
    let start = Instant::now();
    prepare_endings();
    println!("warm {}", start.elapsed().as_micros());
    let mut rng = StdRng::seed_from_u64(0xfaa3_0101);
    let base = if cache {
        0xec16_0000_0000_0000u64
    } else {
        0xec12_0000_0000_0000u64
    };
    for depth in 3..=if cache { 7 } else { 6 } {
        let mut jobs = Vec::new();
        for seed in base + ((depth as u64) << 32).. {
            let Some(mut g) = opening::opening(seed, jobs.len() % 3).unwrap() else {
                continue;
            };
            let turn = jobs.len() % 4;
            while g.phase == Phase::Play && g.records.len() < 52 - 4 * depth + turn {
                g.step(*crate::seeded::pick(&g.legal(), &mut rng).unwrap())
                    .unwrap();
            }
            if g.phase != Phase::Play {
                continue;
            }
            let cards: Vec<_> = baseline::card_choices(&g, false).kept.cards().collect();
            if cards.len() > 1 {
                jobs.push((g.position(), g.hands, cards));
            }
            if jobs.len() == 4096 {
                break;
            }
        }
        for (i, chunk) in jobs.as_chunks::<64>().0.iter().enumerate() {
            let mut result = [Vec::with_capacity(64), Vec::with_capacity(64)];
            let mut ns = [0; 2];
            for j in 0..2 {
                let k = (i + j) % 2;
                let db = if k == 0 { None } else { DB.get() };
                let start = Instant::now();
                for (p, h, cards) in chunk {
                    let table = if cache { root_table(*p) } else { db };
                    result[k]
                        .push(action_values::<7>(*p, *h, cards, table, cache && k == 1).unwrap());
                }
                ns[k] = start.elapsed().as_nanos();
            }
            assert_eq!(result[0], result[1]);
            println!("actions {depth} {i} {} {}", ns[0], ns[1]);
        }
    }
}

#[test]
fn tagged_cache_handles_collisions_and_empty_suits() {
    let g = deals(4, 1).pop().unwrap();
    let mut direct = Search::new(g.position());
    let mut tagged = Search::allocate(g.position(), 17, true);
    for i in (0..8192u64).chain((0..8192).rev()) {
        let live = i | (i << 13) | (i << 26) | (i << 39);
        let hands = std::array::from_fn(|s| Hand(live & (0x0001_1111_1111_1111_u64 << s)));
        assert_eq!(direct.key(live, hands, 0), tagged.key(live, hands, 0));
    }
}
