//! Synthetic duplicate checks only. All rotations pay for every decision.
use super::{play_match, seats, valid_mask, Counters, Decision, Game, Phase, Player, Policy, Work};
use crate::table::{baseline, game::DECLINE, ordered_fixtures::fixed, positions};
use crate::{budget, ordered, Card};
use rand::{rngs::StdRng, RngExt, SeedableRng};

struct Budget {
    bids: u64,
    cards: u64,
    limit: u64,
    spent: u64,
}

// One entry per non-forced decision in the ordinary match trace, including
// exchanges. The same key goes to search and Policy::execute. Only the latter
// derives the private random stream for the physical card.
#[derive(Debug, PartialEq)]
struct Call {
    key: u64,
    observation: String,
    legal: Vec<usize>,
    policy: &'static str,
    selected: usize,
    executed: usize,
    draws: u64,
    confirmations: u64,
}

#[derive(Debug, PartialEq)]
struct Rotation {
    mask: u8,
    contract: &'static str,
    scores: [f32; 4],
    visits: [u64; 4],
    counters: [Counters; 4],
    trace: Vec<Decision>,
    calls: Vec<Call>,
}

impl Budget {
    fn decide(
        &mut self,
        player: &Player,
        g: &Game,
        legal: &[usize],
        key: u64,
        w: &mut Work,
    ) -> Result<(Call, u64), String> {
        let sweeps = if g.bidding() { self.bids } else { self.cards };
        if !(1..=4096).contains(&sweeps) || self.spent >= self.limit {
            return Err("invalid or exhausted fixed budget".into());
        }
        let draws = w.auction.draws + w.draws;
        let confirmations = w.auction.confirmations;
        // A request builds no outer Budget. Reset here so its private
        // continuations are charged once, without the previous call.
        budget::reset_visits();
        let result = fixed(g, key, sweeps, w);
        let visits = budget::last_tree_visits();
        self.spent = self.spent.checked_add(visits).ok_or("visit overflow")?;
        if self.spent > self.limit {
            return Err(format!("visit cap exceeded by {}", self.spent - self.limit));
        }
        let selected = result?;
        assert!(w.auction.adaptive && !w.fixed_outer);
        let call = Call {
            key,
            observation: positions::fingerprint(g),
            legal: legal.to_vec(),
            policy: match w.inference {
                Some(baseline::Inference::Ordered) => ordered::ID,
                None => "rust_a",
                _ => return Err("unexpected duplicate policy".into()),
            },
            selected,
            executed: player.policy.execute(g, legal, selected, key),
            draws: w.auction.draws + w.draws - draws,
            confirmations: w.auction.confirmations - confirmations,
        };
        if g.phase != Phase::Exchange {
            w.record(g, visits, 0);
            assert_eq!(call.draws + call.confirmations, sweeps);
        }
        Ok((call, visits))
    }

    fn rotation(&mut self, game: Game, seed: u64, mask: u8) -> Result<Rotation, String> {
        let ordered = Player::timed(Policy::named("ordered")?, (0, 0));
        let reference = Player::timed(Policy::RustA, (0, 0));
        let mut calls = Vec::new();
        let ((contract, scores, visits, _), counters, mut trace) = play_match(
            game,
            seed,
            seats(mask, &ordered, &reference),
            true,
            |player, g, legal, key, work| {
                let (call, count) = self.decide(player, g, legal, key, work)?;
                let action = call.executed;
                calls.push(call);
                Ok((action, count))
            },
        )?;
        for row in &mut trace {
            row.3 = 0; // No elapsed-time measurement in the comparison.
        }
        Ok(Rotation {
            mask,
            contract,
            scores,
            visits,
            counters,
            trace,
            calls,
        })
    }
}

#[derive(Debug)]
struct Board {
    id: u64,
    seed: u64,
    dealer: u8,
    turned: u8,
    declaration: crate::search::Declaration<'static>,
    games: Vec<Rotation>,
}

// Accept the supplied rl.rotations schedule. Complementary pairs put
// each policy on every hand twice. The first and last masks share seat 0.
fn board(cost: &mut Budget, id: u64, seed: u64, masks: [u8; 4]) -> Result<Board, String> {
    let [a, b, c, d] = masks;
    if !masks.into_iter().all(valid_mask) || a ^ c != 15 || b ^ d != 15 || a & d != 1 {
        return Err("invalid duplicate schedule".into());
    }
    let game = Game::deal(seed);
    let games = masks
        .into_iter()
        .enumerate()
        .map(|(i, mask)| {
            cost.rotation(game.clone(), seed, mask).map_err(|why| {
                format!(
                    "board {id} seed {seed} rotation {i} mask {mask} spent {}: {why}",
                    cost.spent
                )
            })
        })
        .collect::<Result<_, _>>()?;
    Ok(Board {
        id,
        seed,
        dealer: game.auction.dealer,
        turned: game.auction.turned.index(),
        declaration: game.declaration,
        games,
    })
}

fn budget() -> Budget {
    Budget {
        bids: 2,
        cards: 1,
        limit: u64::MAX,
        spent: 0,
    }
}

fn verify(mut game: Game, seed: u64, r: &Rotation) {
    let mut keys = StdRng::seed_from_u64(seed ^ 0x9d8f8c7c40e);
    let mut calls = r.calls.iter();
    let mut visits = [0; 4];
    let mut exchanges = [0; 4];
    for &(actor, action, n, _, count, ev, phase, positive) in &r.trace {
        let p = actor as usize;
        let legal = game.legal();
        assert_eq!(game.actor(), Some(actor));
        assert_eq!(legal.len(), n);
        assert!(legal.contains(&action));
        if n == 1 {
            assert_eq!((count, ev, positive), (0, None, None));
        } else {
            let call = calls.next().unwrap();
            assert_eq!(call.key, keys.random::<u64>());
            assert_eq!(call.observation, positions::fingerprint(&game));
            assert_eq!(call.legal, legal);
            let expected = if r.mask & (1 << p) == 0 {
                "rust_a"
            } else {
                ordered::ID
            };
            assert_eq!(call.policy, expected);
            assert_eq!(call.executed, action);
            if game.phase == Phase::Play {
                let choices = baseline::card_choices(&game, false);
                assert_eq!(
                    choices.representative(Card::from_index(action as u8)),
                    call.selected
                );
            } else {
                assert_eq!(call.selected, action);
            }
            if game.phase == Phase::Exchange {
                assert_eq!(phase, "exchange");
                assert_eq!(
                    (ev, positive, call.draws, call.confirmations),
                    (None, None, 0, 0)
                );
                assert!(count > 0);
                exchanges[p] += count;
            } else {
                assert!(ev.unwrap().is_finite());
                assert!((0.0..=1.0).contains(&positive.unwrap()));
            }
        }
        visits[p] += count;
        game.step(action).unwrap();
    }
    assert!(calls.next().is_none());
    assert_eq!(game.phase, Phase::Done);
    assert_eq!(game.contract(), r.contract);
    assert_eq!(game.scores().unwrap(), r.scores);
    assert_eq!(r.scores.iter().sum::<f32>(), 0.);
    assert_eq!(visits, r.visits);
    for (p, counters) in r.counters.iter().enumerate() {
        assert_eq!(
            visits[p],
            counters["bid_visits"] + counters["play_visits"] + exchanges[p]
        );
    }
}

#[test]
fn complete_duplicate_repeats_and_charges_every_rotation() {
    assert_eq!(ordered::ID, "ordered_outer_v2");
    // Board 0 and board 5 use the same masks in reverse order. Reuse
    // the deal here solely to test order independence.
    let masks = [3, 6, 12, 9];
    let mut cost = budget();
    for bad in [[3, 6, 9, 12], [3, 3, 12, 12], [1, 6, 14, 9]] {
        assert!(board(&mut cost, 0, 0, bad).is_err());
    }
    assert_eq!(cost.spent, 0);
    let first = board(&mut cost, 0, 0, masks).unwrap();
    let original = Game::deal(first.seed);
    assert_eq!(first.id, 0);
    assert_eq!(first.dealer, original.auction.dealer);
    assert_eq!(first.turned, original.auction.turned.index());
    assert!(first.declaration.is_none());
    assert_eq!(first.games.len(), 4);
    for (i, game) in first.games.iter().enumerate() {
        assert_eq!(game.mask, masks[i]);
        verify(original.clone(), first.seed, game);
    }
    let total: u64 = first.games.iter().flat_map(|g| g.visits).sum();
    assert_eq!(cost.spent, total);
    // The ordinary teacher must reproduce the Rust A opener independently
    // when given the tournament key for that exact deal.
    let ordinary = first
        .games
        .iter()
        .find(|r| r.calls[0].policy == "rust_a")
        .unwrap();
    let mut output = Vec::new();
    crate::table::ordered_fixtures::teach(
        &mut output,
        0,
        [first.seed, ordinary.calls[0].key, cost.bids, cost.cards, 1],
        crate::table::ordered_fixtures::Teacher::Standard,
    )
    .unwrap();
    let row: Vec<_> = std::str::from_utf8(&output)
        .unwrap()
        .split_whitespace()
        .collect();
    assert_eq!(row[4], ordinary.calls[0].observation);
    assert_eq!(row[8], ordinary.trace[0].1.to_string());
    assert_eq!(row[9], ordinary.trace[0].4.to_string());
    let mut second = board(&mut cost, 5, 0, [9, 12, 6, 3]).unwrap();
    second.games.reverse();
    assert_eq!(first.games, second.games);
    assert_eq!(cost.spent, 2 * total);
    let opening = first.games[0].trace[0].4;
    assert!(opening > 1);
    let mut capped = Budget {
        limit: opening - 1,
        ..budget()
    };
    let error = board(&mut capped, 0, 0, masks).unwrap_err();
    assert_eq!(capped.spent, opening);
    assert!(error.contains("board 0 seed 0 rotation 0 mask 3"));
    assert!(error.contains("turn 0 seat"));
    assert!(error.ends_with("visit cap exceeded by 1"));
}

#[test]
fn private_inputs_and_confirmation_match_after_redraw() {
    let mut rng = StdRng::seed_from_u64(42);
    let mut cost = Budget {
        bids: 9,
        ..budget()
    };
    for game in [Game::deal(0), positions::replay(0, &[53]).unwrap()] {
        let other = game.sample(&mut rng).unwrap();
        assert_ne!(other.hands, game.hands);
        assert_eq!(other.legal(), game.legal());
        for mode in [0, 9] {
            let player = Player::timed(Policy::duel(mode, None).unwrap(), (0, 0));
            let mut run = |g: &Game| {
                let mut w = player.policy.work();
                let (call, visits) = cost.decide(&player, g, &g.legal(), 810, &mut w).unwrap();
                assert_eq!((call.draws, call.confirmations), (8, 1));
                (call, visits, w.estimate, w.positive, w.auction.full)
            };
            assert_eq!(run(&game), run(&other));
        }
    }
}

#[test]
fn both_policies_execute_both_physical_cards_from_one_group() {
    let game = positions::replay(15, &[79, 30]).unwrap();
    let legal = game.legal();
    assert_eq!(legal, [33, 34]);
    for mode in [0, 9] {
        let player = Player::timed(Policy::duel(mode, None).unwrap(), (0, 0));
        let mut cost = budget();
        for (physical, next) in [(33, "d07299bcb5602950"), (34, "9f31e293513bcdd7")] {
            let key = (0..64)
                .find(|&k| player.policy.execute(&game, &legal, 33, k) == physical)
                .unwrap();
            let mut w = player.policy.work();
            let (call, _) = cost.decide(&player, &game, &legal, key, &mut w).unwrap();
            assert_eq!((call.selected, call.executed), (33, physical));
            let mut replay = game.clone();
            replay.step(call.executed).unwrap();
            assert_eq!(positions::fingerprint(&replay), next);
        }
    }
}

#[test]
fn public_prefix_controls_are_separate_from_duplicate_games() {
    for (seed, prefix) in [
        (0, &[52, 52, 52, 72, 52, 52, 52][..]),
        (1, &[52; 4]),
        (15, &[79, 30]),
    ] {
        let game = positions::replay(seed, prefix).unwrap();
        let mut cost = budget();
        budget::reset_visits();
        budget::record_visits(1 << 50);
        let r = cost.rotation(game.clone(), seed, 3).unwrap();
        verify(game, seed, &r);
        assert!(cost.spent < 1 << 50);
        assert_eq!(cost.spent, r.visits.iter().sum::<u64>());
        match seed {
            0 => assert_eq!(r.trace[0].6, "exchange"),
            1 => assert_eq!((r.trace[0].2, r.trace[0].4), (1, 0)),
            _ => assert_eq!(r.calls[0].selected, 33),
        }
    }
    for prefix in [&[52, 52, 52, 52][..], &[53, 52, 52, 52, DECLINE]] {
        let mut game = Game::deal(0);
        for &action in prefix {
            game.step(action).unwrap();
        }
        let mut cost = budget();
        let r = cost.rotation(game.clone(), 0, 3).unwrap();
        verify(game, 0, &r);
        assert_eq!(r.contract, "Redeal");
        assert_eq!(r.scores, [0.; 4]);
        assert!(r.trace.is_empty());
        assert_eq!(cost.spent, 0);
    }
}
