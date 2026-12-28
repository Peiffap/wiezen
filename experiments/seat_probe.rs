// Added to the disposable allocation test only by experiments.seat_audit.
// Slots are generated once per sweep, before any candidate is evaluated.
#[derive(Default)]
struct Streams {
    anchored: bool,
    slots: [[u64; 4]; 13],
    seen: [[Option<u64>; 4]; 13],
    exchange: Option<u64>,
    exchanges: usize,
    matches: usize,
    repeats: usize,
    prices: Vec<(usize, f64)>,
}

thread_local! {
    static TRACE: RefCell<Streams> = RefCell::default();
}

pub(crate) fn sweep(seed: u64, bid: bool) {
    TRACE.with_borrow_mut(|s| {
        s.seen = Default::default();
        let mut rng = StdRng::seed_from_u64(seed);
        // Keep the original exchange stream. Reserve it on every bid
        // sweep, even if a particular contract has no exchange.
        s.exchange = bid.then(|| rng.random());
        if s.anchored {
            s.slots = std::array::from_fn(|_| std::array::from_fn(|_| rng.random()));
        }
    })
}

pub(crate) fn exchange_seed(seed: u64) -> u64 {
    TRACE.with_borrow_mut(|s| {
        assert_eq!(s.exchange, Some(seed));
        s.exchanges += 1;
    });
    seed
}

pub(crate) fn reply_seed(rng: &mut StdRng, left: u8, next: u8, optional: bool) -> u64 {
    TRACE.with_borrow_mut(|s| {
        let t = usize::from((52 - left) / 4);
        let p = usize::from(next);
        let seed = if s.anchored {
            s.slots[t][p]
        } else {
            rng.random()
        };
        if s.anchored {
            assert_ne!(Some(seed), s.exchange);
        }
        // Forced moves consume their slot but sample no hands. Compare
        // actual private searches to the first such use in this sweep.
        if optional {
            if let Some(first) = s.seen[t][p] {
                s.repeats += 1;
                s.matches += usize::from(first == seed);
            } else {
                s.seen[t][p] = Some(seed);
            }
        }
        seed
    })
}

pub(crate) fn prices(rows: impl Iterator<Item = (usize, f64)>) {
    TRACE.with_borrow_mut(|s| s.prices.extend(rows));
}

fn compare(g: &Game, tag: u64, n: u64, seed: u64) {
    let phase = if g.phase == Phase::Auction {
        "bid"
    } else {
        "play"
    };
    let kind = if phase == "bid" {
        format!("bids_{}", g.bids.len())
    } else {
        g.contract().replace(' ', "_")
    };
    let reviews = [3, 4].map(|j: u64| {
        TRACE.replace(Streams::default());
        let mut r = baseline::Review::default();
        search(g, ((tag + j) << 56) + n, 48, 12, 0, Some(&mut r));
        assert_eq!(r.actions.len(), g.legal().len());
        assert!(r.actions.iter().all(|a| a.2 == 48));
        r
    });
    // The pair is selected by an independent unmodified reviewer. Read
    // prices only after the candidate has finished the entire search.
    let pair = [reviews[0].actions[0].0, reviews[0].actions[1].0];
    for i in 0..2 {
        let key = ((tag + 1 + i) << 56) + n;
        let mut reference = Vec::new();
        for anchored in [false, true] {
            TRACE.replace(Streams {
                anchored,
                ..Default::default()
            });
            let (action, work, worlds) = search(g, key, 32, 4, 0, None);
            let s = TRACE.take();
            assert_eq!(s.prices.len(), g.legal().len());
            if anchored {
                assert_eq!(worlds, reference);
                assert_eq!(s.matches, s.repeats);
            } else {
                reference = worlds;
            }
            let [x, y] = pair.map(|id| s.prices.iter().find(|r| r.0 == id).unwrap().1);
            let [a, b] = reviews
                .each_ref()
                .map(|r| r.actions.iter().find(|r| r.0 == action).unwrap().1);
            let visits = budget::last_tree_visits();
            let private = PRIVATE.get();
            let full = work.full + work.auction.full;
            println!("seatrow {phase} {n} {seed} {kind} {i} {} {action} {visits} {private} {full} {} {} {} {} {a} {b}",u8::from(anchored),s.matches,s.repeats,s.exchanges,x-y);
        }
    }
}

#[test]
fn seat_pilot() {
    cases(173, 2, 4, compare);
}

#[test]
fn seat_streams() {
    cases(185, 32, 48, compare);
}
