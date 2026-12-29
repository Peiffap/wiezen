//! Practice, tournaments and benchmark positions share one four-seat table.
//! The existing `rl` build feature enables these Python bindings together.
#[cfg(test)]
pub(crate) mod aware;
mod baseline;
mod benchmark;
#[cfg(test)]
pub(crate) mod continuation;
mod game;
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
mod tournament;

use pyo3::prelude::*;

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
    neural::register(m)
}
