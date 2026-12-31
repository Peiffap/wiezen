//! Closed Miserie review. Every option uses the same original allocation and
//! continuation stream. Future actors see only their own cards and public facts.
use super::*;
use std::time::Instant;

#[derive(Clone, Copy, PartialEq)]
enum Choice {
    Keep,
    Request(Card),
    Withdraw,
    Accept(Card),
    Refuse(Card),
}

impl Choice {
    fn label(self, turned: Card) -> String {
        let name = |c: Card| {
            format!(
                "{}{}",
                c.rank.symbol(),
                ['♥', '♣', '♦', '♠'][c.suit as usize]
            )
        };
        match self {
            Self::Keep => "Keep turned card".into(),
            Self::Request(c) => format!("Request {}", name(c)),
            Self::Withdraw => "Withdraw".into(),
            Self::Accept(c) => format!("Swap {} for {}", name(c), name(turned)),
            Self::Refuse(c) => format!("Refuse {}", name(c)),
        }
    }
}

pub(super) struct Offer {
    pub hand: Hand,
    pub dealer: PlayerId,
    pub turned: Card,
    pub players: Vec<u8>,
    pub refused: Vec<(PlayerId, Card)>,
    pub pending: Option<Card>,
}

struct Panel {
    spec: ContractSpec,
    public: [Hand; 4],
    dealer: u8,
    turned: Card,
    options: Vec<(Choice, ContractSpec)>,
    draws: DealSampler,
}

fn contract(players: &[u8], dealer: u8) -> Result<ContractSpec, String> {
    let primary = *players.first().ok_or("missing Miserie declarer")?;
    ContractSpec::from_prefix(
        PlayerId::try_from(primary)?,
        None,
        (ContractKind::Miserie, 0),
        None,
        PlayerId((dealer + 1) % 4),
        None,
        None,
        Some(players),
    )
}

impl Offer {
    fn panel(self, fixed: Option<HashMap<PlayerId, Hand>>) -> Result<Panel, String> {
        let Self {
            hand,
            dealer,
            turned,
            players,
            refused,
            pending,
        } = self;
        manual::check_turn(hand, dealer, turned)?;
        if hand.len() != 13 {
            return Err("exchange requires the original 13 cards".into());
        }
        let d = dealer.0;
        let spec = contract(&players, d)?;
        if !transitions::may_exchange(spec, d) {
            return Err("only a dealer declaring closed Miserie may exchange".into());
        }
        let mut public = transitions::initial(d, turned);
        let mut unavailable = Hand::default();
        for (seat, c) in refused {
            if seat == dealer
                || !spec.independent[seat.0 as usize]
                || c == turned
                || hand.contains(c) != (seat.0 == 0)
            {
                return Err("invalid prior refusal".into());
            }
            unavailable.insert(c)?;
            public[seat.0 as usize].insert(c)?;
        }
        let mut options = vec![];
        if let Some(c) = pending {
            if d == 0 || !spec.independent[0] || !hand.contains(c) || unavailable.contains(c) {
                return Err("only a co-declarer holding the requested card may refuse".into());
            }
            options.extend([(Choice::Accept(c), spec), (Choice::Refuse(c), spec)]);
        } else {
            if d != 0 {
                return Err("only the dealer can make a request".into());
            }
            options.push((Choice::Keep, spec));
            for i in 0..52 {
                let c = Card::from_index(i);
                if !hand.contains(c) && !unavailable.contains(c) {
                    options.push((Choice::Request(c), spec));
                }
            }
            if unavailable.0 != 0 {
                let remaining = bidding::withdrawal(BidAction::Miserie, &players, d)?;
                options.push((Choice::Withdraw, contract(&remaining, d)?));
            }
        }
        let mut known = public;
        known[0] = hand;
        if let Some(hands) = fixed {
            known = evidence::review_hands(hands, known, [Hand::default(); 4])?;
        }
        let draws = DealSampler::new(known, &[], [0; 4], None, None, true)?;
        Ok(Panel {
            spec,
            public,
            dealer: d,
            turned,
            options,
            draws,
        })
    }
}

impl Panel {
    fn trial(
        &self,
        mut hands: [Hand; 4],
        choice: Choice,
        spec: ContractSpec,
        seed: u64,
    ) -> Result<f64, String> {
        let mut public = self.public;
        // Match the tournament policy. A co-declarer refuses a dealer's
        // request and a bot dealer keeps after refusal. When reviewing the
        // holder's choice we explicitly evaluate both possible replies.
        let swap = match choice {
            Choice::Keep | Choice::Withdraw => None,
            Choice::Request(c) | Choice::Accept(c) | Choice::Refuse(c) => {
                transitions::request(
                    &mut hands,
                    &mut public,
                    spec.independent,
                    self.dealer,
                    self.turned,
                    c,
                    !matches!(choice, Choice::Accept(_)),
                )?
                .1
            }
        };
        let ev = search::Evidence {
            belief: None,
            contract_ranks: false,
            public,
            played: [Hand::default(); 4],
            voids: [0; 4],
            declaration: None,
            opening: None,
            complete: true,
            swap,
        };
        let won = ev.play(
            search::Position::new(spec, [0; 4], &Trick::default()),
            hands,
            None,
            &mut StdRng::seed_from_u64(seed),
            true,
        )?;
        score_for_seat(won, spec, 0)
    }
}

pub(super) struct ResultRow {
    pub label: String,
    pub stats: OnlineStats,
    pub gap: decision::Gap,
}

pub(super) fn evaluate(
    offer: Offer,
    fixed: Option<HashMap<PlayerId, Hand>>,
    seed: u64,
    millis: u64,
) -> Result<Vec<ResultRow>, String> {
    let clock = budget::Plan::timed(Instant::now(), millis, seed).budget();
    let panel = offer.panel(fixed)?;
    let count = panel.options.len();
    let mut stats = vec![OnlineStats::default(); count];
    let mut pairs = decision::Comparison::default();
    let mut row = Vec::with_capacity(count);
    let mut rng = StdRng::seed_from_u64(seed);
    budget::reset_visits();
    while clock.available() {
        row.clear();
        let Some(()) = clock.run(|| {
            let hands = panel.draws.draw(&mut rng)?;
            let key = rng.random();
            for (i, &(action, spec)) in panel.options.iter().enumerate() {
                let score = panel.trial(hands, action, spec, key)?;
                row.push((i, score, score > 0.));
            }
            budget::check_time()
        })?
        else {
            break;
        };
        for &(i, value, positive) in &row {
            stats[i].add(value, positive, 1.);
        }
        pairs.record(count, &row, 1.);
    }
    if stats[0].n == 0 {
        return Err("exchange budget expired before a complete comparison".into());
    }
    let mut order: Vec<_> = (0..count).collect();
    order.sort_by(|&a, &b| stats[b].mean().total_cmp(&stats[a].mean()));
    let best = order[0];
    let swing = panel.spec.seat_swing(0)?;
    Ok(order
        .into_iter()
        .map(|i| ResultRow {
            label: panel.options[i].0.label(panel.turned),
            stats: stats[i],
            gap: pairs.gap(best, i, "exchange", swing),
        })
        .collect())
}
