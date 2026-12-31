//! Read-only witness for the raw u64 stream in 6c575c6:rust/src/table/tournament.rs.
use rand::{rngs::StdRng, Rng, SeedableRng};
use std::fs::{self, File};
use std::io::{BufReader, Read};

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let seeds = fs::read_to_string(std::env::var("WIEZEN_HISTORY_SEEDS")?)?;
    let mut keys = BufReader::new(File::open(std::env::var("WIEZEN_HISTORY_KEYS")?)?);
    let mut last = None;
    let mut count = 0;
    for (row, line) in seeds.lines().enumerate() {
        let seed: u64 = line.parse()?;
        if line != seed.to_string() || last.is_some_and(|p| seed <= p) {
            return Err(format!("invalid seed at row {row}").into());
        }
        last = Some(seed);
        let mut bytes = [0; 130 * 8];
        keys.read_exact(&mut bytes)?;
        let mut words = bytes
            .chunks_exact(8)
            .map(|w| u64::from_le_bytes(w.try_into().unwrap()));
        let root = seed ^ 0x9d8f8c7c40e;
        if words.next() != Some(seed) || words.next() != Some(root) {
            return Err(format!("wrong deal or root at row {row}").into());
        }
        let mut stream = StdRng::seed_from_u64(root);
        for (ordinal, key) in words.enumerate() {
            if stream.gen::<u64>() != key {
                return Err(format!("stream mismatch at row {row} ordinal {ordinal}").into());
            }
        }
        count = row + 1;
    }
    if last.is_none() || keys.read(&mut [0])? != 0 {
        return Err("empty or trailing records".into());
    }
    println!("verified {count} 128");
    Ok(())
}
