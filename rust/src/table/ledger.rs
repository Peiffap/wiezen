//! One cumulative visit ceiling per synthetic file. The caller owns metering
//! and the stop identity, including any extra arm or rotation coordinates.
#[derive(Default)]
pub(super) struct Ledger {
    pub limit: Option<u64>,
    pub used: u64,
}

impl Ledger {
    pub fn measure<T>(
        &mut self,
        search: impl FnOnce() -> (Result<T, String>, u64),
    ) -> Result<T, String> {
        if self.limit.is_some_and(|limit| self.used >= limit) {
            return Err(format!("0 {} 0 exhausted", self.used));
        }
        let (result, visits) = search();
        let used = self.used.checked_add(visits).ok_or("visit overflow")?;
        self.used = used;
        let excess = used.saturating_sub(self.limit.unwrap_or(u64::MAX));
        if excess != 0 {
            return Err(format!("{visits} {used} {excess} overrun"));
        }
        result.map_err(|why| format!("{visits} {used} 0 failed {why}"))
    }
}
