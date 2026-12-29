//! Small development panel. Keep table type and the observer's prior separate.
use super::*;
use crate::auction::convention::learned::{self, Model};

const DEALS: std::ops::Range<u64> = 31_030_000..31_030_048;
const LIMIT: u64 = 6_000_000_000;

struct Table<'a> {
    model: &'a Model,
    sender: usize,
    prior: [f64; 4],
}

impl Table<'_> {
    fn observe(&mut self, opener: usize, asked: bool) {
        for (seat, p) in self.prior.iter_mut().enumerate() {
            if seat != opener {
                *p = self.model.observe(*p, asked);
            }
        }
    }

    fn board(
        &mut self,
        seed: u64,
        budget: &mut Ledger,
        out: &mut impl Write,
        bids: u64,
    ) -> Result<(), String> {
        let game = Game::deal(seed);
        let first = (game.auction.dealer as usize + 1) % 4;
        let eligible = game.legal().contains(&ASK);
        let player = Player::timed(Policy::RustA, (0, 0));
        let mut opening = None;
        for listener in 0..3 {
            let from = budget.used;
            let mut log = Vec::new();
            let ((contract, points, visits, _), _) = play_match(
                game.clone(),
                seed,
                [&player; 4],
                Some(&mut log),
                |player, g, legal, key, work| {
                    let seat = g.actor().unwrap() as usize;
                    let by_asker = legal.contains(&ASK);
                    let by_responder = legal.contains(&JOIN);
                    work.auction.convention = Profile {
                        anticipate: self.sender != 0,
                        listen: true,
                    };
                    let prior = if by_asker && self.sender == 2 {
                        Some(0.5)
                    } else if by_responder && listener > 0 {
                        Some(if listener == 1 { 0.5 } else { self.prior[seat] })
                    } else {
                        None
                    };
                    let (action, cost) = budget.measure(|| {
                        budget::reset_visits();
                        let mut search =
                            || fixed(g, key, if g.bidding() { bids } else { bids / 4 }, work);
                        let result = match prior {
                            Some(p) => learned::with(self.model, p, search),
                            None => search(),
                        };
                        let n = budget::last_tree_visits();
                        (result.map(|a| (a, n)), n)
                    })?;
                    Ok((player.policy.execute(g, legal, action, key), cost))
                },
            )?;
            assert_eq!(budget.used - from, visits.iter().sum::<u64>());
            assert_eq!(points.iter().sum::<f32>(), 0.);
            let auction = log
                .iter()
                .filter(|d| d.6 == "auction")
                .map(|d| format!("{}:{}", d.0, d.1))
                .collect::<Vec<_>>()
                .join(",");
            let first_bid = log[0].1;
            assert_eq!(*opening.get_or_insert(first_bid), first_bid);
            writeln!(
                out,
                "{seed}\t{}\t{listener}\t{first}\t{}\t{}\t{auction}\t{contract}\t{}\t{}",
                self.sender,
                u8::from(eligible),
                self.prior.map(|p| p.to_string()).join(","),
                points.map(|x| x.to_string()).join(","),
                budget.used - from
            )
            .map_err(|e| e.to_string())?;
        }
        // One public observation per deal, after all counterfactuals.
        // No other bidder has acted when this opportunity is reached.
        if eligible {
            self.observe(first, opening == Some(ASK));
        }
        Ok(())
    }
}

fn table(model: &Model, sender: usize) -> Table<'_> {
    Table {
        model,
        sender,
        prior: [0.5; 4],
    }
}

#[test]
fn left_out_public_history_and_matched_partners() {
    let model = Model::fit(&[(1., [true, false]), (7., [true, true])]);
    let mut t = table(&model, 2);
    t.observe(1, false);
    assert_eq!(t.prior[1], 0.5);
    assert!(t.prior[0] > 0.5);
    let mut rows = Vec::new();
    let mut ledger = Ledger::default();
    t.board(0, &mut ledger, &mut rows, 4).unwrap();
    let other = table(&model, 2);
    assert_eq!(other.prior, [0.5; 4]);
    let text = String::from_utf8(rows).unwrap();
    assert_eq!(text.lines().count(), 3);
    let mut short = Ledger {
        limit: Some(1),
        used: 0,
    };
    assert!(table(&model, 2)
        .board(0, &mut short, &mut Vec::new(), 4)
        .is_err());
    assert!(short.used > 1);
}

#[test]
#[ignore = "development panel only, synthetic calibration"]
fn partner_panel() -> Result<(), Box<dyn std::error::Error>> {
    use std::{env, fs};
    let text = fs::read_to_string(env::var("WIEZEN_PARTNER_FIT")?)?;
    let mut data = Vec::new();
    for line in text.lines() {
        let mut row = line.split_whitespace();
        let t = row.next().unwrap().parse::<f64>()?;
        let mut read = || match row.next() {
            Some("0") => false,
            Some("1") => true,
            _ => panic!("invalid observation"),
        };
        let asks = [read(), read()];
        assert!((0.0..=13.0).contains(&t) && row.next().is_none());
        data.push((t, asks));
    }
    assert_eq!(data.len(), 84);
    let model = Model::fit(&data);
    let mut budget = Ledger {
        limit: Some(LIMIT),
        used: 0,
    };
    let mut out = fs::File::create_new(env::var("WIEZEN_PARTNER_OUT")?)?;
    for block in DEALS.step_by(8) {
        let mut tables = [0, 1, 2].map(|s| table(&model, s));
        for seed in block..block + 8 {
            for t in &mut tables {
                if let Err(e) = t.board(seed, &mut budget, &mut out, 16) {
                    writeln!(out, "stopped\t{seed}\t{}\t{e}", budget.used)?;
                    return Err(e.into());
                }
            }
            out.flush()?;
        }
    }
    writeln!(out, "complete\t{}", budget.used)?;
    out.flush()?;
    Ok(())
}
