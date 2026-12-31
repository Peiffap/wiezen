//! Change only the physical rank within an already chosen group. Compare
//! information available to the teammate and both opponents immediately.
use super::*;

fn channels(run: Hand, shown: Card, holding: Hand) -> [f64; 3] {
    let random = 1. / f64::from(run.len());
    let long = (holding.0 & (8191u64 << (13 * shown.suit as u8))).count_ones() >= 3;
    let low = run.0.isolate_lowest_one();
    let high = run.0.isolate_highest_one();
    let preference = |bit| 0.2 * random + 0.8 * f64::from(bit == 1u64 << shown.index());
    [
        random,
        preference(if long { high } else { low }),
        preference(if long { low } else { high }),
    ]
}

// The receiver knows their own hand, the earlier public history and the
// physical play. They do not know that the sender had equivalent options.
fn proposals(
    g: &Game,
    observer: u8,
    prior: &[Frame],
    model: &Model,
    w: &Weights,
    key: u64,
    mut visit: impl FnMut(&[Hand; 4], Hand, Hand, f64),
) -> Result<(), String> {
    let s = g.spec.unwrap();
    let q = observer as usize;
    let mut known = g.public;
    known[q] = g.hands[q];
    let sampler = crate::sampling::PrivateDraws::new(
        known,
        g.played,
        g.voids,
        g.declaration,
        s.forced_opening.map(|x| x.card),
        true,
        g.exchange,
    )?;
    let f = prior.last().unwrap();
    let sender = f.g.actor().unwrap() as usize;
    let shown = f.shown;
    let b = model.posterior(g, false);
    let mut rng = StdRng::seed_from_u64(key);
    for _ in 0..128 {
        let hands = sampler.draw(&mut rng)?;
        let base = b.weight(&hands, observer) * likelihood(prior, &hands, observer, w);
        let mut h = hands[sender];
        h.insert(shown)?;
        let menu = f.menu(h);
        visit(&hands, h, menu.run, base);
    }
    Ok(())
}

fn read(
    g: &Game,
    observer: u8,
    prior: &[Frame],
    model: &Model,
    w: &Weights,
    key: u64,
) -> Result<[f64; 3], String> {
    let shown = prior.last().unwrap().shown;
    let mask = 8191u64 << (13 * shown.suit as u8);
    let mut totals = [0.; 3];
    let mut long = [0.; 3];
    proposals(g, observer, prior, model, w, key, |_, h, run, base| {
        let odds = channels(run, shown, h);
        let event = (h.0 & mask).count_ones() >= 3;
        for i in 0..3 {
            // The intervention concerns the last physical choice only.
            let weight = base * (odds[i] / odds[0]).sqrt();
            totals[i] += weight;
            long[i] += weight * f64::from(event);
        }
    })?;
    Ok(std::array::from_fn(|i| long[i] / totals[i]))
}

fn sample(n: usize, path: &[usize], model: &Model, w: &Weights) -> Result<String, String> {
    let mut g = Game::deal(BASE + 2048 + n as u64);
    let mut history = vec![];
    let mut output = String::new();
    for &id in path {
        if g.phase == Phase::Play {
            if g.spec.unwrap().kind != ContractKind::VraagWithPartner {
                break;
            }
            let sender = g.actor().unwrap();
            let hand = g.hands[sender as usize];
            let f = Frame::new(&g, Card::from_index(id as u8));
            let m = f.menu(hand);
            let mut rows = [[0.; 5]; 3];
            if m.run.len() > 1 {
                let s = g.spec.unwrap();
                let side = |p| p == s.declarer.0 || p == s.partner.unwrap().0;
                let truth =
                    f64::from((hand.0 & (8191u64 << (13 * f.shown.suit as u8))).count_ones() >= 3);
                let mut ended = false;
                for card in m.run.cards() {
                    let mut alt = g.clone();
                    alt.step(card.index() as usize)?;
                    if alt.phase != Phase::Play {
                        ended = true;
                        break;
                    }
                    history.push(Frame::new(&g, card));
                    let p = channels(m.run, card, hand);
                    for i in 1..4 {
                        let receiver = (sender + i) % 4;
                        let key = 0xed7c_0000_0000_0000
                            + 256 * n as u64
                            + 4 * g.records.len() as u64
                            + i as u64;
                        let prediction = read(&alt, receiver, &history, model, w, key)?;
                        let loss = prediction.map(|x| (x - truth).powi(2));
                        let row = &mut rows[i as usize - 1];
                        // Random sender/reader, matching convention,
                        // unaware reader, inverted reader, invented signal.
                        for (v, t) in row.iter_mut().zip([
                            p[0] * loss[0],
                            p[1] * loss[1],
                            p[1] * loss[0],
                            p[1] * loss[2],
                            p[0] * loss[1],
                        ]) {
                            *v += t;
                        }
                    }
                    history.pop();
                }
                if !ended {
                    for (i, row) in rows.iter().enumerate() {
                        let receiver = (sender + 1 + i as u8) % 4;
                        output += &format!(
                            "message {n} {} {} {} {} {}",
                            g.records.len(),
                            f.row % 3,
                            u8::from(side(sender) == side(receiver)),
                            m.run.len(),
                            truth
                        );
                        for v in row {
                            output += &format!(" {v}");
                        }
                        output.push('\n');
                    }
                }
            }
            history.push(f);
        }
        g.step(id)?;
    }
    Ok(output)
}

#[test]
#[ignore = "first-order communication, not strength"]
fn messages() -> Result<(), Box<dyn std::error::Error>> {
    let (model, paths) = load()?;
    let text = std::fs::read_to_string(std::env::var("SELECTIVE_DEALS")?)?;
    let w = train(&text)?;
    for (block, paths) in paths.chunks(32).enumerate() {
        let rows = paths
            .par_iter()
            .enumerate()
            .map(|(j, path)| sample(block * 32 + j, path, &model, &w))
            .collect::<Result<Vec<_>, _>>()?;
        for row in rows {
            print!("{row}");
        }
    }
    Ok(())
}

#[test]
fn positive_and_normalized_with_or_without_choices() {
    for k in 1..=4 {
        let run = Hand((1 << k) - 1);
        for h in [run, Hand(8191)] {
            let mut z = [0.; 3];
            for c in run.cards() {
                for (s, p) in z.iter_mut().zip(channels(run, c, h)) {
                    assert!(p > 0.);
                    *s += p;
                }
            }
            assert!(z.iter().all(|v| (v - 1.).abs() < 1e-12));
        }
    }
}

#[test]
fn receiver_never_uses_the_actual_sender_hand() {
    let mut g = (0..100)
        .map(Game::deal)
        .find(|g| g.legal().contains(&53))
        .unwrap();
    for id in [53, 54, 52, 52] {
        g.step(id).unwrap();
    }
    let id = g.legal()[0];
    let history = [Frame::new(&g, Card::from_index(id as u8))];
    g.step(id).unwrap();
    let mut rng = StdRng::seed_from_u64(101);
    let other = g.sample(&mut rng).unwrap();
    assert_ne!(other.hands, g.hands);
    let score = |view: &Game| {
        read(
            view,
            g.actor().unwrap(),
            &history,
            &Model {
                rates: [[0.; 26]; ROWS],
            },
            &[[0.1; 10]; 12],
            42,
        )
        .unwrap()
    };
    assert_eq!(score(&g), score(&other));
}

mod cover;
