//! Synthetic shadow of 2's invitation while 1 prices Pass on root Vraag.
//! Record the ordinary comparison first. Only the test can replay a Pass,
//! after the decision, outside the ordinary ticket and work counters.
use super::{tests::suit, *};
use std::cell::{Cell, RefCell};

struct Comparison {
    state: AuctionState,
    effort: usize,
    actor: Bidder,
    join: f64,
    pass: f64,
}

thread_local! {
    static ROOT: Cell<bool> = const { Cell::new(false) };
    static ROWS: RefCell<Option<Vec<Comparison>>> = const { RefCell::new(None) };
}

pub(super) struct Scope(bool);

impl Drop for Scope {
    fn drop(&mut self) {
        ROOT.set(self.0);
    }
}

pub(super) fn root(bid: Bid, replies: &Replies<'_>) -> Scope {
    Scope(
        ROOT.replace(
            bid.action == BidAction::Vraag && replies.belief.is_none() && !replies.bounded,
        ),
    )
}

pub(super) fn observe(actor: &Bidder, state: AuctionState, width: usize, join: f64, pass: f64) {
    if !ROOT.get() || actor.seat != 2 || state.primary != Some(0) {
        return;
    }
    ROWS.with_borrow_mut(|rows| {
        if let Some(rows) = rows {
            assert_eq!(state.next_bidder(), Some(2));
            assert_eq!(actor.worlds.len(), width);
            assert!(!actor.reusable && actor.heard.is_none() && actor.scores.is_empty());
            rows.push(Comparison {
                state,
                effort: search::effort(),
                actor: Bidder::from_worlds(actor.seat, actor.worlds.clone()),
                join,
                pass,
            });
        }
    });
}

pub(super) fn after_pass(
    seat: u8,
    mut state: AuctionState,
    world: &World,
) -> Result<AuctionState, String> {
    assert_eq!(state.next_bidder(), Some(seat));
    state.advance(
        seat,
        Bid {
            action: BidAction::Pass,
            trump: None,
        },
    );
    // Fresh ordinary bidders per private world, including any re-entry.
    // Leave solo acceptance to vraag_value with its original narrower width.
    let mut replies = Replies::seeded(None, world.seeds);
    remaining_bids(&world.hands, state, &mut replies).map(|(end, _)| end)
}

fn fixed() -> budget::Plan<'static> {
    let mut plan = budget::Plan::timed(std::time::Instant::now(), 1, 21);
    plan.fixed = 9;
    plan
}

#[test]
fn observe_only_preserves_both_stages_and_charges_replay_separately() {
    for dealer in [3, 2] {
        let mut state =
            AuctionState::new(PlayerId(dealer), Card::parse("S2").unwrap(), &[], None).unwrap();
        let mut history = Vec::new();
        if dealer == 2 {
            history.push((state, 3, state.replay(3, "Pass", None, None).unwrap()));
        }
        let mut known = [Hand::default(); 4];
        known[0] = suit(Suit::Hearts);
        known[dealer as usize].insert(state.turned).unwrap();
        let mut plan = fixed();
        // Buy the confirmation diagnostic even if Vraag misses the shortlist.
        plan.focus = state
            .legal_bids()
            .iter()
            .position(|b| b.action == BidAction::Vraag);
        let run = || {
            ordered::meter::measured(|| {
                let mut work = AuctionWork {
                    adaptive: true,
                    ..Default::default()
                };
                let (rows, trace) = ordered::collect(4, || {
                    evaluate(state, known, None, &history, false, plan, &mut work).unwrap()
                });
                assert_eq!((work.draws, work.confirmations), (8, 1));
                assert_eq!(trace.outer.calls, if history.is_empty() { 0 } else { 9 });
                let bids: Vec<_> = rows
                    .iter()
                    .map(|r| (r.bid, r.stats.mean().to_bits(), r.finalist))
                    .collect();
                let samples: Vec<_> = trace
                    .samples
                    .iter()
                    .map(|s| {
                        (
                            s.confirm,
                            s.index,
                            s.points.to_bits(),
                            s.weight.to_bits(),
                            s.stands,
                        )
                    })
                    .collect();
                (
                    bids,
                    samples,
                    trace.vraag,
                    trace.outer.visits,
                    trace.outer.worlds,
                )
            })
        };
        let ordinary = run();
        ROWS.set(Some(Vec::new()));
        let recorded = run();
        let mut rows = ROWS.take().unwrap();
        assert_eq!(ordinary, recorded);
        let ((_, _, branches, _, _), cost, tickets) = ordinary;
        assert_ne!(tickets, 0);
        let [screen, confirm] = branches.map(|counts| counts.iter().sum::<u64>());
        assert_eq!((screen, confirm), (8, 1));
        assert_eq!(rows.len() as u64, 4 * screen + 8 * confirm);

        let mut total_visits = cost[0];
        for (effort, width, sweeps) in [(4, 2, screen), (8, 3, confirm)] {
            let mut comparisons = 0;
            let mut flips = 0;
            let mut visits = 0;
            let (budget, _) = ordered::collect(effort, || fixed().budget());
            let (result, shadow, _) = ordered::meter::measured(|| {
                budget.run(|| {
                    for row in rows.iter_mut().filter(|r| r.effort == effort) {
                        assert_eq!(row.actor.worlds.len(), width);
                        let before = budget::last_tree_visits();
                        let pass = row.actor.vraag_value(
                            row.state,
                            width,
                            Invitations::AfterPass,
                            false,
                        )?;
                        visits += budget::last_tree_visits() - before;
                        flips += usize::from(
                            prefers_join(row.join, pass) != prefers_join(row.join, row.pass),
                        );
                        comparisons += 1;
                    }
                    Ok(())
                })
            });
            assert_eq!(result, Ok(Some(())));
            assert_eq!(comparisons, effort as u64 * sweeps);
            assert_eq!(visits, shadow[0]);
            assert!(visits > 0 && shadow[11] >= comparisons * width as u64 * effort as u64);
            total_visits += visits;
            println!("dealer {dealer} effort {effort} comparisons {comparisons} flips {flips} shadow {shadow:?}");
        }
        println!("dealer {dealer} ordinary {cost:?} with replay {total_visits}");
    }
}

fn invitation() -> AuctionState {
    let mut state = AuctionState::new(PlayerId(3), Card::parse("S2").unwrap(), &[], None).unwrap();
    state.replay(0, "Vraag", None, None).unwrap();
    state.replay(1, "Pass", None, None).unwrap();
    state
}

#[test]
fn historical_opening_menu_is_out_of_scope() {
    let prefix = AuctionState::new(PlayerId(2), Card::parse("S2").unwrap(), &[], None).unwrap();
    let mut next = prefix;
    let pass = next.replay(3, "Pass", None, None).unwrap();
    let history = ordered::History(vec![ordered::Event {
        prefix,
        actor: 3,
        observed: ordered::Action::Bid(pass),
    }]);
    let prices = || {
        ordered::meter::measured(|| {
            let settings = ordered::Config::candidate(21, false).outer;
            history.prices(0, suit(Suit::Hearts), settings).unwrap()
        })
    };
    let ordinary = prices();
    ROWS.set(Some(Vec::new()));
    assert_eq!(ordinary, prices());
    assert!(ROWS.take().unwrap().is_empty());
    assert_ne!(ordinary.2, 0);
    assert!(ordinary.0.iter().any(|p| matches!(p.action,
        ordered::Action::Bid(b) if b.action == BidAction::Vraag)));
}

#[test]
fn private_views_ignore_hidden_swaps_and_last_pass_is_exact() {
    let mut state = invitation();
    let mut world = World {
        hands: [Suit::Hearts, Suit::Clubs, Suit::Diamonds, Suit::Spades].map(suit),
        weight: 1.,
        seeds: [1, 2, 3, 4],
    };
    for seat in [2, 3] {
        let price = |world: &World, mode| {
            ordered::meter::measured(|| {
                let mut actor = world.vraag_actor(seat, state, 3).unwrap();
                actor.vraag_value(state, 3, mode, false).unwrap().to_bits()
            })
        };
        let shadow = price(&world, Invitations::AfterPass);
        world.hands.swap(0, 1);
        assert_eq!(shadow, price(&world, Invitations::AfterPass));
        if seat == 3 {
            assert_eq!(shadow, price(&world, Invitations::Stop));
        }
        state.replay(seat, "Pass", None, None).unwrap();
    }
    assert!(!prefers_join(0., -0.));
    assert!(!prefers_join(-3., -3.));
    assert!(prefers_join(f64::EPSILON, 0.));
}

#[test]
fn full_menu_reopens_a_displaced_asker() {
    // Give 3 every club and the asker every trump. The turned card
    // belongs to the dealer, so use a non-dealer 3 for this prefix.
    let mut prefix = AuctionState::new(PlayerId(0), Card::parse("S2").unwrap(), &[], None).unwrap();
    for seat in 1..4 {
        prefix.replay(seat, "Pass", None, None).unwrap();
    }
    prefix.replay(0, "Vraag", None, None).unwrap();
    prefix.replay(1, "Pass", None, None).unwrap();
    let hands = [Suit::Spades, Suit::Hearts, Suit::Diamonds, Suit::Clubs].map(suit);
    let seeds = [1, 2, 3, 4];
    let mut actor = Bidder::from_worlds(
        2,
        vec![World {
            hands,
            weight: 1.,
            seeds,
        }],
    );
    assert_eq!(
        actor
            .vraag_value(prefix, 2, Invitations::Stop, false)
            .unwrap(),
        -20.
    );
    assert_eq!(
        actor
            .vraag_value(prefix, 2, Invitations::AfterPass, false)
            .unwrap(),
        -30.
    );
    prefix.replay(2, "Pass", None, None).unwrap();
    let mut replies = Replies::seeded(None, seeds);
    let (end, stands) = remaining_bids(&hands, prefix, &mut replies).unwrap();
    assert!(!stands);
    assert_eq!(end.next_bidder(), None);
    assert_eq!(end.primary, Some(0));
    assert_eq!(end.bid.action, BidAction::SoloSlim);
    assert!(replies.bidders[3].is_some() && replies.bidders[0].is_some());
}

fn hand(cards: &str) -> Hand {
    let mut h = Hand::default();
    for card in cards.split_whitespace() {
        h.insert(Card::parse(card).unwrap()).unwrap();
    }
    assert_eq!(h.len(), 13);
    h
}

fn check_last_reply(prefix: AuctionState, hands: [Hand; 4], reply: BidAction, defender: f64) {
    assert_eq!(hands.iter().fold(0, |mask, h| mask | h.0).count_ones(), 52);
    assert!(hands[prefix.dealer as usize].contains(prefix.turned));
    let world = World {
        hands,
        weight: 1.,
        seeds: [1, 2, 3, 4],
    };
    let mut actor = Bidder::from_worlds(2, vec![world.clone()]);
    let width = 3;
    // Pin the original opt-out stream independently of the full-menu replies.
    let (solo, _, tickets) = ordered::meter::measured(|| {
        let mut asker = Bidder::sample(0, hands[0], prefix, None, world.seeds[0], width).unwrap();
        asker.standing_value(prefix).unwrap()
    });
    assert!(accepts_alone(solo));
    let (old, work, original) = ordered::meter::measured(|| {
        actor
            .vraag_value(prefix, width, Invitations::Stop, false)
            .unwrap()
    });
    assert_eq!((original, work[11]), (tickets, width as u64));
    assert_eq!(old, Trials::default().points(2, prefix, hands).unwrap());

    // Price the actual last reply separately. Require the same defender
    // value, nested work and tickets from the single-call replay.
    let control = ordered::meter::measured(|| {
        let mut next = prefix;
        next.replay(2, "Pass", None, None).unwrap();
        assert_eq!(next.next_bidder(), Some(3));
        let mut replies = Replies::seeded(None, world.seeds);
        let (end, stands) = remaining_bids(&hands, next, &mut replies).unwrap();
        assert!(stands);
        assert_eq!(end.next_bidder(), None);
        assert_eq!(end.primary, Some(0));
        if reply == BidAction::Meegaan {
            assert_eq!(end.bid.action, BidAction::Meegaan);
            assert_eq!(end.standing, [true, false, false, true]);
            actor.standing_value(end).unwrap()
        } else {
            assert_eq!(end.bid.action, BidAction::Vraag);
            assert_eq!(end.standing, [true, false, false, false]);
            let price = actor
                .vraag_value(prefix, width, Invitations::Stop, false)
                .unwrap();
            assert_eq!(price, old);
            price
        }
    });
    assert_eq!(control.0, defender);
    let replay = ordered::meter::measured(|| {
        actor
            .vraag_value(prefix, width, Invitations::AfterPass, false)
            .unwrap()
    });
    assert_eq!(replay, control);
}

#[test]
fn last_responder_joins_and_two_defends_against_the_sweep() {
    // The opening leader and partner own every heart and spade.
    // The last responder can see seven top trumps in their own hand.
    let hands = [
        hand("H7 H8 H9 H10 HJ HQ HK HA S3 S4 S5 S6 S7"),
        suit(Suit::Clubs),
        suit(Suit::Diamonds),
        hand("H2 H3 H4 H5 H6 S2 S8 S9 S10 SJ SQ SK SA"),
    ];
    check_last_reply(invitation(), hands, BidAction::Meegaan, -14.);
}

#[test]
fn last_responder_passes_and_two_defends_against_the_solo() {
    let mut prefix = AuctionState::new(PlayerId(0), Card::parse("S2").unwrap(), &[], None).unwrap();
    for seat in 1..4 {
        prefix.replay(seat, "Pass", None, None).unwrap();
    }
    prefix.replay(0, "Vraag", None, None).unwrap();
    prefix.replay(1, "Pass", None, None).unwrap();
    // The dealer holds all trumps and cannot lose a trick.
    let hands = [
        suit(Suit::Spades),
        hand("H2 H3 H4 H9 H10 HJ HQ HK D2 D3 D4 D5 D9"),
        hand("C2 C3 C4 C5 C6 C10 CJ CQ CK D10 DJ DQ DA"),
        hand("H5 H6 H7 H8 HA C7 C8 C9 CA D6 D7 D8 DK"),
    ];
    check_last_reply(prefix, hands, BidAction::Pass, -20.);
}
