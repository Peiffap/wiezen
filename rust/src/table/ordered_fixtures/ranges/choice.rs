//! Predict bids forward, then condition legal deals on the other seats' choices.
use super::*;

struct OptionRow {
    id: usize,
    family: usize,
    hand: [f64; WIDTH],
}

struct Menu {
    rows: Vec<OptionRow>,
    seen: usize,
    context: usize,
}

impl Menu {
    fn new(prefix: AuctionState, deal: &Deal, id: usize) -> Self {
        let seat = prefix.next_bidder().unwrap();
        let rows: Vec<_> = prefix
            .legal_bids()
            .into_iter()
            .map(|bid| {
                let family = group(bid);
                let f = features(&[(prefix, seat, bid)], deal);
                let center = [2.5, 1., 1.5, 1.625, 0.83, 2.4, 0.6];
                let hand = std::array::from_fn(|i| f[family * WIDTH + i] - center[i]);
                OptionRow {
                    id: bid_id(bid),
                    family,
                    hand,
                }
            })
            .collect();
        let seen = rows.iter().position(|r| r.id == id).unwrap();
        Self {
            rows,
            seen,
            context: group(prefix.bid) * 4 + usize::from((seat + 3 - prefix.dealer) % 4),
        }
    }

    fn distribution(&self, model: &Model) -> Vec<f64> {
        probabilities(self.rows.iter().map(|r| {
            model.bias[r.id - 52]
                + model.context[self.context][r.family]
                + r.hand
                    .iter()
                    .zip(model.slope[r.family])
                    .map(|(x, w)| x * w)
                    .sum::<f64>()
        }))
    }
}

#[derive(Default)]
struct Model {
    bias: [f64; 28],
    context: [[f64; 7]; 28],
    slope: [[f64; WIDTH]; 7],
}

impl Model {
    fn params(&mut self) -> impl Iterator<Item = &mut f64> {
        self.bias
            .iter_mut()
            .chain(self.context.iter_mut().flatten())
            .chain(self.slope.iter_mut().flatten())
    }

    fn train(data: &[(usize, Menu)], held: usize, private: bool) -> Self {
        let train: Vec<_> = data
            .iter()
            .filter(|(fold, _)| *fold != held)
            .map(|(_, m)| m)
            .collect();
        let mut model = Self::default();
        for _ in 0..100 {
            let mut grad = Self::default();
            for m in &train {
                for (i, (r, p)) in m.rows.iter().zip(m.distribution(&model)).enumerate() {
                    let e = f64::from(i == m.seen) - p;
                    grad.bias[r.id - 52] += e;
                    grad.context[m.context][r.family] += e;
                    if private {
                        for (v, x) in grad.slope[r.family].iter_mut().zip(r.hand) {
                            *v += e * x;
                        }
                    }
                }
            }
            for (w, g) in model.params().zip(grad.params()) {
                *w += 0.2 * (*g / train.len() as f64 - 0.003 * *w);
            }
        }
        model
    }

    fn log_likelihood(&self, events: &[Event], deal: &Deal) -> f64 {
        events
            .iter()
            .map(|&(prefix, seat, bid)| {
                assert_ne!(seat, 0);
                assert_eq!(prefix.next_bidder(), Some(seat));
                let m = Menu::new(prefix, deal, bid_id(bid));
                m.distribution(self)[m.seen].ln()
            })
            .sum()
    }
}

#[test]
fn action_distribution_is_private() {
    let g = (0..100)
        .find_map(|s| positions::replay(s, &[52, 53, 52]).ok())
        .unwrap();
    let other = g.sample(&mut StdRng::seed_from_u64(84)).unwrap();
    assert_ne!(g.hands, other.hands);
    let mut model = Model::default();
    model.slope[2][0] = 1.;
    let predict = |h| Menu::new(g.auction, h, 54).distribution(&model);
    let p = predict(&g.hands);
    assert_eq!(p, predict(&other.hands));
    assert!((p.iter().sum::<f64>() - 1.).abs() < 1e-12);
    assert_eq!(model.log_likelihood(&[], &g.hands), 0.);
}

#[test]
#[ignore = "archived development auctions only"]
fn choice_likelihood() -> Result<(), Box<dyn std::error::Error>> {
    budget::reset_visits();
    let input = fs::read_to_string(env::var("WIEZEN_RANGE_INPUT")?)?;
    let mut data = vec![];
    let banks = replay(&input, None, |g, board, id| {
        let m = Menu::new(g.auction, &g.hands, id);
        assert_eq!(m.rows.iter().map(|r| r.id).collect::<Vec<_>>(), g.legal());
        data.push((board / 102, m));
    })?;
    for fold in 0..4 {
        let model = Model::train(&data, fold, true);
        let public = Model::train(&data, fold, false);
        for (_, m) in data.iter().filter(|(f, _)| *f == fold) {
            println!(
                "bid {fold} {} {}",
                -m.distribution(&public)[m.seen].ln(),
                -m.distribution(&model)[m.seen].ln()
            );
        }
        for b in banks.iter().filter(|b| b.board / 102 == fold) {
            let plain = score(b, &[1. / DRAWS as f64; DRAWS]);
            let logs: Vec<_> = b
                .proposals
                .iter()
                .map(|h| model.log_likelihood(&b.events, h))
                .collect();
            let calc = |div| score(b, &probabilities(logs.iter().map(|l| *l / div)));
            let full = calc(1.);
            let soft = calc((b.events.len().max(1) as f64).sqrt());
            println!(
                "forecast {} {} {} {} {} {} {} {} {} {}",
                b.board, b.kind, plain.0, plain.2, full.0, full.2, full.1, soft.0, soft.2, soft.1
            );
        }
    }
    assert_eq!(budget::last_tree_visits(), 0);
    Ok(())
}

// Only the competition between Pass and higher bids is fitted here.
// Remove Vraag from both the labels and the denominator. The caller
// supplies the invitation probability from a separate convention.
#[cfg(feature = "ending-clock")]
pub(in crate::table) fn conditional_pass(
    input: &str,
    invite: fn(f64) -> f64,
) -> Result<auction::BidLikelihood, Box<dyn std::error::Error>> {
    let mut train = vec![];
    replay(input, None, |g, _, id| {
        if id != 53 && g.legal().contains(&53) {
            let mut menu = Menu::new(g.auction, &g.hands, id);
            menu.rows.retain(|r| r.id != 53);
            menu.seen = menu.rows.iter().position(|r| r.id == id).unwrap();
            train.push((0, menu));
        }
    })?;
    assert!(!train.is_empty());
    let model = Model::train(&train, 1, true);
    if std::env::var_os("WIEZEN_PRINT_PASS_FIT").is_some() {
        println!(
            "fit {} {:?} {:?} {:?}",
            train.len(),
            model.bias,
            &model.context[..4],
            model.slope
        );
    }
    Ok(std::sync::Arc::new(move |events, deal| {
        events
            .iter()
            .map(|&(prefix, p, b)| {
                assert_ne!(p, 0);
                assert_eq!(prefix.next_bidder(), Some(p));
                let t = auction::convention::potential(prefix, p, deal[p as usize]).unwrap();
                let q = invite(t);
                match bid_id(b) {
                    53 => q,
                    52 => {
                        let mut m = Menu::new(prefix, deal, 52);
                        m.rows.retain(|r| r.id != 53);
                        let pass = m.rows.iter().position(|r| r.id == 52).unwrap();
                        (1. - q) * m.distribution(&model)[pass]
                    }
                    _ => unreachable!("outside first response"),
                }
            })
            .product()
    }))
}
