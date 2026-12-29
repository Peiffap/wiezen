//! Synthetic counterfactuals for docs/EVIDENCE_MECHANISM.md. Only a
//! fixture or offline evaluator may take a hidden-world seed.
use super::{
    baseline,
    game::{Game, Phase},
    positions,
};
use crate::{ordered::Proposal, DealSampler, Hand, Rank};
use rand::{rngs::StdRng, SeedableRng};
use std::fmt::Write;

#[derive(Clone, Copy)]
pub(super) struct Fixture {
    pub base: u64,
    pub observer: u8,
    world: u64,
    alternate: Option<u64>,
}

impl Fixture {
    pub fn parse(token: &str) -> Result<Option<Self>, String> {
        if !token.contains('@') {
            return Ok(None);
        }
        let fields = token
            .split('@')
            .map(str::parse::<u64>)
            .collect::<Result<Vec<_>, _>>()
            .map_err(|_| "invalid fixture")?;
        if !(3..=4).contains(&fields.len()) || fields[1] > 7 {
            return Err("expected base@observer@world[@alternate]".into());
        }
        let [base, seat, world] = [fields[0], fields[1], fields[2]];
        let observer = match seat {
            0..=3 => seat as u8,
            _ => {
                // Preserve the original third-bidder (4) and opener (5) fixtures.
                let opener = Game::deal(base).actor().ok_or("missing opener")?;
                (opener + [2, 0, 1, 3][seat as usize - 4]) % 4
            }
        };
        let alternate = fields.get(3).copied();
        if base == world || alternate == Some(base) || alternate == Some(world) {
            return Err("reused fixture seed".into());
        }
        Ok(Some(Self {
            base,
            observer,
            world,
            alternate,
        }))
    }

    pub fn uses(self, seed: u64) -> bool {
        self.base == seed || self.world == seed || self.alternate == Some(seed)
    }

    pub fn start(self) -> Result<Game, String> {
        let g = Game::deal(self.base);
        let mut known = g.public;
        let p = self.observer as usize;
        known[p] = g.hands[p];
        let hands = DealSampler::new(known, &[], [0; 4], g.declaration, None, true)?
            .draw(&mut StdRng::seed_from_u64(self.world))?;
        let matched = Game::start(hands, g.auction.dealer, g.auction.turned);
        if matched.declaration != g.declaration || matched.hands[p] != g.hands[p] {
            return Err("changed observer or declaration".into());
        }
        Ok(matched)
    }

    pub fn teacher(self) -> Result<Game, String> {
        if self.alternate.is_some() {
            return Err("counterfactual completion only allowed at a decision".into());
        }
        self.start()
    }

    pub fn replay(self, prefix: &[usize]) -> Result<Game, String> {
        let mut g = positions::replay_from(self.start()?, prefix)?;
        if g.actor() != Some(self.observer) {
            return Err("expected the matched observer to act".into());
        }
        if let Some(seed) = self.alternate {
            let before = positions::fingerprint(&g);
            let menu = g.legal();
            let (_, sampler) = proposals(&g, self.observer)?;
            g.hands = sampler.draw(&mut StdRng::seed_from_u64(seed))?;
            if positions::fingerprint(&g) != before || g.legal() != menu {
                return Err("changed information set".into());
            }
        }
        Ok(g)
    }
}

pub(super) fn proposals(g: &Game, observer: u8) -> Result<([Hand; 4], DealSampler), String> {
    let mut known = g.public;
    known[observer as usize] = g.hands[observer as usize];
    let sampler = DealSampler::with_exchange(
        known,
        &g.records,
        g.voids,
        g.declaration,
        g.spec.and_then(|s| s.forced_opening).map(|p| p.card),
        true,
        g.exchange,
    )?;
    Ok((known, sampler))
}

pub(super) fn groups(g: &Game, legal: usize) -> usize {
    if g.phase == Phase::Play {
        baseline::card_choices(g, false).kept.len() as usize
    } else {
        legal
    }
}

// Diagnostics only. The count is always for the original turned suit,
// even under no trump or a different eventual contract suit.
pub(super) fn facts(g: &Game, hands: &[Hand; 4]) -> Result<[(usize, usize); 4], String> {
    let original = Proposal {
        hands,
        played: &g.played,
        swap: g.exchange,
        observer: g.actor().ok_or("no actor")?,
        fixed_outer: false,
    }
    .original()?;
    Ok(original.map(|h| strength(h, g.auction.turned.suit)))
}

pub(super) fn strength(hand: Hand, suit: crate::Suit) -> (usize, usize) {
    let mut turned = 0;
    let mut high = 0;
    for c in hand.cards() {
        turned += usize::from(c.suit == suit);
        high += (c.rank as usize).saturating_sub(Rank::Ten as usize);
    }
    (turned, high)
}

pub(super) fn forecasts(
    out: &mut String,
    arm: &str,
    observer: u8,
    facts: &[[(usize, usize); 4]],
    weights: &[f64],
) {
    let total: f64 = weights.iter().sum();
    for seat in 0..4 {
        if seat == observer as usize {
            continue;
        }
        let mut t = [0.; 14];
        let mut h = [0.; 38];
        for (f, &w) in facts.iter().zip(weights) {
            let (n, points) = f[seat];
            t[n] += w / total;
            h[points] += w / total;
        }
        for (name, bins) in [("T", t.as_slice()), ("H", h.as_slice())] {
            write!(out, "forecast {arm} {seat} {name}").unwrap();
            for (i, p) in bins.iter().enumerate() {
                write!(out, " {i}:{p}").unwrap();
            }
            out.push('\n');
        }
    }
}

#[test]
fn matched_redraws_preserve_only_observer_and_public_facts() {
    for base in 0..64 {
        let g = Game::deal(base);
        let fixture = Fixture::parse(&format!("{base}@4@{}", base + 500))
            .unwrap()
            .unwrap();
        let other = fixture.start().unwrap();
        let p = (g.auction.dealer + 3) % 4;
        assert_eq!(p, fixture.observer);
        assert_eq!(other.hands[p as usize], g.hands[p as usize]);
        assert_eq!(other.public, g.public);
        assert_eq!(other.declaration, g.declaration);
        let counts = facts(&other, &other.hands).unwrap();
        assert_eq!(counts.iter().map(|r| r.0).sum::<usize>(), 13);
        assert_eq!(counts.iter().map(|r| r.1).sum::<usize>(), 40);
        let opener = Fixture::parse(&format!("{base}@5@{}", base + 500))
            .unwrap()
            .unwrap();
        assert_eq!(Some(opener.observer), g.actor());
        assert_eq!(
            positions::fingerprint(&opener.replay(&[]).unwrap()),
            positions::fingerprint(&g)
        );
    }
    assert!(Fixture::parse("0@8@10").is_err());
    assert!(Fixture::parse("0@4@10@10").is_err());
    let f = Fixture::parse("0@4@10@20").unwrap().unwrap();
    assert!(f.teacher().is_err());
    assert!(f.replay(&[]).is_err());
}

#[test]
fn relative_positions_replay_the_same_views_as_absolute_seats() {
    for base in 0..64 {
        let g = Game::deal(base);
        let mut seat = g.actor().unwrap();
        for token in [5, 6, 4, 7] {
            let fixture = |s| {
                Fixture::parse(&format!("{base}@{s}@{}", base + 500))
                    .unwrap()
                    .unwrap()
            };
            let f = fixture(token);
            assert_eq!(f.observer, seat);
            assert_eq!(
                f.start().unwrap().hands,
                fixture(seat).start().unwrap().hands
            );
            seat = crate::AuctionState::after(seat);
        }
        assert_eq!(Some(seat), g.actor());
    }
}
