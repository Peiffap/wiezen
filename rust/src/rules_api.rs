//! Deterministic table operations for manual input and stored play.
use super::*;
use pyo3::exceptions::PyValueError;

pub(super) fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(validate_position, m)?)?;
    m.add_function(wrap_pyfunction!(declaration, m)?)?;
    m.add_function(wrap_pyfunction!(partner_lead, m)?)?;
    m.add_function(wrap_pyfunction!(forced_opening, m)?)?;
    m.add_function(wrap_pyfunction!(legal_cards, m)?)?;
    m.add_function(wrap_pyfunction!(trick_winner, m)?)?;
    m.add_function(wrap_pyfunction!(play_prefix, m)?)?;
    m.add_function(wrap_pyfunction!(payouts_fixed, m)?)?;
    Ok(())
}

pub(super) fn parse_records(played_records: Vec<(u8, String)>) -> PyResult<Vec<(u8, Card)>> {
    let records: Vec<(u8, Card)> = played_records
        .into_iter()
        .map(|(p, s)| {
            PlayerId::try_from(p).map_err(PyValueError::new_err)?;
            Ok((p, Card::parse(&s).map_err(PyValueError::new_err)?))
        })
        .collect::<PyResult<_>>()?;
    if records.len() > 52
        || records.iter().map(|(_, c)| c).collect::<HashSet<_>>().len() != records.len()
    {
        return Err(PyValueError::new_err("invalid or duplicate played cards"));
    }
    Ok(records)
}

pub(super) fn totals(tricks_won: Vec<u8>) -> PyResult<[u8; 4]> {
    if tricks_won.len() != 4 || tricks_won.iter().map(|v| *v as usize).sum::<usize>() > 13 {
        return Err(PyValueError::new_err(
            "scoring requires four trick totals summing to at most 13",
        ));
    }
    tricks_won
        .try_into()
        .map_err(|_| PyValueError::new_err("four trick totals required"))
}

#[pyfunction]
fn legal_cards(hand: Vec<String>, lead: Option<&str>) -> PyResult<Vec<String>> {
    let mut cards = Hand::default();
    let mut ordered = Vec::with_capacity(hand.len());
    for text in hand {
        let card = Card::parse(&text).map_err(PyValueError::new_err)?;
        cards.insert(card).map_err(PyValueError::new_err)?;
        ordered.push(card);
    }
    let legal = match lead {
        Some(text) => cards.following(Card::parse(text).map_err(PyValueError::new_err)?.suit),
        None => cards,
    };
    Ok(ordered
        .into_iter()
        .filter(|&c| legal.contains(c))
        .map(Card::text)
        .collect())
}

#[pyfunction]
fn trick_winner(plays: Vec<(u8, String)>, trump: Option<&str>) -> PyResult<u8> {
    let mut trick = Trick::default();
    for (p, card) in parse_records(plays)? {
        trick
            .push(PlayedCard {
                player: PlayerId(p),
                card,
            })
            .map_err(PyValueError::new_err)?;
    }
    trick
        .winner(parse_trump(trump).map_err(PyValueError::new_err)?)
        .map(|p| p.0)
        .ok_or_else(|| PyValueError::new_err("empty trick"))
}

type Prefix = ([u32; 4], u8, u8, [String; 4]);

#[pyfunction]
#[pyo3(signature=(plays, leader, trump, contract, target, declarer, partner))]
fn play_prefix(
    plays: Vec<(u8, String)>,
    leader: u8,
    trump: Option<&str>,
    contract: &str,
    target: u8,
    declarer: u8,
    partner: Option<u8>,
) -> PyResult<Prefix> {
    let records = parse_records(plays)?;
    let spec = ContractSpec::new(
        declarer,
        partner,
        contract,
        target,
        parse_trump(trump).map_err(PyValueError::new_err)?,
        leader,
    )
    .map_err(PyValueError::new_err)?;
    let pos = search::Position::replay(spec, &records).map_err(PyValueError::new_err)?;
    let mut voids = [0; 4];
    play_history(&records, &mut voids).map_err(PyValueError::new_err)?;
    let suits = voids.map(|mask| {
        (0..4)
            .filter(|i| mask & (1 << i) != 0)
            .map(|i| SUITS[i])
            .collect()
    });
    let (_, trick) = records.as_chunks::<4>();
    let lead = trick.first().map_or(pos.next, |p| p.0);
    Ok((pos.won.map(u32::from), lead, pos.next, suits))
}

#[pyfunction]
fn payouts_fixed(
    contract: &str,
    target: u8,
    tricks_won: Vec<u8>,
    declarer: u8,
    players: Option<Vec<u8>>,
) -> PyResult<bool> {
    let declarer = PlayerId::try_from(declarer).map_err(PyValueError::new_err)?;
    let kind = ContractKind::parse(contract).map_err(PyValueError::new_err)?;
    kind.validate_target(contract, target)
        .map_err(PyValueError::new_err)?;
    let mask = declarer_mask(kind, declarer, players.as_deref()).map_err(PyValueError::new_err)?;
    let won = totals(tricks_won)?;
    Ok(scoring::payouts_fixed(
        kind,
        target,
        declarer.0,
        mask,
        won,
        13 - won.iter().sum::<u8>(),
    ))
}

fn parse_hand(cards: Vec<String>) -> PyResult<Hand> {
    let mut hand = Hand::default();
    for text in cards {
        hand.insert(Card::parse(&text).map_err(PyValueError::new_err)?)
            .map_err(PyValueError::new_err)?;
    }
    Ok(hand)
}

#[pyfunction]
fn declaration(cards: Vec<String>) -> PyResult<Option<&'static str>> {
    Ok(parse_hand(cards)?.declaration())
}

#[pyfunction]
fn partner_lead(cards: Vec<String>, label: &str) -> PyResult<String> {
    Ok(parse_hand(cards)?
        .partner_lead(label)
        .map_err(PyValueError::new_err)?
        .text())
}

#[pyfunction]
fn forced_opening(
    hands: HashMap<u8, Vec<String>>,
    label: &str,
    caller: u8,
) -> PyResult<(u8, String)> {
    let deal = evidence::parse_seat_map(hands).map_err(PyValueError::new_err)?;
    (0..4)
        .find_map(|p| {
            bidding::troel_forced_card(&deal, label, caller, p).map(|card| (p, card.text()))
        })
        .ok_or_else(|| PyValueError::new_err("No matching Troel/Troela partner"))
}

/// Prove that at least one complete deal exists. Construction counts
/// legal allocations deterministically and never draws a hidden hand.
#[pyfunction]
#[pyo3(signature=(owners, plays, declared, opening, exchange))]
fn validate_position(
    owners: Vec<(u8, String)>,
    plays: Vec<(u8, String)>,
    declared: Option<(&str, u8, Option<u8>)>,
    opening: Option<&str>,
    exchange: Option<(u8, String, String, u8)>,
) -> PyResult<()> {
    let records = parse_records(plays)?;
    let mut known = [Hand::default(); 4];
    for (p, text) in owners {
        let owner = PlayerId::try_from(p).map_err(PyValueError::new_err)?;
        let card = Card::parse(&text).map_err(PyValueError::new_err)?;
        evidence::record_owner(&mut known, &records, owner, card).map_err(PyValueError::new_err)?;
    }
    let opening = opening
        .map(Card::parse)
        .transpose()
        .map_err(PyValueError::new_err)?;
    let swap = if let Some((dealer, turned, requested, owner)) = exchange {
        Some(sampling::Exchange {
            dealer: PlayerId::try_from(dealer).map_err(PyValueError::new_err)?,
            owner: PlayerId::try_from(owner).map_err(PyValueError::new_err)?,
            turned: Card::parse(&turned).map_err(PyValueError::new_err)?,
            requested: Card::parse(&requested).map_err(PyValueError::new_err)?,
        })
    } else {
        None
    };
    DealSampler::with_exchange(known, &records, [0; 4], declared, opening, true, swap)
        .map_err(|why| PyValueError::new_err(format!("Cannot form a legal deal: {why}")))?;
    Ok(())
}
