//! Learn an inexpensive public-evidence prior only from the selective table.
//! No player sees the simulated deal used to train or to grade its forecast.
use super::{
    game::{Game, Phase},
    ordered_fixtures::fixed,
    player::Policy,
};
use crate::{Belief, BidAction, Card, ContractKind, Suit};
use rand::{rngs::StdRng, RngExt, SeedableRng};
use rayon::prelude::*;
use std::io::Write;

const BASE: u64 = 0xed78_0000_0000_0000;
const BIDS: usize = 16;
const ROWS: usize = 2 * BIDS + 12;
type Rates = [[f64; 26]; ROWS];
struct Model {
    rates: Rates,
}

fn feature(c: Card, trump: Option<Suit>) -> usize {
    c.rank as usize + 13 * usize::from(Some(c.suit) == trump)
}

// Each action appears once. Distinguish the eventual contract and its
// signatories from an earlier bid displaced by someone else's overcall.
fn bids(g: &Game, mut observe: impl FnMut(usize, usize, Option<Suit>)) {
    use BidAction::*;
    let spec = g.spec.unwrap();
    let mut standing = Pass;
    for &(seat, b) in &g.bids {
        let i = seat as usize;
        let row = match b.action {
            Pass if standing == Pass => 0,
            Pass if standing == Vraag => 1,
            Pass => 2,
            Vraag => 3,
            Meegaan => 4,
            Piccolo => 5,
            Abondance(n) => 6 + (n - 9) as usize,
            Miserie => 10,
            MiserieOpTafel => 11,
            Solo => 12,
            SoloSlim => 13,
            Troel | Troela => unreachable!(),
        };
        let final_bid = match b.action {
            Pass => false,
            Vraag => {
                spec.declarer.0 == seat
                    && matches!(
                        spec.kind,
                        ContractKind::VraagWithPartner | ContractKind::VraagAlone
                    )
            }
            Meegaan => {
                spec.partner.is_some_and(|p| p.0 == seat)
                    && spec.kind == ContractKind::VraagWithPartner
            }
            action => {
                action.contract() == Some((spec.kind, spec.target))
                    && if spec.kind.independent() {
                        spec.independent[i]
                    } else {
                        spec.declarer.0 == seat && b.trump == spec.trump
                    }
            }
        };
        let suit = match b.action {
            Abondance(_) | Solo => b.trump,
            _ => Some(g.auction.turned.suit),
        };
        observe(i, row + BIDS * usize::from(final_bid), suit);
        if b.action != Pass {
            standing = b.action;
        }
    }
    if spec.kind == ContractKind::VraagAlone {
        observe(spec.declarer.0 as usize, 14, spec.trump);
    }
}

fn plays(g: &Game, mut observe: impl FnMut(usize, usize, Card, Option<Suit>, usize)) {
    let spec = g.spec.unwrap();
    for (i, &(s, c)) in g.records.iter().enumerate() {
        if i == 0 && spec.forced_opening.is_some() {
            continue;
        }
        let declares = if spec.kind.independent() {
            spec.independent[s as usize]
        } else {
            spec.declarer.0 == s || spec.partner.is_some_and(|p| p.0 == s)
        };
        let lead = g.records[i - i % 4].1.suit;
        let action = if i % 4 == 0 {
            0
        } else if c.suit == lead {
            1
        } else {
            2
        };
        let row = 2 * BIDS
            + 6 * usize::from(spec.kind.independent())
            + 3 * usize::from(declares)
            + action;
        observe(s as usize, row, c, (action == 1).then_some(lead), i);
    }
}

fn game(i: usize) -> Result<String, String> {
    let mut path = format!("{i}");
    let seed = BASE + i as u64;
    let mut g = Game::deal(seed);
    let mut rng = StdRng::seed_from_u64(seed ^ 0x7358_8212_352a_af10);
    while g.phase != Phase::Done {
        let menu = g.legal();
        let id = if let [only] = menu.as_slice() {
            *only
        } else {
            let key = rng.random();
            let a = fixed(
                &g,
                key,
                if g.bidding() { 16 } else { 4 },
                &mut Policy::RustA.work(),
            )?;
            Policy::RustA.execute(&g, &menu, a, key)
        };
        path += &format!(" {id}");
        g.step(id)?;
    }
    Ok(path)
}

impl Model {
    fn fit(rows: &[(usize, Game)]) -> Self {
        let mut seen = [[0.; 26]; ROWS];
        let mut base = [[0.; 26]; ROWS];
        for &(i, ref g) in rows {
            let Some(spec) = g.spec else { continue };
            let original = Game::deal(BASE + i as u64);
            bids(g, |seat, row, trump| {
                // A turned card is public, never evidence of a choice.
                let turned = g.auction.turned;
                for j in 0..52 {
                    let c = Card::from_index(j);
                    if c != turned {
                        let f = feature(c, trump);
                        seen[row][f] += f64::from(original.hands[seat].contains(c));
                        base[row][f] += if g.auction.dealer as usize == seat {
                            12. / 51.
                        } else {
                            13. / 51.
                        };
                    }
                }
            });
            // Compare voluntary choices with opportunity on the same hand.
            // Reconstruct from the post-exchange remainder in reverse.
            let mut legal = g.hands;
            let mut menus = vec![];
            for &(s, c) in g.records.iter().rev() {
                legal[s as usize].insert(c).unwrap();
                menus.push(legal[s as usize]);
            }
            plays(g, |_, row, c, lead, j| {
                let h = menus[menus.len() - 1 - j];
                let available = lead.map_or(h, |s| h.following(s));
                if available.len() == 1 {
                    return;
                }
                seen[row][feature(c, spec.trump)] += 1.;
                for alt in available.cards() {
                    base[row][feature(alt, spec.trump)] += 1. / f64::from(available.len());
                }
            });
        }
        let rates = std::array::from_fn(|r| {
            std::array::from_fn(|k| ((seen[r][k] + 12_f64) / (base[r][k] + 12_f64)).ln())
        });
        Self { rates }
    }

    fn posterior(&self, g: &Game, include_play: bool) -> Belief {
        let mut scores = [[0.; 52]; 4];
        bids(g, |s, row, trump| {
            for (j, v) in scores[s].iter_mut().enumerate() {
                *v += self.rates[row][feature(Card::from_index(j as u8), trump)];
            }
        });
        if include_play {
            let trump = g.spec.unwrap().trump;
            plays(g, |s, row, c, lead, i| {
                let known = self.rates[row][feature(c, trump)];
                for (j, v) in scores[s].iter_mut().enumerate() {
                    let alt = Card::from_index(j as u8);
                    if lead.is_some_and(|suit| alt.suit != suit) {
                        continue;
                    }
                    let gap = self.rates[row][feature(alt, trump)] - known;
                    *v += (2. / (1. + gap.exp())).ln() / (12 - i / 4).max(1) as f64;
                }
            });
        }
        // Belief applies the same half-strength temperature to both players
        // and omits the observing seat. Public ownership cancels in ratios.
        Belief::from_scores(scores.map(|seat| seat.map(|v| (100. * v).round() as i16)))
    }
}

fn replay(line: &str) -> (usize, Game, Vec<usize>) {
    let mut words = line
        .split_ascii_whitespace()
        .map(|n| n.parse::<usize>().unwrap());
    let i = words.next().unwrap();
    let mut g = Game::deal(BASE + i as u64);
    let path: Vec<_> = words.collect();
    for &a in &path {
        g.step(a).unwrap();
    }
    assert!(g.phase == Phase::Done);
    (i, g, path)
}

#[test]
#[ignore = "fresh synthetic selective auctions and private play"]
fn traces() -> Result<(), Box<dyn std::error::Error>> {
    let mut out = std::io::BufWriter::new(std::fs::File::create_new(std::env::var(
        "SELECTIVE_DEALS",
    )?)?);
    for start in (0..4096).step_by(16) {
        let batch = (start..start + 16)
            .into_par_iter()
            .map(game)
            .collect::<Result<Vec<_>, _>>()?;
        for line in batch {
            replay(&line);
            writeln!(out, "{line}")?;
        }
        out.flush()?;
    }
    Ok(())
}

fn evaluate(g: &Game, model: &Model, seed: u64) -> Result<String, String> {
    let beliefs = [
        Belief::default(),
        model.posterior(g, false),
        model.posterior(g, true),
    ];
    forecast(g, seed, |h, obs| {
        beliefs.each_ref().map(|b| b.weight(h, obs))
    })
}

fn forecast(
    g: &Game,
    seed: u64,
    mut weights: impl FnMut(&[crate::Hand; 4], u8) -> [f64; 3],
) -> Result<String, String> {
    let s = g.spec.unwrap();
    let bank = g.private_draws()?;
    let obs = g.actor().unwrap();
    let mut mass = [0.; 3];
    let mut sq = [0.; 3];
    let mut sums = [[[0.; 52]; 4]; 3];
    let mut rng = StdRng::seed_from_u64(seed);
    for _ in 0..128 {
        let h = bank.draw(&mut rng)?;
        for (k, w) in weights(&h, obs).into_iter().enumerate() {
            assert!(w.is_finite() && w > 0.);
            mass[k] += w;
            sq[k] += w * w;
            for (p, hand) in h.iter().enumerate() {
                for c in hand.cards() {
                    sums[k][p][c.index() as usize] += w;
                }
            }
        }
    }
    let mut row = format!("{:?} {} {}", s.kind, s.target, g.records.len());
    let hidden = !(g
        .public
        .iter()
        .fold(g.hands[obs as usize].0, |m, h| m | h.0)
        | g.played.iter().fold(0, |m, h| m | h.0))
        & ((1 << 52) - 1);
    row += &format!(" {}", hidden.count_ones());
    for k in 0..3 {
        let mut loss = 0.;
        let mut err = 0.;
        for (p, h) in g.hands.iter().enumerate() {
            if p == obs as usize {
                continue;
            }
            let mut strength = 0.;
            for c in crate::Hand(hidden).cards() {
                let e = sums[k][p][c.index() as usize] / mass[k] - f64::from(h.contains(c));
                loss += e * e;
                strength += e * f64::from((c.rank as u8).saturating_sub(8));
            }
            err += strength * strength;
        }
        row += &format!(
            " {} {} {}",
            loss / hidden.count_ones().max(1) as f64,
            err / 3.,
            mass[k] * mass[k] / sq[k]
        );
    }
    Ok(row)
}

type Panel = (Model, Vec<Vec<usize>>);
fn load() -> Result<Panel, Box<dyn std::error::Error>> {
    let text = std::fs::read_to_string(std::env::var("SELECTIVE_DEALS")?)?;
    let mut train = vec![];
    let mut test = vec![];
    for (j, line) in text.lines().enumerate() {
        let (i, g, path) = replay(line);
        assert_eq!(i, j);
        if i < 2048 {
            train.push((i, g));
        } else {
            test.push(path);
        }
    }
    assert_eq!(test.len(), 2048);
    Ok((Model::fit(&train), test))
}

#[test]
#[ignore = "whole-deal held-out forecast audit"]
fn forecasts() -> Result<(), Box<dyn std::error::Error>> {
    let (model, paths) = load()?;
    for (n, path) in paths.iter().enumerate() {
        let mut g = Game::deal(BASE + 2048 + n as u64);
        for &a in path {
            if g.phase == Phase::Play && [0, 13, 26, 39].contains(&g.records.len()) {
                let k = 0xed79_0000_0000_0000 + 64 * n as u64 + g.records.len() as u64;
                println!("forecast {n} {}", evaluate(&g, &model, k)?);
            }
            g.step(a)?;
        }
    }
    Ok(())
}

#[test]
fn separates_displaced_invitation_from_standing_offer() {
    for (case, actions) in [[53, 54, 52, 52], [53, 54, 55, 52]].into_iter().enumerate() {
        let mut g = (0..100)
            .map(Game::deal)
            .find(|g| g.legal().contains(&53))
            .unwrap();
        for a in actions {
            g.step(a).unwrap();
        }
        while g.phase == Phase::Auction {
            g.step(52).unwrap();
        }
        let mut tags = vec![];
        bids(&g, |_, idx, _| tags.push(idx));
        assert_eq!(&tags[..2], if case == 0 { &[19, 20] } else { &[3, 4] });
        if case == 1 {
            assert_eq!(tags[2], 21);
        }
    }
}

#[test]
fn forecasting_weights_cannot_see_other_hands() {
    let mut g = (0..100)
        .map(Game::deal)
        .find(|g| g.legal().contains(&53))
        .unwrap();
    for a in [53, 54, 52, 52] {
        g.step(a).unwrap();
    }
    for _ in 0..5 {
        g.step(g.legal()[0]).unwrap();
    }
    let actor = g.actor().unwrap();
    let h = g.hands;
    let mut other = g.clone();
    other.hands = g
        .private_draws()
        .unwrap()
        .draw(&mut StdRng::seed_from_u64(72))
        .unwrap();
    assert_ne!(other.hands, h);
    let model = Model {
        rates: std::array::from_fn(|_| std::array::from_fn(|j| j as f64 / 10.)),
    };
    let w = |game: &Game, play| model.posterior(game, play).weight(&h, actor);
    assert_eq!(w(&g, true), w(&other, true));
    assert_ne!(w(&g, true), w(&g, false));
}

mod bid_clock;
mod compare;
pub(crate) mod solver;
pub(crate) mod terminal_fast;

pub(crate) mod signals;
