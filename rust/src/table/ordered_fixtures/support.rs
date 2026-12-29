//! Synthetic support checks for voluntary Vraag. No changes to the chosen path.
use super::{
    baseline, bid_id, budget, fixed, positions, seat, teach, Fixture, Game, Phase, Policy, Teacher,
    Write,
};
use crate::{ordered, table::ordered_probe::mix, Bid, BidAction};
use std::{collections::HashSet, env, fs};

type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;
type Paid = ([u64; 12], u64);
type Call<'a> = (usize, &'a baseline::Work, Paid);

fn vraag(g: &Game) -> usize {
    bid_id(Bid {
        action: BidAction::Vraag,
        trump: Some(g.auction.turned.suit),
    })
}

#[derive(Default)]
pub(in crate::table) struct Ledger {
    limit: Option<u64>,
    used: u64,
}

pub(super) struct Pair<'a> {
    case: usize,
    params: [u64; 5],
    repeat: u64,
    effort: usize,
    seen: u8,
    visits: [u64; 2],
    ledger: &'a mut Ledger,
}

fn settings(params: [u64; 5], repeat: u64, effort: usize) -> Result<()> {
    let [deal, stream, _, cards, limit] = params;
    if cards != 0
        || !(1..=budget::MAX_EFFORT).contains(&effort)
        || !(1..=256).contains(&limit)
        || repeat.checked_add(limit).is_none()
        || stream.abs_diff(repeat) < limit
        || (repeat..repeat + limit).contains(&deal)
    {
        return Err("invalid support settings or overlapping streams".into());
    }
    Ok(())
}

impl<'a> Pair<'a> {
    pub(super) fn new(
        case: usize,
        params: [u64; 5],
        repeat: u64,
        effort: usize,
        ledger: &'a mut Ledger,
    ) -> Result<Self> {
        settings(params, repeat, effort)?;
        Ok(Self {
            case,
            params,
            repeat,
            effort,
            seen: 0,
            visits: [0; 2],
            ledger,
        })
    }

    pub(super) fn header(&self, out: &mut impl Write, g: &Game) -> Result<()> {
        let [deal, stream, sweeps, _, limit] = self.params;
        let (name, caller) = g.declaration.map_or(("-", None), |(n, p, _)| (n, Some(p)));
        writeln!(
            out,
            "deal {} {deal} {} {} {name} {} {} {stream} {} {sweeps} {} {limit}",
            self.case,
            g.auction.dealer,
            g.auction.turned.index(),
            seat(caller),
            vraag(g),
            self.repeat,
            self.effort
        )?;
        Ok(())
    }

    pub(super) fn measure(
        &mut self,
        turn: u64,
        arm: &str,
        search: impl FnOnce() -> std::result::Result<usize, String>,
    ) -> Result<(usize, Paid)> {
        let case = self.case;
        if self
            .ledger
            .limit
            .is_some_and(|limit| self.ledger.used >= limit)
        {
            return Err(format!(
                "stopped {case} {turn} {arm} 0 {} 0 exhausted",
                self.ledger.used
            )
            .into());
        }
        let (result, counts, tickets) =
            ordered::meter::measured(|| ordered::collect(self.effort, search).0);
        let visits = counts[0];
        let used = self
            .ledger
            .used
            .checked_add(visits)
            .ok_or("visit overflow")?;
        self.ledger.used = used;
        let excess = used.saturating_sub(self.ledger.limit.unwrap_or(u64::MAX));
        if excess != 0 {
            return Err(
                format!("stopped {case} {turn} {arm} {visits} {used} {excess} overrun").into(),
            );
        }
        let action = result
            .map_err(|why| format!("stopped {case} {turn} {arm} {visits} {used} 0 failed {why}"))?;
        Ok((action, (counts, tickets)))
    }

    fn record(
        &mut self,
        out: &mut impl Write,
        turn: u64,
        second: bool,
        result: Option<Call<'_>>,
    ) -> Result<()> {
        let i = self.case;
        let (arm, start) = if second {
            ("E", self.repeat)
        } else {
            ("D", self.params[1])
        };
        let Some((action, work, (counts, tickets))) = result else {
            writeln!(out, "skip {i} {turn} {arm}")?;
            return Ok(());
        };
        let a = &work.auction;
        if a.draws + a.confirmations != self.params[2] || counts[0] != budget::last_tree_visits() {
            return Err("incomplete support decision".into());
        }
        let total = &mut self.visits[usize::from(second)];
        *total = total.checked_add(counts[0]).ok_or("visit overflow")?;
        write!(
            out,
            "work {i} {turn} {arm} {} {action} {} {}",
            start + turn,
            a.draws,
            a.confirmations
        )?;
        for n in counts {
            write!(out, " {n}")?;
        }
        writeln!(out, " {tickets:016x}")?;
        Ok(())
    }

    pub(super) fn repeat(
        &mut self,
        out: &mut impl Write,
        turn: u64,
        g: &Game,
        legal: &[usize],
        primary: Option<Call<'_>>,
    ) -> Result<()> {
        let actor = g.actor().ok_or("missing bidding actor")?;
        let position = (actor + 3 - g.auction.dealer) % 4;
        let hand = g.hands[actor as usize]
            .cards()
            .fold(0, |h, c| mix(h, c.index().into()));
        let eligible = g.phase == Phase::Auction && legal.contains(&vraag(g));
        let key = self.repeat + turn;
        let id = if eligible {
            if self.seen & (1 << actor) != 0 || primary.is_none() {
                return Err("repeated or forced Vraag opportunity".into());
            }
            let id = self.seen.count_ones();
            self.seen |= 1 << actor;
            id.to_string()
        } else {
            "-".to_owned()
        };
        writeln!(
            out,
            "support {} {turn} {position} {hand:016x} {id} {key}",
            self.case
        )?;
        self.record(out, turn, false, primary)?;
        if !eligible {
            return self.record(out, turn, true, None);
        }
        let before = positions::fingerprint(g);
        let mut work = Policy::RustA.work();
        let sweeps = self.params[2];
        let (action, paid) = self.measure(turn, "E", || {
            let choice = fixed(g, key, sweeps, &mut work)?;
            if !legal.contains(&choice) || before != positions::fingerprint(g) || g.legal() != legal
            {
                return Err("invalid challenger choice or changed private view".into());
            }
            Ok(choice)
        })?;
        self.record(out, turn, true, Some((action, &work, paid)))
    }

    pub(super) fn end(self, out: &mut impl Write, g: &Game) -> Result<()> {
        if g.bidding() {
            return Err("support step limit before auction exit".into());
        }
        let [d, e] = self.visits;
        writeln!(
            out,
            "end {} {:?} {} {} {d} {e}",
            self.case,
            g.phase,
            g.contract().replace(' ', "_"),
            self.seen.count_ones()
        )?;
        Ok(())
    }
}

/// Validate the entire file before spending the first visit, including
/// reserved turns that will never be reached. Never reuse a previous output.
fn rows(
    input: &str,
    out: &mut impl Write,
    status: &mut impl Write,
    ledger: &mut Ledger,
) -> Result<()> {
    let mut keys = HashSet::new();
    let mut requests = Vec::new();
    for line in input.lines() {
        let fields = line
            .split_whitespace()
            .map(str::parse)
            .collect::<std::result::Result<Vec<u64>, _>>()?;
        let [deal, stream, repeat, sweeps, effort, limit]: [u64; 6] = fields
            .try_into()
            .map_err(|_| "expected six support fields")?;
        let params = [deal, stream, sweeps, 0, limit];
        let effort = usize::try_from(effort)?;
        super::validate(params)?;
        settings(params, repeat, effort)?;
        if !keys.insert(deal)
            || !(stream..stream + limit).all(|s| keys.insert(s))
            || !(repeat..repeat + limit).all(|s| keys.insert(s))
        {
            return Err("reused deal or support stream".into());
        }
        requests.push((params, repeat, effort));
    }
    if requests.is_empty() {
        return Err("empty support request".into());
    }
    for (i, (params, repeat, effort)) in requests.into_iter().enumerate() {
        teach(
            out,
            i,
            params,
            Teacher::Support {
                repeat,
                effort,
                ledger,
            },
        )?;
    }
    out.flush()?;
    if let Some(limit) = ledger.limit {
        writeln!(status, "charged {} {}", ledger.used, limit - ledger.used)?;
    }
    Ok(())
}

#[test]
#[ignore = "explicit synthetic support controls only, see docs/VRAAG_SUPPORT_WIRE.md"]
fn vraag_support() -> Result<()> {
    let input = fs::read_to_string(env::var("WIEZEN_SUPPORT_INPUT")?)?;
    let limit = env::var_os("WIEZEN_VISIT_CAP")
        .map(|s| s.to_string_lossy().parse())
        .transpose()?;
    let mut out = fs::File::create_new(env::var("WIEZEN_SUPPORT_OUTPUT")?)?;
    rows(
        &input,
        &mut out,
        &mut std::io::stdout(),
        &mut Ledger { limit, used: 0 },
    )
}

#[test]
fn charge_each_arm_and_stop_at_the_last_paid_boundary() {
    // The last deal has no E calls. Exhausting the balance on its last D
    // still permits the E skip and terminal records.
    let declared = (1..810)
        .find(|&seed| Game::deal(seed).declaration.is_some())
        .unwrap();
    let input = format!("0 810 1000 2 4 64\n{declared} 1200 1400 2 4 64\n");
    let run = |limit| {
        let mut ledger = Ledger { limit, used: 0 };
        let (mut output, mut status) = (Vec::new(), Vec::new());
        let result = rows(&input, &mut output, &mut status, &mut ledger);
        if result.is_err() || limit.is_none() {
            assert!(status.is_empty());
        } else if let Some(n) = limit {
            assert_eq!(
                String::from_utf8(status).unwrap(),
                format!("charged {} {}\n", ledger.used, n - ledger.used)
            );
        }
        (result, String::from_utf8(output).unwrap(), ledger.used)
    };
    let (result, plain, total) = run(None);
    result.unwrap();
    let calls: Vec<_> = plain
        .lines()
        .filter(|l| l.starts_with("work "))
        .map(|l| l.split_whitespace().collect::<Vec<_>>())
        .collect();
    let cost = |r: &[&str]| r[8].parse::<u64>().unwrap();
    let (d, e) = (cost(&calls[0]), cost(&calls[1]));
    assert!(d > 0 && e > 0 && total > d + e);
    assert_eq!(total, calls.iter().map(|r| cost(r)).sum::<u64>());
    assert_eq!(calls.last().unwrap()[3], "D");
    assert!(plain.lines().last().unwrap().starts_with("end 1 "));
    for limit in [total, total + 1] {
        let (result, output, used) = run(Some(limit));
        result.unwrap();
        assert_eq!((output.as_str(), used), (plain.as_str(), total));
    }
    for (limit, call, spent, excess, why) in [
        (0, 0, 0, 0, "exhausted"),
        (d - 1, 0, d, 1, "overrun"),
        (d, 1, d, 0, "exhausted"),
        (d + e - 1, 1, d + e, 1, "overrun"),
        (d + e, 2, d + e, 0, "exhausted"),
        (total - 1, calls.len() - 1, total, 1, "overrun"),
    ] {
        let (result, output, used) = run(Some(limit));
        let row = &calls[call];
        let debit = if excess == 0 { 0 } else { cost(row) };
        assert_eq!(
            result.unwrap_err().to_string(),
            format!(
                "stopped {} {} {} {debit} {spent} {excess} {why}",
                row[1], row[2], row[3]
            )
        );
        assert_eq!(used, spent);
        assert!(plain.starts_with(&output));
        assert_eq!(
            output.lines().filter(|s| s.starts_with("work ")).count(),
            call
        );
        if call == 1 {
            assert!(output.lines().last().unwrap().starts_with("work 0 0 D "));
        }
    }
}

#[test]
fn paid_error_and_idle_guard_preserve_the_ledger() {
    let mut ledger = Ledger {
        limit: Some(5),
        used: 0,
    };
    let mut pair = Pair::new(0, [0, 810, 2, 0, 64], 1000, 4, &mut ledger).unwrap();
    let err = pair
        .measure(0, "D", || {
            budget::record_visits(2);
            budget::record_visits(3);
            Err("synthetic".into())
        })
        .unwrap_err();
    assert_eq!(err.to_string(), "stopped 0 0 D 5 5 0 failed synthetic");
    assert!(pair
        .measure(0, "E", || panic!("idle call executed"))
        .is_err());
    assert_eq!(ledger.used, 5);
}

#[test]
fn invalid_tail_never_spends_an_earlier_request() {
    for suffix in [
        "",
        "0 1200 1400 1 4 64",
        "1 1063 1400 1 4 64",
        "873 1200 1400 1 4 64",
        "1 1200 1400 0 4 64",
    ] {
        let mut ledger = Ledger {
            limit: Some(10),
            used: 0,
        };
        let (mut out, mut status) = (Vec::new(), Vec::new());
        assert!(rows(
            &format!("0 810 1000 1 4 64\n{suffix}\n"),
            &mut out,
            &mut status,
            &mut ledger
        )
        .is_err());
        assert!(out.is_empty() && status.is_empty() && ledger.used == 0);
    }
}

#[test]
fn ordinary_steps_and_work_survive_repetition() {
    let declared = (1..810)
        .find(|&seed| Game::deal(seed).declaration.is_some())
        .unwrap();
    for deal in [0, declared] {
        let params = [deal, 810, 9, 0, 64];
        let mut plain = Vec::new();
        teach(&mut plain, 0, params, Teacher::Standard).unwrap();
        let mut log = Vec::new();
        teach(
            &mut log,
            0,
            params,
            Teacher::Support {
                repeat: 1000,
                effort: 4,
                ledger: &mut Ledger::default(),
            },
        )
        .unwrap();
        let mut rows = std::str::from_utf8(&log).unwrap().lines();
        assert!(rows.next().unwrap().starts_with("deal 0 "));
        let mut g = Game::deal(deal);
        let mut opportunities = 0;
        let mut totals = [0u64; 2];
        for line in std::str::from_utf8(&plain).unwrap().lines() {
            if !g.bidding() {
                break;
            }
            assert!(line.starts_with("step "));
            assert_eq!(rows.next().unwrap(), format!("{line} 0 0 0 0"));
            let step: Vec<_> = line.split_whitespace().collect();
            let turn = step[2].parse::<u64>().unwrap();
            let legal = g.legal();
            let check: Vec<_> = rows.next().unwrap().split_whitespace().collect();
            assert_eq!(check[6], (1000 + turn).to_string());
            let paired = legal.contains(&vraag(&g));
            if paired {
                assert_eq!(check[5], opportunities.to_string());
                opportunities += 1;
            } else {
                assert_eq!(check[5], "-");
            }
            for (j, arm) in ["D", "E"].into_iter().enumerate() {
                let fields: Vec<_> = rows.next().unwrap().split_whitespace().collect();
                assert_eq!(fields[3], arm);
                if j == 1 && !paired {
                    assert_eq!(fields[0], "skip");
                    continue;
                }
                assert_eq!(fields.len(), 21);
                assert_eq!(fields[4], ([810, 1000][j] + turn).to_string());
                assert!(legal.contains(&fields[5].parse().unwrap()));
                let n = |k: usize| fields[k].parse::<u64>().unwrap();
                assert_eq!(n(6) + n(7), 9);
                assert!(n(13) + n(17) <= n(8));
                assert!(n(12) + n(16) <= n(19));
                totals[j] += n(8);
                if j == 0 {
                    assert_eq!((fields[5], fields[8]), (step[8], step[9]));
                }
            }
            g.step(step[8].parse().unwrap()).unwrap();
        }
        assert!(!g.bidding());
        assert_eq!(opportunities == 0, deal == declared);
        let [d, e] = totals;
        assert_eq!(
            rows.next().unwrap(),
            format!(
                "end 0 {:?} {} {opportunities} {d} {e}",
                g.phase,
                g.contract().replace(' ', "_")
            )
        );
        assert!(rows.next().is_none());
    }
}

#[test]
fn both_searches_ignore_hidden_completion() {
    let g = Game::deal(0);
    let alt = Fixture::parse("0@5@171")
        .unwrap()
        .unwrap()
        .teacher()
        .unwrap();
    assert_ne!(g.hands, alt.hands);
    assert_eq!(positions::fingerprint(&g), positions::fingerprint(&alt));
    let mut ledger = Ledger::default();
    let mut pair = Pair::new(0, [0, 810, 2, 0, 64], 1000, 4, &mut ledger).unwrap();
    let mut check = |game: &Game, key, arm| {
        let mut work = Policy::RustA.work();
        pair.measure(0, arm, || fixed(game, key, 2, &mut work))
            .unwrap()
    };
    for (key, arm) in [(810, "D"), (1000, "E")] {
        assert_eq!(check(&g, key, arm), check(&alt, key, arm));
    }
}

#[test]
fn opportunities_end_with_the_first_live_bid() {
    let mut g = Game::deal(0);
    let menu = g.legal();
    assert_eq!(menu.len(), 27);
    for _ in 0..4 {
        assert_eq!(g.legal(), menu);
        for &bid in &menu {
            if bid != 52 {
                let mut after = g.clone();
                after.step(bid).unwrap();
                assert!(!after.legal().contains(&vraag(&g)));
            }
        }
        g.step(52).unwrap();
    }
    assert_eq!(g.phase, Phase::Done);
    let mut alone = positions::replay(0, &[53, 52, 52, 52]).unwrap();
    assert!(alone.bidding() && !alone.legal().contains(&vraag(&alone)));
    let params = [0, 810, 2, 0, 64];
    let end = |g: &Game| {
        Pair::new(0, params, 1000, 4, &mut Ledger::default())
            .unwrap()
            .end(&mut Vec::new(), g)
    };
    assert!(end(&alone).is_err());
    alone.step(super::super::game::DECLINE).unwrap();
    assert_eq!(alone.phase, Phase::Done);
    end(&alone).unwrap();
}

#[test]
fn reject_reserved_overlap_and_truncated_auctions() {
    for repeat in [0, 747, 810, 873, u64::MAX - 1] {
        assert!(Pair::new(0, [0, 810, 1, 0, 64], repeat, 4, &mut Ledger::default()).is_err());
    }
    for (deal, stream) in [(0, 1000), (0, u64::MAX), (810, 810)] {
        let mut log = Vec::new();
        let result = teach(
            &mut log,
            0,
            [deal, stream, 1, 0, 64],
            Teacher::Support {
                repeat: 1000,
                effort: 4,
                ledger: &mut Ledger::default(),
            },
        );
        assert!(result.is_err() && log.is_empty());
    }
    let mut ledger = Ledger::default();
    let pair = Pair::new(0, [0, 810, 1, 0, 1], 1000, 4, &mut ledger).unwrap();
    assert!(pair.end(&mut Vec::new(), &Game::deal(0)).is_err());
}
