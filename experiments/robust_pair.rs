//! Offline joint optimisation from a complete, paired Rust response tree.
//! rustc --edition 2021 -O experiments/robust_pair.rs -o /tmp/pair
use std::{env, fmt, fs};

#[derive(Clone, Copy, Debug, PartialEq)]
enum Rule {
    Reference,
    Context([f64; 6]),
    Soft(f64, f64, f64), // centre, price coefficient, share of new rule
}
use Rule::*;
impl fmt::Display for Rule {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Context(c) => write!(f, "context {c:.4?}"),
            Reference => write!(f, "deployed"),
            Soft(t, p, w) => write!(f, "centre {t}, points coefficient {p}, mix {w}"),
        }
    }
}

#[derive(Clone, Copy, Default)]
struct View {
    strength: f64,
    gap: f64,
    reference: f64,
    before: usize,
    reply: usize,
    raise: bool,
}
impl View {
    // Counts come from the public prefix. The alternative and price use
    // this seat's search only. The six weights are shared across positions.
    fn features(self) -> [f64; 6] {
        let centre = if self.reply == 0 { 5. } else { 3. };
        [
            1.,
            ((self.strength - centre) / 2.).clamp(-1., 1.),
            (self.gap / 6.).clamp(-1., 1.),
            self.before as f64 / 1.5 - 1.,
            self.reply.saturating_sub(1) as f64 / 2.,
            f64::from(self.raise),
        ]
    }
    fn adjusted(self, c: [f64; 6]) -> f64 {
        let delta: f64 = self.features().iter().zip(c).map(|(x, b)| x * b).sum();
        let base = if self.reply == 0 { 5. } else { 3. };
        1. / (1. + ((base - self.strength) / 0.6 - 0.25 * self.gap - delta).exp())
    }
    fn rate(self, r: Rule) -> f64 {
        match r {
            Reference => self.reference,
            Context(c) => (self.reference + self.adjusted(c)) / 2.,
            Soft(t, p, w) => {
                self.reference * (1. - w)
                    + w / (1. + ((t - self.strength) / 0.6 - p * self.gap).exp())
            }
        }
    }
}

#[derive(Clone, Copy, Default)]
struct Outcome {
    points: [f64; 4],
    standing: bool,
}
struct Deal {
    ask: View,
    other: Outcome,
    replies: Vec<(View, Outcome)>,
    unjoined: Outcome,
}
fn read(path: &str, start: usize, count: usize) -> Vec<Deal> {
    let text = fs::read_to_string(path).unwrap();
    let mut deals = vec![];
    for (i, s) in text.lines().enumerate() {
        let mut fields = s.split_whitespace();
        let k = start + i;
        assert_eq!(fields.next().unwrap().parse::<usize>().unwrap(), k);
        let seed = fields.next().unwrap().parse::<u64>().unwrap();
        assert_eq!((seed - 0xed73_0000_0000_0000) / 2048, k as u64);
        let mut x: Vec<_> = fields.map(|s| s.parse::<f64>().unwrap()).collect();
        assert!(x.iter().all(|n| n.is_finite()));
        assert!(x.pop().unwrap() > 0.);
        fn end(v: &[f64]) -> Outcome {
            let points: [f64; 4] = v[..4].try_into().unwrap();
            assert_eq!(points.iter().sum::<f64>(), 0.);
            assert!(matches!(v[4], 0. | 1.));
            Outcome {
                points,
                standing: v[4] == 1.,
            }
        }
        let (prefix, last) = x.split_at(x.len() - 5);
        assert!(prefix.len().is_multiple_of(9) && (18..=36).contains(&prefix.len()));
        let mut events = prefix.chunks_exact(9).enumerate().map(|(j, v)| {
            assert!((0.0..=13.).contains(&v[0]) && (0.0..=1.).contains(&v[2]));
            let view = View {
                strength: v[0],
                gap: v[1],
                reference: v[2],
                before: k % 4,
                reply: j,
                raise: v[3] != 52.,
            };
            let outcome = end(&v[4..]);
            if j == 0 {
                assert!((view.rate(Soft(5.5, 0.5, 1.)) - view.reference).abs() < 1e-12);
            } else {
                assert!(matches!(view.reference, 0. | 1.));
                if (j + 1) * 9 < prefix.len() {
                    assert_eq!(v[3], 52.);
                }
                if outcome.standing {
                    assert_eq!(outcome.points[0], outcome.points[j]);
                }
            }
            (view, outcome)
        });
        let (ask, other) = events.next().unwrap();
        let unjoined = end(last);
        assert!(!unjoined.standing);
        deals.push(Deal {
            ask,
            other,
            replies: events.collect(),
            unjoined,
        });
    }
    assert_eq!(deals.len(), count);
    deals
}

type Pair = [Rule; 2];
const REF: Pair = [Reference; 2];
fn population(test: bool) -> Vec<Pair> {
    let delta: &[f64] = if test {
        &[-0.4, -0.15, 0.15, 0.4]
    } else {
        &[-0.5, 0., 0.5]
    };
    let mut pairs = vec![];
    for &a in delta {
        for &b in delta {
            let responsiveness = |d: f64| {
                if !test {
                    0.25
                } else if d.abs() > 0.3 {
                    0.175
                } else {
                    0.375
                }
            };
            pairs.push([
                Soft(5. + a, responsiveness(a), 1.),
                Soft(3. + b, responsiveness(b), 1.),
            ]);
        }
    }
    if !test {
        pairs.push(REF);
    }
    pairs
}

// Backward induction here integrates the frozen local action probabilities.
// No max over outcomes, and no choice depends on another seat's hand.
impl Deal {
    fn gains(&self, pair: Pair, table: Pair) -> [f64; 2] {
        self.margins(pair, table, |_, _| {})
    }
    fn margins(&self, pair: Pair, table: Pair, mut on_choice: impl FnMut(View, f64)) -> [f64; 2] {
        // Probability that a particular responder gets the option, before
        // changing just that seat. Even a player never reached counts.
        let mut reach = [0.; 3];
        let mut mass = self.ask.rate(table[0]) / 3.;
        for (i, (v, _)) in self.replies.iter().enumerate() {
            reach[i] = mass;
            mass *= 1. - v.rate(table[1]);
        }
        let mut next = self.unjoined.points;
        let mut change = 0.;
        for (i, (view, end)) in self.replies.iter().enumerate().rev() {
            let q = view.rate(table[1]);
            on_choice(*view, reach[i] * (end.points[i + 1] - next[i + 1]));
            let delta = view.rate(pair[1]) - view.reference;
            change = (1. - q) * change + delta * (end.points[i + 1] - next[i + 1]);
            for (p, s) in next.iter_mut().zip(end.points) {
                *p += q * (s - *p);
            }
        }
        on_choice(self.ask, next[0] - self.other.points[0]);
        [
            (self.ask.rate(pair[0]) - self.ask.reference) * (next[0] - self.other.points[0]),
            self.ask.rate(table[0]) * change / 3.,
        ]
    }

    fn counts(&self, pair: Pair) -> [f64; 6] {
        let ask = self.ask.rate(pair[0]);
        let mut reach = ask;
        let mut totals = [ask, 0., 0., 0., ask * self.ask.strength, 0.];
        for (v, end) in &self.replies {
            let q = reach * v.rate(pair[1]);
            reach -= q;
            totals[1] += q;
            totals[5] += q * v.strength;
            if end.standing {
                totals[2] += q;
                if end.points[0] > 0. {
                    totals[3] += q;
                }
            }
        }
        totals
    }
}

fn average<const N: usize>(deals: &[Deal], f: impl Fn(&Deal) -> [f64; N]) -> [f64; N] {
    let mut sum = [0.; N];
    for d in deals {
        for (s, x) in sum.iter_mut().zip(f(d)) {
            *s += x;
        }
    }
    sum.map(|x| x / deals.len() as f64)
}

fn grid(ask: bool) -> Vec<Rule> {
    let mut v = vec![Reference];
    let centre = if ask { 5. } else { 3. };
    for dt in [-0.5, 0., 0.5, 1.] {
        for price in [0.125, 0.25, 0.5, 1.] {
            for &mix in if ask { &[1.][..] } else { &[0.5, 1.][..] } {
                let rule = Soft(centre + dt, price, mix);
                if !ask || rule != Soft(5.5, 0.5, 1.) {
                    v.push(rule);
                }
            }
        }
    }
    v
}

fn learn(train: &[Deal]) -> Pair {
    let tables = population(false);
    let mut best = (0., REF);
    // Each unilateral external gain depends on one candidate only.
    let external = |r: Rule, role: usize| {
        let mut p = REF;
        p[role] = r;
        let mut worst = 0_f64;
        let mut sum = 0.;
        for &t in &tables {
            let score = average(train, |d| d.gains(p, t))[role];
            sum += score;
            worst = worst.min(score);
        }
        0.5 * sum / tables.len() as f64 + 0.25 * worst
    };
    let joiners: Vec<_> = grid(false)
        .into_iter()
        .map(|r| (r, external(r, 1)))
        .collect();
    for a in grid(true) {
        let u = external(a, 0);
        for &(r, v) in &joiners {
            let p = [a, r];
            let common = average(train, |d| d.gains(p, p));
            let x = u + 0.5 * common[0];
            let y = v + 0.5 * common[1];
            if x >= 0. && y >= 0. && x + y > best.0 {
                best = (x + y, p);
            }
        }
    }
    best.1
}

fn report(test: &[Deal], pair: Pair) {
    let tables = population(true);
    let mut minimum = [f64::INFINITY; 2];
    for &table in &tables {
        let s = average(test, |d| d.gains(pair, table));
        println!(
            "style {} / {}   {:+.5} {:+.5}",
            table[0], table[1], s[0], s[1]
        );
        for j in 0..2 {
            minimum[j] = minimum[j].min(s[j]);
        }
    }
    println!("Worst per role {:+.5} {:+.5}", minimum[0], minimum[1]);
    for (name, t) in [
        ("Unseen styles", &tables[..]),
        ("Reference", &[REF][..]),
        ("Fitted counterpart", &[pair][..]),
    ] {
        let rows: Vec<_> = test
            .iter()
            .map(|d| {
                let mut u = [0.; 2];
                for &style in t {
                    for (s, x) in u.iter_mut().zip(d.gains(pair, style)) {
                        *s += x / t.len() as f64;
                    }
                }
                u
            })
            .collect();
        for (j, role) in ["Asker", "Responder"].into_iter().enumerate() {
            let mut mean = 0.;
            let mut variance = 0.;
            let n = (rows.len() / 4) as f64;
            for k in 0..4 {
                let values = rows.iter().skip(k).step_by(4).map(|p| p[j]);
                let m = values.clone().sum::<f64>() / n;
                mean += m / 4.;
                variance += values.map(|x| (x - m).powi(2)).sum::<f64>() / (16. * n * (n - 1.));
            }
            // Bonferroni normal approximation for the two primary roles.
            let width = 2.241403 * variance.sqrt();
            let wins = rows.iter().filter(|x| x[j] > 0.).count();
            let losses = rows.iter().filter(|x| x[j] < 0.).count();
            let worst = rows
                .iter()
                .enumerate()
                .min_by(|a, b| a.1[j].total_cmp(&b.1[j]))
                .unwrap();
            println!(
                "{name} · {role} {mean:+.5} [{:+.5}, {:+.5}] ({wins} gains, {losses} losses) worst row {} ({:+.4})",
                mean - width,
                mean + width,
                worst.0,
                worst.1[j]
            );
        }
    }
    for (name, p) in [
        ("Deployed", REF),
        ("Asker only", [pair[0], Reference]),
        ("Responder only", [Reference, pair[1]]),
        ("Joint", pair),
    ] {
        let [q, j, s, w, a, b] = average(test, |d| d.counts(p));
        println!("{name} · ask {:.1}% · ever join given ask {:.1}% · stand given join {:.1}% · made given stand {:.1}% · expected personal tricks {:.2}/{:.2}",100.*q,100.*j/q,100.*s/j,100.*w/s,a/q,b/j);
    }
}
// Simultaneous unilateral updates against a frozen partner distribution.
// One half of the opponent mass stays external at every iteration.
fn gradient(train: &[Deal], c: [[f64; 6]; 2], tables: &[Pair]) -> [[f64; 6]; 2] {
    let pair = c.map(Context);
    let mut grad = [[0.; 6]; 2];
    for d in train {
        for &table in tables {
            d.margins(pair, table, |view, advantage| {
                let j = usize::from(view.reply != 0);
                let prob = view.adjusted(c[j]);
                let slope = 0.5 * prob * (1. - prob) * advantage;
                for (g, x) in grad[j].iter_mut().zip(view.features()) {
                    *g += slope * x;
                }
            });
        }
    }
    grad.map(|r| r.map(|g| g / (tables.len() * train.len()) as f64))
}

fn contextual(train: &[Deal]) -> Pair {
    let external = population(false);
    let mut c = [[0.; 6]; 2];
    for _ in 0..16 {
        let a = gradient(train, c, &external);
        let b = gradient(train, c, &[c.map(Context)]);
        for j in 0..2 {
            for i in 0..6 {
                c[j][i] = (0.9 * c[j][i] + (a[j][i] + b[j][i]) * 0.5).clamp(-0.75, 0.75);
            }
        }
    }
    c.map(Context)
}

fn main() {
    let args: Vec<_> = env::args().collect();
    let (start, n) = match args[1].as_str() {
        "screen" => (0, 512),
        "replication" => (8192, 4096),
        _ => panic!("unknown split"),
    };
    let train = read(&args[2], start, n);
    let pair = if args.get(4).map(String::as_str) == Some("context") {
        contextual(&train)
    } else {
        learn(&train)
    };
    println!("Fit on {n} · Vraag {} · Meegaan {}", pair[0], pair[1]);
    let test = read(&args[3], start + n, n);
    println!(
        "Held out {} boards · {} reply decisions",
        n,
        test.iter().map(|x| x.replies.len()).sum::<usize>()
    );
    report(&test, pair);
}

#[cfg(test)]
mod tests {
    use super::*;
    fn joined(k: usize) -> Outcome {
        let mut points = [-3.; 4];
        points[0] = 3.;
        points[k] = 3.;
        Outcome {
            points,
            standing: true,
        }
    }
    fn fixture() -> Deal {
        let v = View {
            strength: 3.,
            gap: 0.,
            reference: 0.,
            reply: 1,
            ..Default::default()
        };
        Deal {
            ask: View {
                strength: 5.,
                gap: 0.,
                reference: 0.5,
                ..Default::default()
            },
            other: Outcome::default(),
            replies: vec![(v, joined(1)), (v, joined(2)), (v, joined(3))],
            unjoined: Outcome::default(),
        }
    }
    #[test]
    fn response_reach_and_later_join_are_conditional() {
        let d = fixture();
        let p = [Reference, Soft(3., 0.25, 1.)];
        assert_eq!(d.counts(p)[..4], [0.5, 0.4375, 0.4375, 0.4375]);
        // A later partnership costs the earlier defender three.
        assert_eq!(
            d.gains(p, p)[1],
            0.5 * (0.5 * 5.25 + 0.25 * 4.5 + 0.125 * 3.) / 3.
        );
        assert_eq!(d.gains(p, REF)[1], 0.75);
        assert_eq!(d.gains(REF, p), [0.; 2]);
    }
    #[test]
    fn overcall_closes_the_offer_and_failed_contract_counts() {
        let mut d = fixture();
        d.replies.truncate(1);
        d.replies[0].1.points = [-3., -3., 3., 3.];
        let p = [Reference, Soft(3., 0.25, 1.)];
        assert_eq!(d.counts(p)[..4], [0.5, 0.25, 0.25, 0.]);
        assert_eq!(d.gains(p, p)[1], -0.25);
        assert_eq!(learn(&[d])[1], Reference);
    }
    #[test]
    fn derivatives_include_reach_and_later_join() {
        let mut d = fixture();
        for (i, (view, _)) in d.replies.iter_mut().enumerate() {
            view.reply = i + 1;
            view.before = 2;
            view.gap = i as f64;
            view.strength += 0.1;
        }
        d.replies[2].0.raise = true;
        let c = [[0.13; 6]; 2];
        let table = c.map(Context);
        let g = gradient(std::slice::from_ref(&d), c, &[table]);
        for role in 0..2 {
            for i in 0..6 {
                let payoff = |step: f64| {
                    let mut z = c;
                    z[role][i] += step;
                    d.gains(z.map(Context), table)[role]
                };
                assert!(((payoff(1e-5) - payoff(-1e-5)) / 2e-5 - g[role][i]).abs() < 1e-8);
            }
        }
    }
    #[test]
    fn evaluation_styles_are_distinct() {
        let train = population(false);
        assert_eq!(population(true).len(), 16);
        assert!(population(true).iter().all(|p| !train.contains(p)));
    }
}
