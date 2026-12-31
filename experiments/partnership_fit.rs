//! Offline joint fit. See docs/PARTNERSHIP_FIT.md for input and interpretation.
//! Branches are scored by the native game. No live advice or deal generation.
use std::{env, fs};

#[derive(Clone, Copy)]
struct View {
    strength: f64,
    gap: f64,
    before: usize,
    reply: usize,
    raise: bool,
}
#[derive(Clone, Copy)]
struct Outcome {
    points: [f64; 4],
}
struct Deal {
    ask: View,
    other: Outcome,
    replies: Vec<(View, Outcome)>,
    unjoined: Outcome,
}

// Read the two older simulation panels in which the recorded responder
// choice was binary. Reconstruct probabilities from the actor's menu.
// Never fit to a sampled coin toss, a player's name or a hidden hand.
fn read(path: &str, start: usize) -> Vec<Deal> {
    let (base, count) = match start {
        0 => (0xeda7_412c_0000_0000, 1024),
        8192 | 12288 => (0xed73_0000_0000_0000, 4096),
        _ => panic!("unknown panel"),
    };
    let text = fs::read_to_string(path).unwrap();
    let mut out = vec![];
    for (n, line) in text.lines().enumerate() {
        let mut fields = line.split_whitespace();
        let id = start + n;
        assert_eq!(fields.next().unwrap().parse::<usize>().unwrap(), id);
        let seed = fields.next().unwrap().parse::<u64>().unwrap();
        assert_eq!(seed.checked_sub(base).unwrap() / 2048, id as u64);
        let mut f: Vec<_> = fields.map(|s| s.parse::<f64>().unwrap()).collect();
        assert!(f.iter().all(|x| x.is_finite()));
        assert!(f.pop().unwrap() > 0.);
        fn end(v: &[f64]) -> Outcome {
            let points: [f64; 4] = v[..4].try_into().unwrap();
            assert_eq!(points.iter().sum::<f64>(), 0.);
            assert!(matches!(v[4], 0. | 1.));
            Outcome { points }
        }
        let (events, last) = f.split_at(f.len() - 5);
        assert!(matches!(events.len(), 18 | 27 | 36));
        let mut choices = events
            .as_chunks::<9>()
            .0
            .iter()
            .enumerate()
            .map(|(reply, v)| {
                assert!((0.0..=13.).contains(&v[0]) && (0.0..=1.).contains(&v[2]));
                if reply > 0 && (reply + 1) * 9 < events.len() {
                    assert_eq!(v[3], 52.);
                }
                let view = View {
                    strength: v[0],
                    gap: v[1],
                    before: id % 4,
                    reply,
                    raise: v[3] != 52.,
                };
                if start == 0 || reply == 0 {
                    assert!((style(ARCHIVE, view) - v[2]).abs() < 1e-12);
                } else {
                    assert!(matches!(v[2], 0. | 1.));
                }
                if reply != 0 && v[8] == 1. {
                    assert_eq!(v[4], v[4 + reply]);
                }
                (view, end(&v[4..]))
            });
        let (ask, other) = choices.next().unwrap();
        out.push(Deal {
            ask,
            other,
            replies: choices.collect(),
            unjoined: end(last),
        });
    }
    assert_eq!(out.len(), count);
    out
}

type Pair = [(f64, f64); 2];
// A fixed comparator for the December panels. Never follow changes to the
// deployed defaults. The fresh panel verifies both recorded probabilities.
const ARCHIVE: Pair = [(5.5, 0.5), (2.5, 0.125)];
fn role(v: View) -> usize {
    usize::from(v.reply > 0)
}
fn style(table: Pair, v: View) -> f64 {
    let (centre, price) = table[role(v)];
    sigmoid((v.strength - centre) / 0.6 + price * v.gap)
}
fn tables() -> Vec<Pair> {
    let shifts = [-0.5, 0., 0.5];
    shifts
        .into_iter()
        .flat_map(|a| {
            shifts
                .into_iter()
                .map(move |b| [(5. + a, 0.25), (3. + b, 0.25)])
        })
        .collect()
}
// An assignment is made before the deal, when neither player knows who
// will volunteer. Both policies see just their own pre-action view.
type Model = [[f64; 5]; 2];
fn x(v: View) -> [f64; 5] {
    [
        1.,
        (v.strength - 3.25) / 2.,
        v.before as f64 / 1.5 - 1.,
        if v.reply == 0 {
            0.
        } else {
            v.reply as f64 - 2.
        },
        f64::from(v.raise),
    ]
}
fn sigmoid(z: f64) -> f64 {
    1. / (1. + (-z).exp())
}
fn prob(p: &Model, v: View) -> f64 {
    sigmoid(x(v).into_iter().zip(p[role(v)]).map(|(x, b)| x * b).sum())
}
// Relative to every non-invitation branch, the assigned pair can earn
// a*A + sum (a*r_i*B_i). Reaching responder i depends on prior replies.
// The same a occurs in every term, so a change to the listener changes
// the gradient for asking even before any difference in played cards.
#[derive(Default, Clone, Copy)]
struct Term {
    solo: f64,
    both: f64,
    reached: f64,
    target: f64,
}
#[derive(Default)]
struct Row {
    terms: [Term; 4],
}
fn prepare(d: &Deal, tables: &[Pair]) -> Row {
    let mut row = Row::default();
    let w = 1. / tables.len() as f64;
    for &t in tables {
        let a = style(t, d.ask);
        let mut pts = d.unjoined.points;
        let mut reach = 1.;
        let mut reached = [0.; 3];
        for (i, (v, _)) in d.replies.iter().enumerate() {
            reached[i] = reach;
            reach *= 1. - style(t, *v);
        }
        for (i, (v, y)) in d.replies.iter().enumerate().rev() {
            let r = i + 1;
            let u = style(t, *v);
            let own = y.points[r] - pts[r];
            let together = own + y.points[0] - pts[0];
            let z = w * reached[i] / 3.;
            let h = &mut row.terms[r];
            h.solo += z * a * own;
            h.both += z * together;
            h.reached += z * a;
            h.target += z * a * u;
            row.terms[0].both -= z * u * together;
            for (p, q) in pts.iter_mut().zip(y.points) {
                *p += u * (q - *p);
            }
        }
        let h = &mut row.terms[0];
        h.solo += w * (pts[0] - d.other.points[0]);
        // The average sum of the asker and one of three seats is 2/3
        // of the asker's points on the same zero-sum settlement.
        h.both += w * (2. / 3.) * (pts[0] - d.other.points[0]);
        h.reached += w;
        h.target += w * a;
    }
    row
}
fn evaluate(data: &[Deal], rows: &[Row], p: &Model, anchor: f64) -> ([f64; 4], Model) {
    assert_eq!(data.len(), rows.len());
    let mut metrics = [0.; 4];
    let mut grad = Model::default();
    let mut penalty = 0.;
    for (d, row) in data.iter().zip(rows) {
        let a = prob(p, d.ask);
        let a0 = style(ARCHIVE, d.ask);
        let open = row.terms[0];
        let mut b = open.both;
        metrics[0] += (a - a0) * open.solo;
        metrics[2] += (a - a0) * open.both;
        let mut add = |v: View, u: f64, g: f64| {
            let h = row.terms[v.reply];
            penalty +=
                h.target * u.max(1e-30).ln() + (h.reached - h.target) * (1. - u).max(1e-30).ln();
            let slope = 0.5 * g * u * (1. - u) + anchor * (h.target - h.reached * u);
            for (dst, f) in grad[role(v)].iter_mut().zip(x(v)) {
                *dst += slope * f;
            }
        };
        for &(v, _) in &d.replies {
            let u = prob(p, v);
            let u0 = style(ARCHIVE, v);
            let h = row.terms[v.reply];
            metrics[1] += (u - u0) * h.solo;
            metrics[2] += (a * u - a0 * u0) * h.both;
            b += u * h.both;
            add(v, u, h.solo + a * h.both);
        }
        add(d.ask, a, open.solo + b);
    }
    metrics[3] = 0.5 * (metrics[0] + metrics[1] + metrics[2]) + anchor * penalty;
    let n = data.len() as f64;
    for m in &mut metrics {
        *m /= n;
    }
    for g in grad.iter_mut().flatten() {
        *g /= n;
    }
    (metrics, grad)
}
fn train(ds: &[Deal], rows: &[Row], strength: f64) -> Model {
    let mut m = [
        [-1.75 / 0.6, 2. / 0.6, 0., 0., 0.],
        [0.25 / 0.6, 2. / 0.6, 0., 0., 0.],
    ];
    // Simultaneous ascent, evaluating the joint objective at each step.
    for _ in 0..300 {
        let (v, g) = evaluate(ds, rows, &m, strength);
        let mut step = 4.;
        loop {
            let mut next = m;
            for r in 0..2 {
                for j in 0..5 {
                    next[r][j] += step * g[r][j];
                }
            }
            if next.iter().all(|r| r[1] >= 0.) && evaluate(ds, rows, &next, strength).0[3] >= v[3] {
                m = next;
                break;
            }
            step *= 0.5;
            if step < 1e-7 {
                return m;
            }
        }
    }
    m
}
// Keep every assigned responder, prefix and simulated style together
// when estimating uncertainty. Two-sided 97.5% normal intervals per mean.
fn confirm(ds: &[Deal], model: &Model) {
    let offsets = [-0.4_f64, -0.15, 0.15, 0.4];
    let actor = |centre: f64, d: f64| (centre + d, if d.abs() > 0.3 { 0.175 } else { 0.375 });
    let styles: Vec<_> = offsets
        .into_iter()
        .flat_map(|a| {
            offsets
                .into_iter()
                .map(move |b| [actor(5., a), actor(3., b)])
        })
        .collect();
    let mut sum = [0.; 3];
    let mut sum_sq = [0.; 3];
    for d in ds {
        let v = evaluate(std::slice::from_ref(d), &[prepare(d, &styles)], model, 0.).0;
        for i in 0..3 {
            sum[i] += v[i];
            sum_sq[i] += v[i] * v[i];
        }
    }
    let n = ds.len() as f64;
    for (i, key) in ["ask", "reply", "pair"].iter().enumerate() {
        let mean = sum[i] / n;
        let half = 2.2414 * ((sum_sq[i] - n * mean * mean) / (n * (n - 1.))).sqrt();
        println!(
            "{key} {mean:+.6} [{:+.6}, {:+.6}]",
            mean - half,
            mean + half
        );
    }
}

fn main() {
    let args: Vec<_> = env::args().collect();
    assert!(
        matches!(args.len(), 3 | 4),
        "supply replication.train replication.test [fresh]"
    );
    let data = read(&args[1], 8192);
    let validation = read(&args[2], 12288);
    let tables = tables();
    let prepare_rows = |ds: &[Deal]| ds.iter().map(|d| prepare(d, &tables)).collect::<Vec<_>>();
    let rows = prepare_rows(&data);
    let dev = prepare_rows(&validation);
    let mut frozen = None;
    for anchor in [1., 2., 4., 8.] {
        let model = train(&data, &rows, anchor);
        if anchor == 1. {
            frozen = Some(model);
        }
        let [ask, reply, pair, _] = evaluate(&validation, &dev, &model, anchor).0;
        println!(
            "anchor={anchor} ask={ask:+.6} reply={reply:+.6} pair={pair:+.6} policy {model:?}"
        );
    }
    if let Some(path) = args.get(3) {
        confirm(&read(path, 0), &frozen.unwrap());
    }
}

#[test]
fn simultaneous_change_matches_four_explicit_outcomes() {
    let ask = View {
        strength: 4.7,
        gap: 0.5,
        before: 1,
        reply: 0,
        raise: false,
    };
    let first = View {
        strength: 3.2,
        reply: 1,
        ..ask
    };
    let second = View {
        strength: 2.6,
        reply: 2,
        raise: true,
        ..ask
    };
    let d = Deal {
        ask,
        other: Outcome {
            points: [-2., 2., -2., 2.],
        },
        replies: vec![
            (
                first,
                Outcome {
                    points: [4., 4., -4., -4.],
                },
            ),
            (
                second,
                Outcome {
                    points: [-6., 6., -6., 6.],
                },
            ),
        ],
        unjoined: Outcome {
            points: [3., 3., 3., -9.],
        },
    };
    let t = [(4.5, 0.25), (3.5, 0.25)];
    let row = prepare(&d, &[t]);
    let data = [d];
    let rows = [row];
    let model = [[-2., 2., 0.2, 0., -0.1], [0.2, 2., 0.3, -0.05, 0.1]];
    let (metrics, g) = evaluate(&data, &rows, &model, 2.);
    // Seat 3 cannot join here. Its assignment still counts. Pay both
    // seats after the outside action, first join, second join or raise.
    let pair = |p: &dyn Fn(View) -> f64| {
        let a = p(ask);
        let x = style(t, first);
        let y = style(t, second);
        let with_one = a * (8. * p(first) + (1. - p(first)) * (1. - y) * 6.);
        let with_two = (1. - a) * (-4.) + a * (1. - x) * (-12. * p(second) + (1. - p(second)) * 6.);
        let with_three = a * (1. - x) * (1. - y) * (-6.);
        (with_one + with_two + with_three) / 3.
    };
    assert!((metrics[2] - pair(&|v| prob(&model, v)) + pair(&|v| style(ARCHIVE, v))).abs() < 1e-12);
    for (r, role_grad) in g.iter().enumerate() {
        for (j, slope) in role_grad.iter().enumerate() {
            let mut m = model;
            let score = |p: &Model| evaluate(&data, &rows, p, 2.).0[3];
            m[r][j] += 1e-5;
            let hi = score(&m);
            m[r][j] -= 2e-5;
            let lo = score(&m);
            assert!(((hi - lo) / 2e-5 - slope).abs() < 1e-7);
        }
    }
}
