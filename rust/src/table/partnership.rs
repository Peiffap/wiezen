//! Solve the remaining partnership choices on a sampled layout, conditional
//! on no higher contract. The outer player still makes ONE bid across layouts.
use super::*;

struct Layout {
    hands: [Hand; 4],
    // Entries live only inside one auction. Same trump, same opening lead.
    tricks: [Option<u8>; 16],
    solves: u64,
    hits: u64,
}

impl Layout {
    fn new(hands: [Hand; 4]) -> Self {
        Self {
            hands,
            tricks: [None; 16],
            solves: 0,
            hits: 0,
        }
    }

    fn scores(&mut self, s: ContractSpec) -> Result<[i32; 4], String> {
        assert!(matches!(
            s.kind,
            ContractKind::VraagAlone | ContractKind::VraagWithPartner
        ));
        let d = s.declarer.0 as usize;
        let team = (1 << d) | s.partner.map_or(0, |p| 1 << p.0);
        let n = if let Some(n) = self.tricks[team] {
            self.hits += 1;
            n
        } else {
            let n = tail(Position::new(s, [0; 4], &Trick::default()), self.hands)?;
            self.tricks[team] = Some(n);
            // Reversing both team objectives leaves the same optimal line.
            // Reuse the trick count only. Recompute the asymmetric payout.
            if s.partner.is_some() {
                self.tricks[15 ^ team] = Some(13 - n);
            }
            self.solves += 1;
            n
        };
        let mut won = [0; 4];
        won[d] = n;
        won[(15usize ^ team).trailing_zeros() as usize] = 13 - n;
        s.scores(won)
    }

    fn best(&mut self, state: AuctionState) -> Result<[i32; 4], String> {
        use BidAction::*;
        budget::check_time()?;
        if state.bid.action != Meegaan {
            if let Some(p) = state.next_bidder() {
                let bids = state.legal_bids();
                let mut next = |action| {
                    let mut child = state;
                    child.advance(p, *bids.iter().find(|b| b.action == action).unwrap());
                    self.best(child)
                };
                let pass = next(Pass)?;
                let bid = next(if state.primary.is_some() {
                    Meegaan
                } else {
                    Vraag
                })?;
                let i = p as usize;
                return Ok(if bid[i] > pass[i] { bid } else { pass });
            }
        }
        let Some(s) = state.standing_contract(&self.hands)? else {
            return Ok([0; 4]);
        };
        let scores = self.scores(s)?;
        if s.kind == ContractKind::VraagAlone && scores[s.declarer.0 as usize] <= 0 {
            return Ok([0; 4]);
        }
        Ok(scores)
    }
}

pub(super) fn price<const MIX: bool>(
    mut state: AuctionState,
    root: Bid,
    hands: [Hand; 4],
    spec: Option<ContractSpec>,
    stands: bool,
) -> Result<Option<(f64, bool)>, String> {
    use BidAction::*;
    use ContractKind::{VraagAlone, VraagWithPartner};
    if !matches!(root.action, Pass | Vraag | Meegaan)
        || !matches!(state.bid.action, Pass | Vraag)
        || spec.is_some_and(|s| !matches!(s.kind, VraagWithPartner | VraagAlone))
    {
        return Ok(None);
    }
    let mut book = Layout::new(hands);
    state.advance(0, root);
    let open = book.best(state)?[0];
    let value = if MIX {
        let private = match spec {
            Some(s) => book.scores(s)?[0],
            None => 0,
        };
        f64::from(private + open) / 2.
    } else {
        f64::from(open)
    };
    let [roots, solves, hits] = WORK.get();
    WORK.set([roots + 1, solves + book.solves, hits + book.hits]);
    // The existing status field tracks the original private continuation.
    // These trials score only the selected bid on a separate private table.
    Ok(Some((value, stands)))
}

#[test]
#[ignore = "offline sampled partnership choices"]
fn comparison() {
    panel([price::<false>, price::<true>]);
}

#[test]
fn three_partitions_cover_twelve_ordered_pairs() {
    for seed in 0..16 {
        let g = Game::deal(seed);
        if !g.legal().contains(&53) {
            continue;
        }
        let mut book = Layout::new(g.hands);
        let mut state = g.auction;
        for _ in 0..4 {
            let mut offer = state;
            let act = |s: &mut AuctionState, a| {
                let b = s.legal_bids().into_iter().find(|b| b.action == a).unwrap();
                s.advance(s.next_bidder().unwrap(), b);
            };
            act(&mut offer, BidAction::Vraag);
            for _ in 0..3 {
                let mut close = offer;
                act(&mut close, BidAction::Meegaan);
                let spec = close.standing_contract(&g.hands).unwrap().unwrap();
                let direct = Layout::new(g.hands).scores(spec).unwrap();
                assert_eq!(book.scores(spec).unwrap(), direct);
                act(&mut offer, BidAction::Pass);
            }
            act(&mut state, BidAction::Pass);
        }
        assert_eq!((book.solves, book.hits), (3, 9));
    }
}

#[test]
fn askers_can_decline_and_last_volunteer_can_pass() {
    let mut cases = [0; 3];
    for seed in 0..64 {
        let mut g = Game::deal(seed);
        if !g.legal().contains(&53) {
            continue;
        }
        let mut b = Layout::new(g.hands);
        let asker = g.actor().unwrap() as usize;
        for id in [53, 52, 52] {
            g.step(id).unwrap()
        }
        let p = g.actor().unwrap() as usize;
        let s = g.auction;
        let mut alone = g.clone();
        alone.step(52).unwrap();
        let spec = alone.spec.unwrap();
        let raw = b.scores(spec).unwrap();
        let pass = if raw[asker] > 0 { raw } else { [0; 4] };
        assert_eq!(b.best(alone.auction).unwrap(), pass);
        cases[usize::from(raw[asker] > 0)] += 1;
        g.step(54).unwrap();
        let join = b.scores(g.spec.unwrap()).unwrap();
        let best = if join[p] > pass[p] {
            cases[2] += 1;
            join
        } else {
            pass
        };
        assert_eq!(b.best(s).unwrap(), best);
    }
    assert!(cases.iter().all(|&x| x > 0));
}
