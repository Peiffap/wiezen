//! Practice, tournaments and benchmark positions share one four-seat table.
//! The existing `rl` build feature enables these Python bindings together.
#[cfg(test)]
pub(crate) mod aware;
mod baseline;
mod benchmark;
mod game;
#[cfg(test)]
mod ledger;
#[cfg(test)]
mod mechanism;
mod neural;
#[cfg(test)]
mod ordered_fixtures;
#[cfg(test)]
pub(crate) mod ordered_probe;
mod player;
mod positions;
mod practice;
#[cfg(feature = "ending-clock")]
pub(crate) use positions::double_dummy::offer::Forecast;
mod tournament;

use pyo3::prelude::*;
use rand::{rngs::StdRng, SeedableRng};

fn table_root(seed: u64) -> u64 {
    seed ^ 0x9d8f8c7c40e
}

// Practice also draws later deals from this stream. Each caller owns
// the points at which it advances the generator.
fn table_rng(seed: u64) -> StdRng {
    StdRng::seed_from_u64(table_root(seed))
}

pub(super) fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(positions::position_case, m)?)?;
    m.add_function(wrap_pyfunction!(positions::position_view, m)?)?;
    m.add_function(wrap_pyfunction!(benchmark::position_search, m)?)?;
    m.add_class::<practice::PracticeTable>()?;
    m.add("AUCTION_RULES", "clockwise_reopen_v1")?;
    m.add_function(wrap_pyfunction!(positions::rl_recheck, m)?)?;
    m.add_function(wrap_pyfunction!(tournament::four_clock_match, m)?)?;
    m.add("RL_DUEL_TRACE_VERSION", 2)?;
    m.add_function(wrap_pyfunction!(tournament::rl_duel, m)?)?;
    #[cfg(feature = "ending-clock")]
    m.add_function(wrap_pyfunction!(
        positions::double_dummy::clock::ending_clocks,
        m
    )?)?;
    #[cfg(feature = "ending-clock")]
    m.add_function(wrap_pyfunction!(
        positions::double_dummy::offer::offer_clocks,
        m
    )?)?;
    #[cfg(feature = "ending-clock")]
    m.add_function(wrap_pyfunction!(
        positions::double_dummy::fast::fast_tricks,
        m
    )?)?;
    #[cfg(feature = "ending-clock")]
    m.add_function(wrap_pyfunction!(
        positions::double_dummy::clock::private_bounds,
        m
    )?)?;
    #[cfg(feature = "ending-clock")]
    m.add_function(wrap_pyfunction!(
        positions::double_dummy::clock::panel::solver_play,
        m
    )?)?;
    #[cfg(feature = "ending-clock")]
    m.add_function(wrap_pyfunction!(
        positions::double_dummy::clock::panel::solver_match,
        m
    )?)?;
    neural::register(m)
}
