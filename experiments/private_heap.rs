//! Test-only allocation accounting for the archived af769ac auction.
//! See docs/REPLY_MEMORY.md. Never use these counters for a timed comparison.
use super::{baseline, game::Phase, player::Policy, positions};
use crate::{budget, tree};
use std::alloc::{GlobalAlloc, Layout, System};
use std::cell::Cell;

#[derive(Default, Clone, Copy)]
struct Meter {
    current: i64,
    peak: i64,
    total: u64,
    requests: u64,
    reallocs: u64,
    parked: i64,
    high: i64,
    trees: i64,
    most: i64,
    nodes: i64,
    highnodes: i64,
    parks: u64,
    resumes: u64,
}
// Const, non-dropping TLS and integer arithmetic only in allocator callbacks.
// Never allocate, panic or call the test harness while accounting.
thread_local! { static ACTIVE: Cell<Option<Meter>> = const { Cell::new(None) }; }

fn edit(f: impl FnOnce(&mut Meter)) {
    let _ = ACTIVE.try_with(|v| {
        if let Some(mut m) = v.get() {
            f(&mut m);
            v.set(Some(m));
        }
    });
}

fn charge(old: usize, new: usize) {
    edit(|m| {
        m.current = m.current.wrapping_add(new as i64).wrapping_sub(old as i64);
        m.peak = m.peak.max(m.current);
        m.total = m.total.wrapping_add(new as u64);
        m.requests = m.requests.wrapping_add(u64::from(new != 0));
        m.reallocs = m.reallocs.wrapping_add(u64::from(old != 0 && new != 0));
    });
}
struct Count;
#[global_allocator]
static COUNT: Count = Count;
// SAFETY: forward each request and its original pointer/layout to System.
// A failed realloc keeps the old allocation and its live charge.
unsafe impl GlobalAlloc for Count {
    unsafe fn alloc(&self, l: Layout) -> *mut u8 {
        let p = unsafe { System.alloc(l) };
        if !p.is_null() {
            charge(0, l.size())
        }
        p
    }
    unsafe fn alloc_zeroed(&self, l: Layout) -> *mut u8 {
        let p = unsafe { System.alloc_zeroed(l) };
        if !p.is_null() {
            charge(0, l.size())
        }
        p
    }
    unsafe fn dealloc(&self, p: *mut u8, l: Layout) {
        charge(l.size(), 0);
        unsafe { System.dealloc(p, l) }
    }
    unsafe fn realloc(&self, p: *mut u8, l: Layout, n: usize) -> *mut u8 {
        let q = unsafe { System.realloc(p, l, n) };
        if !q.is_null() {
            charge(l.size(), n)
        }
        q
    }
}

pub(crate) fn retain(bytes: usize, trees: usize, delta: i64, resumed: bool) {
    edit(|m| {
        m.parked += delta * bytes as i64;
        m.high = m.high.max(m.parked);
        m.trees += delta * trees as i64;
        m.most = m.most.max(m.trees);
        m.nodes += delta;
        m.highnodes = m.highnodes.max(m.nodes);
        m.parks += u64::from(delta > 0);
        m.resumes += u64::from(resumed)
    })
}

#[test]
#[ignore]
fn measure_private_heap() {
    let data = std::fs::read_to_string(std::env::var("MEM_CASES").unwrap()).unwrap();
    let draws = 96usize;
    let parse = |s: &str| {
        if s == "-" {
            return vec![];
        }
        s.split(',')
            .map(|v| v.parse::<usize>().unwrap())
            .collect::<Vec<_>>()
    };
    let name = std::env::var("MEM_ARM").unwrap();
    let on = match name.as_str() {
        "rust_a" => false,
        "bounded_replies" => true,
        _ => panic!("arm"),
    };
    assert_eq!(data.lines().count(), 56);
    println!("start");
    tree::spare_bytes(true);
    for line in data.lines() {
        let q: Vec<_> = line.split_whitespace().collect();
        assert_eq!(q.len(), 8);
        assert!(matches!(q[1], "bid" | "alone"));
        let id = q[0].parse::<u64>().unwrap();
        let g = positions::replay(q[2].parse().unwrap(), &parse(q[3])).unwrap();
        assert_eq!(
            g.phase,
            if q[1] == "bid" {
                Phase::Auction
            } else {
                Phase::Alone
            }
        );
        assert_eq!(positions::fingerprint(&g), q[4]);
        assert_eq!(g.actor().unwrap(), q[6].parse::<u8>().unwrap());
        assert_eq!(g.legal(), parse(q[7]));
        assert!(g.legal().len() > 1);
        let stream = q[5].parse::<u64>().unwrap();
        assert_eq!(stream, (50u64 << 56) + id);
        let mut plan = budget::Plan::timed(std::time::Instant::now(), 1, stream);
        plan.fixed = draws;
        let mut work = Policy::RustA.work();
        work.auction.bounded = on;
        assert!(work.auction.trace.is_none() && plan.profile.is_none());
        assert!(crate::ordered::effort().is_none());
        let initial = tree::spare_bytes(false) as i64;
        ACTIVE.set(Some(Meter::default()));
        let action = baseline::select(&g, plan, &mut work, None).unwrap();
        let visits = budget::last_tree_visits();
        let auction = &work.auction;
        let (initial_draws, confirmations, full, eliminated) = (
            auction.draws,
            auction.confirmations,
            auction.full,
            auction.eliminated,
        );
        let value = work.estimate.unwrap().to_bits();
        let positive = work.positive.unwrap().to_bits();
        drop(work);
        let m = ACTIVE.take().unwrap();
        let final_spare = tree::spare_bytes(false) as i64;
        assert_eq!(m.parked, 0);
        assert_eq!(m.nodes, 0);
        assert_eq!(m.trees, 0);
        assert!(initial + m.peak >= m.high);
        assert_eq!(initial_draws + confirmations, draws as u64);
        assert!(g.legal().contains(&action));
        let peak = initial + m.peak;
        let residual = initial + m.current - final_spare;
        println!(
            "memory {id} {} {name} {} {action} {value} {positive} {initial_draws} \
                 {confirmations} {full} {eliminated} {visits} {initial} {} {peak} {} {} {} {} \
                 {final_spare} {residual} {} {} {} {} {}",
            q[1],
            q[4],
            m.peak,
            m.total,
            m.requests,
            m.reallocs,
            m.current,
            m.high,
            m.most,
            m.highnodes,
            m.parks,
            m.resumes
        );
    }
    println!("verified {}", data.lines().count());
}

// Exercise the accounting before entering the search process, separately.
#[test]
#[ignore]
fn count_known_allocations() {
    let a = Layout::from_size_align(192, 8).unwrap();
    let b = Layout::from_size_align(448, 8).unwrap();
    let c = Layout::from_size_align(64, 8).unwrap();
    ACTIVE.set(Some(Meter::default()));
    unsafe {
        let p = COUNT.alloc(a);
        assert!(!p.is_null());
        let q = COUNT.alloc_zeroed(c);
        assert!(!q.is_null());
        let p = COUNT.realloc(p, a, b.size());
        assert!(!p.is_null());
        COUNT.dealloc(q, c);
        COUNT.dealloc(p, b);
    }
    let m = ACTIVE.take().unwrap();
    assert_eq!(
        (m.peak, m.current, m.total, m.requests, m.reallocs),
        (512, 0, 704, 3, 1)
    );

    // Two coexisting prices, one resumed and one discarded.
    ACTIVE.set(Some(Meter::default()));
    retain(320, 2, 1, false);
    retain(80, 1, 1, false);
    retain(320, 2, -1, true);
    retain(80, 1, -1, false);
    let m = ACTIVE.take().unwrap();
    assert_eq!((m.high, m.most, m.highnodes), (400, 3, 2));
    assert_eq!((m.parked, m.trees, m.nodes), (0, 0, 0));
    assert_eq!((m.parks, m.resumes), (2, 1));
}
