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
