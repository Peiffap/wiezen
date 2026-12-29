//! Recorded auctions may stop before all replies, omit joins or lack the
//! turned card. Only a complete, validated observation can enter search.
use super::*;
use pyo3::{exceptions::PyValueError, types::PyDict};

pub(super) type Action = (u8, String, Option<u8>, Option<String>);

pub(super) fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(auction_view, m)?)?;
    m.add_function(wrap_pyfunction!(after_withdrawal, m)?)?;
    m.add_function(wrap_pyfunction!(validate_auction, m)?)?;
    m.add(
        "BID_PRIORITIES",
        BidAction::ACTIONS
            .into_iter()
            .rev()
            .map(|(a, label)| (label, a.priority()))
            .collect::<Vec<_>>(),
    )?;
    Ok(())
}

#[pyfunction]
#[pyo3(signature=(dealer,turned,bids,alone,order,declaration))]
fn validate_auction(
    dealer: u8,
    turned: Card,
    bids: Vec<Action>,
    alone: bool,
    order: Vec<u8>,
    declaration: Option<(&str, u8, Option<u8>)>,
) -> PyResult<()> {
    let mut state = AuctionState::new(
        PlayerId::try_from(dealer).map_err(PyValueError::new_err)?,
        turned,
        &order,
        declaration,
    )
    .map_err(PyValueError::new_err)?;
    for (seat, label, joins, suit) in bids {
        state
            .replay(seat, &label, joins, suit.as_deref())
            .map_err(PyValueError::new_err)?;
    }
    state.roots(alone).map_err(PyValueError::new_err)?;
    Ok(())
}

#[pyfunction]
fn after_withdrawal(
    py: Python<'_>,
    label: &str,
    players: Vec<PlayerId>,
    dealer: PlayerId,
) -> PyResult<Option<Py<PyDict>>> {
    let action = BidAction::parse(label).map_err(PyValueError::new_err)?;
    let seats: Vec<_> = players.into_iter().map(|p| p.0).collect();
    let remaining = bidding::withdrawal(action, &seats, dealer.0).map_err(PyValueError::new_err)?;
    if remaining.is_empty() {
        return Ok(None);
    }
    let result = PyDict::new(py);
    ordinary(
        &result,
        Bid {
            action,
            trump: None,
        },
        remaining,
        dealer.0,
        None,
    )?;
    Ok(Some(result.unbind()))
}

type Preview = (u8, Option<u8>, Option<u8>);

#[pyfunction]
#[pyo3(signature=(bids, turned=None, base=None, preview=None, dealer=None))]
fn auction_view<'py>(
    py: Python<'py>,
    bids: Vec<Action>,
    turned: Option<Card>,
    base: Option<&str>,
    preview: Option<Preview>,
    dealer: Option<u8>,
) -> PyResult<Bound<'py, PyDict>> {
    use BidAction::*;
    let turned = turned.map(|c| c.suit);
    let mut top = Bid {
        action: BidAction::parse(base.unwrap_or("Pass")).map_err(PyValueError::new_err)?,
        trump: None,
    };
    let mut remaining = 4;
    let mut indices = Vec::new();
    let mut rounds = Vec::new();
    let mut round = 1;
    for (i, (seat, label, _, trump)) in bids.iter().enumerate() {
        PlayerId::try_from(*seat).map_err(PyValueError::new_err)?;
        let action = BidAction::parse(label).map_err(PyValueError::new_err)?;
        if top.respond(indices.len(), action, &mut remaining) {
            indices.clear();
            round += usize::from(i > 0);
        }
        rounds.push(round);
        if action != Pass {
            indices.push(i);
            let trump = if matches!(action, Vraag | SoloSlim) {
                turned
            } else {
                parse_trump(trump.as_deref()).map_err(PyValueError::new_err)?
            };
            top = Bid { action, trump };
        }
    }
    let out = PyDict::new(py);
    if let Some(dealer) = dealer {
        PlayerId::try_from(dealer).map_err(PyValueError::new_err)?;
        let last = bids.last().map_or(dealer, |b| b.0);
        out.set_item("next", (remaining > 0).then(|| AuctionState::after(last)))?;
    }
    out.set_item("remaining", remaining)?;
    out.set_item("standing", &indices)?;
    out.set_item("rounds", rounds)?;
    let mut choices = if remaining == 0 {
        Vec::new()
    } else {
        top.choices(indices.len(), turned)
    };
    choices.sort_by_key(|bid| bid.action.priority());
    out.set_item(
        "choices",
        choices
            .into_iter()
            .map(|bid| (bid.action.label(), bid.trump.map(Suit::symbol)))
            .collect::<Vec<_>>(),
    )?;
    let Some((dealer, caller, partner)) = preview else {
        return Ok(out);
    };
    PlayerId::try_from(dealer).map_err(PyValueError::new_err)?;
    if top.action == Pass {
        return Ok(out);
    }
    let result = PyDict::new(py);
    if matches!(top.action, Troel | Troela) {
        result.set_item("contract", top.action.label())?;
        result.set_item("target", if top.action == Troel { 8 } else { 9 })?;
        result.set_item("declarer", caller)?;
        result.set_item("partner", partner)?;
        result.set_item("leader", partner)?;
        result.set_item("trump", (top.action == Troela).then_some("H"))?;
    } else {
        let players: Vec<_> = indices.iter().map(|&i| bids[i].0).collect();
        ordinary(&result, top, players, dealer, turned)?;
    }
    out.set_item("contract", result)?;
    Ok(out)
}

fn ordinary(
    result: &Bound<'_, PyDict>,
    top: Bid,
    players: Vec<u8>,
    dealer: u8,
    turned: Option<Suit>,
) -> PyResult<()> {
    let mut standing = [false; 4];
    for &seat in &players {
        standing[seat as usize] = true
    }
    let &first = players
        .first()
        .ok_or_else(|| PyValueError::new_err("missing primary bidder"))?;
    let spec = top
        .ordinary_contract(first, standing, dealer, turned)
        .map_err(PyValueError::new_err)?;
    let label = if spec.kind == ContractKind::Abondance {
        top.action.label()
    } else {
        spec.kind.label()
    };
    result.set_item("contract", label)?;
    result.set_item("target", spec.target)?;
    result.set_item("declarer", spec.declarer.0)?;
    result.set_item("partner", spec.partner.map(|p| p.0))?;
    result.set_item("leader", spec.opening_leader.0)?;
    result.set_item("trump", spec.trump.map(Suit::symbol))?;
    if spec.kind.independent() && players.len() > 1 {
        result.set_item(
            "miserie_players",
            players.into_iter().map(usize::from).collect::<Vec<_>>(),
        )?;
    }
    Ok(())
}
