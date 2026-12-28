//! Training-only starts. The archive stores seeds for an opening observation,
//! never a full hidden deal, a policy label or a prescribed result.
use super::{
    network::{Net, Weights},
    play_episode, Example, Exploration, Game,
};
use crate::seeded;
use crate::{Card, Hand};
use pyo3::{exceptions::PyValueError, prelude::*};
use rand::{rngs::StdRng, SeedableRng};
use rayon::prelude::*;

const ACTIONS: [usize; 9] = [56, 60, 64, 68, 74, 79, 55, 72, 73];

fn start(id: u64) -> (Game, usize) {
    // All features are seat-relative. The opener is left of the dealer.
    let mut rng = StdRng::seed_from_u64(id);
    let kind = *seeded::pick(&ACTIONS, &mut rng).unwrap();
    let suit = seeded::length(&mut rng, 0..4);
    let action = if matches!(kind, 56 | 60 | 64 | 68 | 74) {
        kind + suit
    } else {
        kind
    };
    let mut deck = std::array::from_fn::<_, 52, _>(|i| Card::from_index(i as u8));
    loop {
        seeded::shuffle(&mut deck, &mut rng);
        // Keep a random subset of a strong holding. The rest of the hand
        // is random, so play must distinguish winners from near misses.
        let mut anchors = match kind {
            55 | 72 | 73 => {
                let mut low: Vec<_> = (0..4)
                    .flat_map(|s| (0..3).map(move |r| 13 * s + r))
                    .collect();
                low.push(13 * suit + if kind == 55 { 12 } else { 3 });
                low
            }
            79 => {
                // Dealer must still hold the turned trump.
                let mut high: Vec<_> = (1..13).map(|r| 13 * suit + r).collect();
                high.push(13 * ((suit + 1) % 4) + 12);
                high
            }
            _ => {
                let n = if kind == 74 { 13 } else { 9 + (kind - 56) / 4 };
                (13 - n..13).map(|r| 13 * suit + r).collect()
            }
        };
        seeded::shuffle(&mut anchors, &mut rng);
        let replace = *seeded::pick(&[0, 0, 1, 2, 3, 5, 8], &mut rng).unwrap();
        anchors.truncate(anchors.len() - replace);
        // Keep the dealer's last card out of the opener's hand.
        let mut hands = [Hand::default(); 4];
        let mut count = 0;
        for keep in [true, false] {
            for card in deck {
                if anchors.contains(&(card.index() as usize)) == keep {
                    hands[count / 13].0 |= 1 << card.index();
                    count += 1;
                }
            }
        }
        let mut possible: Vec<_> = hands[3]
            .cards()
            .filter(|c| kind != 79 || c.suit as usize == suit)
            .collect();
        seeded::shuffle(&mut possible, &mut rng);
        if let Some(&turn) = possible.first() {
            let game = Game::start(hands, 3, turn);
            if game.declaration.is_none() {
                return (game, action);
            }
        }
    }
}

fn enter_contract(game: &mut Game, action: usize) -> Result<(), String> {
    game.step(action)?;
    while game.bidding() {
        game.step(52)?;
    }
    Ok(())
}

// Intended contract, actual final contract, opener points and opener records.
type Practice = (&'static str, &'static str, f32, Vec<Example>);

#[pyfunction]
#[pyo3(signature=(weights, seed, starts, simulations, bid_temperature, active_bids, paired_trumps=false))]
#[allow(clippy::too_many_arguments)]
pub(super) fn rl_practice(
    py: Python<'_>,
    weights: Weights,
    seed: u64,
    starts: Vec<(u64, bool)>,
    simulations: u32,
    bid_temperature: f32,
    active_bids: bool,
    paired_trumps: bool,
) -> PyResult<Vec<Practice>> {
    if starts.len() > 4096
        || !(1..=1_000_000).contains(&simulations)
        || !matches!(bid_temperature, 0.5 | 1.0)
    {
        return Err(PyValueError::new_err("invalid practice settings"));
    }
    let net = Net::new(weights).map_err(PyValueError::new_err)?;
    let exploration = if active_bids {
        Exploration::ActiveBids
    } else {
        Exploration::Standard
    };
    py.detach(|| {
        let results = starts
            .into_par_iter()
            .enumerate()
            .map(|(i, (id, revisit))| {
                let (game, action) = start(id);
                let simulate = |bid| -> Result<Practice, String> {
                    // Replay the same draw for paired trumps. Both episodes
                    // then start with the same hand and random stream.
                    let mut rng = StdRng::seed_from_u64(seed.wrapping_add(i as u64));
                    let opening = game.sample(&mut rng)?;
                    let mut play = opening.clone();
                    enter_contract(&mut play, bid)?;
                    let target = play.contract();
                    let g = if revisit { opening } else { play };
                    let ((actual, examples), _, _) = play_episode(
                        &net,
                        g,
                        (&mut rng, seed.wrapping_add(i as u64)),
                        simulations,
                        exploration,
                        bid_temperature,
                        true,
                    )?;
                    let reward = examples.first().ok_or("missing opener decision")?.3;
                    Ok((target, actual, reward * super::SCALE, examples))
                };
                let original = simulate(action)?;
                // Change only trump on the same sampled deal. The simulator
                // supplies both settlements. Never force a free auction.
                let contrast = if paired_trumps && !revisit && matches!(action, 56..=71 | 74..=77) {
                    let base = if action >= 74 {
                        74
                    } else {
                        action - action % 4
                    };
                    let offset = 1 + (id % 3) as usize;
                    Some(simulate(base + (action - base + offset) % 4)?)
                } else {
                    None
                };
                Ok::<_, String>((original, contrast))
            })
            .collect::<Result<Vec<_>, _>>()?;
        // Keep the first N results aligned with the caller's start IDs.
        let (mut original, extra): (Vec<_>, Vec<_>) = results.into_iter().unzip();
        original.extend(extra.into_iter().flatten());
        Ok::<_, String>(original)
    })
    .map_err(PyValueError::new_err)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::HashSet;

    #[test]
    fn starts_are_legal_reproducible_and_redraw_private_opponents() {
        let mut seen = HashSet::new();
        let mut rng = StdRng::seed_from_u64(42);
        for id in 0..400 {
            let (g, a) = start(id);
            assert_eq!(g.actor(), Some(0));
            assert_eq!(g.features(), start(id).0.features());
            assert!(g.declaration.is_none());
            assert!(g.legal().contains(&a));
            let mut other = g.sample(&mut rng).unwrap();
            assert_eq!(g.features(), other.features());
            assert_eq!(g.hands[0], other.hands[0]);
            assert_ne!(g.hands[1], other.hands[1]);
            assert!(other.hands[3].contains(g.auction.turned));
            for h in other.hands {
                assert_eq!(h.len(), 13);
            }
            assert_eq!(
                other.hands.iter().fold(0, |bits, h| bits | h.0),
                (1u64 << 52) - 1
            );
            enter_contract(&mut other, a).unwrap();
            seen.insert(other.contract());
            assert_eq!(other.actor(), Some(0));
            assert!(!other.bidding());
        }
        assert_eq!(seen.len(), 9);
    }
}
