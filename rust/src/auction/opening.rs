//! Frozen conditional logit fitted to 1,130 synthetic opening menus.
//! Given that the bidder did not ask, how likely were they to pass
//! instead of choosing one of the higher contracts?
use super::*;

const BIAS: [f64; 26] = [
    3.224598289733316,
    0.9470549924905692,
    -0.15369869546371612,
    -0.05715747450478258,
    -0.18746383011323056,
    -0.009450591623258807,
    -0.18623735216527856,
    -0.1870401867023553,
    -0.18746383011323056,
    -0.18783540481696065,
    -0.18623735216527856,
    -0.1870401867023553,
    -0.18746383011323056,
    -0.18783540481696065,
    -0.18623735216527856,
    -0.1870401867023553,
    -0.18746383011323056,
    -0.18783540481696065,
    0.12404987650925967,
    -0.23048055838310566,
    -0.2354792078359156,
    -0.2355377875515555,
    -0.23588858561098683,
    -0.2360524169246503,
    -0.23438184466423612,
    -0.23438184466423612,
];
const POSITION: [[f64; 5]; 4] = [
    [
        1.4680815796050612,
        0.4189971176622041,
        -1.1108005536132115,
        -0.09790967910388206,
        -0.6783684645501826,
    ],
    [
        0.9479317686813495,
        0.33571968610706304,
        -0.8592313623068824,
        0.015800179483535605,
        -0.4402202719650669,
    ],
    [
        0.656699399230962,
        0.0705173242562491,
        -0.46004330925434517,
        -0.0668000179344738,
        -0.2003733962983921,
    ],
    [
        0.15188554221594328,
        0.12182086446505261,
        -0.22342568792403159,
        0.04247883568097403,
        -0.09275955443793849,
    ],
];
const SLOPE: [[f64; 7]; 5] = [
    [
        0.4823411915670498,
        -0.19632016703741534,
        -0.5901942921863849,
        -0.14763531870376279,
        0.20947479637449443,
        -0.3571708942831252,
        -0.6232288273816952,
    ],
    [
        -0.7874931114121523,
        0.17936899262661754,
        0.5984412088348988,
        -0.002837173670429998,
        -0.33588871775774204,
        0.07583496876345551,
        -0.23729379679231982,
    ],
    [
        0.45947258313512096,
        0.16791290497702802,
        -0.3754413440033661,
        0.3734697003455821,
        0.35887312615474465,
        0.2077763440267073,
        0.4208671002216689,
    ],
    [
        -0.41403618431372574,
        -0.24563230601837244,
        0.5719952175194934,
        -0.025743100470023695,
        -0.13916735702079497,
        0.13381350571124606,
        0.22781979721491308,
    ],
    [
        0.2597155210237059,
        0.09467057545214293,
        -0.2048007901646428,
        0.029321319082945253,
        0.0826877966219842,
        -0.0602539242182845,
        0.21183572673743428,
    ],
];

fn features(hand: Hand, suit: Suit) -> [f64; 7] {
    let mut lengths = [0u8; 4];
    let mut x = [0.; 7];
    for c in hand.cards() {
        lengths[c.suit as usize] += 1;
        let high = (c.rank as usize).saturating_sub(Rank::Ten as usize) as f64;
        x[0] += high / 4.;
        x[1] += f64::from(c.rank == Rank::Ace);
        x[2] += f64::from(c.rank <= Rank::Four) / 2.;
        if c.suit == suit {
            x[3] += 0.5;
            x[4] += high / 3.;
        }
    }
    x[5] = f64::from(lengths.into_iter().max().unwrap()) / 2.;
    x[6] = lengths.into_iter().filter(|n| *n <= 1).count() as f64;
    let center = [2.5, 1., 1.5, 1.625, 0.83, 2.4, 0.6];
    std::array::from_fn(|i| x[i] - center[i])
}

fn conditional_pass(prefix: AuctionState, seat: u8, hand: Hand) -> f64 {
    use BidAction::*;
    let position = usize::from((seat + 3 - prefix.dealer) % 4);
    let inputs =
        [Suit::Hearts, Suit::Clubs, Suit::Diamonds, Suit::Spades].map(|s| features(hand, s));
    let mut pass = 0.;
    let mut total = 0.;
    for b in prefix.legal_bids() {
        let suit = b.trump.unwrap_or(prefix.turned.suit) as usize;
        let (index, family) = match b.action {
            Vraag => continue,
            Pass => (0, 0),
            Piccolo => (1, 1),
            Abondance(n) => (2 + 4 * usize::from(n - 9) + suit, 2),
            Miserie => (18, 3),
            MiserieOpTafel => (19, 3),
            Solo => (20 + b.trump.map_or(4, |s| s as usize), 4),
            SoloSlim => (25, 4),
            _ => unreachable!("only opening menus"),
        };
        let logit = BIAS[index]
            + POSITION[position][family]
            + inputs[suit]
                .iter()
                .zip(SLOPE[family])
                .map(|(x, w)| x * w)
                .sum::<f64>();
        let weight = logit.exp();
        total += weight;
        if b.action == Pass {
            pass = weight;
        }
    }
    pass / total
}

pub(super) fn weight(history: &[Observation], deal: &[Hand; 4]) -> Result<f64, String> {
    let mut weight = 1.;
    for &(prefix, seat, bid) in history {
        debug_assert_eq!(bid.action, BidAction::Pass);
        let hand = deal[seat as usize];
        let t = convention::potential(prefix, seat, hand)?;
        // Frozen population model. A passer could also have asked.
        let ask = 1. / (1. + (-(t - 5.) / 0.6).exp());
        weight *= (1. - ask) * conditional_pass(prefix, seat, hand);
    }
    Ok(weight)
}
