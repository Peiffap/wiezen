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
            (9, None) => Ok(Self::Inference(baseline::Inference::Ordered)),
            (8, None) => Ok(Self::Inference(baseline::Inference::FollowCount)),
            _ => Err("invalid engine mode or weights".into()),
        }
    }

    pub(super) fn named(engine: &str) -> Result<Self, String> {
        match engine {
            "rust_a" => Ok(Self::RustA),
            "contract_ranks" => Ok(Self::ContractRanks),
            "inference" => Ok(Self::Inference(baseline::Inference::Pairwise)),
            "uniform" => Ok(Self::Uniform),
            "ordered" => Ok(Self::Inference(baseline::Inference::Ordered)),
            "follow_count" => Ok(Self::Inference(baseline::Inference::FollowCount)),
            _ => Err("unknown Rust player".into()),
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
        if let Policy::Neural(model) = &self.policy {
            let deadline = (self.simulations == 0).then(|| start + Duration::from_millis(ms));
            let (action, visits, points) =
                model.choose(game, legal, seed, self.simulations, deadline)?;
            work.estimate = Some(points);
            return Ok((action, visits));
        }
        let action = baseline::choose(game, ms, seed, work)?;
        if game.phase == Phase::Exchange {
            return Ok((action, 0));
        }
        let count = crate::budget::last_tree_visits();
        let micros = start.elapsed().as_micros() as u64;
        if game.bidding() {
            work.bids += 1;
            work.bid_visits += count;
            work.bid_us += micros;
        } else {
            work.plays += 1;
            work.play_visits += count;
            work.play_us += micros;
        }
        Ok((action, count))
    }
}
