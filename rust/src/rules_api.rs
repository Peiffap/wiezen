//! Deterministic table operations for manual input and stored play.
use super::*;
use pyo3::exceptions::PyValueError;

pub(super) fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(contract_info, m)?)?;
    m.add_function(wrap_pyfunction!(validate_position, m)?)?;
    m.add_function(wrap_pyfunction!(turned_cards, m)?)?;
    m.add_function(wrap_pyfunction!(declarations, m)?)?;
    m.add_function(wrap_pyfunction!(manual_request, m)?)?;
    m.add_function(wrap_pyfunction!(possible_cards, m)?)?;
    m.add_function(wrap_pyfunction!(declaration, m)?)?;
    m.add_function(wrap_pyfunction!(partner_lead, m)?)?;
    m.add_function(wrap_pyfunction!(forced_opening, m)?)?;
    m.add_function(wrap_pyfunction!(legal_cards, m)?)?;
    m.add_function(wrap_pyfunction!(trick_winner, m)?)?;
    m.add_function(wrap_pyfunction!(replay_prefix, m)?)?;
    m.add_function(wrap_pyfunction!(payouts_fixed, m)?)?;
    Ok(())
}

#[derive(IntoPyObject)]
struct ContractInfo {
    contract: &'static str,
    target: u8,
    independent: bool,
    partnership: bool,
}

#[pyfunction]
#[pyo3(signature=(label, target=None, *, joined=true))]
fn contract_info(label: &str, target: Option<u8>, joined: bool) -> PyResult<ContractInfo> {
    let (kind, target) =
        ContractKind::resolve(label, target, joined).map_err(PyValueError::new_err)?;
    Ok(ContractInfo {
        contract: kind.display(target),
        target,
        independent: kind.independent(),
        partnership: kind.is_partnership(),
    })
}

pub(super) fn parse_records(played_records: Vec<(PlayerId, Card)>) -> PyResult<Vec<(u8, Card)>> {
    let mut seen = Hand::default();
    played_records
        .into_iter()
        .map(|(seat, card)| {
            seen.insert(card).map_err(PyValueError::new_err)?;
            Ok((seat.0, card))
        })
        .collect()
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
fn legal_cards(hand: Vec<Card>, lead: Option<Card>) -> PyResult<Vec<u8>> {
    let cards = card_api::collect(&hand)?;
    let legal = lead.map_or(cards, |card| cards.following(card.suit));
    Ok(hand
        .into_iter()
        .filter(|&c| legal.contains(c))
        .map(Card::index)
        .collect())
}

#[pyfunction]
fn trick_winner(plays: Vec<(PlayerId, Card)>, trump: Option<&str>) -> PyResult<u8> {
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

#[derive(IntoPyObject)]
struct Prefix {
    won: [u32; 4],
    lead: u8,
    actor: u8,
    voids: [String; 4],
    trump: Option<char>,
    trick_start: usize,
    settled: bool,
}

#[pyfunction]
#[pyo3(signature=(plays, leader, trump, contract, target, declarer, partner, hand=None, *, miserie_players=None))]
#[allow(clippy::too_many_arguments)]
fn replay_prefix(
    plays: Vec<(PlayerId, Card)>,
    leader: PlayerId,
    trump: Option<&str>,
    contract: &str,
    target: u8,
    declarer: PlayerId,
    partner: Option<PlayerId>,
    hand: Option<Hand>,
    miserie_players: Option<Vec<u8>>,
) -> PyResult<Prefix> {
    let records = parse_records(plays)?;
    let spec = ContractSpec::from_prefix(
        declarer,
        partner,
        ContractKind::resolve(contract, Some(target), partner.is_some())
            .map_err(PyValueError::new_err)?,
        parse_trump(trump).map_err(PyValueError::new_err)?,
        leader,
        records.first().map(|p| p.1),
        hand,
        miserie_players.as_deref(),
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
    Ok(Prefix {
        won: pos.won.map(u32::from),
        lead,
        actor: pos.next,
        voids: suits,
        trump: pos.spec.trump.map(Suit::symbol),
        trick_start: records.len() - trick.len(),
        // Assist can be partway through a trick after an earlier settlement.
        settled: pos.settled(),
    })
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
    let (kind, _) =
        ContractKind::resolve(contract, Some(target), true).map_err(PyValueError::new_err)?;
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

#[pyfunction]
fn declaration(cards: Hand) -> Option<&'static str> {
    cards.declaration()
}

#[pyfunction]
fn partner_lead(cards: Hand, label: &str) -> PyResult<u8> {
    Ok(cards
        .partner_lead(label)
        .map_err(PyValueError::new_err)?
        .index())
}

#[pyfunction]
fn forced_opening(hands: HashMap<PlayerId, Hand>, label: &str, caller: u8) -> PyResult<(u8, u8)> {
    let deal = evidence::seat_map(hands);
    (0..4)
        .find_map(|p| {
            bidding::troel_forced_card(&deal, label, caller, p).map(|card| (p, card.index()))
        })
        .ok_or_else(|| PyValueError::new_err("No matching Troel/Troela partner"))
}

type Swap = (PlayerId, Card, Card, PlayerId);
type Declared<'a> = (&'a str, u8, Option<u8>);

fn known_cards(owners: Vec<(PlayerId, Card)>, records: &[(u8, Card)]) -> PyResult<[Hand; 4]> {
    let mut known = [Hand::default(); 4];
    for (owner, card) in owners {
        evidence::record_owner(&mut known, records, owner, card).map_err(PyValueError::new_err)?;
    }
    Ok(known)
}

fn swap((dealer, turned, requested, owner): Swap) -> sampling::Exchange {
    sampling::Exchange {
        dealer,
        turned,
        requested,
        owner,
    }
}

/// Prove that at least one complete deal exists. Stop at the
/// first legal allocation without drawing a hidden hand.
#[pyfunction]
#[pyo3(signature=(owners, plays, declared, opening, exchange))]
fn validate_position(
    owners: Vec<(PlayerId, Card)>,
    plays: Vec<(PlayerId, Card)>,
    declared: Option<Declared<'_>>,
    opening: Option<Card>,
    exchange: Option<Swap>,
) -> PyResult<()> {
    let records = parse_records(plays)?;
    let known = known_cards(owners, &records)?;
    DealSampler::validate(known, &records, declared, opening, exchange.map(swap))
        .map_err(|why| PyValueError::new_err(format!("Cannot form a legal deal: {why}")))?;
    Ok(())
}

#[pyfunction]
#[pyo3(signature=(owners, plays, declared, opening, exchange, actor, forced))]
fn possible_cards(
    owners: Vec<(PlayerId, Card)>,
    plays: Vec<(PlayerId, Card)>,
    declared: Option<Declared<'_>>,
    opening: Option<Card>,
    exchange: Option<Swap>,
    actor: PlayerId,
    forced: bool,
) -> PyResult<u64> {
    let records = parse_records(plays)?;
    let known = known_cards(owners, &records)?;
    Ok(evidence::possible_cards(
        known,
        records,
        declared,
        opening,
        exchange.map(swap),
        actor,
        forced,
    )
    .0)
}

#[pyfunction]
#[pyo3(signature=(hand,dealer,card=None))]
fn turned_cards(hand: Hand, dealer: PlayerId, card: Option<Card>) -> PyResult<u64> {
    if let Some(card) = card {
        manual::check_turn(hand, dealer, card).map_err(PyValueError::new_err)?;
    }
    Ok(manual::turns(hand, dealer).0)
}

#[pyfunction]
#[pyo3(signature=(hand,answers,dealer,turned))]
fn declarations(
    hand: Hand,
    answers: Vec<(PlayerId, Option<String>)>,
    dealer: Option<PlayerId>,
    turned: Option<Card>,
) -> PyResult<Option<(&'static str, u8)>> {
    manual::declarations(hand, answers, dealer, turned).map_err(PyValueError::new_err)
}

#[pyfunction]
#[pyo3(signature=(hand,dealer,turned,owner,refused,refusing,choice))]
fn manual_request(
    hand: Hand,
    dealer: PlayerId,
    turned: Card,
    owner: PlayerId,
    refused: Vec<(PlayerId, Card)>,
    refusing: Option<Vec<PlayerId>>,
    choice: Option<(Card, Card)>,
) -> PyResult<u64> {
    manual::request(hand, dealer, turned, owner, refused, refusing, choice)
        .map(|h| h.0)
        .map_err(PyValueError::new_err)
}
