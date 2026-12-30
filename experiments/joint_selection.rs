//! Offline policy selection from the nine already settled joint profiles.
//! One choice per role and public context, never per board or counterpart.
use std::{env, fs};

type Pair = [usize; 2];
type Row = [[f64; 2]; 10];
const ARM: [[usize; 3]; 3] = [[0, 7, 5], [6, 1, 9], [4, 8, 3]];

fn read(path: &str, start: usize, n: usize) -> Vec<Row> {
    let text = fs::read_to_string(path).unwrap();
    assert!(text.contains("1 passed; 0 failed"));
    let data: Vec<_> = text
        .lines()
        .filter_map(|s| s.strip_prefix("held "))
        .enumerate()
        .map(|(i, s)| {
            let fields: Vec<_> = s
                .split_whitespace()
                .map(|s| s.parse::<f64>().unwrap())
                .collect();
            assert_eq!(fields.len(), 70);
            assert!(fields.iter().all(|v| v.is_finite()));
            assert_eq!(fields[0], (start + i) as f64);
            assert_eq!(fields[1], (i % 4) as f64);
            for row in ARM {
                for j in row {
                    assert_eq!(fields[4 + 6 * j], fields[4 + 6 * row[0]]);
                }
            }
            std::array::from_fn(|j| [fields[8 + 6 * j], fields[9 + 6 * j]])
        })
        .collect();
    assert_eq!(data.len(), n);
    data
}

// Replace only the named actor against the same counterpart. The responder
// payoff already includes the upstream probability of receiving the offer.
fn gains(x: &Row, [a, r]: Pair) -> [[f64; 2]; 3] {
    std::array::from_fn(|s| {
        [
            x[ARM[a][s]][0] - x[ARM[0][s]][0],
            x[ARM[s][r]][1] - x[ARM[s][0]][1],
        ]
    })
}

fn select(train: &[Row], opening: bool) -> Pair {
    let mut best = ([0, 0], 0.);
    for a in 0..3 {
        for r in 0..3 {
            let mut means = [[0.; 2]; 3];
            let mut n = 0.;
            for (i, x) in train.iter().enumerate() {
                if (i % 4 == 0) != opening {
                    continue;
                }
                n += 1.;
                for (sum, row) in means.iter_mut().zip(gains(x, [a, r])) {
                    sum[0] += row[0];
                    sum[1] += row[1];
                }
            }
            if means.iter().flatten().any(|&v| v < -0.05 * n) {
                continue;
            }
            let together = means[r][0] + means[a][1];
            let value = (together + means.iter().flatten().sum::<f64>() / 3.) / (2. * n);
            if value > best.1 {
                best = ([a, r], value);
            }
        }
    }
    best.0
}

fn main() {
    let mut args = env::args().skip(1);
    let train = read(&args.next().unwrap(), 12288, 192);
    let rules = [select(&train, true), select(&train, false)];
    println!("fixed {rules:?}");
    let Some(test) = args.next() else {
        return;
    };
    for (i, x) in read(&test, 16384, 768).iter().enumerate() {
        let [a, r] = rules[usize::from(i % 4 != 0)];
        let g = gains(x, [a, r]);
        println!(
            "transfer {} {} {} {} {} {} {} {} {}",
            16384 + i,
            a,
            r,
            g[0][0],
            g[0][1],
            g[r][0],
            g[a][1],
            x[ARM[a][r]][0] - x[0][0],
            x[ARM[a][r]][1] - x[0][1]
        );
    }
}

#[test]
fn fallback_and_unilateral_signs() {
    let mut x = [[0.; 2]; 10];
    assert_eq!(select(&[x], true), [0, 0]);
    x[4] = [2., -3.];
    x[5] = [-3., 2.];
    x[3] = [1., 1.];
    assert_eq!(gains(&x, [2, 2]), [[2., 2.], [0., 0.], [4., 4.]]);
    assert_eq!(select(&[x], true), [2, 2]);
    x[5][1] = -1.;
    x[7][1] = -1.;
    assert_eq!(select(&[x], true), [2, 0]);
}
