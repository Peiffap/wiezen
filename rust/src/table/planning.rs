//! Offline experiment on the first searched future lead of the acting seat.
use super::{baseline, game::Phase, player::Policy, positions};
use crate::budget::{self, Plan};
use std::cell::Cell;
use std::collections::HashSet;
use std::time::{Duration, Instant};

thread_local! {
    static ENABLED: Cell<bool> = const { Cell::new(false) };
    static DEEPER_LEADS: Cell<u64> = const { Cell::new(0) };
}

pub(crate) fn enabled() -> bool {
    ENABLED.get()
}

pub(crate) fn record_lead() {
    DEEPER_LEADS.set(DEEPER_LEADS.get() + 1);
}

fn with_mode<T>(deeper: bool, f: impl FnOnce() -> T) -> T {
    struct Restore(bool);
    impl Drop for Restore {
        fn drop(&mut self) {
            ENABLED.set(self.0);
        }
    }
    let _mode = Restore(ENABLED.replace(deeper));
    DEEPER_LEADS.set(0);
    f()
}

type Choice = (usize, u64, u64, u64, u128);

fn choose(g: &super::game::Game, seed: u64, deeper: bool, ms: u64) -> Result<Choice, String> {
    let mut work = Policy::RustA.work();
    let start = Instant::now();
    let action = with_mode(deeper, || {
        baseline::select(g, Plan::timed(start, ms, seed), &mut work, None)
    })?;
    let elapsed = start.elapsed().as_micros();
    if elapsed > u128::from(ms) * 1000 {
        return Err(format!("decision exceeded {ms} ms: {elapsed} µs"));
    }
    Ok((
        action,
        work.draws,
        budget::last_tree_visits(),
        DEEPER_LEADS.get(),
        elapsed,
    ))
}

fn line(request: &str, reverse: bool) -> Result<String, String> {
    let mut columns = request.split_whitespace();
    let mut number = || {
        columns
            .next()
            .and_then(|v| v.parse::<u64>().ok())
            .ok_or("missing numeric key")
    };
    let (deal, stream) = (number()?, number()?);
    let id = columns.next().ok_or("missing observation")?;
    let path: Vec<usize> = columns
        .map(str::parse)
        .collect::<Result<_, _>>()
        .map_err(|_| "invalid public path")?;
    let game = positions::replay(deal, &path)?;
    let menu = game.legal();
    if deal == stream
        || game.phase != Phase::Play
        || menu.len() < 2
        || positions::fingerprint(&game) != id
    {
        return Err("wrong view or invalid planning case".into());
    }
    let first = choose(&game, stream, reverse, 1000)?;
    let second = choose(&game, stream, !reverse, 1000)?;
    let (a, b) = if reverse {
        (second, first)
    } else {
        (first, second)
    };
    if !menu.contains(&a.0) || !menu.contains(&b.0) || a.3 != 0 {
        return Err("unexpected choice or intervention".into());
    }
    Ok(format!(
        "{deal} {stream} {id} {} {} {} {} {} {} {} {} {} {}",
        a.0, b.0, a.1, b.1, a.2, b.2, a.3, b.3, a.4, b.4
    ))
}

#[test]
#[ignore = "registered one-second planning comparison"]
fn planning_equal_clock() -> Result<(), Box<dyn std::error::Error>> {
    if rayon::current_num_threads() != 1 {
        return Err("planning timing requires one worker".into());
    }
    let requests = std::fs::read_to_string(std::env::var("WIEZEN_PLANNING_CLOCK")?)?;
    let inputs: Vec<_> = requests.lines().collect();
    if inputs.len() != 36 {
        return Err("expected 36 frozen positions".into());
    }
    let mut keys = HashSet::new();
    for row in &inputs {
        for key in row.split_whitespace().take(2) {
            if !keys.insert(key.parse::<u64>()?) {
                return Err("repeated planning key".into());
            }
        }
    }
    for (i, request) in inputs.iter().enumerate() {
        println!("choice {}", line(request, i % 2 == 1)?);
    }
    println!("planning_complete {}", inputs.len());
    Ok(())
}

#[test]
fn deeper_lead_preserves_the_deadline_and_restores_effort() {
    let clock = budget::Budget::new(Instant::now(), 100);
    let result = clock.run(|| {
        let old = budget::effort();
        assert_ne!(old, budget::MAX_EFFORT);
        let expired = budget::trial_effort(budget::MAX_EFFORT, || {
            assert_eq!(budget::effort(), budget::MAX_EFFORT);
            std::thread::sleep(Duration::from_millis(110));
            budget::check_time()
        });
        assert_eq!(budget::effort(), old);
        expired
    });
    assert_eq!(result.unwrap(), None);
    assert!(!enabled());
    with_mode(true, || assert!(enabled()));
    assert!(!enabled());
}

#[test]
fn both_arms_use_the_same_private_menu() {
    let (seed, path, id) = (0..256)
        .find_map(|seed| {
            positions::generate(seed, "defend")
                .unwrap()
                .map(|view| (seed, view.0, view.6))
        })
        .expect("synthetic defender view");
    let g = positions::replay(seed, &path).unwrap();
    assert_eq!(positions::fingerprint(&g), id);
    let menu = g.legal();
    let baseline = choose(&g, 9_534_124, false, 1000).unwrap();
    let candidate = choose(&g, 9_534_124, true, 1000).unwrap();
    assert!(menu.contains(&baseline.0) && menu.contains(&candidate.0));
    assert_eq!(baseline.3, 0);
    assert!(baseline.1 > 0 && candidate.1 > 0 && candidate.3 > 0);
}
