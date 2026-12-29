//! The label boundary for manual entry, saved records, and presentation.
//! Search and rule bindings extract checked Card and Hand directly.
use super::*;
use pyo3::{exceptions::PyValueError, types::PyInt, Borrowed};

fn number(value: Borrowed<'_, '_, PyAny>, upper: u64) -> PyResult<u64> {
    if value.is_exact_instance_of::<PyInt>() {
        if let Ok(n) = value.extract::<u64>() {
            if n < upper {
                return Ok(n);
            }
        }
    }
    Err(PyValueError::new_err(format!(
        "expected an integer in 0..{upper}"
    )))
}

impl<'a, 'py> FromPyObject<'a, 'py> for PlayerId {
    type Error = PyErr;
    fn extract(value: Borrowed<'a, 'py, PyAny>) -> PyResult<Self> {
        Ok(PlayerId(number(value, 4)? as u8))
    }
}

impl<'a, 'py> FromPyObject<'a, 'py> for Hand {
    type Error = PyErr;
    fn extract(value: Borrowed<'a, 'py, PyAny>) -> PyResult<Self> {
        number(value, 1 << 52).map(Hand)
    }
}

impl<'a, 'py> FromPyObject<'a, 'py> for Card {
    type Error = PyErr;
    fn extract(value: Borrowed<'a, 'py, PyAny>) -> PyResult<Self> {
        Ok(Card::from_index(number(value, 52)? as u8))
    }
}

pub(super) fn collect(cards: &[Card]) -> PyResult<Hand> {
    let mut hand = Hand::default();
    for &card in cards {
        hand.insert(card).map_err(PyValueError::new_err)?;
    }
    Ok(hand)
}

fn parse(labels: Vec<String>) -> PyResult<Hand> {
    let mut hand = Hand::default();
    for text in labels {
        hand.insert(Card::parse(&text).map_err(PyValueError::new_err)?)
            .map_err(PyValueError::new_err)?;
    }
    Ok(hand)
}

#[pyfunction]
fn card_id(text: &str) -> PyResult<u8> {
    Card::parse(text)
        .map(Card::index)
        .map_err(PyValueError::new_err)
}

#[pyfunction]
fn label(card: Card) -> String {
    card.text()
}

#[pyfunction]
fn mask(labels: Vec<String>) -> PyResult<u64> {
    Ok(parse(labels)?.0)
}

#[pyfunction]
fn from_ids(ids: Vec<Card>) -> PyResult<u64> {
    Ok(collect(&ids)?.0)
}

#[pyfunction]
fn ids(labels: Vec<String>) -> PyResult<Vec<u8>> {
    labels.iter().map(|s| card_id(s)).collect()
}

#[pyfunction]
fn labels(hand: Hand) -> Vec<String> {
    hand.cards().map(Card::text).collect()
}

#[pyfunction]
fn records(plays: Vec<(PlayerId, String)>) -> PyResult<Vec<(u8, u8)>> {
    plays
        .into_iter()
        .map(|(seat, text)| Ok((seat.0, card_id(&text)?)))
        .collect()
}

#[pyfunction]
fn hands(raw: HashMap<PlayerId, Vec<String>>) -> PyResult<HashMap<u8, u64>> {
    raw.into_iter()
        .map(|(seat, cards)| Ok((seat.0, mask(cards)?)))
        .collect()
}

#[pyfunction]
fn remaining(hand: Hand, played: Hand) -> Vec<String> {
    labels(Hand(hand.0 & !played.0))
}

#[pyfunction]
fn known(
    raw: Vec<Hand>,
    evidence: Vec<(PlayerId, Card)>,
    played: Hand,
) -> PyResult<Vec<Vec<String>>> {
    let mut hands: [Hand; 4] = raw
        .try_into()
        .map_err(|_| PyValueError::new_err("expected four hands"))?;
    for (seat, card) in evidence {
        evidence::record_owner(&mut hands, &[], seat, card).map_err(PyValueError::new_err)?;
    }
    Ok(hands.map(|h| remaining(h, played)).into())
}

#[pyfunction]
fn exchange(
    hand: Hand,
    turned: Card,
    requested: Card,
    dealer: PlayerId,
    owner: PlayerId,
) -> PyResult<Vec<String>> {
    if dealer == owner || turned == requested {
        return Err(PyValueError::new_err(
            "exchange needs distinct seats and cards",
        ));
    }
    let mut h = hand;
    if dealer.0 == 0 || owner.0 == 0 {
        let (give, take) = if dealer.0 == 0 {
            (turned, requested)
        } else {
            (requested, turned)
        };
        if !h.remove(give) {
            return Err(PyValueError::new_err(
                "Exchange disagrees with the recorded hand",
            ));
        }
        h.insert(take).map_err(PyValueError::new_err)?;
    }
    Ok(labels(h))
}

/// Only for settled archives. Keep private reconstruction out of Observation.
#[pyfunction]
fn timeline(
    plays: Vec<(PlayerId, Card)>,
    remaining: HashMap<PlayerId, Hand>,
) -> PyResult<Vec<[u64; 4]>> {
    let plays = rules_api::parse_records(plays)?;
    let mut deal = evidence::seat_map(remaining);
    let mut used = Hand::default();
    for hand in deal {
        if used.0 & hand.0 != 0 {
            return Err(PyValueError::new_err("duplicate remaining card"));
        }
        used.0 |= hand.0;
    }
    for &(seat, card) in &plays {
        used.insert(card).map_err(PyValueError::new_err)?;
        deal[seat as usize]
            .insert(card)
            .map_err(PyValueError::new_err)?;
    }
    let mut views = Vec::with_capacity(plays.len() + 1);
    views.push(deal.map(|h| h.0));
    for (seat, card) in plays {
        deal[seat as usize].remove(card);
        views.push(deal.map(|h| h.0));
    }
    Ok(views)
}

#[pyfunction]
fn restore(
    mut hands: [Hand; 4],
    dealer: PlayerId,
    turned: Card,
    requested: Card,
    owner: PlayerId,
) -> PyResult<[u64; 4]> {
    sampling::Exchange {
        dealer,
        owner,
        turned,
        requested,
    }
    .restore(&mut hands)
    .map_err(PyValueError::new_err)?;
    Ok(hands.map(|h| h.0))
}

#[pyfunction]
fn unseen(known: Vec<Hand>) -> Vec<String> {
    let used = known.iter().fold(0, |mask, h| mask | h.0);
    labels(Hand(((1 << 52) - 1) & !used))
}

#[pyfunction]
fn subset(cards: Hand, available: Hand) -> bool {
    cards.0 & !available.0 == 0
}

#[pyfunction]
fn position(
    hand: Hand,
    played: Hand,
    plays: Vec<(PlayerId, Card)>,
    seat: PlayerId,
) -> PyResult<()> {
    let mut seen = Hand::default();
    for &(_, card) in &plays {
        seen.insert(card).map_err(PyValueError::new_err)?;
    }
    if seen != played || hand.0 & played.0 != 0 {
        return Err(PyValueError::new_err(
            "Known cards conflict with played_records",
        ));
    }
    if hand.len() as usize + plays.iter().filter(|(p, _)| *p == seat).count() != 13 {
        return Err(PyValueError::new_err(
            "The acting seat must supply its complete remaining hand",
        ));
    }
    Ok(())
}

#[pyfunction]
fn parse_entry(raw: &str) -> PyResult<Vec<String>> {
    let text = raw.to_ascii_uppercase();
    let mut chars = text.chars().peekable();
    let mut seen = Hand::default();
    let mut out = Vec::new();
    while let Some(c) = chars.next() {
        if c.is_whitespace() || c == ',' || c == ';' {
            continue;
        }
        let mut token = c.to_string();
        if let Some(rank) = chars.next() {
            token.push(rank);
            if rank == '1' && chars.peek() == Some(&'0') {
                token.push(chars.next().unwrap());
            }
        }
        let card = Card::parse(&token)
            .map_err(|_| PyValueError::new_err(format!("Unrecognised card notation: {token}")))?;
        seen.insert(card)
            .map_err(|_| PyValueError::new_err("Duplicate card in entry"))?;
        out.push(card.text());
    }
    Ok(out)
}

pub(super) fn register(parent: &Bound<'_, PyModule>) -> PyResult<()> {
    let m = PyModule::new(parent.py(), "cards")?;
    let deck = Hand((1 << 52) - 1);
    m.add("DECK", labels(deck))?;
    m.add("SUITS", SUITS.iter().collect::<String>())?;
    m.add("RANKS", RANKS)?;
    m.add(
        "RANK",
        deck.cards()
            .map(|c| (c.text(), c.rank as u8))
            .collect::<HashMap<_, _>>(),
    )?;
    m.add(
        "HEARTS",
        deck.cards()
            .filter(|c| c.suit == Suit::Hearts)
            .map(Card::text)
            .collect::<Vec<_>>()
            .into_iter()
            .rev()
            .collect::<Vec<_>>(),
    )?;
    m.add(
        "ACES",
        deck.cards()
            .filter(|c| c.rank == Rank::Ace)
            .map(Card::text)
            .collect::<Vec<_>>(),
    )?;
    m.add("FULL", deck.0)?;
    macro_rules! functions {
        ($($fun:ident),*) => { $(m.add_function(wrap_pyfunction!($fun,&m)?)?;)* };
    }
    functions!(
        card_id,
        label,
        mask,
        from_ids,
        ids,
        labels,
        records,
        hands,
        remaining,
        known,
        exchange,
        timeline,
        restore,
        unseen,
        subset,
        position,
        parse_entry
    );
    parent.add_submodule(&m)
}
