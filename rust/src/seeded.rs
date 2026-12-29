//! A position archive stores a seed and actions, not a copy of the deal.
//! Keep the draw widths, rejection boundaries and shuffle order used to
//! create those archives, independent of rand's evolving range optimizations.
use rand::{rngs::StdRng, RngExt};

// Multiply a full-width random word by the number of choices. The upper
// word selects a bucket. Keeping a multiple of the bound in the low word
// gives each bucket equal probability. Changing the cutoff even to another
// unbiased one would change the number of draws consumed by later seats.
macro_rules! ticket {
    ($name:ident, $word:ty) => {
        #[inline]
        pub(crate) fn $name(rng: &mut StdRng, count: $word) -> $word {
            debug_assert_ne!(count, 0);
            let limit = count << count.leading_zeros();
            loop {
                let word = rng.random::<$word>();
                let (low, high) = word.carrying_mul(count, 0);
                #[cfg(all(test, feature = "rl"))]
                crate::sampling::private_audit::ticket(
                    <$word>::BITS,
                    count.into(),
                    word.into(),
                    low < limit,
                );
                if low < limit {
                    return high;
                }
            }
        }
    };
}

ticket!(ticket128, u128);
ticket!(ticket64, u64);
ticket!(ticket32, u32);

/// Slice selection always consumed a 32-bit word, even on 64-bit machines.
pub(crate) fn shuffle<T>(values: &mut [T], rng: &mut StdRng) {
    for i in (1..values.len()).rev() {
        let j = ticket32(rng, (i + 1) as u32) as usize;
        values.swap(i, j);
    }
}

#[cfg(feature = "rl")]
pub(crate) fn pick<'a, T>(values: &'a [T], rng: &mut StdRng) -> Option<&'a T> {
    (!values.is_empty()).then(|| &values[ticket32(rng, values.len() as u32) as usize])
}

/// The scenario generator uses 64-bit lengths rather than slice indices.
#[cfg(feature = "rl")]
pub(crate) fn length(rng: &mut StdRng, range: std::ops::Range<usize>) -> usize {
    range.start + ticket64(rng, range.len() as u64) as usize
}
