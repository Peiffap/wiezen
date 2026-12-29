//! One settlement table for manual scoring, native games and search.
use crate::{Card, ContractKind, ContractSpec, Hand, PlayerId, Rank};

/// Shared by running searches and the scoring boundary. A partial trick
/// stays winnable until the fourth card determines its owner.
pub(super) fn payouts_fixed(
    kind: ContractKind,
    target: u8,
    declarer: u8,
    independent: [bool; 4],
    won: [u8; 4],
    remaining: u8,
) -> bool {
    if remaining == 0 {
        return true;
    }
    let taken = won[declarer as usize];
    match kind {
        ContractKind::Solo | ContractKind::SoloSlim | ContractKind::Abondance => {
            taken >= target || taken + remaining < target
        }
        k if k.independent() => (0..4).all(|p| !independent[p] || won[p] > target),
        _ => false,
    }
}

pub(super) fn contract_utility_value(
    kind: ContractKind,
    target: u8,
    side_tricks: u8,
    declarer_tricks: u8,
) -> Result<i32, String> {
    let utility = match kind {
        ContractKind::VraagWithPartner => match side_tricks {
            13 => 14,
            8..=12 => 2 + i32::from(side_tricks) - 8,
            _ => 2 * i32::from(side_tricks) - 20,
        },
        ContractKind::Troel => match side_tricks {
            13 => 28,
            8..=12 => 4 + 2 * (i32::from(side_tricks) - 8),
            _ => 2 * i32::from(side_tricks) - 20,
        },
        ContractKind::VraagAlone => match side_tricks {
            13 => 20,
            5..=12 => 2 + i32::from(side_tricks) - 5,
            _ => 2 * i32::from(side_tricks) - 12,
        },
        ContractKind::Troela => match side_tricks {
            13 => 24,
            9..=12 => 4 + 2 * (i32::from(side_tricks) - 9),
            _ => 2 * i32::from(side_tricks) - 22,
        },
        ContractKind::Piccolo => {
            if declarer_tricks == 1 {
                5
            } else {
                -5
            }
        }
        ContractKind::Miserie => {
            if declarer_tricks == 0 {
                7
            } else {
                -7
            }
        }
        ContractKind::MiserieOnTable => {
            if declarer_tricks == 0 {
                14
            } else {
                -14
            }
        }
        ContractKind::Abondance => {
            let points = match target {
                9 => 5,
                10 => 6,
                11 => 8,
                12 => 9,
                _ => {
                    return Err(format!(
                        "unsupported Abondance target {target}; expected 9–12"
                    ))
                }
            };
            if side_tricks >= target {
                points
            } else {
                -points
            }
        }
        ContractKind::Solo => {
            if declarer_tricks == 13 {
                25
            } else {
                -25
            }
        }
        ContractKind::SoloSlim => {
            if declarer_tricks == 13 {
                30
            } else {
                -30
            }
        }
    };
    Ok(utility)
}

/// Each independent contract settles against all three other seats, including
/// the other declarers. Contributions from the separate contracts add up.
fn independent_settlement(
    won: [u8; 4],
    kind: ContractKind,
    target: u8,
    independent: [bool; 4],
) -> Result<[i32; 4], String> {
    let mut changes = [0; 4];
    for (p, tricks) in won.into_iter().enumerate() {
        if independent[p] {
            let unit = contract_utility_value(kind, target, tricks, tricks)?;
            for score in &mut changes {
                *score -= unit;
            }
            changes[p] += 4 * unit;
        }
    }
    Ok(changes)
}

const OPPONENTS: i32 = 3;

/// Return per-opponent units where applicable and all four actual seat deltas.
pub(super) fn settle(
    won: [u8; 4],
    kind: ContractKind,
    target: u8,
    declarer: PlayerId,
    partner: Option<PlayerId>,
    independent: [bool; 4],
) -> Result<(Option<i32>, [i32; 4]), String> {
    if kind.independent() && independent.iter().filter(|v| **v).count() > 1 {
        return Ok((
            None,
            independent_settlement(won, kind, target, independent)?,
        ));
    }
    let d = declarer.0 as usize;
    let side = won[d] + partner.map_or(0, |p| won[p.0 as usize]);
    let unit = contract_utility_value(kind, target, side, won[d])?;
    let mut changes = [-unit; 4];
    if let Some(p) = partner {
        changes[p.0 as usize] = unit;
        changes[d] = unit;
    } else {
        changes[d] = OPPONENTS * unit;
    }
    Ok((Some(unit), changes))
}

impl ContractSpec {
    /// Single-game exports express a sole declarer's score per opponent.
    /// Multiple independent contracts have no common unit.
    pub(super) fn export_value(self, actor: PlayerId, points: f64) -> f64 {
        if actor == self.declarer
            && self.partner.is_none()
            && self.independent.iter().filter(|v| **v).count() <= 1
        {
            points / f64::from(OPPONENTS)
        } else {
            points
        }
    }

    /// Bounds on the actor's settlement across legal completions. Independent
    /// bids settle separately, so include even opposing contracts. Ignore
    /// feasibility of simultaneous extremes for a conservative range.
    pub(super) fn seat_range(self, actor: u8) -> Result<(f64, f64), String> {
        self.range_through(actor, 13)
    }

    /// Only for a bidder's own full hand before a standing contract starts.
    /// When a lone declarer lacks the trump ace, a defender must win its
    /// trick. This says nothing about the value of a bid after overcalls.
    pub(super) fn standing_ceiling(self, actor: u8, hand: Hand) -> Result<f64, String> {
        let cannot_sweep = self.declarer.0 == actor
            && self.partner.is_none()
            && hand.len() == 13
            && self
                .trump
                .is_some_and(|s| !hand.contains(Card::new(s, Rank::Ace)));
        let last = if cannot_sweep { 12 } else { 13 };
        Ok(self.range_through(actor, last)?.1)
    }

    fn range_through(self, actor: u8, last: u8) -> Result<(f64, f64), String> {
        let unit = |n| contract_utility_value(self.kind, self.target, n, n);
        if self.kind.independent() {
            let shares: i32 = (0..4)
                .filter(|&p| self.independent[p])
                .map(|p| if p == actor as usize { 3 } else { 1 })
                .sum();
            let limit = f64::from(shares * unit(self.target)?);
            return Ok((-limit, limit));
        }
        let (loss, win) = (f64::from(unit(0)?), f64::from(unit(last)?));
        if self.declarer.0 == actor && self.partner.is_none() {
            Ok((3. * loss, 3. * win))
        } else if self.declarer.0 == actor || self.partner.is_some_and(|p| p.0 == actor) {
            Ok((loss, win))
        } else {
            Ok((-win, -loss))
        }
    }

    pub(super) fn seat_swing(self, actor: u8) -> Result<f64, String> {
        let (min, max) = self.seat_range(actor)?;
        Ok(max - min)
    }

    pub(super) fn scores(self, won: [u8; 4]) -> Result<[i32; 4], String> {
        let (_, changes) = settle(
            won,
            self.kind,
            self.target,
            self.declarer,
            self.partner,
            self.independent,
        )?;
        Ok(changes)
    }
}

pub(super) fn score_for_seat(won: [u8; 4], spec: ContractSpec, seat: u8) -> Result<f64, String> {
    Ok(f64::from(spec.scores(won)?[seat as usize]))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::Suit;
    #[test]
    fn export_units_follow_the_actors_settlement() {
        let mut solo = ContractSpec::new(0, None, "Miserie", 0, None, 1).unwrap();
        assert_eq!(solo.export_value(PlayerId(0), -21.), -7.);
        assert_eq!(solo.export_value(PlayerId(1), 7.), 7.);
        solo.independent[2] = true;
        assert_eq!(solo.export_value(PlayerId(0), -14.), -14.);
        assert_eq!(solo.export_value(PlayerId(2), -14.), -14.);
        let team = ContractSpec::new(0, Some(2), "Troel", 8, Some(Suit::Hearts), 2).unwrap();
        assert_eq!(team.export_value(PlayerId(0), 4.), 4.);
        assert_eq!(team.export_value(PlayerId(2), 4.), 4.);
    }

    #[test]
    fn payout_swing_uses_the_actor_and_every_independent_contract() {
        let mut spec = ContractSpec::new(0, None, "Miserie op tafel", 0, None, 1).unwrap();
        spec.independent[2] = true;
        assert_eq!(spec.seat_range(2).unwrap(), (-56., 56.));
        assert_eq!(spec.seat_swing(2).unwrap(), 112.);
        assert_eq!(spec.seat_swing(1).unwrap(), 56.);
        let spec = ContractSpec::new(0, None, "Vraag alleen", 5, Some(Suit::Hearts), 1).unwrap();
        assert_eq!(spec.seat_range(0).unwrap(), (-36., 60.));
        assert_eq!(spec.seat_range(1).unwrap(), (-20., 12.));
        assert_eq!(spec.seat_swing(0).unwrap(), 96.);
        assert_eq!(spec.seat_swing(1).unwrap(), 32.);
    }

    #[test]
    fn partnership_utility_applies_once_per_seat() {
        let troel = ContractSpec::new(0, Some(2), "Troel", 8, Some(Suit::Hearts), 2).unwrap();
        assert_eq!(score_for_seat([4, 3, 4, 2], troel, 0).unwrap(), 4.0);
        let troela = ContractSpec::new(1, Some(3), "Troela", 9, Some(Suit::Hearts), 3).unwrap();
        for (total, amount) in [(0, -22), (7, -8), (8, -6), (9, 4), (10, 6), (13, 24)] {
            assert_eq!(
                score_for_seat([13 - total, total, 0, 0], troela, 0).unwrap(),
                -f64::from(amount)
            );
        }
    }

    #[test]
    fn independent_declarers_settle_each_contract_separately() {
        for (kind, target, stake) in [
            ("Piccolo", 1, 5),
            ("Miserie", 0, 7),
            ("Miserie op tafel", 0, 14),
        ] {
            let mut spec = ContractSpec::new(0, None, kind, target, None, 1).unwrap();
            spec.independent[2] = true;
            assert_eq!(
                spec.scores([target, 4, target, 9 - 2 * target]).unwrap(),
                [2 * stake, -2 * stake, 2 * stake, -2 * stake]
            );
            assert_eq!(
                spec.scores([target, 4, 2, 7 - target]).unwrap(),
                [4 * stake, 0, -4 * stake, 0]
            );
            spec.independent[1] = true;
            assert_eq!(
                spec.scores([target, target, 2, 11 - 2 * target]).unwrap(),
                [3 * stake, 3 * stake, -5 * stake, -stake]
            );
            assert_eq!(
                spec.scores([2, 4, 2, 5]).unwrap(),
                [-stake, -stake, -stake, 3 * stake]
            );
        }
    }

    #[test]
    fn settlement_progressions_and_sweeps() {
        use ContractKind::*;
        for (kind, target, loss, sweep) in [
            (VraagAlone, 5, -12, 20),
            (VraagWithPartner, 8, -20, 14),
            (Troel, 8, -20, 28),
            (Troela, 9, -22, 24),
        ] {
            for t in 0..target {
                assert_eq!(
                    contract_utility_value(kind, target, t, t),
                    Ok(loss + 2 * i32::from(t))
                );
            }
            assert_eq!(contract_utility_value(kind, target, 13, 13), Ok(sweep));
        }
        for (target, points) in [(9, 5), (10, 6), (11, 8), (12, 9)] {
            assert_eq!(
                contract_utility_value(Abondance, target, target, target),
                Ok(points)
            );
            assert_eq!(contract_utility_value(Abondance, target, 0, 0), Ok(-points));
        }
    }
}
