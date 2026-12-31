//! Who can still beat the second-highest outstanding rank in its suit?
//! Vary only the physical card shown this turn, never the chosen group.
use super::*;

fn odds(run: Hand, card: Card) -> [f64; 3] {
    let p = 1. / f64::from(run.len());
    let prefer = |mask| 0.2 * p + 0.8 * f64::from(mask == 1u64 << card.index());
    [
        p,
        prefer(run.0.isolate_lowest_one()),
        prefer(run.0.isolate_highest_one()),
    ]
}

fn higher(g: &Game, c: Card) -> Option<Card> {
    let seen = g.played.iter().fold(0, |mask, h| mask | h.0);
    let above = (8191u64 << (13 * c.suit as u8)) & !seen & (!1u64 << c.index());
    (above.count_ones() == 1).then(|| Card::from_index(above.trailing_zeros() as u8))
}

fn inspect(n: usize, path: &[usize], model: &Model, w: &Weights) -> Result<String, String> {
    let mut g = Game::deal(BASE + 2048 + n as u64);
    let mut history = vec![];
    let mut out = String::new();
    for (step, &id) in path.iter().enumerate() {
        if g.phase != Phase::Play {
            g.step(id)?;
            continue;
        }
        let s = g.spec.unwrap();
        if s.kind != ContractKind::VraagWithPartner {
            break;
        }
        let side = |p| p == s.declarer.0 || p == s.partner.unwrap().0;
        let p = g.actor().unwrap();
        let k = g.trick.plays.len();
        let later = |q| (1..4 - k as u8).any(|i| (p + i) % 4 == q);
        let threatened = (0..4).any(|q| later(q) && side(q) != side(p));
        let f = Frame::new(&g, Card::from_index(id as u8));
        let run = f.menu(g.hands[p as usize]).run;
        // A lead or a follow that overtakes. Do not select on the true
        // location of the outstanding rank or on the eventual trick winner.
        for card in run.cards() {
            if let Some(lead) = g.trick.lead_suit() {
                let won = g.trick.winner(s.trump).unwrap();
                let best = g.trick.plays.iter().find(|x| x.player == won).unwrap().card;
                if card.suit != lead || !crate::beats(card, best, lead, s.trump) {
                    continue;
                }
            }
            let Some(top) = higher(&g, card) else {
                continue;
            };
            let mut alt = g.clone();
            alt.step(card.index() as usize)?;
            if alt.phase != Phase::Play {
                continue;
            }
            let owner = |h: &[Hand; 4]| h.iter().position(|v| v.contains(top)).unwrap() as u8;
            let truth = owner(&alt.hands);
            let actual = odds(run, card);
            history.push(Frame::new(&g, card));
            for i in 1..4 {
                let q = (p + i) % 4;
                // Keep observers who already know the answer as explicit zeros.
                let key =
                    0xed7d_0000_0000_0000 + 256 * n as u64 + 4 * g.records.len() as u64 + i as u64;
                let mut mass = [[0.; 4]; 3];
                proposals(&alt, q, &history, model, w, key, |hands, _, group, base| {
                    let who = owner(hands) as usize;
                    let probs = odds(group, card);
                    for (row, prob) in mass.iter_mut().zip(probs) {
                        row[who] += base * (prob / probs[0]).sqrt();
                    }
                })?;
                let role = |r| {
                    if r == p {
                        0
                    } else if side(r) == side(p) {
                        1
                    } else if later(r) {
                        2
                    } else {
                        3
                    }
                };
                out += &format!(
                    "cover {n} {} {} {} {} {} {} {} {}",
                    g.records.len(),
                    card.index(),
                    u8::from(threatened),
                    role(q),
                    u8::from(later(q)),
                    u8::from(truth == q),
                    role(truth),
                    run.len()
                );
                for (prob, row) in actual.into_iter().zip(mass) {
                    let total = row.iter().sum::<f64>();
                    assert!(total > 0.);
                    let team = (0..4)
                        .filter(|&r| side(r) == side(p))
                        .map(|r| row[r as usize])
                        .sum::<f64>();
                    out += &format!(" {prob} {} {}", row[p as usize] / total, team / total);
                }
                out.push('\n');
            }
            history.pop();
            // Attach actual outcomes only after computing all three forecasts.
            // Never play recorded responses to a different physical card.
            if card == f.shown && threatened && k > 0 {
                let lead = g.trick.lead_suit().unwrap();
                let won = g.trick.winner(s.trump).unwrap();
                let best = g.trick.plays.iter().find(|x| x.player == won).unwrap().card;
                let duck = g
                    .position()
                    .legal(g.hands[p as usize])
                    .cards()
                    .any(|c| !crate::beats(c, best, lead, s.trump));
                for &reply in &path[step + 1..step + 4 - k] {
                    alt.step(reply)?;
                }
                assert!(alt.trick.plays.is_empty());
                out += &format!(
                    "actual {n} {} {} {} {} {} {} {} {}\n",
                    g.records.len(),
                    card.index(),
                    u8::from(duck),
                    u8::from(side(won.0) == side(p)),
                    u8::from(alt.leader == p),
                    u8::from(alt.played[truth as usize].contains(top)),
                    u8::from(truth == p),
                    u8::from(side(truth) == side(p))
                );
            }
        }
        history.push(f);
        g.step(id)?;
    }
    Ok(out)
}

#[test]
#[ignore = "one-play rank signal in paired Vraag games"]
fn winners() -> Result<(), Box<dyn std::error::Error>> {
    let (model, paths) = load()?;
    let text = std::fs::read_to_string(std::env::var("SELECTIVE_DEALS")?)?;
    let w = train(&text)?;
    for (n, path) in paths.iter().enumerate() {
        print!("{}", inspect(n, path, &model, &w)?);
    }
    Ok(())
}

#[test]
fn underplay_needs_a_live_gap_and_a_real_choice() {
    let mut g = Game::deal(BASE);
    let [q, k, a] = [10, 11, 12].map(Card::from_index);
    assert_eq!(higher(&g, q), None);
    assert_eq!(higher(&g, k), Some(a));
    assert_eq!(higher(&g, a), None);
    g.played[1].insert(k).unwrap();
    assert_eq!(higher(&g, q), Some(a));
    assert_eq!(higher(&g, Card::from_index(25)), None);
    assert_eq!(odds(Hand(1 << 11), k), [1.; 3]);
    let both = Hand(3 << 11);
    assert_eq!(odds(both, k), [0.5, 0.9, 0.1]);
    assert_eq!(odds(both, a), [0.5, 0.1, 0.9]);
}
