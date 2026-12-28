//! Offline paired proposal banks for docs/ORDERED_AUCTION_VALIDATION.md.
//! Only the replay driver sees the deal seed. The scorer sees proposals.
use super::{
    game::{bid_id, Game, Phase, ACCEPT, DECLINE},
    positions,
};
use crate::{
    auction, budget,
    ordered::{self, Action, Event, History, Proposal, Settings},
    AuctionState, ContractKind, DealSampler, Hand, PlayerId,
};
use rand::{rngs::StdRng, SeedableRng};
use std::fmt::Write;

fn id(action: Action) -> usize {
    match action {
        Action::Bid(bid) => bid_id(bid),
        Action::Accept => ACCEPT,
        Action::Decline => DECLINE,
    }
}

fn history(g: &Game) -> Result<History, String> {
    let anonymous = g.declaration.map(|(kind, p, _)| (kind, p, None));
    let mut prefix =
        AuctionState::new(PlayerId(g.auction.dealer), g.auction.turned, &[], anonymous)?;
    let mut events = Vec::new();
    for &(actor, bid) in &g.bids {
        events.push(Event {
            prefix,
            actor,
            observed: Action::Bid(bid),
        });
        prefix.advance(actor, bid);
    }
    if g.phase == Phase::Play && g.spec.unwrap().kind == ContractKind::VraagAlone {
        events.push(Event {
            prefix,
            actor: prefix.primary.unwrap(),
            observed: Action::Accept,
        });
    }
    Ok(History(events))
}

// Non-cryptographic identity checks for synthetic fixtures only.
fn mix(hash: u64, x: u64) -> u64 {
    (hash ^ x).wrapping_mul(0x100000001b3)
}

fn view(history: &History, i: usize, hand: Hand) -> u64 {
    let first = history.0[0].prefix;
    let mut hash = [
        first.dealer,
        first.turned.index(),
        first.primary.unwrap_or(4),
        history.0[i].actor,
    ]
    .into_iter()
    .fold(hand.0, |h, n| mix(h, n.into()));
    for byte in first.bid.action.label().bytes() {
        hash = mix(hash, byte.into());
    }
    history.0[..i].iter().fold(hash, |h, e| {
        mix(mix(h, e.actor.into()), id(e.observed) as u64)
    })
}

#[derive(Clone, Copy, PartialEq)]
enum Scope {
    Outer,
    Inner,
    Fixed,
}

fn summarize(out: &mut String, arm: &str, deals: &[[Hand; 4]], known: &[Hand; 4], logs: &[f64]) {
    let shift = logs.iter().copied().fold(f64::NEG_INFINITY, f64::max);
    let weights: Vec<_> = logs.iter().map(|x| (x - shift).exp()).collect();
    let sum: f64 = weights.iter().sum();
    let squares: f64 = weights.iter().map(|x| x * x).sum();
    let finite = weights.iter().filter(|x| x.is_finite()).count();
    let zero = weights.iter().filter(|&&x| x == 0.).count();
    writeln!(
        out,
        "mass {arm} {shift} {sum} {squares} {} {} {finite} {zero}",
        1. / sum,
        sum * sum / squares
    )
    .unwrap();
    // Never print sampled holdings. Only aggregate remaining unknown cards.
    if deals.len() < 2 {
        return;
    }
    let mut owners = [[0.; 4]; 52];
    for (hands, w) in deals.iter().zip(weights) {
        for p in 0..4 {
            for card in Hand(hands[p].0 & !known[p].0).cards() {
                owners[card.index() as usize][p] += w / sum;
            }
        }
    }
    for (card, [a, b, c, d]) in owners.into_iter().enumerate() {
        if a + b + c + d > 0. {
            writeln!(out, "owner {arm} {card} {a} {b} {c} {d}").unwrap();
        }
    }
}

fn bank(
    g: &Game,
    scope: Scope,
    count: usize,
    bank_seed: u64,
    settings: Settings,
) -> Result<String, String> {
    settings.validate()?;
    if !(1..=4096).contains(&count)
        || (scope == Scope::Fixed && count != 1)
        || bank_seed == settings.seed
        || !matches!(g.phase, Phase::Auction | Phase::Alone | Phase::Play)
    {
        return Err("invalid size, streams or phase".into());
    }
    let observer = g.actor().unwrap();
    let history = history(g)?;
    let reference: Vec<_> = history
        .0
        .iter()
        .filter_map(|e| match e.observed {
            Action::Bid(bid) if e.actor != observer => Some((e.prefix, e.actor, bid)),
            _ => None,
        })
        .collect();
    let mut known = g.public;
    known[observer as usize] = g.hands[observer as usize];
    let opening = g.spec.and_then(|s| s.forced_opening).map(|p| p.card);
    let sampler = DealSampler::with_exchange(
        known,
        &g.records,
        g.voids,
        g.declaration,
        opening,
        true,
        g.exchange,
    )?;
    let mut out = String::new();
    let mut deals = Vec::new();
    let mut control = Vec::new();
    let mut candidate = Vec::new();
    let mut support = std::collections::HashSet::new();
    for i in 0..count {
        let offset = (i as u64).wrapping_mul(0x9e37_79b9_7f4a_7c15);
        let mut rng = StdRng::seed_from_u64(bank_seed.wrapping_add(offset));
        let hands = match scope {
            Scope::Outer => sampler.draw(&mut rng)?,
            Scope::Inner => g.sample(&mut rng)?.hands,
            Scope::Fixed => g.hands,
        };
        let proposal = Proposal {
            hands: &hands,
            played: &g.played,
            swap: g.exchange,
            observer,
            fixed_outer: scope == Scope::Fixed,
        };
        let before = (ordered::worlds(), budget::last_tree_visits());
        let a = if g.bidding() && scope == Scope::Outer {
            auction::evidence_weight(&reference, &hands, g.declaration, settings.seed ^ offset)?
                .ln()
        } else {
            0.
        };
        let mid = (ordered::worlds(), budget::last_tree_visits());
        let mut event_work = mid;
        let b = history.log_weight(proposal, settings, |j, event, hand, menu, factor| {
            let why = if proposal.fixed_outer {
                "fixed"
            } else if event.actor == observer {
                "own"
            } else {
                "include"
            };
            let digest = hand.map_or(0, |h| view(&history, j, h));
            let now = (ordered::worlds(), budget::last_tree_visits());
            write!(
                out,
                "event {i} {j} {} {} {why} {digest:016x} {factor} {} {}",
                event.actor,
                id(event.observed),
                now.0 - event_work.0,
                now.1 - event_work.1
            )
            .unwrap();
            event_work = now;
            if menu.is_empty() {
                if matches!(event.observed, Action::Bid(_)) {
                    for bid in event.prefix.legal_bids() {
                        write!(out, " {}", bid_id(bid)).unwrap();
                    }
                } else {
                    write!(out, " {ACCEPT} {DECLINE}").unwrap();
                }
            }
            for price in menu {
                write!(
                    out,
                    " {}:{}:{}",
                    id(price.action),
                    price.points,
                    price.probability
                )
                .unwrap();
            }
            out.push('\n');
        })?;
        let key = hands.map(|h| h.0);
        let digest = if proposal.fixed_outer {
            0
        } else {
            key.into_iter().fold(0, mix)
        };
        support.insert(key);
        writeln!(
            out,
            "world {i} {digest:016x} {a} {b} {} {} {} {}",
            mid.0 - before.0,
            mid.1 - before.1,
            ordered::worlds() - mid.0,
            budget::last_tree_visits() - mid.1
        )
        .unwrap();
        deals.push(hands);
        control.push(a);
        candidate.push(b);
    }
    writeln!(out, "support {observer} {count} {}", support.len()).unwrap();
    summarize(&mut out, "A", &deals, &known, &control);
    summarize(&mut out, "U", &deals, &known, &vec![0.; count]);
    summarize(&mut out, "B", &deals, &known, &candidate);
    Ok(out)
}

#[test]
#[ignore = "explicit synthetic fixtures only, see docs/ORDERED_AUCTION_VALIDATION.md"]
fn ordered_bank() -> Result<(), Box<dyn std::error::Error>> {
    use std::{env, fs, io::Write};
    let text = fs::read_to_string(env::var("WIEZEN_ORDERED_INPUT")?)?;
    let mut out = fs::File::create_new(env::var("WIEZEN_ORDERED_OUTPUT")?)?;
    for (index, line) in text.lines().enumerate() {
        let mut fields = line.split_whitespace();
        let mut next = || fields.next().ok_or("missing field");
        let seed: u64 = next()?.parse()?;
        let prefix: Vec<usize> = match next()? {
            "-" => vec![],
            ids => ids.split(',').map(str::parse).collect::<Result<_, _>>()?,
        };
        let scope = match next()? {
            "outer" => Scope::Outer,
            "inner" => Scope::Inner,
            "fixed" => Scope::Fixed,
            _ => return Err("unknown scope".into()),
        };
        let count = next()?.parse()?;
        let bank_seed = next()?.parse()?;
        let settings = Settings {
            seed: next()?.parse()?,
            worlds: next()?.parse()?,
            width: next()?.parse()?,
            scale: next()?.parse()?,
            mixture: next()?.parse()?,
            exponent: next()?.parse()?,
        };
        if fields.next().is_some() || seed == bank_seed || seed == settings.seed {
            return Err("unexpected fields or reused seed".into());
        }
        let game = positions::replay(seed, &prefix)?;
        writeln!(
            out,
            "case {index} {:?} {}",
            game.phase,
            positions::fingerprint(&game)
        )?;
        out.write_all(bank(&game, scope, count, bank_seed, settings)?.as_bytes())?;
    }
    Ok(())
}

fn settings() -> Settings {
    Settings {
        worlds: 2,
        width: 1,
        scale: 2.,
        mixture: 0.05,
        exponent: 0.5,
        seed: 903,
    }
}

fn table(ids: &[usize]) -> Game {
    let mut g = (0..100)
        .map(|s| Game::deal_at(s, Some(3)))
        .find(|g| g.declaration.is_none())
        .unwrap();
    for &a in ids {
        g.step(a).unwrap();
    }
    g
}

fn proposal(g: &Game, observer: u8) -> Proposal<'_> {
    Proposal {
        hands: &g.hands,
        played: &g.played,
        swap: g.exchange,
        observer,
        fixed_outer: false,
    }
}

#[test]
fn same_legal_prefix_preserves_the_menu_across_suffixes_and_hidden_redraws() {
    // All four bids before seat 0 rejoins remain public, including its pass.
    let g = table(&[52, 53, 52, 52, 54]);
    let h = history(&g).unwrap();
    assert_eq!(h.0.len(), 5);
    let inspect = |game: &Game, observer| {
        let mut rows = Vec::new();
        let log = history(game)
            .unwrap()
            .log_weight(
                proposal(game, observer),
                settings(),
                |i, e, hand, menu, factor| {
                    assert_eq!(hand.is_none(), e.actor == observer);
                    if e.actor == observer {
                        assert!(menu.is_empty());
                        assert_eq!(factor, 0.);
                    } else {
                        assert_eq!(e.prefix.next_bidder(), Some(e.actor));
                        assert!(
                            (menu.iter().map(|p| p.probability).sum::<f64>() - 1.).abs() < 1e-12
                        );
                        assert!(menu
                            .iter()
                            .all(|p| p.probability > 0. && p.points.is_finite()));
                        let observed = menu.iter().find(|p| p.action == e.observed).unwrap();
                        assert_eq!(observed.probability.ln(), factor);
                        rows.push((i, menu.to_vec()));
                    }
                },
            )
            .unwrap();
        (log, rows)
    };
    let (_, rows) = inspect(&g, 0);
    assert_eq!(rows.iter().map(|x| x.0).collect::<Vec<_>>(), [1, 2, 3]);
    let (_, earlier) = inspect(&table(&[52, 53]), 3);
    let (_, later) = inspect(&g, 3);
    assert_eq!(&later[..2], &earlier);
    let other = g.sample(&mut StdRng::seed_from_u64(731)).unwrap();
    assert_ne!(other.hands, g.hands);
    assert_eq!(inspect(&other, 3).1[0], later[0]);
    assert_eq!(inspect(&other, 3).1[3], later[3]);
}

#[test]
fn displaced_bids_and_reopened_joins_reweight_the_same_proposals() {
    for (left, right) in [
        (vec![72, 64, 52, 52, 52], vec![52, 64, 52, 52, 52]),
        (vec![53, 54, 52, 52], vec![52, 53, 52, 52, 54]),
    ] {
        let mut a = table(&left);
        let mut b = table(&right);
        for _ in 0..2 {
            let action = a.legal()[0];
            a.step(action).unwrap();
            b.step(action).unwrap();
        }
        assert_eq!(a.actor(), b.actor());
        assert_eq!(a.hands, b.hands);
        assert_eq!(a.public, b.public);
        assert_eq!(a.voids, b.voids);
        let run = |game| bank(game, Scope::Outer, 4, 311, settings()).unwrap();
        let worlds = |s: &str| {
            s.lines()
                .filter(|l| l.starts_with("world "))
                .map(|l| {
                    let cols: Vec<_> = l.split_whitespace().collect();
                    (cols[2].to_owned(), cols[4].parse::<f64>().unwrap())
                })
                .collect::<Vec<_>>()
        };
        let x = worlds(&run(&a));
        let y = worlds(&run(&b));
        assert!(x.iter().zip(&y).all(|(p, q)| p.0 == q.0));
        assert!((1..4).any(|i| (x[i].1 - x[0].1) - (y[i].1 - y[0].1) != 0.));
    }
}

#[test]
fn unjoined_acceptance_follows_passes_and_fixed_bypasses_only_outer_evidence() {
    let g = table(&[53, 52, 52, 52, ACCEPT]);
    let h = history(&g).unwrap();
    assert_eq!(h.0[4].observed, Action::Accept);
    let mut actual = proposal(&g, 1);
    actual.fixed_outer = true;
    let before = ordered::worlds();
    assert_eq!(
        h.log_weight(actual, settings(), |_, _, hand, menu, _| {
            assert!(hand.is_none() && menu.is_empty());
        })
        .unwrap(),
        0.
    );
    assert_eq!(ordered::worlds(), before);
    actual.fixed_outer = false;
    let mut acceptance = false;
    let log = h
        .log_weight(actual, settings(), |i, _, _, menu, _| {
            if i == 4 {
                assert_eq!(menu[0].action, Action::Accept);
                assert_eq!(menu[1].action, Action::Decline);
                assert_eq!(menu[1].points, 0.);
                acceptance = true;
            }
        })
        .unwrap();
    assert!(acceptance && log < 0. && ordered::worlds() > before);
    let neutral = Settings {
        mixture: 1.,
        ..settings()
    };
    let run = |game: &Game| {
        h.log_weight(proposal(game, 0), neutral, |_, _, _, _, _| {})
            .unwrap()
    };
    assert_eq!(
        run(&g),
        run(&g.sample(&mut StdRng::seed_from_u64(44)).unwrap())
    );
    assert_eq!(
        History::default()
            .log_weight(actual, settings(), |_, _, _, _, _| unreachable!())
            .unwrap(),
        0.
    );
}

#[test]
fn reconstructed_bidding_hands_survive_play_and_exchange() {
    for scenario in ["swapped", "refused", "open", "troel", "troela", "void"] {
        let (seed, prefix) = (0..4096)
            .find_map(|s| positions::generate(s, scenario).unwrap().map(|v| (s, v.0)))
            .unwrap();
        let g = positions::replay(seed, &prefix).unwrap();
        let original = proposal(&g, g.actor().unwrap()).original().unwrap();
        assert_eq!(original, Game::deal(seed).hands);
        let o = bank(&g, Scope::Outer, 2, 918, settings()).unwrap();
        assert_eq!(o, bank(&g, Scope::Outer, 2, 918, settings()).unwrap());
        assert!(!o.contains("NaN"));
        assert!(!bank(&g, Scope::Inner, 2, 918, settings())
            .unwrap()
            .contains("NaN"));
    }
}
