//! Synthetic support checks for voluntary Vraag. No changes to the chosen path.
use super::{
    baseline, bid_id, budget, fixed, positions, seat, teach, Fixture, Game, Phase, Policy, Teacher,
    Write,
};
use crate::{ordered, table::ordered_probe::mix, Bid, BidAction};

type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;
type Paid = ([u64; 12], u64);
type Call<'a> = (usize, &'a baseline::Work, Paid);

fn vraag(g: &Game) -> usize {
    bid_id(Bid {
        action: BidAction::Vraag,
        trump: Some(g.auction.turned.suit),
    })
}

pub(super) struct Pair {
    case: usize,
    params: [u64; 5],
    repeat: u64,
    effort: usize,
    seen: u8,
    visits: [u64; 2],
}

impl Pair {
    pub(super) fn new(case: usize, params: [u64; 5], repeat: u64, effort: usize) -> Result<Self> {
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
        Ok(Self {
            case,
            params,
            repeat,
            effort,
            seen: 0,
            visits: [0; 2],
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
        &self,
        turn: u64,
        arm: &str,
        search: impl FnOnce() -> std::result::Result<usize, String>,
    ) -> Result<(usize, Paid)> {
        let (result, counts, tickets) =
            ordered::meter::measured(|| ordered::collect(self.effort, search).0);
        let action = result.map_err(|why| {
            format!(
                "case {} turn {turn} {arm} after {} visits: {why}",
                self.case, counts[0]
            )
        })?;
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
        let (action, paid) =
            self.measure(turn, "E", || fixed(g, key, self.params[2], &mut work))?;
        if before != positions::fingerprint(g) || g.legal() != legal {
            return Err("challenger changed the private view".into());
        }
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
    let pair = Pair::new(0, [0, 810, 2, 0, 64], 1000, 4).unwrap();
    let check = |game: &Game, key, arm| {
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
    let pair = || Pair::new(0, params, 1000, 4).unwrap();
    assert!(pair().end(&mut Vec::new(), &alone).is_err());
    alone.step(super::super::game::DECLINE).unwrap();
    assert_eq!(alone.phase, Phase::Done);
    pair().end(&mut Vec::new(), &alone).unwrap();
}

#[test]
fn reject_reserved_overlap_and_truncated_auctions() {
    for repeat in [0, 747, 810, 873, u64::MAX - 1] {
        assert!(Pair::new(0, [0, 810, 1, 0, 64], repeat, 4).is_err());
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
            },
        );
        assert!(result.is_err() && log.is_empty());
    }
    let pair = Pair::new(0, [0, 810, 1, 0, 1], 1000, 4).unwrap();
    assert!(pair.end(&mut Vec::new(), &Game::deal(0)).is_err());
}
