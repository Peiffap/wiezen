//! Shared request format for the archived solver and the current private probe.
use std::fmt::Display;

pub(super) struct Branch {
    pub id: String,
    pub seed: u64,
    pub seat: usize,
    pub action: usize,
    pub at: usize,
    pub view: String,
    pub path: Vec<usize>,
}

fn take<'a>(fields: &mut impl Iterator<Item = &'a str>) -> Result<&'a str, String> {
    fields
        .next()
        .ok_or_else(|| "incomplete terminal branch".into())
}

pub(super) fn number<T: std::str::FromStr>(field: &str) -> Result<T, String> {
    field
        .parse()
        .map_err(|_| format!("invalid number: {field}"))
}

impl Branch {
    pub fn parse(line: &str) -> Result<Self, String> {
        let mut f = line.split_whitespace();
        let id = take(&mut f)?.to_owned();
        let seed = number(take(&mut f)?)?;
        let seat = number(take(&mut f)?)?;
        let action = number(take(&mut f)?)?;
        let at = number(take(&mut f)?)?;
        let view = take(&mut f)?.to_owned();
        let path: Vec<usize> = f.map(number).collect::<Result<_, _>>()?;
        if seat >= 4 || path.get(at) != Some(&action) {
            return Err("invalid terminal actor or alternative".into());
        }
        Ok(Self {
            id,
            seed,
            seat,
            action,
            at,
            view,
            path,
        })
    }
}
impl Display for Branch {
    fn fmt(&self, out: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(
            out,
            "{} {} {} {} {} {}",
            self.id, self.seed, self.seat, self.action, self.at, self.view
        )?;
        for action in &self.path {
            write!(out, " {action}")?;
        }
        Ok(())
    }
}
