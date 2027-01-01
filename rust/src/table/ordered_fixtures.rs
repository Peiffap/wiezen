//! Offline synthetic replays. Only the labels test inspects other hands.
//! The teacher writes actions, never labels, and never opens a label file.
use super::{
    baseline,
    game::{bid_id, Game, Phase},
    mechanism::{self, Fixture},
    player::Policy,
    positions,
};
use crate::{budget, Card, DealSampler, Hand};
use rand::{rngs::StdRng, RngExt, SeedableRng};
use std::{env, fs, io::Write};

mod support;

fn seat(id: Option<u8>) -> String {
    id.map_or_else(|| "-".into(), |x| x.to_string())
}

fn feasible(g: &Game, known: [Hand; 4], card: Card) -> u8 {
    // Constrain the candidate owner, then ask for any legal completion.
    // Includes voids, capacity, overcalled declarations and pre-swap limits.
    let mut mask = 0;
    for p in 0..4 {
        let mut fixed = known;
        fixed[p].insert(card).unwrap();
        if DealSampler::from_history(
            fixed,
            g.played,
            g.voids,
            g.declaration,
            g.spec.and_then(|s| s.forced_opening).map(|p| p.card),
            true,
            g.exchange,
        )
        .is_ok()
        {
            mask |= 1 << p;
        }
    }
    mask
}

fn labels(out: &mut impl Write, i: usize, g: &Game) -> Result<(), Box<dyn std::error::Error>> {
    let actor = g.actor().ok_or("finished replay")?;
    let mut known = g.public;
    known[actor as usize] = g.hands[actor as usize];
    let (label, caller) = g
        .declaration
        .map_or(("-", None), |(name, p, _)| (name, Some(p)));
    writeln!(out, "case {i} {:?} {}", g.phase, positions::fingerprint(g))?;
    writeln!(
        out,
        "public {actor} {} {} {label} {} {} {}",
        g.auction.dealer,
        g.auction.turned.index(),
        seat(caller),
        seat(g.spec.map(|s| s.declarer.0)),
        seat(g.spec.and_then(|s| s.partner).map(|p| p.0))
    )?;
    let [a, b, c, d] = g.voids;
    writeln!(out, "voids {a} {b} {c} {d}")?;
    write!(out, "legal")?;
    for a in g.legal() {
        write!(out, " {a}")?;
    }
    write!(out, "\nbids")?;
    for &(p, b) in &g.bids {
        write!(out, " {p}:{}", bid_id(b))?;
    }
    write!(out, "\nknown")?;
    let mut unseen = (1u64 << 52) - 1;
    for (p, h) in known.iter().enumerate() {
        unseen &= !(h.0 | g.played[p].0);
        for c in h.cards() {
            write!(out, " {}:{p}", c.index())?;
        }
    }
    write!(out, "\nfeasible")?;
    let mut truth = Vec::new();
    for c in Hand(unseen).cards() {
        let mask = feasible(g, known, c);
        write!(out, " {}:{mask}", c.index())?;
        let owner = g
            .hands
            .iter()
            .position(|h| h.contains(c))
            .ok_or("missing synthetic owner")?;
        if mask & (1 << owner) == 0 || mask & (1 << actor) != 0 {
            return Err("invalid support".into());
        }
        truth.push((c.index(), owner));
    }
    write!(out, "\ntruth")?;
    for (card, owner) in truth {
        write!(out, " {card}:{owner}")?;
    }
    writeln!(out)?;
    Ok(())
}

#[test]
#[ignore = "separate synthetic scoring labels only"]
fn ordered_labels() -> Result<(), Box<dyn std::error::Error>> {
    let cases = fs::read_to_string(env::var("WIEZEN_LABEL_INPUT")?)?;
    let mut out = fs::File::create_new(env::var("WIEZEN_LABEL_OUTPUT")?)?;
    for (i, line) in cases.lines().enumerate() {
        let (deal, ids) = line.split_once(' ').ok_or("expected seed and prefix")?;
        let prefix = if ids == "-" {
            Vec::new()
        } else {
            ids.split(',').map(str::parse).collect::<Result<_, _>>()?
        };
        if let Some(fixture) = Fixture::parse(deal)? {
            let g = fixture.replay(&prefix)?;
            labels(&mut out, i, &g)?;
            writeln!(
                out,
                "view {} {:?} {} {} {}",
                fixture.observer,
                g.phase,
                g.contract().replace(' ', "_"),
                g.records.len(),
                mechanism::groups(&g, g.legal().len())
            )?;
            for (p, (t, h)) in mechanism::facts(&g, &g.hands)?.into_iter().enumerate() {
                writeln!(out, "facts {p} {t} {h}")?;
            }
        } else {
            labels(&mut out, i, &positions::replay(deal.parse()?, &prefix)?)?;
        }
    }
    Ok(())
}

pub(super) struct Matched {
    fixture: Fixture,
    uniform: bool,
    play_seed: u64,
    opening_seed: Option<u64>,
    effort: usize,
}

pub(super) enum Teacher<'a, 'b> {
    Standard,
    Matched(Matched),
    Frozen(&'a mut super::aware::Mixed<'b>),
    Support {
        repeat: u64,
        effort: usize,
        ledger: &'a mut super::ledger::Ledger,
    },
}

pub(super) fn fixed(
    g: &Game,
    key: u64,
    sweeps: u64,
    work: &mut baseline::Work,
) -> Result<usize, String> {
    let mut plan = budget::Plan::timed(std::time::Instant::now(), 1, key);
    plan.fixed = sweeps as usize;
    baseline::select(g, plan, work, None)
}

fn validate(params: [u64; 5]) -> Result<(), Box<dyn std::error::Error>> {
    let [deal, stream, bids, cards, limit] = params;
    if !(1..=4096).contains(&bids)
        || cards > 4096
        || limit == 0
        || stream.checked_add(limit).is_none()
        || (stream..stream + limit).contains(&deal)
    {
        return Err("invalid teacher settings or reused seed".into());
    }
    Ok(())
}

pub(super) fn teach(
    out: &mut impl Write,
    i: usize,
    params: [u64; 5],
    teacher: Teacher<'_, '_>,
) -> Result<(), Box<dyn std::error::Error>> {
    validate(params)?;
    let mut paired = None;
    let (matched, mut mixed) = match teacher {
        Teacher::Standard => (None, None),
        Teacher::Matched(m) => (Some(m), None),
        Teacher::Frozen(m) => (None, Some(m)),
        Teacher::Support {
            repeat,
            effort,
            ledger,
        } => {
            paired = Some(support::Pair::new(i, params, repeat, effort, ledger)?);
            (None, None)
        }
    };
    let [deal, stream, bids, cards, limit] = params;
    let mut game = if let Some(m) = &matched {
        if limit > 256
            || cards == 0
            || !(1..=budget::MAX_EFFORT).contains(&m.effort)
            || m.play_seed.checked_add(52).is_none()
        {
            return Err("invalid matched budget or stream".into());
        }
        let auction = stream..stream + limit;
        if auction.clone().any(|seed| m.fixture.uses(seed))
            || (m.play_seed..=m.play_seed + 52)
                .any(|seed| auction.contains(&seed) || m.fixture.uses(seed))
        {
            return Err("overlapping teacher streams".into());
        }
        let g = m.fixture.teacher()?;
        if let Some(key) = m.opening_seed {
            if m.uniform
                || g.actor() != Some(m.fixture.observer)
                || m.fixture.uses(key)
                || auction.contains(&key)
                || (m.play_seed..=m.play_seed + 52).contains(&key)
            {
                return Err("invalid matched opening seed or teacher".into());
            }
        }
        let (name, caller) = g
            .declaration
            .map_or(("-", None), |(name, p, _)| (name, Some(p)));
        writeln!(
            out,
            "observer {i} {} {} {} {} {}",
            m.fixture.observer,
            g.auction.dealer,
            g.auction.turned.index(),
            name.replace(' ', "_"),
            seat(caller)
        )?;
        g
    } else {
        Game::deal(deal)
    };
    if let Some(p) = &paired {
        p.header(out, &game)?;
    }
    let initial = mixed.as_ref().map(|m| m.left);
    let policy = Policy::RustA;
    for turn in 0..limit {
        if paired.is_some() && !game.bidding() {
            break;
        }
        let Some(actor) = game.actor() else {
            break;
        };
        if game.phase == Phase::Play
            && (cards == 0 || (mixed.is_some() && !game.records.is_empty()))
        {
            break;
        }
        let legal = game.legal();
        let groups = mechanism::groups(&game, legal.len());
        let mut work = policy.work();
        let mut seed = "-".to_owned();
        let mut arm = "-";
        let mut effective = None;
        let mut primary = None;
        budget::reset_visits();
        let action = if let [only] = legal.as_slice() {
            *only
        } else {
            let key = match (&matched, game.phase) {
                (Some(m), Phase::Auction) if turn == 0 => m.opening_seed.unwrap_or(stream),
                (Some(m), Phase::Play) => m.play_seed + game.records.len() as u64,
                (Some(m), Phase::Exchange) => m.play_seed + 52,
                _ => stream + turn,
            };
            seed = key.to_string();
            if let Some(m) = mixed.as_deref().filter(|_| game.bidding()) {
                let (chosen, name, ess) = m.bid(&game, key, bids as usize)?;
                arm = name;
                effective = Some(ess);
                chosen
            } else if game.bidding() && matched.as_ref().is_some_and(|m| m.uniform) {
                legal[StdRng::seed_from_u64(key).random_range(0..legal.len())]
            } else {
                let sweeps = if game.bidding() { bids } else { cards };
                let mut search = || fixed(&game, key, sweeps, &mut work);
                let chosen = if let Some(m) = mixed.as_deref() {
                    arm = "A";
                    m.play(search)?
                } else if let Some(m) = &matched {
                    crate::ordered::collect(m.effort, search).0?
                } else if let Some(p) = &mut paired {
                    let (action, paid) = p.measure(turn, "D", search)?;
                    primary = Some(paid);
                    action
                } else {
                    search()?
                };
                policy.execute(&game, &legal, chosen, key)
            }
        };
        let draws = if effective.is_some() {
            bids
        } else {
            work.draws + work.auction.draws + work.auction.confirmations
        };
        let menu = legal
            .iter()
            .map(usize::to_string)
            .collect::<Vec<_>>()
            .join(",");
        write!(
            out,
            "step {i} {turn} {:?} {} {actor} {} {seed} {action} {} {draws} {} {} {menu} {groups}",
            game.phase,
            positions::fingerprint(&game),
            legal.len(),
            budget::last_tree_visits(),
            game.records.len(),
            game.contract().replace(' ', "_")
        )?;
        if mixed.is_some() {
            write!(
                out,
                " {arm} {}",
                effective.map_or_else(|| "-".into(), |x| x.to_string())
            )?;
        }
        if let Some(m) = mixed.as_deref_mut() {
            m.left = m
                .left
                .checked_sub(budget::last_tree_visits())
                .ok_or("mixed cap exceeded")?;
        }
        if matched.is_some() || paired.is_some() {
            let [a, b, c, d] = game.voids;
            write!(out, " {a} {b} {c} {d}")?;
        }
        writeln!(out)?;
        if let Some(p) = &mut paired {
            p.repeat(
                out,
                turn,
                &game,
                &legal,
                primary.map(|paid| (action, &work, paid)),
            )?;
        }
        game.step(action)?;
    }
    if let Some(m) = mixed {
        let reason = if game.records.len() == 1 {
            "lead"
        } else if game.phase == Phase::Done {
            "redeal"
        } else {
            return Err("mixed step limit".into());
        };
        writeln!(
            out,
            "end {i} {reason} {} {}",
            game.contract().replace(' ', "_"),
            initial.unwrap() - m.left
        )?;
    } else if let Some(p) = paired {
        p.end(out, &game)?;
    } else if matched.is_some() {
        writeln!(
            out,
            "end {i} {:?} {}",
            game.phase,
            game.contract().replace(' ', "_")
        )?;
    } else {
        writeln!(out, "end {i} {:?}", game.phase)?;
    }
    Ok(())
}

#[test]
#[ignore = "explicit synthetic teacher trajectories only"]
fn ordered_teacher() -> Result<(), Box<dyn std::error::Error>> {
    let cases = fs::read_to_string(env::var("WIEZEN_TEACHER_INPUT")?)?;
    let mut out = fs::File::create_new(env::var("WIEZEN_TEACHER_OUTPUT")?)?;
    for (i, line) in cases.lines().enumerate() {
        let fields = line
            .split_whitespace()
            .map(str::parse)
            .collect::<Result<Vec<u64>, _>>()?;
        teach(
            &mut out,
            i,
            fields
                .try_into()
                .map_err(|_| "expected five teacher fields")?,
            Teacher::Standard,
        )?;
    }
    Ok(())
}

#[test]
fn ordered_labels_only_cover_remaining_unknowns_and_teacher_steps_replay() {
    let mut log = Vec::new();
    teach(&mut log, 0, [0, 810, 1, 1, 64], Teacher::Standard).unwrap();
    let mut g = Game::deal(0);
    for line in std::str::from_utf8(&log)
        .unwrap()
        .lines()
        .filter(|l| l.starts_with("step "))
    {
        let fields: Vec<_> = line.split_whitespace().collect();
        assert_eq!(fields[4], positions::fingerprint(&g));
        assert_eq!(fields[6], g.legal().len().to_string());
        assert_eq!(fields[7] == "-", g.legal().len() == 1);
        assert!(fields[13]
            .split(',')
            .eq(g.legal().iter().map(usize::to_string)));
        let groups = fields[14].parse::<usize>().unwrap();
        assert!((1..=g.legal().len()).contains(&groups));
        if g.phase != Phase::Play {
            assert_eq!(groups, g.legal().len());
        }
        g.step(fields[8].parse().unwrap()).unwrap();
    }
    for ids in [&[][..], &[53, 54, 52, 52], &[79, 30]] {
        let seed = if ids == [79, 30] { 15 } else { 0 };
        let g = positions::replay(seed, ids).unwrap();
        let mut rows = Vec::new();
        labels(&mut rows, 0, &g).unwrap();
        let rows = std::str::from_utf8(&rows).unwrap();
        let counts: Vec<_> = rows
            .lines()
            .skip(5)
            .map(|s| s.split_whitespace().count() - 1)
            .collect();
        assert_eq!(counts[1], counts[2]);
        assert_eq!(counts[0] + counts[1] + g.records.len(), 52);
    }
}

#[test]
fn ordered_support_survives_voids_disclosures_and_swaps() {
    for scenario in ["swapped", "refused", "open", "troel", "troela", "void"] {
        let (deal, prefix) = (0..4096)
            .find_map(|s| positions::generate(s, scenario).unwrap().map(|v| (s, v.0)))
            .unwrap();
        let g = positions::replay(deal, &prefix).unwrap();
        let mut rows = Vec::new();
        labels(&mut rows, 0, &g).unwrap();
        let mut other = Vec::new();
        use rand::SeedableRng;
        let redraw = g
            .sample(&mut rand::rngs::StdRng::seed_from_u64(923))
            .unwrap();
        labels(&mut other, 0, &redraw).unwrap();
        let metadata = |s: Vec<u8>| {
            String::from_utf8(s)
                .unwrap()
                .split_once("\ntruth")
                .unwrap()
                .0
                .to_owned()
        };
        assert_eq!(metadata(rows), metadata(other));
    }
}

#[test]
#[ignore = "matched synthetic evidence generators"]
fn mechanism_teacher() -> Result<(), Box<dyn std::error::Error>> {
    let cases = fs::read_to_string(env::var("WIEZEN_MECHANISM_INPUT")?)?;
    let mut out = fs::File::create_new(env::var("WIEZEN_MECHANISM_OUTPUT")?)?;
    for (i, line) in cases.lines().enumerate() {
        let fields: Vec<_> = line.split_whitespace().collect();
        let [token, stream, bids, effort, policy, cards, limit, play, rest @ ..] =
            fields.as_slice()
        else {
            return Err("missing teacher fields".into());
        };
        let opening_seed = match rest {
            [] => None,
            [seed] => Some(seed.parse()?),
            _ => return Err("unexpected teacher fields".into()),
        };
        let fixture = Fixture::parse(token)?.ok_or("missing observer")?;
        let uniform = match *policy {
            "A" => false,
            "UniformLegal" => true,
            _ => return Err("unknown teacher".into()),
        };
        teach(
            &mut out,
            i,
            [
                fixture.base,
                stream.parse()?,
                bids.parse()?,
                cards.parse()?,
                limit.parse()?,
            ],
            Teacher::Matched(Matched {
                fixture,
                uniform,
                play_seed: play.parse()?,
                opening_seed,
                effort: effort.parse()?,
            }),
        )?;
    }
    Ok(())
}

#[test]
fn contracted_search_replays_the_physical_card_from_the_matched_teacher() {
    // Frozen b94b789 mechanism_teacher, 0@5@171 1000 4 4 A 1 128 2000 901, turn 8.
    let fixture = Fixture::parse("0@5@171").unwrap().unwrap();
    // The opening observer is seat 0 but the fourth card belongs to seat 3.
    let mut game =
        positions::replay_from(fixture.teacher().unwrap(), &[53, 55, 52, 52, 52, 0, 12, 1])
            .unwrap();
    assert_eq!(positions::fingerprint(&game), "5794c6f518365537");
    let legal = game.legal();
    assert_eq!(legal, [6, 7, 9, 10]);
    assert_eq!(
        baseline::card_choices(&game, false).representatives(),
        [6, 6, 9, 9]
    );
    let policy = Policy::RustA;
    let mut work = policy.work();
    // This historical teacher used no auction evidence in card play.
    work.auction.fitted_replies = false;
    let mut plan = budget::Plan::timed(std::time::Instant::now(), 1, 2003);
    plan.fixed = 1;
    budget::reset_visits();
    let (choice, _) = crate::ordered::collect(4, || baseline::select(&game, plan, &mut work, None));
    let choice = choice.unwrap();
    assert_eq!(
        (choice, work.full, budget::last_tree_visits()),
        (6, 2, 6812)
    );
    let card = policy.execute(&game, &legal, choice, 2003);
    assert_eq!(card, 7);
    game.step(card).unwrap();
    assert_eq!(positions::fingerprint(&game), "aa06499c3e1e2b5e");
}

#[test]
fn matched_uniform_uses_only_public_bidding_menus() {
    let trajectory = |token| {
        let fixture = Fixture::parse(token).unwrap().unwrap();
        let mut data = Vec::new();
        teach(
            &mut data,
            0,
            [fixture.base, 800, 2, 1, 128],
            Teacher::Matched(Matched {
                fixture,
                uniform: true,
                effort: 2,
                play_seed: 2000,
                opening_seed: None,
            }),
        )
        .unwrap();
        let mut g = fixture.start().unwrap();
        let mut bids = Vec::new();
        for line in std::str::from_utf8(&data)
            .unwrap()
            .lines()
            .filter(|l| l.starts_with("step "))
        {
            let cells: Vec<_> = line.split_whitespace().collect();
            let action = cells[8].parse::<usize>().unwrap();
            assert_eq!(cells[4], positions::fingerprint(&g));
            assert_eq!(cells[15..], g.voids.map(|v| v.to_string()));
            if g.bidding() {
                assert_eq!(&cells[9..11], &["0", "0"]);
                bids.push(action);
            }
            g.step(action).unwrap();
        }
        assert_eq!(g.phase, Phase::Done);
        bids
    };
    assert_eq!(trajectory("0@4@171"), trajectory("0@4@172"));
}

#[test]
fn matched_opening_repeats_only_the_screened_decision() {
    let mut screen = Vec::new();
    teach(&mut screen, 0, [0, 901, 4, 0, 1], Teacher::Standard).unwrap();
    let screen = std::str::from_utf8(&screen)
        .unwrap()
        .lines()
        .next()
        .unwrap();
    for world in [171, 172] {
        let fixture = Fixture::parse(&format!("0@5@{world}")).unwrap().unwrap();
        let stream = 3000 + world * 256;
        let play_seed = stream + 100;
        let run = |key| {
            let mut rows = Vec::new();
            teach(
                &mut rows,
                0,
                [0, stream, 4, 1, 2],
                Teacher::Matched(Matched {
                    fixture,
                    uniform: false,
                    play_seed,
                    opening_seed: Some(key),
                    effort: 4,
                }),
            )?;
            Ok::<_, Box<dyn std::error::Error>>(String::from_utf8(rows)?)
        };
        let report = run(901).unwrap();
        let mut steps = report.lines().filter(|l| l.starts_with("step "));
        assert_eq!(steps.next().unwrap(), format!("{screen} 0 0 0 0"));
        let second = steps.next().unwrap().split_whitespace().collect::<Vec<_>>();
        assert_eq!(second[7], (stream + 1).to_string());
        for collision in [0, world, stream, stream + 1, play_seed + 52] {
            assert!(run(collision).is_err());
        }
    }
}
