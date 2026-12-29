//! Offline paired proposal banks for docs/ORDERED_AUCTION_VALIDATION.md.
//! Only the replay driver sees the deal seed. The scorer sees proposals.
use super::{
    baseline,
    game::{bid_id, Game, Phase, ACCEPT, DECLINE},
    mechanism::{self, Fixture},
    positions,
};
use crate::{
    auction, budget,
    ordered::{self, Action, Event, History, Proposal, Settings},
    AuctionState, ContractKind, Hand, PlayerId,
};
use rand::{rngs::StdRng, SeedableRng};
use std::fmt::Write;

pub(crate) fn id(action: Action) -> usize {
    match action {
        Action::Bid(bid) => bid_id(bid),
        Action::Accept => ACCEPT,
        Action::Decline => DECLINE,
    }
}

pub(super) fn history(g: &Game) -> Result<History, String> {
    let anonymous = g.declaration.map(|(kind, p, _)| (kind, p, None));
    let mut prefix =
        AuctionState::new(PlayerId(g.auction.dealer), g.auction.turned, &[], anonymous)?;
    let mut events = Vec::new();
    for &(actor, bid) in &g.bids {
        events.push(Event {
            prefix,
            actor,
            observed: Action::Bid(bid),
        });
        prefix.advance(actor, bid);
    }
    if g.phase == Phase::Play && g.spec.unwrap().kind == ContractKind::VraagAlone {
        events.push(Event {
            prefix,
            actor: prefix.primary.unwrap(),
            observed: Action::Accept,
        });
    }
    Ok(History(events))
}

// Non-cryptographic identity checks for synthetic fixtures only.
fn mix(hash: u64, x: u64) -> u64 {
    (hash ^ x).wrapping_mul(0x100000001b3)
}

fn view(history: &History, i: usize, hand: Hand) -> u64 {
    let first = history.0[0].prefix;
    let mut hash = [
        first.dealer,
        first.turned.index(),
        first.primary.unwrap_or(4),
        history.0[i].actor,
    ]
    .into_iter()
    .fold(hand.0, |h, n| mix(h, n.into()));
    for byte in first.bid.action.label().bytes() {
        hash = mix(hash, byte.into());
    }
    history.0[..i].iter().fold(hash, |h, e| {
        mix(mix(h, e.actor.into()), id(e.observed) as u64)
    })
}

#[derive(Clone, Copy, PartialEq)]
enum Scope {
    Outer,
    Inner,
    Fixed,
}

fn summarize(
    out: &mut String,
    arm: &str,
    deals: &[[Hand; 4]],
    known: &[Hand; 4],
    logs: &[f64],
) -> Vec<f64> {
    let shift = logs.iter().copied().fold(f64::NEG_INFINITY, f64::max);
    let weights: Vec<_> = logs.iter().map(|x| (x - shift).exp()).collect();
    let sum: f64 = weights.iter().sum();
    let squares: f64 = weights.iter().map(|x| x * x).sum();
    let finite = weights.iter().filter(|x| x.is_finite()).count();
    let zero = weights.iter().filter(|&&x| x == 0.).count();
    writeln!(
        out,
        "mass {arm} {shift} {sum} {squares} {} {} {finite} {zero}",
        1. / sum,
        sum * sum / squares
    )
    .unwrap();
    // Never print sampled holdings. Only aggregate remaining unknown cards.
    if deals.len() < 2 {
        return weights;
    }
    let mut owners = [[0.; 4]; 52];
    for (hands, &w) in deals.iter().zip(&weights) {
        for p in 0..4 {
            for card in Hand(hands[p].0 & !known[p].0).cards() {
                owners[card.index() as usize][p] += w / sum;
            }
        }
    }
    for (card, [a, b, c, d]) in owners.into_iter().enumerate() {
        if a + b + c + d > 0. {
            writeln!(out, "owner {arm} {card} {a} {b} {c} {d}").unwrap();
        }
    }
    weights
}

#[derive(Default)]
struct BankAudit {
    cap: ordered::VisitCap,
    keys: bool,
}

fn bank(
    g: &Game,
    scope: Scope,
    count: usize,
    bank_seed: u64,
    settings: Settings,
    matched: bool,
    audit: &mut BankAudit,
) -> Result<String, String> {
    settings.validate()?;
    if !(1..=4096).contains(&count)
        || (scope == Scope::Fixed && count != 1)
        || bank_seed == settings.seed
        || !matches!(g.phase, Phase::Auction | Phase::Alone | Phase::Play)
    {
        return Err("invalid size, streams or phase".into());
    }
    let observer = g.actor().unwrap();
    let history = history(g)?;
    // Match the native root rotation for the new matched forecasts.
    // Preserve absolute-seat tickets on the original archived banks.
    let origin = if matched && g.bidding() { observer } else { 0 };
    let local = |p: u8| (p + 4 - origin) % 4;
    let declaration = g.declaration.map(|(label, p, _)| (label, local(p), None));
    let reference: Vec<_> = history
        .0
        .iter()
        .filter_map(|e| match e.observed {
            Action::Bid(bid) if e.actor != observer => {
                Some((e.prefix.relative_to(origin), local(e.actor), bid))
            }
            _ => None,
        })
        .collect();
    let (known, sampler) = mechanism::proposals(g, observer)?;
    let mut out = String::new();
    let mut deals = Vec::new();
    let mut control = Vec::new();
    let mut candidate = Vec::new();
    let mut support = std::collections::HashSet::new();
    for i in 0..count {
        let offset = (i as u64).wrapping_mul(0x9e37_79b9_7f4a_7c15);
        let mut rng = StdRng::seed_from_u64(bank_seed.wrapping_add(offset));
        let hands = match scope {
            Scope::Outer => sampler.draw(&mut rng)?,
            Scope::Inner => g.sample(&mut rng)?.hands,
            Scope::Fixed => g.hands,
        };
        let proposal = Proposal {
            hands: &hands,
            played: &g.played,
            swap: g.exchange,
            observer,
            fixed_outer: scope == Scope::Fixed,
        };
        let (before, mid, a, b) = audit.cap.call(|| {
            let before = ordered::snapshot();
            let a = if g.bidding() && scope == Scope::Outer {
                let mut relative = hands;
                relative.rotate_left(origin as usize);
                auction::evidence_weight(
                    &reference,
                    &relative,
                    declaration,
                    settings.seed ^ offset,
                    false,
                )?
                .ln()
            } else {
                0.
            };
            let mid = ordered::snapshot();
            let mut event_work = mid;
            let b = history.log_weight(proposal, settings, |j, event, hand, menu, factor| {
                let why = if proposal.fixed_outer {
                    "fixed"
                } else if event.actor == observer {
                    "own"
                } else {
                    "include"
                };
                if audit.keys {
                    let actual = ordered::meter::take_key();
                    assert_eq!(actual.map(|(index, _)| index), hand.map(|_| j));
                    match actual {
                        Some((_, seed)) => writeln!(out, "key {i} {j} {seed}"),
                        None => writeln!(out, "key {i} {j} -"),
                    }
                    .unwrap();
                }
                let digest = hand.map_or(0, |h| view(&history, j, h));
                let now = ordered::snapshot();
                write!(
                    out,
                    "event {i} {j} {} {} {why} {digest:016x} {factor} {} {}",
                    event.actor,
                    id(event.observed),
                    now.0 - event_work.0,
                    now.1 - event_work.1
                )
                .unwrap();
                event_work = now;
                if menu.is_empty() {
                    if matches!(event.observed, Action::Bid(_)) {
                        for bid in event.prefix.legal_bids() {
                            write!(out, " {}", bid_id(bid)).unwrap();
                        }
                    } else {
                        write!(out, " {ACCEPT} {DECLINE}").unwrap();
                    }
                }
                for price in menu {
                    write!(
                        out,
                        " {}:{}:{}",
                        id(price.action),
                        price.points,
                        price.probability
                    )
                    .unwrap();
                }
                out.push('\n');
            })?;
            Ok((before, mid, a, b))
        })?;
        let key = hands.map(|h| h.0);
        let digest = if proposal.fixed_outer {
            0
        } else {
            key.into_iter().fold(0, mix)
        };
        support.insert(key);
        writeln!(
            out,
            "world {i} {digest:016x} {a} {b} {} {} {} {}",
            mid.0 - before.0,
            mid.1 - before.1,
            ordered::worlds() - mid.0,
            budget::last_tree_visits() - mid.1
        )
        .unwrap();
        deals.push(hands);
        control.push(a);
        candidate.push(b);
    }
    writeln!(out, "support {observer} {count} {}", support.len()).unwrap();
    let facts = if matched && scope == Scope::Outer && deals.len() >= 2 {
        deals
            .iter()
            .map(|h| mechanism::facts(g, h))
            .collect::<Result<Vec<_>, _>>()?
    } else {
        vec![]
    };
    for (arm, log) in [("A", control), ("U", vec![0.; count]), ("B", candidate)] {
        let weights = summarize(&mut out, arm, &deals, &known, &log);
        if !facts.is_empty() {
            mechanism::forecasts(&mut out, arm, observer, &facts, &weights);
        }
    }
    Ok(out)
}

#[test]
#[ignore = "explicit synthetic fixtures only, see docs/ORDERED_AUCTION_VALIDATION.md"]
fn ordered_bank() -> Result<(), Box<dyn std::error::Error>> {
    use std::{env, fs};
    ordered::meter::setup();
    let text = fs::read_to_string(env::var("WIEZEN_ORDERED_INPUT")?)?;
    let mut out = fs::File::create_new(env::var("WIEZEN_ORDERED_OUTPUT")?)?;
    let mut audit = BankAudit {
        cap: ordered::VisitCap::read()?,
        keys: match env::var("WIEZEN_EVENT_KEYS").as_deref() {
            Ok("1") => true,
            Err(env::VarError::NotPresent) => false,
            _ => return Err("expected WIEZEN_EVENT_KEYS=1 or unset".into()),
        },
    };
    ordered_rows(&text, &mut out, &mut audit)?;
    std::io::Write::flush(&mut out)?;
    ordered::meter::finish();
    audit.cap.finish();
    Ok(())
}

fn ordered_rows(
    text: &str,
    mut out: impl std::io::Write,
    audit: &mut BankAudit,
) -> Result<(), Box<dyn std::error::Error>> {
    for (index, line) in text.lines().enumerate() {
        ordered::meter::reset(index);
        let mut fields = line.split_whitespace();
        let mut next = || fields.next().ok_or("missing field");
        let token = next()?;
        let fixture = Fixture::parse(token)?;
        let seed = match fixture {
            Some(f) => f.base,
            None => token.parse::<u64>()?,
        };
        let prefix: Vec<usize> = match next()? {
            "-" => vec![],
            ids => ids.split(',').map(str::parse).collect::<Result<_, _>>()?,
        };
        let kind = next()?;
        let scope = match kind {
            "outer" => Some(Scope::Outer),
            "inner" => Some(Scope::Inner),
            "fixed" => Some(Scope::Fixed),
            "sweep" | "joined" | "paired" | "tricks" | "actor" | "volunteer" => None,
            _ => return Err("unknown scope".into()),
        };
        if scope.is_none() && (audit.cap.limit.is_some() || audit.keys) {
            return Err("bank audit requires outer, inner or fixed proposals".into());
        }
        let count = next()?.parse()?;
        let bank_seed = next()?.parse()?;
        let settings = Settings {
            seed: next()?.parse()?,
            worlds: next()?.parse()?,
            width: next()?.parse()?,
            scale: next()?.parse()?,
            mixture: next()?.parse()?,
            exponent: next()?.parse()?,
        };
        if seed == bank_seed || seed == settings.seed {
            return Err("unexpected fields or reused seed".into());
        }
        let game = if let Some(f) = fixture {
            if f.uses(bank_seed) || f.uses(settings.seed) {
                return Err("reused observer fixture seed".into());
            }
            if kind == "volunteer" {
                // A synthetic responder's own decision, never the asker's view.
                positions::replay_from(f.teacher()?, &prefix)?
            } else {
                f.replay(&prefix)?
            }
        } else {
            positions::replay(seed, &prefix)?
        };
        let volunteer = kind == "volunteer";
        if volunteer
            && (fixture.is_none() || game.phase != Phase::Auction || bank_seed == settings.seed)
        {
            return Err("expected matched volunteer and separate seeds".into());
        }
        writeln!(
            out,
            "case {index} {:?} {}",
            game.phase,
            positions::fingerprint(&game)
        )?;
        let result = if matches!(kind, "actor" | "volunteer") {
            settings.validate()?;
            if !game.bidding() || count != 1 {
                return Err("expected one pre-action bidding view".into());
            }
            let p = game.actor().unwrap();
            let mut h = history(&game)?;
            let observed = if volunteer {
                Action::Bid(
                    game.auction
                        .legal_bids()
                        .into_iter()
                        .find(|b| b.action == crate::BidAction::Meegaan)
                        .ok_or("no Meegaan opportunity")?,
                )
            } else if game.phase == Phase::Alone {
                Action::Accept
            } else {
                Action::Bid(game.auction.legal_bids()[0])
            };
            let i = h.0.len();
            h.0.push(Event {
                prefix: game.auction,
                actor: p,
                observed,
            });
            ordered::meter::begin(p);
            ordered::meter::set_actor();
            let menu = h.prices(i, game.hands[p as usize], settings)?;
            let mut body = String::new();
            for r in &menu {
                writeln!(
                    body,
                    "price {p} {} {} {}",
                    id(r.action),
                    r.points,
                    r.probability
                )?;
            }
            if volunteer {
                let join = menu
                    .iter()
                    .find(|r| r.action == observed)
                    .ok_or("missing join price")?;
                let other = menu
                    .iter()
                    .filter(|r| r.action != observed)
                    .map(|r| r.points)
                    .max_by(f64::total_cmp)
                    .ok_or("missing alternative")?;
                writeln!(
                    body,
                    "volunteer {p} {} {}",
                    join.probability,
                    join.points - other
                )?;
            }
            body
        } else if let Some(scope) = scope {
            bank(
                &game,
                scope,
                count,
                bank_seed,
                settings,
                fixture.is_some(),
                audit,
            )?
        } else {
            Sweep {
                joined: matches!(kind, "joined" | "tricks"),
                paired: matches!(kind, "paired" | "tricks"),
                draws: count,
                seed: bank_seed,
                outer: settings,
                arm: next()?,
                mode: next()?,
                effort: next()?.parse()?,
                inner_worlds: next()?.parse()?,
                inner_width: next()?.parse()?,
            }
            .run(&game)?
        };
        if fields.next().is_some() {
            return Err("unexpected fields".into());
        }
        out.write_all(result.as_bytes())?;
    }
    Ok(())
}

#[derive(Clone, Copy)]
struct Sweep<'a> {
    joined: bool,
    paired: bool,
    draws: usize,
    seed: u64,
    outer: Settings,
    arm: &'a str,
    mode: &'a str,
    effort: usize,
    inner_worlds: usize,
    inner_width: usize,
}

fn show(x: Option<f64>) -> String {
    x.map_or_else(|| "-".into(), |n| n.to_string())
}

impl Sweep<'_> {
    fn run(self, g: &Game) -> Result<String, String> {
        self.outer.validate()?;
        let legal = g.legal();
        let partnership = g.phase == Phase::Play
            && g.spec
                .is_some_and(|s| s.kind == ContractKind::VraagWithPartner);
        // The tricks report augments an unchanged paired card search.
        let histograms = self.paired && self.joined;
        if histograms && !partnership {
            return Err("expected joined card play for trick histograms".into());
        }
        // Both partners' first turns matter for role forecasts, even if
        // following suit leaves no choice. Never change bot execution.
        let forced_forecast =
            self.joined && self.mode != "select" && partnership && legal.len() == 1;
        if !(1..=4096).contains(&self.draws)
            || !(1..=budget::MAX_EFFORT).contains(&self.effort)
            || self.seed == self.outer.seed
            || (legal.len() < 2 && !forced_forecast)
            || !(g.bidding() || g.phase == Phase::Play)
            || !matches!(self.mode, "review" | "fixed" | "select")
        {
            return Err("unsupported sweep, effort, streams or position".into());
        }
        let fixed_outer = self.mode == "fixed";
        let inner = if (self.inner_worlds, self.inner_width) == (0, 0) {
            None
        } else {
            let inner = Settings {
                worlds: self.inner_worlds,
                width: self.inner_width,
                seed: self.outer.seed ^ 0x2fee_8749_d38d_86b4,
                ..self.outer
            };
            inner.validate()?;
            Some(inner)
        };
        let inference = match self.arm {
            "A" | "U" if inner.is_none() => None,
            "B" => Some(baseline::Inference::Probe(ordered::Config {
                outer: self.outer,
                inner,
                fixed_outer,
            })),
            _ => return Err("unknown arm or inner likelihood on a control".into()),
        };
        let mut work = baseline::Work {
            inference,
            uniform: self.arm == "U",
            fixed_outer,
            ..Default::default()
        };
        work.auction.adaptive = self.paired;
        let mut plan = budget::Plan::timed(std::time::Instant::now(), 1, self.seed);
        plan.fixed = self.draws;
        plan.review = self.mode != "select";
        let mut review = baseline::Review::default();
        let before = ordered::worlds();
        let (choice, trace) = ordered::collect(self.effort, || {
            if forced_forecast {
                baseline::play(g, g.actor().unwrap(), plan, &mut work, Some(&mut review))
            } else {
                baseline::select(
                    g,
                    plan,
                    &mut work,
                    (plan.review || self.paired).then_some(&mut review),
                )
            }
        });
        let choice = choice?;
        let mut out = String::new();
        let full = work.full + work.auction.full;
        let draws = work.draws + work.auction.draws;
        let confirm = work.auction.confirmations;
        if full as usize != trace.samples.len() || (draws + confirm) as usize != self.draws {
            return Err("incomplete sweep".into());
        }
        writeln!(
            out,
            "decision {} {} {} {choice} {} {} {draws} {confirm} {full} {} {}",
            self.arm,
            self.mode,
            g.actor().unwrap(),
            work.estimate.unwrap(),
            work.positive.unwrap(),
            work.grouped_cards,
            work.eliminated + work.auction.eliminated
        )
        .unwrap();
        writeln!(
            out,
            "work {} {} {} {}",
            budget::last_tree_visits(),
            ordered::worlds() - before,
            trace.card_draws,
            trace.exchange_draws
        )
        .unwrap();
        for (scope, cost) in [("outer", trace.outer), ("inner", trace.inner)] {
            writeln!(
                out,
                "cost {scope} {} {} {} {}",
                cost.calls, cost.events, cost.worlds, cost.visits
            )
            .unwrap();
        }
        for (stage, [join, alone, decline, displaced]) in trace.vraag.into_iter().enumerate() {
            if join + alone + decline + displaced > 0 {
                writeln!(out, "vraag {stage} {join} {alone} {decline} {displaced}").unwrap();
            }
        }
        let reps = if g.phase == Phase::Play {
            baseline::card_choices(g, false).representatives()
        } else {
            legal.clone()
        };
        let kept: Vec<_> = legal
            .iter()
            .zip(&reps)
            .filter_map(|(&a, &r)| (a == r).then_some(a))
            .collect();
        if self.paired {
            for &a in &legal {
                let i = review
                    .actions
                    .iter()
                    .position(|r| r.0 == a)
                    .ok_or("missing paired action")?;
                let gap = review.gaps[i];
                writeln!(
                    out,
                    "paired {a} {} {} {} {} {}",
                    gap.stage,
                    gap.samples,
                    show(gap.points),
                    show(gap.se),
                    u8::from(gap.contender)
                )
                .unwrap();
            }
        }
        if self.joined {
            joined_rows(&mut out, g, &kept, &trace.samples, histograms);
        }
        let mut totals = vec![[crate::OnlineStats::default(); 2]; legal.len()];
        let mut standing = totals.clone();
        for row in trace.samples {
            let stage = usize::from(row.confirm);
            totals[row.index][stage].add(row.points, row.points > 0., row.weight);
            if row.stands {
                standing[row.index][stage].add(row.points, row.points > 0., row.weight);
            }
            if g.phase == Phase::Alone {
                totals[1][stage].add(0., false, row.weight);
            }
        }
        let mut means = Vec::new();
        for (&action, &rep) in legal.iter().zip(&reps) {
            let i = kept.iter().position(|&a| a == rep).unwrap();

            for (stage, st) in totals[i].iter().enumerate() {
                if st.n == 0 {
                    continue;
                }
                let played = standing[i][stage];
                let branch = if g.bidding() {
                    format!(
                        "{} {} {} {} {}",
                        played.n,
                        played.sum_w,
                        played.sum_w2,
                        played.wins_w,
                        played.sum_w * played.mean()
                    )
                } else {
                    "- - - - -".into()
                };
                writeln!(
                    out,
                    "action {action} {rep} {stage} {} {} {} {branch} {} {} {}",
                    st.n,
                    st.sum_w,
                    st.sum_w2,
                    st.wins_w,
                    st.mean() * st.sum_w,
                    st.effective_n()
                )
                .unwrap();
                if plan.review {
                    let (_, ev, n, positive) = review
                        .actions
                        .iter()
                        .find(|r| r.0 == action)
                        .ok_or("missing action")?;
                    means.push(*ev);
                    if *n != st.n as usize
                        || (ev - st.mean()).abs() > 1e-8
                        || *positive != st.wins_w / st.sum_w
                    {
                        return Err("action statistics mismatch".into());
                    }
                }
            }
        }
        if plan.review {
            if means.len() != legal.len() {
                return Err("incomplete action estimates".into());
            }
            for action in &legal {
                let i = review.actions.iter().position(|r| r.0 == *action).unwrap();
                let se = review.gaps[i].se;
                writeln!(out, "gap_se {action} {}", show(se)).unwrap();
            }
        }
        Ok(out)
    }
}

fn settings() -> Settings {
    Settings {
        worlds: 2,
        width: 1,
        scale: 2.,
        mixture: 0.05,
        exponent: 0.5,
        seed: 903,
    }
}

fn table(ids: &[usize]) -> Game {
    let mut g = (0..100)
        .map(|s| Game::deal_at(s, Some(3)))
        .find(|g| g.declaration.is_none())
        .unwrap();
    for &a in ids {
        g.step(a).unwrap();
    }
    g
}

fn proposal(g: &Game, observer: u8) -> Proposal<'_> {
    Proposal {
        hands: &g.hands,
        played: &g.played,
        swap: g.exchange,
        observer,
        fixed_outer: false,
    }
}

#[test]
fn same_legal_prefix_preserves_the_menu_across_suffixes_and_hidden_redraws() {
    // All four bids before seat 0 rejoins remain public, including its pass.
    let g = table(&[52, 53, 52, 52, 54]);
    let h = history(&g).unwrap();
    assert_eq!(h.0.len(), 5);
    let inspect = |game: &Game, observer| {
        let mut rows = Vec::new();
        let log = history(game)
            .unwrap()
            .log_weight(
                proposal(game, observer),
                settings(),
                |i, e, hand, menu, factor| {
                    assert_eq!(hand.is_none(), e.actor == observer);
                    if e.actor == observer {
                        assert!(menu.is_empty());
                        assert_eq!(factor, 0.);
                    } else {
                        assert_eq!(e.prefix.next_bidder(), Some(e.actor));
                        assert!(
                            (menu.iter().map(|p| p.probability).sum::<f64>() - 1.).abs() < 1e-12
                        );
                        assert!(menu
                            .iter()
                            .all(|p| p.probability > 0. && p.points.is_finite()));
                        let observed = menu.iter().find(|p| p.action == e.observed).unwrap();
                        assert_eq!(observed.probability.ln(), factor);
                        rows.push((i, menu.to_vec()));
                    }
                },
            )
            .unwrap();
        (log, rows)
    };
    let (_, rows) = inspect(&g, 0);
    assert_eq!(rows.iter().map(|x| x.0).collect::<Vec<_>>(), [1, 2, 3]);
    let (_, earlier) = inspect(&table(&[52, 53]), 3);
    let (_, later) = inspect(&g, 3);
    assert_eq!(&later[..2], &earlier);
    let other = g.sample(&mut StdRng::seed_from_u64(731)).unwrap();
    assert_ne!(other.hands, g.hands);
    assert_eq!(inspect(&other, 3).1[0], later[0]);
    assert_eq!(inspect(&other, 3).1[3], later[3]);
}

#[test]
fn displaced_bids_and_reopened_joins_reweight_the_same_proposals() {
    for (left, right) in [
        (vec![72, 64, 52, 52, 52], vec![52, 64, 52, 52, 52]),
        (vec![53, 54, 52, 52], vec![52, 53, 52, 52, 54]),
    ] {
        let mut a = table(&left);
        let mut b = table(&right);
        for _ in 0..2 {
            let action = a.legal()[0];
            a.step(action).unwrap();
            b.step(action).unwrap();
        }
        assert_eq!(a.actor(), b.actor());
        assert_eq!(a.hands, b.hands);
        assert_eq!(a.public, b.public);
        assert_eq!(a.voids, b.voids);
        let run = |game| {
            bank(
                game,
                Scope::Outer,
                4,
                311,
                settings(),
                false,
                &mut BankAudit::default(),
            )
            .unwrap()
        };
        let worlds = |s: &str| {
            s.lines()
                .filter(|l| l.starts_with("world "))
                .map(|l| {
                    let cols: Vec<_> = l.split_whitespace().collect();
                    (cols[2].to_owned(), cols[4].parse::<f64>().unwrap())
                })
                .collect::<Vec<_>>()
        };
        let x = worlds(&run(&a));
        let y = worlds(&run(&b));
        assert!(x.iter().zip(&y).all(|(p, q)| p.0 == q.0));
        assert!((1..4).any(|i| (x[i].1 - x[0].1) - (y[i].1 - y[0].1) != 0.));
    }
}

#[test]
fn unjoined_acceptance_follows_passes_and_fixed_bypasses_only_outer_evidence() {
    let g = table(&[53, 52, 52, 52, ACCEPT]);
    let h = history(&g).unwrap();
    assert_eq!(h.0[4].observed, Action::Accept);
    let mut actual = proposal(&g, 1);
    actual.fixed_outer = true;
    let before = ordered::worlds();
    assert_eq!(
        h.log_weight(actual, settings(), |_, _, hand, menu, _| {
            assert!(hand.is_none() && menu.is_empty());
        })
        .unwrap(),
        0.
    );
    assert_eq!(ordered::worlds(), before);
    actual.fixed_outer = false;
    let mut acceptance = false;
    let log = h
        .log_weight(actual, settings(), |i, _, _, menu, _| {
            if i == 4 {
                assert_eq!(menu[0].action, Action::Accept);
                assert_eq!(menu[1].action, Action::Decline);
                assert_eq!(menu[1].points, 0.);
                acceptance = true;
            }
        })
        .unwrap();
    assert!(acceptance && log < 0. && ordered::worlds() > before);
    let neutral = Settings {
        mixture: 1.,
        ..settings()
    };
    let run = |game: &Game| {
        h.log_weight(proposal(game, 0), neutral, |_, _, _, _, _| {})
            .unwrap()
    };
    assert_eq!(
        run(&g),
        run(&g.sample(&mut StdRng::seed_from_u64(44)).unwrap())
    );
    assert_eq!(
        History::default()
            .log_weight(actual, settings(), |_, _, _, _, _| unreachable!())
            .unwrap(),
        0.
    );
}

#[test]
fn reconstructed_bidding_hands_survive_play_and_exchange() {
    for scenario in ["swapped", "refused", "open", "troel", "troela", "void"] {
        let (seed, prefix) = (0..4096)
            .find_map(|s| positions::generate(s, scenario).unwrap().map(|v| (s, v.0)))
            .unwrap();
        let g = positions::replay(seed, &prefix).unwrap();
        let original = proposal(&g, g.actor().unwrap()).original().unwrap();
        assert_eq!(original, Game::deal(seed).hands);
        assert_eq!(
            mechanism::facts(&g, &g.hands).unwrap(),
            mechanism::facts(&Game::deal(seed), &original).unwrap()
        );
        let run = |scope| {
            bank(
                &g,
                scope,
                2,
                918,
                settings(),
                false,
                &mut BankAudit::default(),
            )
            .unwrap()
        };
        let o = run(Scope::Outer);
        assert_eq!(o, run(Scope::Outer));
        assert!(!o.contains("NaN"));
        assert!(!run(Scope::Inner).contains("NaN"));
    }
}

fn sweep() -> Sweep<'static> {
    Sweep {
        joined: false,
        paired: false,
        draws: 2,
        seed: 501,
        outer: settings(),
        arm: "B",
        mode: "review",
        effort: 2,
        inner_worlds: 1,
        inner_width: 1,
    }
}

#[test]
fn constant_prices_match_unit_decisions_aliases_and_paired_errors() {
    for ids in [vec![74, 52], vec![53, 52, 52, 52], vec![74, 52, 52, 52]] {
        let g = positions::replay(0, &ids).unwrap();
        let b = Sweep {
            outer: Settings {
                mixture: 1.,
                ..settings()
            },
            ..sweep()
        };
        let u = Sweep {
            arm: "U",
            inner_worlds: 0,
            inner_width: 0,
            ..b
        };
        let decision = |s: Sweep| {
            s.run(&g)
                .unwrap()
                .lines()
                .filter(|l| !l.starts_with("cost ") && !l.starts_with("work "))
                .collect::<Vec<_>>()
                .join("\n")
                .replace("decision B", "decision U")
        };
        assert_eq!(decision(b), decision(u));
    }
    let g = positions::replay(15, &[79, 30]).unwrap();
    let result = sweep().run(&g).unwrap();
    assert!(result.contains("action 34 33 0 2 "));
    assert!(result.contains("gap_se 34 0\n"));
}

#[test]
fn fixed_skips_outer_pricing_but_replies_still_price_the_public_history() {
    for ids in [vec![74, 52], vec![74, 52, 52, 52]] {
        let g = positions::replay(0, &ids).unwrap();
        let fixed = Sweep {
            mode: "fixed",
            ..sweep()
        };
        let report = fixed.run(&g).unwrap();
        assert_eq!(report, fixed.run(&g).unwrap());
        assert!(report.contains("cost outer 2 0 0 0\n"));
        assert!(!report.contains("cost inner 0 "));
        let review = sweep().run(&g).unwrap();
        assert!(review.contains(if g.bidding() {
            "cost outer 2 4 "
        } else {
            "cost outer 2 6 "
        }));
        let only = Sweep {
            inner_worlds: 0,
            inner_width: 0,
            ..sweep()
        }
        .run(&g)
        .unwrap();
        assert!(only.contains("cost inner 0 0 0 0"));
    }
}

#[test]
fn outer_only_keeps_search_stream_and_reconciles_confirmation() {
    let g = positions::replay(0, &[53]).unwrap();
    let b = Sweep {
        mode: "select",
        draws: 10,
        inner_worlds: 0,
        inner_width: 0,
        ..sweep()
    };
    let u = Sweep { arm: "U", ..b };
    // With no earlier actions B has no events at the root and must
    // preserve every payment, work count and shortlist.
    let opening = Game::deal(0);
    let ub = u.run(&opening).unwrap();
    let bb = b.run(&opening).unwrap();
    assert_eq!(
        bb.replace("decision B", "decision U")
            .replace("cost outer 10", "cost outer 0"),
        ub
    );
    let detail = b.run(&g).unwrap();
    let actions: Vec<_> = detail
        .lines()
        .filter(|l| l.starts_with("action "))
        .collect();
    assert_eq!(actions.len(), g.legal().len() + 4);
    assert!(detail.contains("action 52 52 1 2 "));
    assert!(detail.contains("cost outer 10 10 "));
    assert!(!detail.contains("gap_se"));
}

#[test]
fn cancellation_between_events_aborts_the_whole_price() {
    let g = table(&[53, 54, 52, 52]);
    let h = history(&g).unwrap();
    let signal = budget::SearchCancelToken::default();
    let mut plan = budget::Plan::timed(std::time::Instant::now(), 1, 777);
    plan.fixed = 1;
    plan.cancel = Some(&signal);
    let mut events = 0;
    let interrupted = plan.budget().run(|| {
        h.log_weight(proposal(&g, 3), settings(), |_, _, _, _, _| {
            events += 1;
            signal.cancel();
        })
    });
    assert_eq!(interrupted.unwrap_err(), "search cancelled");
    assert_eq!(events, 1);
    budget::check_time().unwrap();
}

/// Forecasts use public absolute seat IDs. Only auction searches have
/// rotated their root to seat zero. Card totals include completed tricks.
fn joined_rows(
    out: &mut String,
    g: &Game,
    kept: &[usize],
    samples: &[ordered::Sample],
    histograms: bool,
) {
    #[derive(Default)]
    struct Totals {
        n: usize,
        w: f64,
        w2: f64,
        tricks: [f64; 4],
        roles: [[f64; 14]; 2],
    }
    let actor = g.actor().unwrap();
    let seat = |p: u8| if g.bidding() { (actor + p) % 4 } else { p };
    let mut groups = std::collections::BTreeMap::new();
    for row in samples {
        let Some(play) = row.joined else { continue };
        let key = (
            kept[row.index],
            u8::from(row.confirm),
            seat(play.asker),
            seat(play.joiner),
            row.stands,
        );
        let t = groups.entry(key).or_insert_with(Totals::default);
        if histograms {
            for (bins, role) in t.roles.iter_mut().zip([play.asker, play.joiner]) {
                bins[play.won[role as usize] as usize] += row.weight;
            }
        }
        t.n += 1;
        t.w += row.weight;
        t.w2 += row.weight * row.weight;
        for (p, n) in play.won.iter().enumerate() {
            t.tricks[seat(p as u8) as usize] += f64::from(*n) * row.weight;
        }
    }
    for ((id, stage, asker, joiner, stands), t) in groups {
        let standing = if !g.bidding() {
            "-"
        } else if stands {
            "1"
        } else {
            "0"
        };
        let [a, b, c, d] = t.tricks;
        writeln!(
            out,
            "joined {id} {stage} {actor} {asker} {joiner} {standing} {} {} {} {a} {b} {c} {d}",
            t.n, t.w, t.w2
        )
        .unwrap();
        if histograms {
            for (bins, role) in t.roles.iter().zip([asker, joiner]) {
                write!(out, "tricks {id} {stage} {role}").unwrap();
                for mass in bins {
                    write!(out, " {mass}").unwrap();
                }
                out.push('\n');
            }
        }
    }
}

/// Keep synthetic truth outside the predictor and its output file.
fn settled(token: &str, ids: &[usize]) -> Result<String, String> {
    let mut g = match Fixture::parse(token)? {
        Some(f) => f.teacher()?,
        None => Game::deal(token.parse().map_err(|_| "invalid deal seed")?),
    };
    for &id in ids {
        g.step(id)?;
    }
    if g.phase != Phase::Done {
        return Err("unfinished synthetic replay".into());
    }
    if let Some(play) = g
        .spec
        .and_then(|spec| ordered::Joined::from_play(spec, g.won))
    {
        let [a, b, c, d] = play.won;
        Ok(format!(
            "joined {} {} {a} {b} {c} {d}",
            play.asker, play.joiner
        ))
    } else {
        Ok("other".into())
    }
}

#[test]
#[ignore = "completed synthetic trajectories only, separate from forecasts"]
fn joined_settlement() -> Result<(), Box<dyn std::error::Error>> {
    use std::{env, fs, io::Write};
    let text = fs::read_to_string(env::var("WIEZEN_SETTLED_INPUT")?)?;
    let mut out = fs::File::create_new(env::var("WIEZEN_SETTLED_OUTPUT")?)?;
    for (index, line) in text.lines().enumerate() {
        let (seed, path) = line.split_once(' ').ok_or("missing replay")?;
        let ids: Vec<usize> = path.split(',').map(str::parse).collect::<Result<_, _>>()?;
        writeln!(out, "actual {index} {}", settled(seed, &ids)?)?;
    }
    Ok(())
}

#[test]
fn joined_forecast_keeps_losses_and_table_seats_without_changing_search() {
    let config = Sweep {
        arm: "U",
        mode: "fixed",
        draws: 2,
        inner_worlds: 0,
        inner_width: 0,
        ..sweep()
    };
    let run = |config: Sweep, g: &Game| {
        let original = config.run(g).unwrap();
        let report = Sweep {
            joined: true,
            ..config
        }
        .run(g)
        .unwrap();
        let stripped = report
            .lines()
            .filter(|l| !l.starts_with("joined "))
            .collect::<Vec<_>>()
            .join("\n");
        assert_eq!(stripped, original.trim_end());
        report
    };
    // Relative root seat zero must be converted back to the joining seat.
    let joining = positions::replay(0, &[53]).unwrap();
    let offer = run(
        Sweep {
            mode: "review",
            draws: 3,
            effort: 4,
            ..config
        },
        &joining,
    );
    // All three stood, one made. Losing continuations also contribute.
    assert!(offer.contains("action 54 54 0 3 3 3 3 3 3 1 "));
    assert!(offer.contains("joined 54 0 1 0 1 1 3 3 3 "));
    let mut ids = vec![53, 54, 52, 52];
    let mut g = positions::replay(0, &ids).unwrap();
    let mut checked = false;
    while g.phase == Phase::Play {
        if !checked
            && g.records.len() > 36
            && g.records.len() % 4 != 0
            && g.legal().len() > 1
            && g.actor() != Some(0)
        {
            let rows = run(config, &g);
            let mut n = 0;
            for line in rows.lines().filter(|l| l.starts_with("joined ")) {
                let fields: Vec<_> = line.split_whitespace().collect();
                assert_eq!(fields[3], g.actor().unwrap().to_string());
                assert_eq!(&fields[4..10], ["0", "1", "-", "2", "2", "2"]);
                let sums: Vec<f64> = fields[10..].iter().map(|x| x.parse().unwrap()).collect();
                assert_eq!(sums.iter().sum::<f64>(), 26.);
                for (p, won) in g.won.iter().enumerate() {
                    assert!(sums[p] >= 2. * f64::from(*won));
                }
                n += 1;
            }
            assert_eq!(n, baseline::card_choices(&g, false).kept.len() as usize);
            checked = true;
        }
        if g.records.len() == 51 {
            assert!(config.run(&g).is_err());
            let forecast = Sweep {
                joined: true,
                ..config
            }
            .run(&g)
            .unwrap();
            assert!(forecast.contains("joined "));
            assert!(forecast.contains("work 0 0 0 0"));
            assert!(Sweep {
                joined: true,
                mode: "select",
                ..config
            }
            .run(&g)
            .is_err());
        }
        let a = g.legal()[0];
        ids.push(a);
        g.step(a).unwrap();
    }
    assert!(checked);
    let [a, b, c, d] = g.won;
    assert_eq!(
        settled("0", &ids).unwrap(),
        format!("joined 0 1 {a} {b} {c} {d}")
    );
    assert!(settled("0", &ids[..ids.len() - 1]).is_err());
    assert_eq!(settled("0", &[52; 4]).unwrap(), "other");
    assert!(!run(config, &positions::replay(0, &[53, 52, 52, 52]).unwrap()).contains("joined "));
}

#[test]
fn paired_probe_reproduces_named_policies_and_duel_mode() {
    use super::player::Policy;
    let seed = 501;
    for (deal, prefix) in [
        (0, &[53][..]),
        (0, &[53, 54, 52, 52]),
        (0, &[53, 52, 52, 52]),
        (15, &[79, 30]),
    ] {
        let g = positions::replay(deal, prefix).unwrap();
        for (arm, name, mode) in [("A", "rust_a", 0), ("B", "ordered", 9)] {
            let config = Sweep {
                paired: true,
                draws: 16,
                seed,
                outer: ordered::Config::candidate(seed, false).outer,
                arm,
                mode: "select",
                effort: 4,
                inner_worlds: 0,
                inner_width: 0,
                ..sweep()
            };
            let report = config.run(&g).unwrap();
            let lines = |kind: &str| report.lines().filter(|l| l.starts_with(kind)).count();
            assert_eq!(lines("paired "), g.legal().len());
            let mut work = Policy::named(name).unwrap().work();
            let duel = Policy::duel(mode, None).unwrap().work();
            assert!(work.auction.adaptive && duel.auction.adaptive);
            assert_eq!(
                matches!(duel.inference, Some(baseline::Inference::Ordered)),
                arm == "B"
            );
            let mut plan = budget::Plan::timed(std::time::Instant::now(), 1, seed);
            plan.fixed = config.draws;
            let mut review = baseline::Review::default();
            let action = baseline::select(&g, plan, &mut work, Some(&mut review)).unwrap();
            assert!(report.starts_with(&format!(
                "decision {arm} select {} {action} {} {} {} {} {} ",
                g.actor().unwrap(),
                work.estimate.unwrap(),
                work.positive.unwrap(),
                work.draws + work.auction.draws,
                work.auction.confirmations,
                work.full + work.auction.full
            )));
            assert!(report.contains(&format!("\nwork {} ", budget::last_tree_visits())));
            for ((a, _, _, _), gap) in review.actions.iter().zip(review.gaps) {
                assert!(report.contains(&format!(
                    "paired {a} {} {} {} {} {}\n",
                    gap.stage,
                    gap.samples,
                    show(gap.points),
                    show(gap.se),
                    u8::from(gap.contender)
                )));
            }
        }
    }
}

#[test]
fn ordered_raise_and_reopened_auction_use_the_original_menu() {
    // Match a lower suit with the turned one after two opening passes,
    // a Vraag and a join. Keep each decision even when it is superseded.
    let mut g = table(&[52, 52, 53, 52, 54, 55]);
    let turned = g.auction.turned.suit as usize;
    let lower = 60 + (turned + 1) % 4;
    for id in [lower, 60 + turned, 52, 52, 52] {
        g.step(id).unwrap();
    }
    let h = history(&g).unwrap();
    let mut rows = Vec::new();
    h.log_weight(proposal(&g, 0), settings(), |i, e, hand, menu, _| {
        if e.actor == 0 {
            assert!(hand.is_none());
            return;
        }
        let expected: Vec<_> = e.prefix.legal_bids().into_iter().map(bid_id).collect();
        let actual: Vec<_> = menu.iter().map(|p| id(p.action)).collect();
        assert_eq!(actual, expected);
        rows.push((i, id(e.observed)));
        if i == 7 {
            assert!(!actual.contains(&lower));
            assert!(actual.contains(&(60 + turned)));
        }
    })
    .unwrap();
    assert_eq!(
        rows,
        [
            (1, 52),
            (2, 53),
            (3, 52),
            (5, 55),
            (6, lower),
            (7, 60 + turned),
            (9, 52),
            (10, 52)
        ]
    );
}

#[test]
fn ordered_public_reveal_does_not_change_earlier_likelihoods() {
    let start = (0..4096)
        .map(Game::deal)
        .find(|g| g.declaration.is_some())
        .unwrap();
    let mut g = start.clone();
    for _ in 0..4 {
        g.step(52).unwrap();
    }
    assert!(g.declaration.unwrap().2.is_some());
    let before = |game: &Game| {
        let mut out = Vec::new();
        history(game)
            .unwrap()
            .log_weight(proposal(game, 1), settings(), |i, _, _, menu, log| {
                out.push((i, menu.to_vec(), log));
            })
            .unwrap();
        out
    };
    let revealed = before(&g);
    let mut prefix = start;
    for n in 1..=3 {
        prefix.step(52).unwrap();
        assert_eq!(before(&prefix), revealed[..n]);
    }
}

#[test]
fn ordered_prices_do_not_depend_on_the_absolute_seat_numbers() {
    // Relabel the same physical proposal, including its original observer.
    // Redrawing opponents after relabeling would test the outer sampler too.
    for (declared, actions) in [
        (false, &[52, 53][..]),
        (false, &[53, 54, 55]),
        (false, &[52, 53, 52, 52, 54]),
        (false, &[52, 53, 52, 52, 52, ACCEPT]),
        (false, &[72, 64, 52, 52, 52]),
        (true, &[52, 52, 52, 52]),
        (true, &[73, 52, 52, 52]),
    ] {
        let start = (0..4096)
            .map(|s| Game::deal_at(s, Some(3)))
            .find(|g| g.declaration.is_some() == declared)
            .unwrap();
        let inspect = |rotation: usize, seed| {
            let mut hands = start.hands;
            hands.rotate_right(rotation);
            let mut g = Game::start(
                hands,
                (start.auction.dealer + rotation as u8) % 4,
                start.auction.turned,
            );
            for &a in actions {
                g.step(a).unwrap();
            }
            let mut events = Vec::new();
            let before = budget::last_tree_visits();
            let weight = history(&g)
                .unwrap()
                .log_weight(
                    proposal(&g, g.actor().unwrap()),
                    ordered::Config::candidate(seed, false).outer,
                    |_, event, _, menu, log| {
                        events.push((event.observed, menu.to_vec(), log.to_bits()));
                    },
                )
                .unwrap();
            (
                events,
                weight.to_bits(),
                budget::last_tree_visits() - before,
            )
        };
        for seed in [1731, 1732] {
            let expected = inspect(0, seed);
            assert!(expected.2 > 0);
            for rotation in 1..4 {
                assert_eq!(inspect(rotation, seed), expected);
            }
        }
    }
}

#[test]
#[ignore = "fixed private draw audit, no clock"]
fn private_profile() {
    use crate::sampling::private_audit;
    for (i, scenario) in [
        "opening",
        "declaration",
        "troel",
        "troela",
        "alone",
        "swapped",
        "refused",
        "open",
        "void",
        "ordinary_play",
    ]
    .into_iter()
    .enumerate()
    {
        let base = (0xdc30u64 << 48) + (i as u64) * 65536;
        let (deal, ids) = (base..base + 16384)
            .find_map(|s| {
                let v = positions::generate(s, scenario).unwrap()?;
                (v.2.len() > 1).then_some((s, v.0))
            })
            .unwrap();
        let g = positions::replay(deal, &ids).unwrap();
        for arm in ["A", "B"] {
            let seed = (0xdc31u64 << 48) + i as u64;
            let config = Sweep {
                paired: true,
                mode: "select",
                arm,
                draws: 4,
                effort: 4,
                seed,
                outer: ordered::Config::candidate(seed, false).outer,
                inner_width: 0,
                inner_worlds: 0,
                joined: false,
            };
            let label = format!("{scenario}_{arm}");
            println!("case {label} {deal} {ids:?} {}", positions::fingerprint(&g));
            let report = private_audit::run(&label, || config.run(&g).unwrap());
            print!("{report}");
        }
    }
}

#[test]
fn meter_shared_repeated_public_prefixes() {
    use ordered::meter;
    let mut raised = table(&[52, 52, 53, 52, 54, 55]);
    let suit = raised.auction.turned.suit as usize;
    for a in [60 + (suit + 1) % 4, 60 + suit, 52, 52, 52] {
        raised.step(a).unwrap();
    }
    for g in [
        raised,
        table(&[53, 54, 52, 52]),
        table(&[72, 64, 52, 52, 52]),
        table(&[53, 52, 52, 52, 80]),
        table(&[78, 52, 52, 52]),
        table(&[79]),
    ] {
        let h = history(&g).unwrap();
        for observer in 0..4 {
            for w in [4, 16, 32, 33] {
                let settings = Settings {
                    worlds: w,
                    ..ordered::Config::candidate((0xdb53u64 << 48) + w as u64, false).outer
                };
                let run = |flag| {
                    meter::toggle(flag);
                    let mut log = Vec::new();
                    budget::reset_visits();
                    let total = h
                        .log_weight(proposal(&g, observer), settings, |i, e, hand, menu, f| {
                            assert_eq!(hand.is_none(), e.actor == observer);
                            log.push((i, menu.to_vec(), f));
                        })
                        .unwrap();

                    (
                        (total, log, meter::digest_and_clear()),
                        budget::last_tree_visits(),
                    )
                };
                let base = run(0);
                for flag in 1..=3 {
                    let test = run(flag);
                    assert_eq!(test.0, base.0);
                    assert!(test.1 <= base.1);
                }
            }
        }
    }
}

#[test]
fn compulsory_declarations_and_own_actions_add_no_event_weight() {
    let declared = (0..256)
        .map(Game::deal)
        .find(|g| g.declaration.is_some())
        .unwrap();
    let own = table(&[53]);
    for (g, seat) in [(&declared, declared.actor().unwrap()), (&own, 0)] {
        let history = history(g).unwrap();
        let before = ordered::snapshot();
        for exponent in [0.5, 1.] {
            let log = history
                .log_weight(
                    proposal(g, seat),
                    Settings {
                        exponent,
                        ..settings()
                    },
                    |_, e, hand, menu, factor| {
                        assert_eq!(e.actor, seat);
                        assert!(hand.is_none() && menu.is_empty());
                        assert_eq!(factor, 0.);
                        assert!(ordered::meter::take_key().is_none());
                    },
                )
                .unwrap();
            assert_eq!(log, 0.);
        }
        assert_eq!(ordered::snapshot(), before);
    }
}

#[test]
fn bank_audit_preserves_fixed_and_single_event_identities() {
    for request in [
        "0@5@171 - outer 2",
        "0@6@171 53 outer 2",
        "0@4@171 52,52 fixed 1",
    ] {
        let run = |exponent| {
            let mut out = Vec::new();
            let mut audit = BankAudit {
                keys: true,
                ..Default::default()
            };
            ordered_rows(
                &format!("{request} 501 601 4 2 2 0.05 {exponent}"),
                &mut out,
                &mut audit,
            )
            .unwrap();
            String::from_utf8(out).unwrap()
        };
        let first = run(0.5);
        assert_eq!(first, run(1.));
        if request.contains("fixed") {
            assert!(first.contains("key 0 0 -\n") && first.contains("key 0 1 -\n"));
            assert!(!first.contains("forecast ") && !first.contains("owner "));
        } else if request.contains(" 53 ") {
            assert!(first.contains("key 0 0 14290846233930340648\n"));
        } else {
            assert!(!first.contains("key "));
        }
    }
}

#[test]
fn paired_banks_preserve_absolute_keys_and_charge_both_prices() {
    let run = |exponent: f64, limit, keys| {
        let input = format!("0@5@171 52,53,52,52 outer 2 501 601 4 2 2 0.05 {exponent}");
        let mut audit = BankAudit {
            cap: ordered::VisitCap { limit, used: 0 },
            keys,
        };
        let mut out = Vec::new();
        ordered::meter::toggle(0);
        let result = ordered_rows(&input, &mut out, &mut audit);
        let tickets = ordered::meter::digest_and_clear();
        result.map(|()| (String::from_utf8(out).unwrap(), tickets, audit.cap.used))
    };
    let (a, tickets, _) = run(0.5, None, true).unwrap();
    let mut visits = 0;
    for line in a.lines().filter(|l| l.starts_with("world ")) {
        let cells: Vec<_> = line.split_whitespace().collect();
        for i in [6, 8] {
            let n = cells[i].parse::<u64>().unwrap();
            assert!(n > 0);
            visits += n;
        }
    }
    assert!(visits > 1 && tickets != 0);
    let (b, paired, used) = run(1., Some(visits), true).unwrap();
    assert_eq!((paired, used), (tickets, visits));
    let raw = |s: &str| {
        s.lines()
            .filter(|l| l.starts_with("key ") || l.starts_with("event "))
            .collect::<Vec<_>>()
            .join("\n")
    };
    assert_eq!(raw(&a), raw(&b));
    for i in 0..2 {
        for (j, seed) in [
            "-",
            "6369270020566934845",
            "18031774770335408386",
            "2086615523901762839",
        ]
        .iter()
        .enumerate()
        {
            assert!(a.contains(&format!("key {i} {j} {seed}\nevent {i} {j} ")));
        }
    }
    let (plain, _, _) = run(0.5, Some(visits), false).unwrap();
    assert_eq!(
        plain.trim_end(),
        a.lines()
            .filter(|l| !l.starts_with("key "))
            .collect::<Vec<_>>()
            .join("\n")
    );
    let error = run(1., Some(visits - 1), true).unwrap_err();
    assert_eq!(error.to_string(), "visit cap exceeded by 1");
}

#[test]
fn matched_forecasts_ignore_hidden_labels_and_keep_full_support() {
    let replay = |suffix: &str| {
        Fixture::parse(&format!("0@4@171{suffix}"))
            .unwrap()
            .unwrap()
            .replay(&[52, 52])
            .unwrap()
    };
    let g = replay("");
    let other = replay("@199");
    assert_ne!(g.hands, other.hands);
    let forecast = |g: &Game| {
        bank(
            g,
            Scope::Outer,
            3,
            918,
            settings(),
            true,
            &mut BankAudit::default(),
        )
        .unwrap()
    };
    let data = forecast(&g);
    assert_eq!(data, forecast(&other));
    let mut count = 0;
    for line in data.lines().filter(|l| l.starts_with("forecast ")) {
        count += 1;
        let cells: Vec<_> = line.split_whitespace().collect();
        assert_ne!(cells[2], g.actor().unwrap().to_string());
        assert_eq!(cells.len(), 4 + if cells[3] == "T" { 14 } else { 38 });
        let mass: f64 = cells[4..]
            .iter()
            .map(|s| s.split_once(':').unwrap().1.parse::<f64>().unwrap())
            .sum();
        assert!((mass - 1.).abs() < 1e-12);
    }
    assert_eq!(count, 18);
}

#[test]
fn meter_retains_ordinary_actor_and_matched_outputs() {
    let run = |fixture: &str, flag| {
        ordered::meter::toggle(flag);
        let mut data = Vec::new();
        let text=format!("{fixture} 52,52 outer 3 501 601 4 2 2 0.05 0.5\n{fixture} 52,52 actor 1 701 801 4 2 2 0.05 0.5");
        ordered_rows(&text, &mut data, &mut BankAudit::default()).unwrap();
        ordered::meter::digest_and_clear();
        String::from_utf8(data).unwrap()
    };
    for token in ["0", "0@4@171", "0@4@171@199"] {
        let baseline = run(token, 0);
        assert!(baseline.contains("price 2 "));
        assert_eq!(baseline.contains("forecast B "), token.contains('@'));
        // Historical trial visits can change. All prices and support must match.
        let prices = |s: &str| {
            s.lines()
                .map(|l| {
                    let mut cells: Vec<_> = l.split_whitespace().collect();
                    match cells[0] {
                        "event" => {
                            cells.remove(9);
                        }
                        "world" => {
                            cells.remove(8);
                        }
                        _ => (),
                    }
                    cells.join(" ")
                })
                .collect::<Vec<_>>()
                .join("\n")
        };
        assert_eq!(prices(&baseline), prices(&run(token, 2)));
    }
    assert_eq!(run("0@4@171", 0), run("0@4@171@199", 0));
}

#[test]
fn shared_prices_survive_ticket_rejection_and_repeated_hands() {
    use rand::RngExt;
    let g = positions::replay(0, &[53]).unwrap();
    let actor = g.actor().unwrap();
    let model = ordered::Model {
        history: history(&g).unwrap(),
        config: ordered::Config::candidate(77, false),
    };
    // Exercise an actual rejection. No sampler word or proposal count
    // should change a fixed bidder's price at the same event.
    let mut rng = (0..128)
        .find_map(|seed| {
            let mut once = StdRng::seed_from_u64(seed);
            let _: u128 = once.random();
            let mut after = StdRng::seed_from_u64(seed);
            crate::seeded::ticket128(&mut after, 1);
            (once.random::<u64>() != after.random::<u64>()).then_some(after)
        })
        .unwrap();
    let (_, trace) = ordered::collect(2, || {
        let deal = g.sample(&mut rng).unwrap();
        let initial = model.weight(proposal(&deal, actor), true).unwrap();
        let other = g.sample(&mut rng).unwrap();
        assert_ne!(other.hands, deal.hands);
        model.weight(proposal(&other, actor), true).unwrap();
        let repeated = model.weight(proposal(&deal, actor), true).unwrap();
        assert_eq!(initial.to_bits(), repeated.to_bits());
    });
    assert_eq!((trace.outer.calls, trace.outer.events), (3, 3));
    assert_eq!(model.weight(proposal(&g, g.bids[0].0), true).unwrap(), 1.);
}

#[test]
fn shared_price_replicates_keep_worlds_and_actor_views() {
    let g = positions::replay(0, &[53]).unwrap();
    let run = |seed| {
        bank(
            &g,
            Scope::Outer,
            6,
            311,
            Settings { seed, ..settings() },
            false,
            &mut BankAudit::default(),
        )
        .unwrap()
    };
    let a = run(701);
    let b = run(702);
    assert_eq!(a, run(701));
    let mut changed = false;
    assert_eq!(a.lines().count(), b.lines().count());
    for (x, y) in a.lines().zip(b.lines()) {
        // Only compare the proposal and pre-action view fields. Both
        // weighting models may change their estimates with a new seed.
        let fields = if x.starts_with("event ") {
            changed |= x.split_whitespace().nth(7) != y.split_whitespace().nth(7);
            7
        } else if x.starts_with("world ") {
            3
        } else {
            continue;
        };
        assert!(x
            .split_whitespace()
            .take(fields)
            .eq(y.split_whitespace().take(fields)));
    }
    assert!(changed);
}

#[test]
fn shared_prices_cover_both_stages_and_preserve_aliases() {
    let later = positions::replay(0, &[53]).unwrap();
    let base = Sweep {
        arm: "B",
        mode: "select",
        paired: true,
        draws: 17,
        inner_width: 0,
        inner_worlds: 0,
        outer: ordered::Config::candidate(77, false).outer,
        ..sweep()
    };
    for draws in [16, 17] {
        let report = Sweep { draws, ..base }.run(&later).unwrap();
        let fields: Vec<_> = report.lines().next().unwrap().split_whitespace().collect();
        assert_eq!(fields[7], draws.div_ceil(2).to_string());
        assert_eq!(fields[8], (draws / 2).to_string());
        assert!(report.contains(&format!("cost outer {draws} {draws} ")));
    }
    let forced = positions::replay(15, &[79, 30]).unwrap();
    let report = base.run(&forced).unwrap();
    assert!(report.contains("paired 34 "));
    assert!(report.starts_with("decision B select 1 33 "));
}

#[test]
fn matched_volunteer_prices_the_responder_before_their_choice() {
    let run = |view: &str| {
        let mut out = Vec::new();
        ordered_rows(
            &format!("{view} volunteer 1 800 900 4 2 2 0.05 0.5"),
            &mut out,
            &mut BankAudit::default(),
        )?;
        Ok::<_, Box<dyn std::error::Error>>(String::from_utf8(out)?)
    };
    for bad in ["0 53", "0@5@171@180 53", "0@5@171 -", "0@5@171 53,54"] {
        assert!(run(bad).is_err());
    }
    let fixture = Fixture::parse("0@5@171").unwrap().unwrap();
    let mut g = fixture.teacher().unwrap();
    for prefix in ["53", "53,52", "53,52,52"] {
        g.step(if g.bids.is_empty() { 53 } else { 52 }).unwrap();
        let data = run(&format!("0@5@171 {prefix}")).unwrap();
        let mut rows = data.lines();
        assert_eq!(
            rows.next().unwrap(),
            format!("case 0 Auction {}", positions::fingerprint(&g))
        );
        let actor = g.actor().unwrap();
        let (mut other, mut total) = (f64::NEG_INFINITY, 0.);
        let mut join = None;
        for action in g.legal() {
            let fields = rows.next().unwrap().split_whitespace().collect::<Vec<_>>();
            assert_eq!(fields[1], actor.to_string());
            assert_eq!(fields[2], action.to_string());
            let ev = fields[3].parse::<f64>().unwrap();
            let prob = fields[4].parse::<f64>().unwrap();
            total += prob;
            if action == 54 {
                join = Some((ev, prob));
            } else {
                other = other.max(ev);
            }
        }
        let (ev, prob) = join.unwrap();
        assert!((total - 1.).abs() < 1e-12);
        assert_eq!(
            rows.next().unwrap(),
            format!("volunteer {actor} {prob} {}", ev - other)
        );
        assert!(rows.next().is_none());
    }
}

#[test]
fn matched_tricks_preserve_paired_choices_and_keep_settlement_separate() {
    let run = |world, report, arm| {
        let mut out = Vec::new();
        let text =
            format!("0@5@{world} 53,54,52,52 {report} 4 501 601 4 2 2 0.05 0.5 {arm} select 4 0 0");
        ordered_rows(&text, &mut out, &mut BankAudit::default()).unwrap();
        String::from_utf8(out).unwrap()
    };
    for arm in ["A", "B"] {
        let data = run(171, "tricks", arm);
        assert_eq!(data, run(172, "tricks", arm));
        let paired = data
            .lines()
            .filter(|l| !l.starts_with("tricks ") && !l.starts_with("joined "))
            .collect::<Vec<_>>()
            .join("\n");
        assert_eq!(paired, run(171, "paired", arm).trim_end());
        let mut rows = data
            .lines()
            .filter(|l| l.starts_with("joined ") || l.starts_with("tricks "));
        let mut n = 0;
        while let Some(group) = rows.next() {
            let fields = group.split_whitespace().collect::<Vec<_>>();
            assert_eq!(&fields[3..7], ["0", "0", "1", "-"]);
            let w = fields[8].parse::<f64>().unwrap();
            for seat in 0..2 {
                let row = rows.next().unwrap().split_whitespace().collect::<Vec<_>>();
                assert_eq!(&row[..3], ["tricks", fields[1], fields[2]]);
                assert_eq!(row[3], seat.to_string());
                let bins: Vec<f64> = row[4..].iter().map(|x| x.parse().unwrap()).collect();
                assert_eq!(bins.len(), 14);
                assert!((bins.iter().sum::<f64>() - w).abs() < 1e-10);
                let sum: f64 = bins.iter().enumerate().map(|(i, x)| i as f64 * x).sum();
                assert!((sum - fields[10 + seat].parse::<f64>().unwrap()).abs() < 1e-10);
            }
            n += 1;
        }
        assert!(n > 0);
    }
    let token = "0@5@171";
    let mut path = vec![53, 54, 52, 52];
    let mut g = Fixture::parse(token)
        .unwrap()
        .unwrap()
        .replay(&path)
        .unwrap();
    while g.phase == Phase::Play {
        let card = g.legal()[0];
        path.push(card);
        g.step(card).unwrap();
    }
    let [a, b, c, d] = g.won;
    assert_eq!(
        settled(token, &path).unwrap(),
        format!("joined 0 1 {a} {b} {c} {d}")
    );
    assert!(settled("0@5@171@180", &path).is_err());
    assert_eq!(settled(token, &[53, 52, 52, 52, DECLINE]).unwrap(), "other");
}
