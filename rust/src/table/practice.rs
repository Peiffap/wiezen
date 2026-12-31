//! Human table. The other three hands and their search inputs stay in Rust.
use super::{
    baseline::{Capture, Inference},
    game::{self, Game, Phase},
    neural::{Net, Weights},
    player::{valid_clock, Player, Policy},
};
use crate::{auction, bindings, BidAction, Card, ContractKind, Hand, PlayerId};
use pyo3::{exceptions::PyValueError, prelude::*, types::PyDict};
use rand::{rngs::StdRng, RngExt};
use std::collections::BTreeMap;
use std::time::{Instant, SystemTime, UNIX_EPOCH};

type Seat = (String, u64, u64, Option<Weights>);
type Action = (usize, String, Option<char>);
const WITHDRAW: usize = 83;
const ALLOW: usize = 84;
const REFUSE: usize = 85;

#[pyclass(module = "wiezen_core._wiezen_core")]
pub(super) struct PracticeTable {
    game: Game,
    bots: Vec<Player>,
    rng: StdRng,
    seed: u64,
    draws: usize,
    pending: Option<Card>,
    version: u64,
    pool: rayon::ThreadPool,
    decisions: Vec<BotDecision>,
    undo: Vec<Turn>,
    redo: Vec<(Turn, Vec<BotDecision>)>,
}

// A turn starts immediately before a human choice. Keep the hidden layout
// and random stream entirely on the native side. Move large bot reports
// between timelines instead of cloning accumulated searches on each action.
struct Turn {
    game: Game,
    draws: usize,
    pending: Option<Card>,
    reports: usize,
}

/// Never contains a hand, a seed, a search tree or a hidden proposal.
/// The immutable player configuration lives on the table.
struct BotDecision {
    seat: u8,
    phase: Phase,
    index: usize,
    action: usize,
    generated: SystemTime,
    elapsed: f64,
    visits: u64,
    points: f64,
    positive: Option<f64>,
    capture: Capture,
}

impl BotDecision {
    fn snapshot<'py>(
        &self,
        py: Python<'py>,
        table: &PracticeTable,
    ) -> PyResult<Bound<'py, PyDict>> {
        let player = &table.bots[self.seat as usize - 1];
        let (engine, policy) = match &player.policy {
            Policy::RustA => ("rust_a", crate::AUCTION_POLICY),
            Policy::Inference(Inference::Ordered) => ("ordered", crate::ordered::ID),
            Policy::Neural(_) => ("neural", super::neural::SEARCH),
            _ => unreachable!("not a practice player"),
        };
        let (phase, chosen) = match self.phase {
            Phase::Auction => (
                "auction",
                auction::label(table.game.bids[self.index].1, false),
            ),
            Phase::Alone => (
                "ask_alone",
                if self.action == game::ACCEPT {
                    "Vraag alleen"
                } else {
                    "Redeal"
                }
                .to_owned(),
            ),
            Phase::Play => ("play", Card::from_index(self.action as u8).text()),
            _ => unreachable!("only completed bid and play estimates are retained"),
        };
        let row = PyDict::new(py);
        row.set_item("seat", self.seat)?;
        row.set_item("phase", phase)?;
        row.set_item("index", self.index)?;
        row.set_item("action", self.action)?;
        row.set_item("chosen", chosen)?;
        row.set_item("engine", engine)?;
        row.set_item("policy", policy)?;
        row.set_item("card_ms", player.clock.0)?;
        row.set_item("bid_ms", player.clock.1)?;
        row.set_item("elapsed_ms", self.elapsed * 1000.)?;
        row.set_item("tree_visits", self.visits)?;
        row.set_item("expected_score", self.points)?;
        if let Ok(t) = self.generated.duration_since(UNIX_EPOCH) {
            row.set_item("generated_ms", t.as_millis())?;
        }
        if let Some(p) = self.positive {
            row.set_item("positive_probability", p)?;
        }
        let rows = match &self.capture {
            Capture::Bids(state, bids) => bindings::bid_rows(py, *state, bids)?,
            Capture::Cards(spec, cards) => (
                bindings::card_rows(py, *spec, PlayerId(self.seat), cards, Card::text)?,
                None,
            ),
            // Neural choice exposes just the backed-up score and visit count.
            Capture::Requested | Capture::Off => return Ok(row),
        };
        row.set_item(
            "rows",
            bindings::finish_rows(py, rows, self.elapsed, self.visits)?,
        )?;
        Ok(row)
    }
}

fn cards(h: Hand) -> Vec<String> {
    h.cards().map(Card::text).collect()
}

impl PracticeTable {
    fn checkpoint(&self) -> Turn {
        Turn {
            game: self.game.clone(),
            draws: self.draws,
            pending: self.pending,
            reports: self.decisions.len(),
        }
    }

    fn restore(&mut self, turn: Turn) {
        self.game = turn.game;
        self.rng = super::table_rng(self.seed);
        self.draws = turn.draws;
        for _ in 0..self.draws {
            self.rng.random::<u64>();
        }
        self.pending = turn.pending;
        // Never restore a browser version, even on an identical position.
        self.version += 1;
    }

    fn actor(&self) -> Option<u8> {
        if self.pending.is_some() {
            Some(0)
        } else {
            self.game.actor()
        }
    }

    fn menu(&self) -> Vec<Action> {
        let g = &self.game;
        let option = |id, name: &str| (id, name.to_owned(), None);
        if self.actor() != Some(0) {
            return vec![];
        }
        if self.pending.is_some() {
            return vec![
                option(ALLOW, "Accept exchange"),
                option(REFUSE, "Refuse exchange"),
            ];
        }
        if g.phase == Phase::Auction {
            return g
                .auction
                .legal_bids()
                .into_iter()
                .rev()
                .map(|b| {
                    (
                        game::bid_id(b),
                        b.action.label().to_owned(),
                        b.trump.map(|t| t.symbol()),
                    )
                })
                .collect();
        }
        let mut menu: Vec<_> = g
            .legal()
            .into_iter()
            .filter_map(|id| {
                Some(match id {
                    game::ACCEPT => option(id, "Play alone"),
                    game::DECLINE => option(id, "Pass & redeal"),
                    game::KEEP => option(id, "Keep turned card"),
                    _ => {
                        let card = Card::from_index(id as u8);
                        if g.phase == Phase::Exchange && g.refused.iter().any(|&(c, _)| c == card) {
                            return None;
                        }
                        option(id, &card.text())
                    }
                })
            })
            .collect();
        if g.phase == Phase::Exchange && !g.refused.is_empty() {
            menu.push(option(WITHDRAW, "Withdraw from Miserie"));
        }
        menu
    }

    fn apply(&mut self, action: usize) -> Result<(), String> {
        let g = &mut self.game;
        if let Some(request) = self.pending {
            g.request(request, action == REFUSE)?;
            self.pending = None;
        } else if action == WITHDRAW {
            let spec = g.spec.as_mut().ok_or("missing contract")?;
            // An opening passer may match after the dealer. Preserve bid order.
            let players: Vec<_> = g
                .bids
                .iter()
                .filter_map(|&(seat, bid)| (bid.action == BidAction::Miserie).then_some(seat))
                .collect();
            let remaining = crate::bidding::withdrawal(g.auction.bid.action, &players, 0)?;
            spec.declarer = PlayerId(*remaining.first().ok_or("missing co-declarer")?);
            spec.independent[0] = false;
            g.auction.standing[0] = false;
            g.auction.primary = Some(spec.declarer.0);
            g.phase = Phase::Play;
        } else if g.phase == Phase::Exchange && action < 52 {
            let card = Card::from_index(action as u8);
            let human_dealer = g.auction.dealer == 0;
            if !human_dealer
                && g.hands[0].contains(card)
                && g.spec.is_some_and(|s| s.independent[0])
            {
                self.pending = Some(card);
            } else {
                g.step(action)?;
                // Tournament co-declarers refuse. Only a human dealer
                // needs another decision after a refusal.
                if human_dealer && g.exchange.is_none() {
                    g.phase = Phase::Exchange;
                }
            }
        } else {
            g.step(action)?;
        }
        self.version += 1;
        Ok(())
    }
}

#[pymethods]
impl PracticeTable {
    #[new]
    fn new(seed: u64, dealer: u8, seats: Vec<Seat>) -> PyResult<Self> {
        if dealer >= 4 || seats.len() != 3 {
            return Err(PyValueError::new_err(
                "Choose three opponents and a valid dealer",
            ));
        }
        let mut bots = Vec::new();
        for (engine, cards, bids, weights) in seats {
            if !valid_clock((cards, bids)) {
                return Err(PyValueError::new_err("Invalid practice clocks"));
            }
            let policy = match (engine.as_str(), weights) {
                ("neural", Some(w)) => Policy::Neural(Net::new(w).map_err(PyValueError::new_err)?),
                ("rust_a" | "ordered", None) => {
                    Policy::named(&engine).map_err(PyValueError::new_err)?
                }
                _ => return Err(PyValueError::new_err("Invalid practice player or weights")),
            };
            bots.push(Player::timed(policy, (cards, bids)));
        }
        let pool = rayon::ThreadPoolBuilder::new()
            .num_threads(1)
            .build()
            .map_err(|e| PyValueError::new_err(e.to_string()))?;
        Ok(Self {
            game: Game::deal_at(seed, Some(dealer)),
            bots,
            rng: super::table_rng(seed),
            seed,
            draws: 0,
            pending: None,
            version: 0,
            pool,
            decisions: Vec::new(),
            undo: Vec::new(),
            redo: Vec::new(),
        })
    }

    fn view<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyDict>> {
        let g = &self.game;
        let out = PyDict::new(py);
        out.set_item("version", self.version)?;
        out.set_item("phase", format!("{:?}", g.phase))?;
        out.set_item("actor", self.actor())?;
        let standing: Vec<_> = (0..4).filter(|&p| g.auction.standing[p]).collect();
        out.set_item("standing", standing)?;
        out.set_item("dealer", g.auction.dealer)?;
        out.set_item("turned", g.auction.turned.text())?;
        out.set_item("declaration", g.declaration.map(|(kind, p, _)| (kind, p)))?;
        out.set_item("hand", cards(g.hands[0]))?;
        out.set_item("menu", self.menu())?;
        out.set_item(
            "bids",
            g.bids
                .iter()
                .map(|(p, b)| (*p, b.action.label(), b.trump.map(|s| s.symbol())))
                .collect::<Vec<_>>(),
        )?;
        out.set_item("contract", g.contract())?;
        out.set_item("pending", self.pending.map(Card::text))?;
        out.set_item(
            "exchange",
            g.exchange.map(|x| (x.requested.text(), x.owner.0)),
        )?;
        out.set_item(
            "refused",
            g.refused
                .iter()
                .map(|(c, p)| (c.text(), *p))
                .collect::<Vec<_>>(),
        )?;
        out.set_item("won", g.won.map(usize::from).to_vec())?;
        out.set_item("leader", g.leader)?;
        out.set_item(
            "records",
            g.records
                .iter()
                .map(|(p, c)| (*p, c.text()))
                .collect::<Vec<_>>(),
        )?;
        if let Some(spec) = g.spec {
            out.set_item("trump", spec.trump.map(|s| s.symbol()))?;
            out.set_item("target", spec.target)?;
            let side: Vec<_> = (0..4)
                .filter(|&p| {
                    p == spec.declarer.0
                        || Some(PlayerId(p)) == spec.partner
                        || spec.independent[p as usize]
                })
                .collect();
            out.set_item(
                "side",
                side.into_iter().map(usize::from).collect::<Vec<_>>(),
            )?;
            if spec.kind == ContractKind::MiserieOnTable {
                let open = PyDict::new(py);
                for i in 1..4 {
                    if spec.independent[i] {
                        open.set_item(i, cards(g.public[i]))?;
                    }
                }
                out.set_item("open", open)?;
            }
        }
        if g.phase == Phase::Done {
            if !self.decisions.is_empty() {
                let decisions = self
                    .decisions
                    .iter()
                    .map(|d| d.snapshot(py, self))
                    .collect::<PyResult<Vec<_>>>()?;
                out.set_item("bot_decisions", decisions)?;
            }
            out.set_item(
                "scores",
                g.scores()
                    .map_err(PyValueError::new_err)?
                    .map(|s| s as i32)
                    .to_vec(),
            )?;
        }
        Ok(out)
    }

    /// The cards still held at settlement, including any earlier exchange.
    /// Active tables expose only the existing private view.
    fn completed_hands(&self) -> PyResult<BTreeMap<u8, Vec<String>>> {
        if self.game.phase != Phase::Done {
            return Err(PyValueError::new_err("hands are hidden until settlement"));
        }
        Ok((0..4)
            .map(|p| (p, cards(self.game.hands[p as usize])))
            .collect())
    }

    fn act(&mut self, version: u64, action: usize) -> PyResult<()> {
        if self.version != version || !self.menu().iter().any(|a| a.0 == action) {
            return Err(PyValueError::new_err("Illegal or stale action"));
        }
        let prior = self.checkpoint();
        self.apply(action).map_err(PyValueError::new_err)?;
        self.undo.push(prior);
        self.redo.clear();
        Ok(())
    }

    fn can_undo(&self) -> bool {
        self.game.phase != Phase::Done && !self.undo.is_empty()
    }

    fn can_redo(&self) -> bool {
        self.actor() == Some(0) && !self.redo.is_empty()
    }

    fn undo(&mut self, version: u64) -> PyResult<()> {
        if self.version != version || !self.can_undo() {
            return Err(PyValueError::new_err("No current move to undo"));
        }
        let prior = self.undo.pop().unwrap();
        let now = self.checkpoint();
        let suffix = self.decisions.split_off(prior.reports);
        self.redo.push((now, suffix));
        self.restore(prior);
        Ok(())
    }

    fn redo(&mut self, version: u64) -> PyResult<()> {
        if self.version != version || !self.can_redo() {
            return Err(PyValueError::new_err("No current move to redo"));
        }
        let (next, suffix) = self.redo.pop().unwrap();
        self.undo.push(self.checkpoint());
        self.decisions.extend(suffix);
        self.restore(next);
        Ok(())
    }

    fn advance(&mut self, py: Python<'_>, version: u64) -> PyResult<()> {
        let seat = self
            .actor()
            .filter(|&p| p != 0 && version == self.version)
            .ok_or_else(|| PyValueError::new_err("No opponent to move"))?;
        let bot = &self.bots[seat as usize - 1];
        let legal = self.game.legal();
        if let [only] = legal.as_slice() {
            return self.apply(*only).map_err(PyValueError::new_err);
        }
        let phase = self.game.phase;
        let index = if phase == Phase::Play {
            self.game.records.len()
        } else {
            self.game.bids.len()
        };
        self.draws += 1;
        let seed = self.rng.random();
        let mut work = bot.policy.work();
        work.capture = Capture::Requested;
        let (action, visits, elapsed) = py
            .detach(|| {
                self.pool.install(|| {
                    let start = Instant::now();
                    let (action, visits) = bot.choose(&self.game, &legal, seed, &mut work)?;
                    Ok::<_, String>((action, visits, start.elapsed().as_secs_f64()))
                })
            })
            .map_err(PyValueError::new_err)?;
        if !legal.contains(&action) {
            return Err(PyValueError::new_err("Opponent chose an illegal action"));
        }
        self.apply(action).map_err(PyValueError::new_err)?;
        if matches!(phase, Phase::Auction | Phase::Alone | Phase::Play) {
            if let Some(points) = work.estimate.filter(|p| p.is_finite()) {
                self.decisions.push(BotDecision {
                    seat,
                    phase,
                    index,
                    action,
                    generated: SystemTime::now(),
                    elapsed,
                    visits,
                    points,
                    positive: work.positive,
                    capture: work.capture,
                });
            }
        }
        Ok(())
    }

    fn next_deal(&mut self, version: u64) -> PyResult<()> {
        if self.game.phase != Phase::Done || self.version != version {
            return Err(PyValueError::new_err(
                "Finish this hand before dealing again",
            ));
        }
        self.draws += 1;
        self.game = Game::deal_at(self.rng.random(), Some((self.game.auction.dealer + 1) % 4));
        self.decisions.clear();
        self.undo.clear();
        self.redo.clear();
        self.version += 1;
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn next_deal_keeps_the_original_stream_after_decision_keys() {
        use rand::SeedableRng;
        for prior in [0, 3] {
            let mut table =
                PracticeTable::new(0, 3, vec![("rust_a".into(), 250, 2000, None); 3]).unwrap();
            let mut original = StdRng::seed_from_u64(0x9d8f8c7c40e);
            for _ in 0..prior {
                assert_eq!(table.rng.random::<u64>(), original.random::<u64>());
            }
            for _ in 0..4 {
                table.apply(52).unwrap();
            }
            table.next_deal(table.version).unwrap();
            let expected = Game::deal_at(original.random(), Some(0));
            assert_eq!(table.game.auction.dealer, 0);
            assert_eq!(table.game.auction.turned, expected.auction.turned);
            assert_eq!(table.game.hands, expected.hands);
            assert_eq!(table.rng.random::<u64>(), original.random::<u64>());
        }
    }

    #[test]
    fn retaining_rows_preserves_fixed_choices_work_and_physical_aliases() {
        use super::super::{baseline, positions};
        use crate::budget;
        for (seed, prefix) in [(0, vec![53]), (0, vec![53, 52, 52, 52]), (15, vec![79, 30])] {
            let g = positions::replay(seed, &prefix).unwrap();
            let legal = g.legal();
            for policy in [Policy::RustA, Policy::named("ordered").unwrap()] {
                let run = |capture| {
                    let mut work = policy.work();
                    work.capture = capture;
                    let mut plan = budget::Plan::timed(Instant::now(), 1, 909);
                    plan.fixed = 3;
                    let choice = baseline::select(&g, plan, &mut work, None).unwrap();
                    (
                        (
                            choice,
                            work.estimate,
                            work.positive,
                            work.full,
                            work.auction.full,
                            budget::last_tree_visits(),
                        ),
                        work.capture,
                    )
                };
                let (base, _) = run(Capture::Off);
                let (recorded, rows) = run(Capture::Requested);
                assert_eq!(base, recorded);
                let (choice, estimate, positive, ..) = recorded;
                match rows {
                    Capture::Bids(_, rows) => {
                        let best = &rows[0];
                        if g.phase == Phase::Alone {
                            let decline = best.redeal.unwrap();
                            assert_eq!(decline.first, choice == game::DECLINE);
                            assert_eq!(decline.gap.samples, 3);
                            assert_eq!(
                                estimate,
                                Some(if decline.first { 0. } else { best.stats.mean() })
                            );
                        } else {
                            assert_eq!(rows.len(), legal.len());
                            assert_eq!(game::bid_id(best.bid), choice);
                            assert_eq!(estimate, Some(best.stats.mean()));
                        }
                    }
                    Capture::Cards(_, rows) => {
                        assert_eq!(legal, [33, 34]);
                        assert_eq!(choice, 33);
                        let mut seen = [false; 2];
                        for stream in 0..64 {
                            let played = policy.execute(&g, &legal, choice, stream);
                            seen[played - 33] = true;
                            let r = rows
                                .iter()
                                .find(|r| r.card.index() as usize == played)
                                .unwrap();
                            assert_eq!(r.alias.unwrap_or(r.card).index(), 33);
                            assert_eq!((Some(r.points), Some(r.positive)), (estimate, positive));
                        }
                        assert_eq!(seen, [true; 2]);
                    }
                    _ => panic!("missing completed estimates"),
                }
            }
        }
    }

    #[test]
    fn opening_passer_can_join_the_left_players_vraag() {
        let mut table =
            PracticeTable::new(0, 3, vec![("rust_a".into(), 250, 2000, None); 3]).unwrap();
        for action in [52, 53, 52, 52] {
            table.apply(action).unwrap();
        }
        assert_eq!(table.actor(), Some(0));
        let actions: Vec<_> = table.menu().iter().map(|a| a.0).collect();
        for action in [52, 54, 55, 79] {
            assert!(actions.contains(&action));
        }
        assert!(table.act(table.version, 53).is_err());
        table.act(table.version, 54).unwrap();
        let spec = table.game.spec.unwrap();
        assert_eq!(spec.declarer, PlayerId(1));
        assert_eq!(spec.partner, Some(PlayerId(0)));
        assert_eq!(table.game.phase, Phase::Play);
    }

    fn ordinary_table(dealer: u8) -> PracticeTable {
        let seed = (0..)
            .find(|&s| Game::deal_at(s, Some(dealer)).declaration.is_none())
            .unwrap();
        PracticeTable::new(seed, dealer, vec![("rust_a".into(), 250, 2000, None); 3]).unwrap()
    }

    #[test]
    fn only_a_finished_table_releases_unplayed_cards() {
        let mut t = ordinary_table(3);
        assert!(t.completed_hands().is_err());
        for _ in 0..4 {
            t.apply(52).unwrap();
        }
        let redeal = t.completed_hands().unwrap();
        assert_eq!(redeal.len(), 4);
        assert!(redeal.values().all(|h| h.len() == 13));
        t.next_deal(t.version).unwrap();
        assert!(t.completed_hands().is_err());

        let mut t = exchange(0);
        let request = t.game.hands[2].cards().next().unwrap();
        t.apply(request.index() as usize).unwrap();
        assert!(t.completed_hands().is_err());
        while let Some(&action) = t.game.legal().first() {
            t.apply(action).unwrap();
        }
        let remaining = t.completed_hands().unwrap();
        assert_eq!(
            remaining.values().map(Vec::len).sum::<usize>() + t.game.records.len(),
            52
        );
        for (seat, card) in [(0, request), (2, t.game.auction.turned)] {
            assert!(
                remaining[&seat].contains(&card.text()) || t.game.records.contains(&(seat, card))
            );
        }
    }

    fn exchange(dealer: u8) -> PracticeTable {
        let mut table = ordinary_table(dealer);
        while let Some(p) = table.game.actor() {
            if table.game.phase != Phase::Auction {
                break;
            }
            table
                .apply(if p == 0 || p == dealer || (dealer == 0 && p == 1) {
                    72
                } else {
                    52
                })
                .unwrap();
        }
        assert_eq!(table.game.phase, Phase::Exchange);
        table
    }

    #[test]
    fn human_dealer_may_retry_or_withdraw_after_refusal() {
        let mut t = exchange(0);
        let id = t.game.hands[1].cards().next().unwrap().index() as usize;
        t.apply(id).unwrap();
        let menu = t.menu();
        assert!(menu.iter().any(|a| a.0 == WITHDRAW));
        assert!(menu.iter().any(|a| a.0 < 52));
        assert!(!menu.iter().any(|a| a.0 == id));
        t.apply(WITHDRAW).unwrap();
        let spec = t.game.spec.unwrap();
        assert_eq!(spec.independent, [false, true, false, false]);
        assert_eq!(spec.declarer.0, 1);
        assert_eq!(t.actor(), Some(1));
    }

    #[test]
    fn withdrawal_preserves_first_declarer_when_an_earlier_passer_matches() {
        let mut t = ordinary_table(0);
        // Seat 2 opens, then the dealer and returning seat 1 both match.
        for action in [52, 72, 52, 72, 72] {
            t.apply(action).unwrap();
        }
        assert_eq!(t.game.phase, Phase::Exchange);
        let request = t.game.hands[1].cards().next().unwrap().index() as usize;
        t.act(t.version, request).unwrap();
        t.act(t.version, WITHDRAW).unwrap();
        let spec = t.game.spec.unwrap();
        assert_eq!(spec.independent, [false, true, true, false]);
        assert_eq!(spec.declarer, PlayerId(2));
        assert_eq!(t.game.auction.primary, Some(2));
        assert_eq!(t.game.auction.standing, spec.independent);
        assert_eq!(t.game.phase, Phase::Play);
    }

    #[test]
    fn human_co_declarer_can_accept_or_refuse_a_bot_request() {
        for action in [ALLOW, REFUSE] {
            let mut t = exchange(3);
            let held = t.game.hands[0].cards().next().unwrap();
            let turned = t.game.auction.turned;
            t.apply(held.index() as usize).unwrap();
            assert_eq!(t.actor(), Some(0));
            assert_eq!(t.menu().len(), 2);
            t.apply(action).unwrap();
            assert_eq!(t.game.phase, Phase::Play);
            assert_eq!(t.game.hands[0].contains(held), action == REFUSE);
            assert_eq!(t.game.hands[0].contains(turned), action == ALLOW);
            assert!(t.game.hands.iter().all(|h| h.len() == 13));
        }
    }
}
