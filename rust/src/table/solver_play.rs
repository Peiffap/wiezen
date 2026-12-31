//! A single private decision on a joined Vraag, then independent play.
use super::*;
use rand::RngExt;

#[path = "solver_decisions.rs"]
pub(in crate::table) mod decisions;

#[derive(Clone, Copy, PartialEq)]
enum Mode {
    Shortcut,
    Fast,
    Bids,
    History,
    Corrected,
    Shallow,
}

fn estimate(g: &Game, key: u64, ms: u64, mode: Mode) -> Result<ResultRow, String> {
    estimate_with_cache(g, key, ms, mode, None)
}

fn estimate_with_cache(
    g: &Game,
    key: u64,
    ms: u64,
    mode: Mode,
    compact: Option<bool>,
) -> Result<ResultRow, String> {
    let start = Instant::now();
    // Keep effort fixed at four on private checks, even on cheap layouts.
    let clock = Plan::timed(start, if mode == Mode::Shortcut { ms / 4 } else { ms }, key).budget();
    let bank = sampler(g)?;
    let pos = g.position();
    let ev = baseline::evidence(g);
    // Keep every real constraint in the sampler. Only the optional
    // soft evidence is ablated. Never score the actual hidden layout.
    let belief = match mode {
        Mode::History => {
            baseline::play_belief(g, pos.spec, key, Some(baseline::Inference::Pairwise))?
        }
        Mode::Bids => {
            let mut prefix = g.clone();
            prefix.records.clear();
            baseline::play_belief(&prefix, pos.spec, key, Some(baseline::Inference::Pairwise))?
        }
        _ => None,
    };
    let mut weighted = [0.; 7];
    let cards: Vec<_> = baseline::card_choices(g, false).kept.cards().collect();
    assert!((2..=7).contains(&cards.len()));
    let mut rng = StdRng::seed_from_u64(key);
    let mut left = bank.layouts();
    let mut swaps = HashMap::new();
    let mut base = [0i64; 7];
    let mut first = [0i64; 7];
    let mut residual = [0i64; 7];
    let mut n = 0usize;
    let mut checks = 0;
    let mut extra = 0;
    // Once every layout is solved the exact DD mean is known. Only the
    // new timed hybrid spends the balance on independent private rollouts.
    let extend = compact.is_some() && mode == Mode::Corrected;
    while (left > 0 || extend) && clock.available() {
        let covered = left == 0;
        let check =
            covered || mode == Mode::Shallow || (mode == Mode::Corrected && n.is_multiple_of(4));
        let Some((dd, diff, weight)) = clock.run(|| {
            let h = if covered {
                bank.draw(&mut rng)?
            } else {
                unique(&bank, &mut rng, &mut swaps, &mut left)?
            };
            let dd = if covered || mode == Mode::Shallow {
                [0; 7]
            } else {
                fast::clock_values(pos, h, &cards, compact.unwrap_or(false))?
            };
            let mut diff = [0; 7];
            if check {
                let (_, seed) = budget::sweep_seeds(key, (n + extra) as u64);
                for (j, &card) in cards.iter().enumerate() {
                    let won =
                        ev.play(pos, h, Some(card), &mut StdRng::seed_from_u64(seed), true)?;
                    diff[j] = pos.spec.scores(won)?[pos.next as usize] - dd[j];
                }
            }
            budget::check_time()?;
            let weight = belief.as_ref().map(|b| b.weight(&h, pos.next));
            Ok((dd, diff, weight))
        })?
        else {
            break;
        };
        for j in 0..cards.len() {
            if let Some(w) = weight {
                assert!(w.is_finite() && w > 0.);
                weighted[j] += w * f64::from(dd[j] - dd[0]);
            }
            base[j] += i64::from(dd[j]);
            residual[j] += i64::from(diff[j]);
        }
        // Each extra observation adds its private score, with no second
        // copy of the complete DD mean in the shared numerator below.
        if covered {
            extra += 1;
            continue;
        }
        n += 1;
        checks += usize::from(check);
        if mode == Mode::Shortcut {
            if n == 16 {
                first = base;
            }
            if n == 32 {
                break;
            }
        }
    }
    // mean(DD) + mean(private - DD on the checked subset).
    // Compare exact numerators to avoid roundoff in ties.
    let j = if belief.is_some() {
        (0..cards.len())
            .min_by(|&a, &b| weighted[b].total_cmp(&weighted[a]))
            .unwrap()
    } else {
        (0..cards.len())
            .min_by_key(|&j| -(base[j] * checks.max(1) as i64 + residual[j] * n as i64))
            .unwrap()
    };
    drop(swaps);
    drop(bank);
    if mode == Mode::Shortcut
        && (n < 32 || !decisions::consensus(&first[..cards.len()], &base[..cards.len()]))
    {
        let mut row = private_from(g, key, ms, start)?;
        row.common = 0;
        return Ok(row);
    }
    Ok(ResultRow {
        pick: (n > 0).then_some(cards[j].index() as usize),
        draws: n,
        common: if mode == Mode::Shortcut {
            1
        } else {
            checks + extra
        },
        micros: start.elapsed().as_micros(),
    })
}

fn joined(seed: u64, partner: usize, left: usize) -> Result<Option<Game>, String> {
    let mut g = Game::deal(seed);
    if !g.legal().contains(&53) {
        return Ok(None);
    }
    g.step(53)?;
    for i in 0..3 {
        g.step(if i == partner { 54 } else { 52 })?;
    }
    let mut rng = StdRng::seed_from_u64(seed ^ 0x2bee_bf30);
    while g.phase == Phase::Play && g.records.len() < 52 - left {
        let id = if let [id] = g.legal().as_slice() {
            *id
        } else {
            choose(&g, true, &mut rng)?
        };
        g.step(id)?;
    }
    Ok((g.phase == Phase::Play).then_some(g))
}

// The harness can settle on the actual layout only after locking the root.
// Subsequent decisions always see private information with a fresh search.
fn settle(mut g: Game, root: usize, key: u64) -> Result<i32, String> {
    let actor = g.position().next as usize;
    let legal = g.legal();
    let mut rng = StdRng::seed_from_u64(key);
    let id = Policy::RustA.execute(&g, &legal, root, rng.random());
    g.step(id)?;
    Ok(continue_play(g, &mut rng)?.scores()?[actor] as i32)
}

fn continue_play(mut g: Game, rng: &mut StdRng) -> Result<Game, String> {
    let mut work = Policy::RustA.work();
    while g.phase == Phase::Play {
        let legal = g.legal();
        let id = if let [only] = legal.as_slice() {
            *only
        } else {
            let seed = rng.random();
            let mut plan = Plan::timed(Instant::now(), 1, seed);
            plan.fixed = 8;
            let action = baseline::select(&g, plan, &mut work, None)?;
            Policy::RustA.execute(&g, &legal, action, seed)
        };
        g.step(id)?;
    }
    Ok(g)
}

fn measure(g: &Game, seed: u64, n: usize, ms: u64) -> Result<(), String> {
    let key = seed ^ 0x4ab5_270b_4b06_a79d;
    let mut rows = [const { None }; 4];
    for i in 0..4 {
        let slot = (i + n + usize::from(ms > 20) * 2) % 4;
        rows[slot] = Some(match slot {
            0 => private(g, key, ms)?,
            1 => estimate(g, key, ms, Mode::Fast)?,
            2 => estimate(g, key, ms, Mode::Corrected)?,
            _ => estimate(g, key, ms, Mode::Shallow)?,
        });
    }
    let rows = rows.map(Option::unwrap);
    let bank = sampler(g)?;
    let mut seen = HashSet::new();
    let mut common = 0;
    for i in 0..rows[0].draws {
        seen.insert(draw(&bank, key, i as u64)?.0.map(|x| x.0));
        if i + 1 == rows[0].common {
            common = seen.len();
        }
    }
    let pos = g.position();
    let fallback = baseline::card_choices(g, false)
        .kept
        .cards()
        .next()
        .unwrap()
        .index() as usize;
    let reference = rows[0].pick.unwrap_or(fallback);
    let mut line = format!(
        "play {seed} {ms} {} {} {} {common} {}",
        pos.left,
        u8::from(side(pos, pos.next)),
        bank.layouts(),
        seen.len()
    );
    let mut grades = HashMap::new();
    for row in rows {
        let id = row.pick.unwrap_or(fallback);
        if let std::collections::hash_map::Entry::Vacant(slot) = grades.entry(id) {
            let score = settle(g.clone(), id, seed ^ 0xfaca_41de_a9ae_d725)?;
            let delta = grade(g, &bank, seed ^ 0xd104_637a_020b_427e, [reference, id])?;
            slot.insert((score, delta));
        }
        let (score, delta) = grades[&id];
        line.push_str(&format!(
            " {} {} {} {} {score} {delta}",
            row.micros,
            row.draws,
            row.common,
            row.pick.unwrap_or(99)
        ));
    }
    println!("{line}");
    Ok(())
}

#[pyfunction]
pub(in crate::table) fn solver_play() -> PyResult<()> {
    fast::prepare_endings();
    run().map_err(pyo3::exceptions::PyValueError::new_err)
}
fn run() -> Result<(), String> {
    assert_eq!(rayon::current_num_threads(), 1);
    for depth in 4..=6 {
        let mut n = 0;
        for i in 0..2048u64 {
            let seed = 0xebd8_0000_0000_0000 + depth * 4096 + i;
            let Some(g) = joined(seed, n % 3, 4 * depth as usize - (n / 3) % 4)? else {
                continue;
            };
            if baseline::card_choices(&g, false).kept.len() < 2 {
                continue;
            }
            measure(&g, seed, n, 20)?;
            if n < 32 {
                measure(&g, seed, n, 100)?;
            }
            n += 1;
            if n == 128 {
                break;
            }
        }
        assert_eq!(n, 128);
    }
    Ok(())
}

#[test]
fn every_root_matches_plain_minimax() {
    let mut covered = [[0; 4]; 2];
    for i in 0..128 {
        let seed = 0xebd9_0000_0000_0000 + i;
        let Some(g) = joined(seed, i as usize % 3, 16 - (i as usize / 3) % 4).unwrap() else {
            continue;
        };
        let pos = g.position();
        let cards: Vec<_> = pos.legal(g.hands[pos.next as usize]).cards().collect();
        let scores = fast::values(pos, g.hands, &cards).unwrap();
        let mut solver = Solver::new(pos).unwrap();
        for (i, c) in cards.into_iter().enumerate() {
            let (next, h) = after(pos, g.hands, c);
            assert_eq!(
                scores[i],
                solver.value(next, h, i32::MIN, i32::MAX).unwrap()
            );
        }
        covered[usize::from(side(pos, pos.next))][g.records.len() % 4] += 1;
    }
    assert!(covered.iter().flatten().all(|&n| n > 0));
}

// In a single-seat rotation the solver has an ordinary private partner.
fn seats(pos: Position) -> [u8; 4] {
    let asker = pos.spec.declarer.0;
    let partner = pos.spec.partner.unwrap().0;
    let mut defenders = (1..4).map(|i| (asker + i) % 4).filter(|&p| p != partner);
    [
        asker,
        partner,
        defenders.next().unwrap(),
        defenders.next().unwrap(),
    ]
}

fn team(pos: Position, slot: usize, single: bool) -> u8 {
    if single {
        1 << seats(pos)[slot]
    } else {
        (0..4)
            .filter(|&p| side(pos, p) == slot.is_multiple_of(2))
            .fold(0, |mask, p| mask | (1 << p))
    }
}

fn finish(
    mut g: Game,
    seed: u64,
    mode: Mode,
    players: u8,
    clocks: [u64; 2],
) -> Result<String, String> {
    let d = g.position().spec.declarer.0 as usize;
    let mut calls = [0; 2];
    let mut us = [0u128; 2];
    let mut draws = [0; 2];
    let mut missed = [0; 2];
    let mut late = [0; 2];
    while g.phase == Phase::Play {
        let pos = g.position();
        let k = usize::from(players & (1 << pos.next) != 0);
        let legal = g.legal();
        let options = baseline::card_choices(&g, false).kept;
        let (key, alias) = budget::sweep_seeds(seed, g.records.len() as u64);
        let mut action = options.cards().next().ok_or("no available card")?.index() as usize;
        if options.len() > 1 {
            let ms = clocks[k];
            let row = if k == 0 {
                private(&g, key, ms)?
            } else {
                estimate(&g, key, ms, mode)?
            };
            calls[k] += 1;
            us[k] += row.micros;
            draws[k] += row.draws;
            late[k] += usize::from(row.micros > u128::from(ms) * 1000);
            if let Some(id) = row.pick {
                action = id
            } else {
                missed[k] += 1;
            }
        }
        let card = Policy::RustA.execute(&g, &legal, action, alias);
        g.step(card)?;
    }
    let score = g.scores()?[d] as i32;
    let mut text = format!(" {score}");
    for k in 0..2 {
        text.push_str(&format!(
            " {} {} {} {} {}",
            calls[k], us[k], draws[k], missed[k], late[k]
        ));
    }
    Ok(text)
}

#[pyfunction]
#[pyo3(signature=(longer=false, single=false, *, panel=None))]
pub(in crate::table) fn solver_match(
    longer: bool,
    single: bool,
    panel: Option<&str>,
) -> PyResult<()> {
    let study = match (longer, single, panel) {
        (false, false, None) => "match",
        (true, false, None) => "long",
        (false, true, None) => "seat",
        (
            false,
            false,
            Some(name @ ("consensus" | "fixed_cards" | "signals" | "roles" | "mixed_roles")),
        ) => name,
        (false, false, Some("shortcut")) => "shortcut",
        (false, false, Some("second")) => "second",
        (true, false, Some("second")) => "second_long",
        (false, false, Some("decisions")) => "decisions",
        (false, false, Some("relead")) => "relead",
        (false, false, Some("natural_short")) => "natural_short",
        (false, false, Some("mixed_short")) => "mixed_short",
        (true, false, Some("natural")) => "natural_long",
        (true, false, Some("mixed")) => "mixed_long",
        (false, false, Some("natural")) => "natural",
        (false, false, Some("mixed")) => "mixed",
        (false, false, Some("partners")) => "partners",
        (false, false, Some("replicate")) => "replicate",
        _ => {
            return Err(pyo3::exceptions::PyValueError::new_err(
                "select a single solver panel",
            ))
        }
    };
    if study != "signals" {
        fast::prepare_endings();
    }
    matches(study).map_err(pyo3::exceptions::PyValueError::new_err)
}
fn matches(study: &str) -> Result<(), String> {
    if matches!(
        study,
        "consensus" | "fixed_cards" | "signals" | "roles" | "mixed_roles"
    ) {
        return decisions::parallel(study);
    }
    assert_eq!(rayon::current_num_threads(), 1);
    if matches!(
        study,
        "decisions" | "relead" | "second" | "second_long" | "shortcut"
    ) {
        return decisions::run(study);
    }
    let mut n = 0;
    if matches!(
        study,
        "natural" | "mixed" | "natural_long" | "mixed_long" | "natural_short" | "mixed_short"
    ) {
        return natural(study);
    }
    let (base, ms, count, boards) = match study {
        "partners" => (0xebdc_0000_0000_0000u64, 20, 3, 384),
        "replicate" => (0xebdd_0000_0000_0000, 20, 4, 1536),
        "seat" => (0xebdc_0000_0000_0000, 20, 4, 384),
        "long" => (0xebdb_0000_0000_0000, 100, 2, 384),
        "match" => (0xebda_0000_0000_0000, 20, 4, 384),
        _ => unreachable!(),
    };
    let single = matches!(study, "seat" | "replicate");
    for seed in base..base + 4096 {
        let Some(g) = joined(seed, n % 3, 24)? else {
            continue;
        };
        let mut games = vec![String::new(); count];
        for i in 0..count {
            // Rotate within each offset when there are exactly three games.
            let order = if study == "partners" { n / 3 } else { n };
            let slot = (order + i) % count;
            let mode = if study == "match" && slot >= 2 {
                Mode::Shallow
            } else {
                Mode::Fast
            };
            // The third companion is the common all-private benchmark.
            let players = if study == "partners" && slot == 2 {
                0
            } else {
                team(g.position(), slot, single)
            };
            games[slot] = finish(
                g.clone(),
                seed ^ 0xad12_b7aa_b201_005e,
                mode,
                players,
                [ms; 2],
            )?;
        }
        let tag = if study == "long" { "match" } else { study };
        println!("{tag} {seed} {}{}", n % 3, games.concat());
        n += 1;
        if n == boards {
            break;
        }
    }
    assert_eq!(n, boards);
    Ok(())
}

#[test]
fn one_seat_per_role() {
    for partner in 0..3 {
        let g = (0..128)
            .find_map(|s| joined(s, partner, 24).unwrap())
            .unwrap();
        let pos = g.position();
        let masks: [u8; 4] = std::array::from_fn(|i| team(pos, i, true));
        assert!(masks.iter().all(|m| m.count_ones() == 1));
        assert_eq!(masks.iter().fold(0, |x, y| x | y), 15);
        assert_eq!(masks[0] | masks[1], team(pos, 0, false));
        assert_eq!(masks[2] | masks[3], team(pos, 1, false));
        assert_eq!(masks[0], 1 << pos.spec.declarer.0);
        assert_eq!(masks[1], 1 << pos.spec.partner.unwrap().0);
    }
}

// Freeze the entire auction and the first seven tricks before assigning
// the solver. One line for every board, even with no eligible contract.
fn natural(study: &str) -> Result<(), String> {
    let mixed = study.starts_with("mixed");
    let short = study.ends_with("_short");
    let variants: &[(Mode, u64)] = if short {
        &[(Mode::Fast, 20)]
    } else if study.ends_with("_long") {
        &[(Mode::Fast, 20), (Mode::Fast, 100)]
    } else {
        &[(Mode::Fast, 20), (Mode::Bids, 20), (Mode::History, 20)]
    };
    let base = match study {
        "natural" => 0xebde_0000_0000_0000u64,
        "mixed" => 0xebdf_0000_0000_0000,
        "natural_long" | "natural_short" => 0xebe0_0000_0000_0000,
        "mixed_long" | "mixed_short" => 0xebe1_0000_0000_0000,
        _ => unreachable!(),
    };
    let mut eligible = 0;
    for i in 0..512 {
        let seed = base + i;
        let (g, mask, status) = prefix(seed, i as usize, mixed)?;
        let header = format!("{study} {seed} {mask}");
        if status != "joined" {
            println!("{header} {status}");
            continue;
        }
        let pos = g.position();
        let [a, b, ..] = seats(pos);
        let mut games = vec![String::new(); variants.len() * 4];
        // Rotate both mode and seat order, interleaving variants for each
        // assigned player. No policy receives the auction style labels.
        for r in 0..4 {
            let seat = (r + eligible) % 4;
            for j in 0..variants.len() {
                let m = (j + eligible + seat) % variants.len();
                let (mode, ms) = variants[m];
                games[m * 4 + seat] = finish(
                    g.clone(),
                    seed ^ 0xad12_b7aa_b201_005e,
                    mode,
                    team(pos, seat, true),
                    if short { [100, ms] } else { [ms; 2] },
                )?;
            }
        }
        println!("{header} joined {a} {b}{}", games.concat());
        eligible += 1;
    }
    Ok(())
}

fn forward(g: &mut Game, policy: &Policy, sweeps: usize, rng: &mut StdRng) -> Result<(), String> {
    let legal = g.legal();
    if let [only] = legal.as_slice() {
        return g.step(*only);
    }
    let seed = rng.random();
    let mut plan = Plan::timed(Instant::now(), 1, seed);
    plan.fixed = sweeps;
    let chosen = baseline::select(g, plan, &mut policy.work(), None)?;
    g.step(policy.execute(g, &legal, chosen, seed))
}

fn prefix(seed: u64, i: usize, mixed: bool) -> Result<(Game, u8, &'static str), String> {
    prefix_until(seed, i, mixed, 28)
}

fn prefix_until(
    seed: u64,
    i: usize,
    mixed: bool,
    played: usize,
) -> Result<(Game, u8, &'static str), String> {
    let mut g = Game::deal(seed);
    let mut rng = StdRng::seed_from_u64(seed ^ 0x74b9_b2e1_2c03_89df);
    let mask = if mixed {
        [3u8, 6, 12, 9, 5, 10][i % 6]
    } else {
        0
    };
    while matches!(g.phase, Phase::Auction | Phase::Alone) {
        let seat = g.actor().ok_or("missing bidder")?;
        let policy = if mask & (1 << seat) == 0 {
            Policy::RustA
        } else {
            Policy::Inference(baseline::Inference::Ordered)
        };
        forward(&mut g, &policy, 16, &mut rng)?;
    }

    if g.phase != Phase::Play || g.position().spec.kind != crate::ContractKind::VraagWithPartner {
        return Ok((g, mask, "other"));
    }
    while g.phase == Phase::Play && g.records.len() < played {
        forward(&mut g, &Policy::RustA, 4, &mut rng)?;
    }
    let status = if g.phase == Phase::Play {
        "joined"
    } else {
        "settled"
    };
    Ok((g, mask, status))
}

// Both arms start their own full deadline at this private decision.
#[cfg(test)]
pub(in crate::table) fn partner_card(
    g: &Game,
    key: u64,
    shortcut: bool,
) -> Result<(usize, u128, bool), String> {
    let row = if shortcut {
        estimate(g, key, 100, Mode::Shortcut)?
    } else {
        private(g, key, 100)?
    };
    Ok((
        row.pick.ok_or("no complete late comparison")?,
        row.micros,
        shortcut && row.common == 1,
    ))
}

#[cfg(test)]
#[path = "full_budget.rs"]
mod full_budget;

#[cfg(test)]
#[path = "auction_solver.rs"]
mod auction_solver;
