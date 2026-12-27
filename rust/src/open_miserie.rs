//! Card choices after the open hands are on the table.
use super::{legal, Card, Hand, PlayerId, Rank, Trick};

/// Copy only the remaining cards that everyone at the table can see.
/// Called again after each play, including in the middle of a trick.
pub(super) fn exposed(hands: &[Hand; 4], sides: &[u8; 4]) -> [Option<Hand>; 4] {
    std::array::from_fn(|p| (sides[p] != 4).then_some(hands[p]))
}

pub(super) fn choose(
    hand: Hand,
    player: PlayerId,
    trick: &Trick,
    public: [Option<Hand>; 4],
    won: &[u8; 4],
) -> Card {
    let choices = legal(hand, trick);
    if choices.len() == 1 {
        return choices[0];
    }
    let actor = player.0 as usize;
    let avoiding = public[actor].is_some() && won[actor] == 0;
    let target = |p: usize| p != actor && public[p].is_some() && won[p] == 0;
    let lead = trick.lead_suit();
    let winning = trick
        .plays
        .iter()
        .filter(|p| Some(p.card.suit) == lead)
        .max_by_key(|p| p.card.rank);

    // Keep an undefeated declarer on top. If void, discard a high card.
    if let Some(best) = winning {
        if let Some(duck) = choices
            .iter()
            .copied()
            .filter(|c| c.suit != best.card.suit || c.rank < best.card.rank)
            .max_by_key(|c| (c.rank, std::cmp::Reverse(c.suit)))
        {
            if avoiding || target(best.player.0 as usize) || duck.suit != best.card.suit {
                return duck;
            }
        }
    }

    // Before the exposed hand acts, play below its lowest card in a suit.
    // Other seats can still overtake. Prefer suits with less room to duck.
    let mut lowest = [None::<Rank>; 4];
    for (p, shown) in public.iter().enumerate() {
        if !target(p) || trick.plays.iter().any(|play| play.player.0 as usize == p) {
            continue;
        }
        let mut seen = [false; 4];
        for c in shown.unwrap().cards() {
            let i = c.suit as usize;
            if !seen[i] {
                seen[i] = true;
                lowest[i] = lowest[i].max(Some(c.rank));
            }
        }
    }
    let pressure = |c: Card| {
        let high = winning.map_or(c.rank, |w| w.card.rank.max(c.rank));
        lowest[c.suit as usize].filter(|&floor| floor > high)
    };
    if let Some(c) = choices
        .iter()
        .copied()
        .filter(|&c| pressure(c).is_some())
        .max_by_key(|&c| {
            (
                pressure(c),
                std::cmp::Reverse(c.rank),
                std::cmp::Reverse(c.suit),
            )
        })
    {
        return c;
    }
    if !avoiding && lead.is_none() {
        if let Some(c) = choices
            .iter()
            .filter(|c| lowest[c.suit as usize].is_some())
            .min_by_key(|c| c.rank)
        {
            return *c;
        }
    }
    *choices.iter().min_by_key(|c| c.rank).unwrap()
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::PlayedCard;

    fn cards(text: &str) -> Hand {
        let mut hand = Hand::default();
        for c in text.split_whitespace() {
            hand.insert(Card::parse(c).unwrap()).unwrap();
        }
        hand
    }

    #[test]
    fn leave_the_exposed_king_winning() {
        let mut trick = Trick::default();
        for (seat, name) in ["CK", "C7", "CQ"].into_iter().enumerate() {
            trick
                .push(PlayedCard {
                    player: PlayerId(seat as u8),
                    card: Card::parse(name).unwrap(),
                })
                .unwrap();
        }
        let public = [Some(cards("C6 C8 C9 CJ")), None, None, None];
        assert_eq!(
            choose(cards("CA C4"), PlayerId(3), &trick, public, &[0; 4]).text(),
            "C4"
        );
    }

    #[test]
    fn a_second_declarer_is_visible_but_the_defenders_hand_is_private() {
        let hands = [cards("H3 D2"), cards("H2"), cards("DA"), cards("HK")];
        let table = exposed(&hands, &[4, 1, 2, 4]);
        assert_eq!(table, [None, Some(hands[1]), Some(hands[2]), None]);
        let lead = |table| choose(hands[0], PlayerId(0), &Trick::default(), table, &[0; 4]).text();
        assert_eq!(lead(table), "D2");
        assert_eq!(lead([None, Some(hands[1]), None, None]), "H3");
        assert_eq!(
            lead([Some(hands[0]), Some(cards("HA")), Some(cards("D3")), None]),
            "H3"
        );
    }
}
