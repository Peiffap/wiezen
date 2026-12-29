//! Policy selection, clocks and work accounting for a single seat.
use super::{
    baseline::{self, Work},
    game::{Game, Phase},
    neural::{Net, Weights},
};
use std::time::{Duration, Instant};

// The numeric mode is part of the Python interface. Retired IDs stay invalid.
pub(super) enum Policy {
    RustA,
    FixedShortlist,
    ContractRanks,
    Inference(baseline::Inference),
    Uniform,
    Neural(Net),
}

impl Policy {
    pub(super) fn duel(mode: u8, weights: Option<Weights>) -> Result<Self, String> {
        match (mode, weights) {
            (0, Some(w)) => Net::new(w).map(Self::Neural),
            (0, None) => Ok(Self::RustA),
            (5, None) => Ok(Self::ContractRanks),
            (6, None) => Ok(Self::Inference(baseline::Inference::Pairwise)),
            (7, None) => Ok(Self::Uniform),
            (8, None) => Ok(Self::Inference(baseline::Inference::FollowCount)),
            (9, None) => Self::named("ordered"),
            _ => Err("invalid engine mode or weights".into()),
        }
    }

    pub(super) fn named(engine: &str) -> Result<Self, String> {
        match engine {
            "rust_a" => Ok(Self::RustA),
            "fixed_shortlist" => Ok(Self::FixedShortlist),
            "contract_ranks" => Ok(Self::ContractRanks),
            "inference" => Ok(Self::Inference(baseline::Inference::Pairwise)),
            "uniform" => Ok(Self::Uniform),
            "ordered" => Ok(Self::Inference(baseline::Inference::Ordered)),
            "follow_count" => Ok(Self::Inference(baseline::Inference::FollowCount)),
            _ => Err("unknown Rust player".into()),
        }
    }

    pub(super) fn execute(&self, game: &Game, legal: &[usize], action: usize, seed: u64) -> usize {
        if game.phase == Phase::Play && legal.len() > 1 {
            baseline::card_choices(game, matches!(self, Self::ContractRanks))
                .execute(crate::Card::from_index(action as u8), seed)
                .index() as usize
        } else {
            action
        }
    }

    pub(super) fn work(&self) -> Work {
        Work {
            contract_ranks: matches!(self, Self::ContractRanks),
            inference: match self {
                Self::Inference(mode) => Some(*mode),
                _ => None,
            },
            uniform: matches!(self, Self::Uniform),
            auction: crate::auction::AuctionWork {
                convention: match self {
                    Self::RustA | Self::FixedShortlist | Self::ContractRanks => {
                        crate::auction::convention::Profile::REFERENCE
                    }
                    _ => Default::default(),
                },
                adaptive: matches!(
                    self,
                    Self::RustA | Self::Inference(baseline::Inference::Ordered)
                ),
                ..Default::default()
            },
            ..Default::default()
        }
    }
}

pub(super) type Clock = (u64, u64);
pub(super) fn valid_clock((cards, bids): Clock) -> bool {
    (1..=30_000).contains(&cards) && (1..=120_000).contains(&bids)
}

pub(super) struct Player {
    pub(super) policy: Policy,
    pub(super) clock: Clock,
    pub(super) simulations: u32,
}

impl Player {
    pub(super) fn timed(policy: Policy, clock: Clock) -> Self {
        Self {
            policy,
            clock,
            simulations: 0,
        }
    }

    /// The tournament and human practice opponents use the same search.
    pub(super) fn choose(
        &self,
        game: &Game,
        legal: &[usize],
        seed: u64,
        work: &mut Work,
    ) -> Result<(usize, u64), String> {
        let start = Instant::now();
        let ms = if game.bidding() {
            self.clock.1
        } else {
            self.clock.0
        };
        let execute = |action| self.policy.execute(game, legal, action, seed);
        if let Policy::Neural(model) = &self.policy {
            let deadline = (self.simulations == 0).then(|| start + Duration::from_millis(ms));
            let (action, visits, points) =
                model.choose(game, legal, seed, self.simulations, deadline)?;
            work.estimate = Some(points);
            return Ok((execute(action), visits));
        }
        let action = execute(baseline::choose(game, ms, seed, work)?);
        if game.phase == Phase::Exchange {
            return Ok((action, 0));
        }
        let count = crate::budget::last_tree_visits();
        work.record(game, count, start.elapsed().as_micros() as u64);
        Ok((action, count))
    }
}

impl Work {
    pub(super) fn record(&mut self, game: &Game, count: u64, micros: u64) {
        if game.bidding() {
            self.bids += 1;
            self.bid_visits += count;
            self.bid_us += micros;
        } else {
            self.plays += 1;
            self.play_visits += count;
            self.play_us += micros;
        }
    }
}

#[test]
fn neural_execution_samples_the_selected_class_without_extra_search_or_stale_history() {
    use super::{game::ACTIONS, positions};
    let game = positions::replay(0, &[79]).unwrap();
    let legal = game.legal();
    let mut bias = vec![0.; ACTIONS + 1];
    bias[5] = 100.;
    let player = Player {
        policy: Policy::duel(
            0,
            Some((vec![0.; 1024], vec![0.], vec![0.; ACTIONS + 1], bias)),
        )
        .unwrap(),
        clock: (0, 0),
        simulations: 1,
    };
    let mut seen = [false; 2];
    for seed in 0..32 {
        let run = || {
            let mut work = player.policy.work();
            let (action, visits) = player.choose(&game, &legal, seed, &mut work).unwrap();
            assert_eq!(visits, 1);
            assert!(matches!(action, 4 | 5));
            let mut replay = game.clone();
            replay.step(action).unwrap();
            assert_eq!(replay.records.last().unwrap().1.index() as usize, action);
            (action, work.estimate, positions::fingerprint(&replay))
        };
        let row = run();
        assert_eq!(row, run());
        seen[row.0 - 4] = true;
    }
    assert_eq!(seen, [true; 2]);
}

#[test]
fn rust_a_uses_the_same_auction_policy_by_name_and_duel_mode() {
    assert!(Policy::named("adaptive_auction").is_err());
    for policy in [
        Policy::named("rust_a").unwrap(),
        Policy::duel(0, None).unwrap(),
    ] {
        assert!(policy.work().auction.adaptive);
    }
    for name in [
        "fixed_shortlist",
        "inference",
        "uniform",
        "contract_ranks",
        "follow_count",
    ] {
        assert!(!Policy::named(name).unwrap().work().auction.adaptive);
    }
}
