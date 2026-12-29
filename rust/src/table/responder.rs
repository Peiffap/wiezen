//! Test-only immediate replies. See docs/PRIVATE_RESPONDER.md.
use super::{
    game::{bid_id, Game, Phase},
    mechanism, ordered_probe, positions,
};
use crate::{
    auction::Bidder,
    budget,
    ordered::{self, VisitCap},
    sampling::private_audit::{capture, Probe},
    Belief, BidAction, Hand,
};
use std::fmt::Write;
use std::{env, fs, io::Write as _};

#[derive(Clone, Copy, PartialEq)]
enum Arm {
    Base,
    Unit,
    Conditioned,
    Independent,
}
use Arm::*;

struct View {
    game: Game,
    actor: u8,
    asker: u8,
    original: u64,
    independent: u64,
    scorer: u64,
}

impl View {
    fn parse(line: &str) -> Result<Self, Box<dyn std::error::Error>> {
        let fields = line.split_whitespace().collect::<Vec<_>>();
        let [deal, prefix, original, independent, scorer] = fields[..] else {
            return Err("expected deal, prefix and three seeds".into());
        };
        let (deal, original, independent, scorer) = (
            deal.parse()?,
            original.parse()?,
            independent.parse()?,
            scorer.parse()?,
        );
        let companion = ordered::Config::candidate(scorer, false).outer.seed;
        let mut keys = [deal, original, independent, scorer, companion];
        keys.sort_unstable();
        if keys.windows(2).any(|p| p[0] == p[1]) {
            return Err("reused responder stream".into());
        }
        let ids = prefix
            .split(',')
            .map(str::parse)
            .collect::<Result<Vec<_>, _>>()?;
        let game = positions::replay(deal, &ids)?;
        if game.phase != Phase::Auction
            || game.declaration.is_some()
            || game
                .bids
                .first()
                .is_none_or(|(_, b)| b.action != BidAction::Vraag)
            || !game
                .auction
                .legal_bids()
                .iter()
                .any(|b| b.action == BidAction::Meegaan)
        {
            return Err("expected a voluntary response to opening Vraag".into());
        }
        let actor = game.actor().ok_or("missing responder")?;
        let asker = game.bids[0].0;
        Ok(Self {
            game,
            actor,
            asker,
            original,
            independent,
            scorer,
        })
    }

    fn bank(&self, seed: u64, n: usize) -> Result<(Bidder, Probe), String> {
        let (bidder, audit) = capture(|| {
            Bidder::sample(
                self.actor,
                self.game.hands[self.actor as usize],
                self.game.auction,
                None,
                seed,
                n,
            )
        });
        Ok((bidder?, audit))
    }

    fn reply(&self, n: usize, arm: Arm) -> Result<Reply, String> {
        let g = &self.game;
        let start = budget::last_tree_visits();
        let before = ordered::worlds();
        let (mut bidder, root) = self.bank(self.original, n)?;
        let hands = |b: &Bidder| b.proposals().map(|(h, _)| h).collect::<Vec<_>>();
        let original = hands(&bidder);
        let (mut donor, alien) = if arm == Independent {
            let (other, trace) = self.bank(self.independent, n)?;
            (Some(other), trace)
        } else {
            (None, Probe::default())
        };
        let bank_worlds = ordered::worlds() - before;
        let mut config = ordered::Config::candidate(self.scorer, false);
        if matches!(arm, Conditioned | Independent) {
            config.inner = Some(config.outer);
        }
        let mut evidence = Belief::ordered(config);
        evidence.ordered.as_mut().unwrap().history = ordered_probe::history(g)?;
        // Capturing the likelihood separately keeps its random tickets
        // and private tree steps out of the matched response digest.
        let ((result, scoring), trace) = ordered::collect(n, || {
            capture(|| match &mut donor {
                Some(other) => {
                    other.condition(&evidence)?;
                    bidder.transfer_weights(other);
                    Ok(())
                }
                None if arm == Base => Ok(()),
                None => bidder.condition(&evidence),
            })
        });
        result?;
        assert!(original == hands(&bidder));
        let weights: Vec<_> = bidder.proposals().map(|(_, w)| w).collect();
        if let Some(other) = donor {
            assert!(other
                .proposals()
                .map(|(_, w)| w)
                .eq(weights.iter().copied()));
        }
        let calls = if matches!(arm, Conditioned | Independent) {
            n as u64
        } else {
            0
        };
        assert_eq!(trace.inner.calls, calls);
        let eligible = g.bids.iter().filter(|(p, _)| *p != self.actor).count();
        assert_eq!(trace.inner.events, calls * eligible as u64);
        assert_eq!(scoring.events.0, trace.inner.events * 3);
        assert_eq!(trace.inner.worlds + bank_worlds, ordered::worlds() - before);
        assert_eq!(trace.inner.visits, budget::last_tree_visits() - start);
        let at_choice = ordered::worlds();
        let (choice, path) = capture(|| bidder.choose(g.auction));
        let choice = bid_id(choice?);
        let visits = budget::last_tree_visits() - start;
        let reply_worlds = ordered::worlds() - at_choice;
        assert_eq!(path.worlds.0, reply_worlds * 9);
        let menu = &path.prices;
        assert!(menu.iter().map(|(b, _)| bid_id(*b)).eq(g.legal()));
        let mut join = None;
        let mut rival = f64::NEG_INFINITY;
        for &(bid, price) in menu {
            assert!(price.is_finite());
            if bid.action == BidAction::Meegaan {
                join = Some(price);
            } else {
                rival = rival.max(price);
            }
        }
        let margin = join.ok_or("no volunteer price")? - rival;
        let facts = original
            .iter()
            .map(|h| mechanism::facts(g, h))
            .collect::<Result<Vec<_>, _>>()?;
        Ok(Reply {
            choice,
            margin,
            weights,
            facts,
            visits,
            bank_worlds,
            reply_worlds,
            root,
            alien,
            path,
            cost: trace.inner,
            scorer: scoring.events.1,
        })
    }

    fn compare(&self, cap: &mut VisitCap, out: &mut String) -> Result<(), String> {
        write!(out, "legal").unwrap();
        for id in self.game.legal() {
            write!(out, " {id}").unwrap();
        }
        out.push('\n');
        let mut prefix = None;
        for n in [4, 8] {
            let mut run = |arm| cap.call(|| self.reply(n, arm));
            let base = run(Base)?;
            let unit = run(Unit)?;
            let informed = run(Conditioned)?;
            let control = run(Independent)?;
            assert_eq!(base.root.worlds.0, 9 * n as u64);
            assert_eq!(control.alien.worlds.0, base.root.worlds.0);
            for other in [&unit, &informed, &control] {
                assert_eq!(base.root.worlds, other.root.worlds);
                assert_eq!(base.root.first_four, other.root.first_four);
                assert_eq!(base.root.path, other.root.path);
                assert_eq!(base.path.worlds, other.path.worlds);
                assert_eq!(base.path.path, other.path.path);
                assert_eq!(base.reply_worlds, other.reply_worlds);
                assert_eq!(base.visits, other.visits - other.cost.visits);
                assert!(base.facts == other.facts);
            }
            assert_eq!(base.choice, unit.choice);
            assert_eq!(base.weights, unit.weights);
            assert!(base.path.prices.iter().map(|p| p.1.to_bits()).eq(unit
                .path
                .prices
                .iter()
                .map(|p| p.1.to_bits())));
            assert_eq!(informed.scorer, control.scorer);
            let first = (base.root.first_four, control.alien.first_four);
            if let Some(expected) = prefix {
                assert_eq!(first, expected);
            } else {
                prefix = Some(first);
            }
            for (name, row) in [
                ("base", base),
                ("unit", unit),
                ("conditioned", informed),
                ("independent", control),
            ] {
                row.write(out, self.actor, name);
            }
        }
        Ok(())
    }
}

struct Reply {
    choice: usize,
    margin: f64,
    weights: Vec<f64>,
    facts: Vec<[(usize, usize); 4]>,
    visits: u64,
    bank_worlds: u64,
    reply_worlds: u64,
    root: Probe,
    alien: Probe,
    path: Probe,
    cost: ordered::Cost,
    scorer: u64,
}

impl Reply {
    fn write(&self, out: &mut String, actor: u8, name: &str) {
        let n = self.weights.len();
        let mut stats = crate::OnlineStats::default();
        for &w in &self.weights {
            assert!(w.is_normal() && w > 0.);
            stats.add(0., false, w);
        }
        writeln!(
            out,
            "reply {n} {name} {} {} {} {} {} {} {} {} {} {}",
            self.choice,
            self.margin,
            stats.effective_n(),
            self.visits,
            self.cost.visits,
            self.cost.calls,
            self.cost.events,
            self.cost.worlds,
            self.bank_worlds,
            self.reply_worlds
        )
        .unwrap();
        write!(out, "weights").unwrap();
        for w in &self.weights {
            write!(out, " {w}").unwrap();
        }
        write!(out, "\nprices").unwrap();
        for &(b, p) in &self.path.prices {
            write!(out, " {}:{p}", bid_id(b)).unwrap();
        }
        write!(out, "\nstream").unwrap();
        for hash in [
            self.root.first_four,
            self.root.worlds.1,
            self.alien.first_four,
            self.alien.worlds.1,
            self.path.worlds.1,
            self.path.path[0].1,
            self.path.path[1].1,
            self.path.path[2].1,
            self.scorer,
        ] {
            write!(out, " {hash:016x}").unwrap();
        }
        out.push('\n');
        mechanism::forecasts(out, name, actor, &self.facts, &self.weights);
    }
}

type ResultFile = Result<(), Box<dyn std::error::Error>>;

fn rows(input: &str, truth: bool, cap: &mut VisitCap, mut out: impl std::io::Write) -> ResultFile {
    let mut count = 0;
    for (index, line) in input.lines().enumerate() {
        let mut view = View::parse(line)?;
        let fingerprint = positions::fingerprint(&view.game);
        let View {
            actor,
            asker,
            original,
            independent,
            scorer,
            ..
        } = view;
        if truth {
            let (t, h) = mechanism::facts(&view.game, &view.game.hands)?[asker as usize];
            writeln!(out, "facts {index} {fingerprint} {actor} {asker} {t} {h}")?;
        } else {
            let held = view.game.hands[actor as usize];
            view.game.hands = [Hand::default(); 4];
            view.game.hands[actor as usize] = held;
            assert_eq!(positions::fingerprint(&view.game), fingerprint);
            let mut body = String::new();
            view.compare(cap, &mut body)?;
            writeln!(
                out,
                "case {index} {fingerprint} {actor} {asker} {original} {independent} {scorer}"
            )?;
            out.write_all(body.as_bytes())?;
        }
        count += 1;
    }
    if count == 0 {
        return Err("empty responder input".into());
    }
    writeln!(out, "verified {count}")?;
    Ok(())
}

fn driver(truth: bool) -> ResultFile {
    let mut cap = VisitCap::read()?;
    let input = fs::read_to_string(env::var("WIEZEN_ORDERED_INPUT")?)?;
    let mut out = fs::File::create_new(env::var("WIEZEN_ORDERED_OUTPUT")?)?;
    rows(&input, truth, &mut cap, &mut out)?;
    out.flush()?;
    cap.finish();
    Ok(())
}

#[test]
#[ignore = "fixed synthetic responder comparison only"]
fn private_replies() -> ResultFile {
    driver(false)
}

#[test]
#[ignore = "synthetic truth export after forecasts are sealed"]
fn private_truth() -> ResultFile {
    driver(true)
}

#[test]
fn paired_replies_use_only_the_public_prefix_and_actor_hand() -> ResultFile {
    let input = "0 53 710 720 730\n0 53,52,52 711 721 731";
    let mut output = Vec::new();
    rows(input, false, &mut VisitCap::default(), &mut output)?;
    let wire = std::str::from_utf8(&output)?;
    assert_eq!(wire.lines().count(), 2 * (2 + 8 * 10) + 1);
    assert!(wire.ends_with("verified 2\n"));
    assert!(!wire.contains("facts "));
    // The full synthetic replay has the same answer as the redacted replay.
    let mut expected = String::new();
    View::parse(input.lines().next().unwrap())?.compare(&mut VisitCap::default(), &mut expected)?;
    assert!(wire.lines().skip(1).take(81).eq(expected.lines()));
    let mut facts = Vec::new();
    rows(input, true, &mut VisitCap::default(), &mut facts)?;
    let facts = std::str::from_utf8(&facts)?;
    assert_eq!(facts.lines().count(), 3);
    for (case, labels) in wire
        .lines()
        .filter(|s| s.starts_with("case "))
        .zip(facts.lines())
    {
        assert!(case
            .split_whitespace()
            .skip(1)
            .take(4)
            .eq(labels.split_whitespace().skip(1).take(4)));
    }
    assert!(View::parse("0 53 710 710 730").is_err());
    assert!(View::parse("0 52 710 720 730").is_err());
    Ok(())
}

#[test]
fn empty_and_own_only_bids_are_neutral() -> ResultFile {
    let view = View::parse("0 53 710 720 730")?;
    let mut cfg = ordered::Config::candidate(view.scorer, false);
    cfg.inner = Some(cfg.outer);
    let mut evidence = Belief::ordered(cfg);
    let mut history = ordered_probe::history(&view.game)?;
    let opening = history.0.pop().unwrap();
    let mut bidder = Bidder::sample(
        view.asker,
        view.game.hands[view.asker as usize],
        opening.prefix,
        None,
        view.original,
        4,
    )?;
    for own in [false, true] {
        if own {
            evidence.ordered.as_mut().unwrap().history.0.push(opening);
        }
        let (r, probe) = capture(|| bidder.condition(&evidence));
        r?;
        assert_eq!(probe.events.0, 0);
        assert!(bidder.proposals().all(|(_, w)| w == 1.));
    }
    Ok(())
}
