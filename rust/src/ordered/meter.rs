use super::*;
use crate::table::ordered_probe::id;
use std::cell::{Cell, RefCell};
use std::io::{BufWriter, Write};
thread_local! {
    static ENABLED: Cell<bool> = const { Cell::new(false) };
    static DIGEST: Cell<u64> = const { Cell::new(0) };
    static OUT: RefCell<Option<BufWriter<std::fs::File>>> = const { RefCell::new(None) };
    static CASE: Cell<usize> = const { Cell::new(0) };
    static CALL: Cell<usize> = const { Cell::new(0) };
    static OBS: Cell<u8> = const { Cell::new(0) };
    static STATUS: Cell<&'static str> = const { Cell::new("include") };
    static COST: Cell<Tally> = const { Cell::new(Tally([0; 12])) };
    static LOSSES: Cell<(usize, usize)> = const { Cell::new((0, 0)) };
    static RESTORES: Cell<u64> = const { Cell::new(0) };
    static SHARE: Cell<bool> = const { Cell::new(false) };
    static CHECK: Cell<bool> = const { Cell::new(false) };
    static PATH: RefCell<Vec<Vec<u8>>> = const { RefCell::new(Vec::new()) };
    static SKIP: Cell<bool> = const { Cell::new(false) };
}

pub fn setup() {
    match std::env::var("WIEZEN_PRICE_CUT").as_deref().unwrap_or("0") {
        "0" => (),
        "1" => SKIP.set(true),
        "2" => SHARE.set(true),
        "3" => {
            SHARE.set(true);
            SKIP.set(true);
        }
        _ => panic!("expected 0,1,2 or 3"),
    }
    if let Ok(p) = std::env::var("WIEZEN_PRICES_OUTPUT") {
        let mut f = BufWriter::new(std::fs::File::create_new(p).unwrap());
        writeln!(f,"case call observer event actor observed action status worlds visits trials nested cache invites iw iv it accepts aw av at proved points probability tickets").unwrap();
        OUT.set(Some(f));
        ENABLED.set(true);
    }
}
pub fn finish() {
    ENABLED.set(false);
    if let Some(mut out) = OUT.take() {
        out.flush().unwrap();
    }
}
pub fn reset(i: usize) {
    DIGEST.set(0);
    CASE.set(i);
    CALL.set(0);
}
pub fn begin(obs: u8) {
    OBS.set(obs);
    CALL.set(CALL.get() + 1);
}
pub fn cut() -> bool {
    SKIP.get()
}
#[derive(Copy, Clone, Default)]
pub struct Tally([u64; 12]);
pub fn add(i: usize, n: u64) {
    if !ENABLED.get() {
        return;
    }
    let mut t = COST.get();
    t.0[i] += n;
    COST.set(t)
}
pub fn proposal(p: Proposal, i: usize, e: Event) {
    let status = if p.fixed_outer {
        "fixed"
    } else if p.observer == e.actor {
        "own"
    } else {
        "include"
    };
    STATUS.set(status);
    if status != "include" {
        emit(i, e, 0, None, Tally::default());
    }
}
pub fn set_actor() {
    STATUS.set("actor");
}
pub fn tick() -> (u64, u64, u64, Tally) {
    (
        budget::last_tree_visits(),
        worlds(),
        COST.get().0[1],
        COST.get(),
    )
}
pub fn charge_nested(accept: bool, start: (u64, u64, u64, Tally)) {
    let j = if accept { 7 } else { 3 };
    add(j, 1);
    let end = tick();
    let less = |i: usize| {
        if accept {
            0
        } else {
            end.3 .0[i] - start.3 .0[i]
        }
    };
    add(j + 1, end.1 - start.1 - less(8));
    add(j + 2, end.0 - start.0 - less(9));
    add(j + 3, end.2 - start.2 - less(10));
}
pub fn capture(start: (u64, u64, u64, Tally)) -> Tally {
    let mut t = COST.take();
    t.0[0] = budget::last_tree_visits() - start.0;
    t.0[11] = worlds() - start.1;
    t
}
pub fn init() {
    COST.set(Tally::default());
}
pub fn emit(i: usize, e: Event, n: usize, row: Option<Price>, t: Tally) {
    OUT.with_borrow_mut(|out| {
        let Some(out) = out else { return };
        let status = STATUS.get();
        let obs = if status == "actor" {
            "-".into()
        } else {
            id(e.observed).to_string()
        };
        let [visits, trials, cache, invites, iw, iv, it, accepts, aw, av, at, nested] = t.0;
        let action = row.map_or_else(|| "-".into(), |r| id(r.action).to_string());
        let tail = row.map_or_else(
            || "- -".into(),
            |r| format!("{} {}", r.points, r.probability),
        );
        let high = matches!(
            row.map(|r| r.action),
            Some(Action::Bid(Bid {
                action: BidAction::Abondance(_) | BidAction::Solo | BidAction::SoloSlim,
                ..
            }))
        );
        let proved = usize::from((cut() || sharing()) && high && trials == 0);
        writeln!(
            out,
            "{} {} {} {i} {} {obs} {action} {status} {n} {visits} {trials} {nested} {cache} \
             {invites} {iw} {iv} {it} {accepts} {aw} {av} {at} {proved} {tail} {:016x}",
            CASE.get(),
            CALL.get() - 1,
            OBS.get(),
            e.actor,
            DIGEST.get()
        )
        .unwrap();
    });
}

pub fn exact(actor: u8, hand: Hand, prefix: AuctionState, bid: Bid) -> Result<Option<f64>, String> {
    if !matches!(
        bid.action,
        BidAction::Abondance(_) | BidAction::Solo | BidAction::SoloSlim
    ) || hand.len() != 13
    {
        return Ok(None);
    }
    let spec = bid.ordinary_contract(actor, [false; 4], prefix.dealer, Some(prefix.turned.suit))?;
    let Some(suit) = spec.trump else {
        return Ok(None);
    };
    if spec.partner.is_some() || spec.declarer.0 != actor {
        return Ok(None);
    }
    let missing = (0..13)
        .rev()
        .take_while(|&r| !hand.contains(crate::Card::new(suit, crate::Rank::from_index(r))))
        .count();
    if 13 - missing.div_ceil(3) < spec.target as usize {
        Ok(Some(spec.seat_range(actor)?.0))
    } else {
        Ok(None)
    }
}

pub fn ticket(n: u64) {
    if ENABLED.get() {
        DIGEST.set((DIGEST.get() ^ n).wrapping_mul(0x100000001b3));
    }
}

#[test]
fn meter_boundaries() {
    use crate::{Bid, Card, PlayerId, Rank, Suit};
    let p = AuctionState::new(PlayerId(3), Card::parse("H2").unwrap(), &[], None).unwrap();
    let mut strong = Hand(0);
    for i in 0..13 {
        strong
            .insert(Card::new(Suit::Hearts, Rank::from_index(i)))
            .unwrap();
    }
    for k in 0..=13 {
        let mut hand = strong;
        for r in 0..k {
            hand.remove(Card::new(Suit::Hearts, Rank::from_index(12 - r)));
            hand.insert(Card::new(Suit::Clubs, Rank::from_index(r)))
                .unwrap();
        }
        for (a, threshold, loss) in [
            (BidAction::Solo, 1, -75.),
            (BidAction::SoloSlim, 1, -90.),
            (BidAction::Abondance(12), 4, -27.),
            (BidAction::Abondance(11), 7, -24.),
            (BidAction::Abondance(10), 10, -18.),
            (BidAction::Abondance(9), 13, -15.),
        ] {
            let b = Bid {
                action: a,
                trump: Some(Suit::Hearts),
            };
            assert_eq!(
                exact(0, hand, p, b).unwrap(),
                (k >= threshold).then_some(loss)
            );
            assert_eq!(exact(0, Hand(hand.0 & (hand.0 - 1)), p, b).unwrap(), None);
        }
        for a in [
            BidAction::Solo,
            BidAction::Pass,
            BidAction::Meegaan,
            BidAction::Vraag,
        ] {
            assert_eq!(
                exact(
                    0,
                    hand,
                    p,
                    Bid {
                        action: a,
                        trump: None
                    }
                )
                .unwrap(),
                None
            );
        }
    }
}
#[test]
fn meter_hold_prices() {
    use crate::{Card, PlayerId};
    use rand::SeedableRng;
    for w in [4, 16] {
        let settings = Settings {
            worlds: w,
            ..Config::candidate(91121, false).outer
        };
        for k in 0..16 {
            let mut rng = rand::rngs::StdRng::seed_from_u64((0xdb50u64 << 48) + k);
            let c = Card::parse("S2").unwrap();
            let prefix = AuctionState::new(PlayerId(3), c, &[], None).unwrap();
            let mut known = [Hand(0); 4];
            known[3].insert(c).unwrap();
            let h = crate::DealSampler::new(known, &[], [0; 4], None, None, true)
                .unwrap()
                .draw(&mut rng)
                .unwrap()[0];
            let hist = History(vec![Event {
                prefix,
                actor: 0,
                observed: Action::Bid(prefix.legal_bids()[0]),
            }]);
            let run = |skip| {
                SKIP.set(skip);
                reset(0);
                begin(1);
                ENABLED.set(true);
                budget::reset_visits();
                let menu = hist.prices(0, h, settings).unwrap();
                ENABLED.set(false);
                SKIP.set(false);
                (menu, DIGEST.get(), budget::last_tree_visits())
            };
            let a = run(false);
            let b = run(true);
            assert_eq!(a.0, b.0);
            assert_eq!(a.1, b.1);
            assert!(a.2 >= b.2);
        }
    }
}

pub fn sharing() -> bool {
    SHARE.get()
}
pub fn card(first: bool, c: u8) {
    if CHECK.get() {
        PATH.with_borrow_mut(|path| {
            if first {
                path.push(Vec::new());
            }
            path.last_mut().unwrap().push(c);
        })
    }
}

pub fn restore() {
    if CHECK.get() {
        RESTORES.set(RESTORES.get() + 1);
    }
}
pub fn result(score: f64) {
    let (n, w) = LOSSES.get();
    LOSSES.set((n + 1, w + usize::from(score >= 0.)));
}
pub fn clear_results() {
    LOSSES.set((0, 0));
}
pub fn all_lost(n: usize) -> bool {
    n > 0 && LOSSES.get() == (n, 0)
}

#[test]
fn meter_path_induction() {
    use crate::{Card, PlayerId};
    use rand::SeedableRng;
    let mut checks = 0;
    let mut shorter = 0;
    let mut one = 0;
    let mut mixed = 0;
    let mut all_win = 0;
    let mut observed = 0;
    CHECK.set(true);
    RESTORES.set(0);
    let c = Card::parse("S2").unwrap();
    let prefix = AuctionState::new(PlayerId(3), c, &[], None).unwrap();
    let mut known = [Hand(0); 4];
    known[3].insert(c).unwrap();
    let sampler = crate::DealSampler::new(known, &[], [0; 4], None, None, true).unwrap();
    for w in [1, 4, 16, 32, 33, 65] {
        for k in 0..48 {
            let seed = (0xdb51u64 << 48) + k;
            let h = if k == 0 {
                Hand((1 << 13) - 1)
            } else {
                sampler
                    .draw(&mut rand::rngs::StdRng::seed_from_u64(seed))
                    .unwrap()[0]
            };
            let mut bidder = Bidder::sample(0, h, prefix, None, seed ^ 0x3896142774, w).unwrap();
            let mut failed: [Option<Vec<Vec<u8>>>; 4] = Default::default();
            for bid in prefix.legal_bids().into_iter().rev() {
                if !matches!(
                    bid.action,
                    BidAction::Abondance(_) | BidAction::Solo | BidAction::SoloSlim
                ) {
                    continue;
                }
                let s = if let Some(v) = bid.trump {
                    v as usize
                } else {
                    continue;
                };
                clear_results();
                PATH.take();
                let points = bidder.price(prefix, bid, 2).unwrap();
                let paths = PATH.take();
                assert_eq!(paths.len(), w);
                let (n, wins) = LOSSES.get();
                assert_eq!(n, w);
                one += usize::from(wins == 1 && w > 1);
                mixed += usize::from(wins > 0 && wins < w);
                all_win += usize::from(wins == w);
                observed += 1;
                if let Some(prev) = &failed[s] {
                    assert_eq!(wins, 0);
                    assert_eq!(
                        points,
                        bid.ordinary_contract(
                            0,
                            [false; 4],
                            prefix.dealer,
                            Some(prefix.turned.suit)
                        )
                        .unwrap()
                        .seat_range(0)
                        .unwrap()
                        .0
                    );
                    for (lo, hi) in prev.iter().zip(&paths) {
                        assert!(lo.starts_with(hi));
                        checks += 1;
                        shorter += usize::from(lo.len() > hi.len());
                    }
                }
                if all_lost(w) {
                    failed[s] = Some(paths);
                }
            }
        }
    }
    CHECK.set(false);
    println!("guards {observed} prefixes {checks} shorter {shorter} restores {} one {one} mixed {mixed} all_win {all_win}",RESTORES.get());
    assert!(checks > 0 && shorter > 0 && RESTORES.get() > 0 && one > 0 && mixed > 0 && all_win > 0);
}

pub fn toggle(flag: usize) {
    reset(0);
    ENABLED.set(true);
    SHARE.set(flag & 2 != 0);
    SKIP.set(flag & 1 != 0);
}
pub fn digest_and_clear() -> u64 {
    ENABLED.set(false);
    SHARE.set(false);
    SKIP.set(false);
    DIGEST.get()
}

/// One ordinary fixed search, with the same exclusive nested counters as emit().
pub(crate) fn measured<T>(search: impl FnOnce() -> T) -> (T, [u64; 12], u64) {
    budget::reset_visits();
    toggle(0);
    init();
    let start = tick();
    let result = search();
    (result, capture(start).0, digest_and_clear())
}

// Keep proof state strictly within a single fresh actor menu. A higher
// target can only settle in failure on a prefix of each losing path.
// Normalized utilities, visit order and every legal choice on that
// prefix coincide. Never infer all losses from a rounded mean.
pub struct Ladder([u8; 4]);
impl Ladder {
    pub fn new() -> Self {
        Self([14; 4])
    }
    pub fn price(
        &mut self,
        hand: Hand,
        prefix: AuctionState,
        bid: Bid,
        worlds: usize,
        run: impl FnOnce() -> Result<f64, String>,
    ) -> Result<(f64, Tally), String> {
        let start = tick();
        clear_results();
        let mut proved = None;
        if cut() {
            proved = exact(0, hand, prefix, bid)?;
        }
        let mut guard = None;
        if sharing()
            && matches!(
                bid.action,
                BidAction::Abondance(_) | BidAction::Solo | BidAction::SoloSlim
            )
        {
            if let Some(trump) = bid.trump {
                let spec =
                    bid.ordinary_contract(0, [false; 4], prefix.dealer, Some(prefix.turned.suit))?;
                let loss = spec.seat_range(0)?.0;
                if self.0[trump as usize] <= spec.target {
                    proved = Some(loss);
                }
                guard = Some((trump as usize, spec.target));
            }
        }

        let points = if let Some(value) = proved {
            value
        } else {
            run()?
        };
        if let Some((suit, target)) = guard {
            if proved.is_some() || all_lost(worlds) {
                self.0[suit] = self.0[suit].min(target);
            }
        }
        Ok((points, capture(start)))
    }
}
