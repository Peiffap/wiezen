//! Test-only allocation accounting for the archived af769ac auction.
//! See docs/REPLY_MEMORY.md. Never use these counters for a timed comparison.
use super::{baseline, game::Phase, player::Policy, positions};
use crate::{budget, tree};
include!("heap_meter.rs");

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
