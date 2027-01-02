//! Compact the fixed owners of one suit into the relative order of its live ranks.

pub(super) struct Owners(#[cfg(any(target_arch = "x86", target_arch = "x86_64"))] [u32; 4]);

#[cfg(any(target_arch = "x86", target_arch = "x86_64"))]
const fn spread(mut bits: u32) -> u32 {
    bits = (bits | (bits << 8)) & 0x00ff_00ff;
    bits = (bits | (bits << 4)) & 0x0f0f_0f0f;
    bits = (bits | (bits << 2)) & 0x3333_3333;
    (bits | (bits << 1)) & 0x5555_5555
}

#[cfg(any(target_arch = "x86", target_arch = "x86_64"))]
const fn mask(ranks: u32) -> u32 {
    let even = spread(ranks.reverse_bits() >> 19);
    even | (even << 1)
}

#[cfg(any(target_arch = "x86", target_arch = "x86_64"))]
const fn selections() -> [u32; 8192] {
    let mut keys = [0; 8192];
    let mut i = 0;
    while i < keys.len() {
        keys[i] = mask(i as u32);
        i += 1;
    }
    keys
}

#[cfg(any(target_arch = "x86", target_arch = "x86_64"))]
static SELECTION: [u32; 8192] = selections();

impl Owners {
    pub(super) fn available() -> bool {
        #[cfg(any(target_arch = "x86", target_arch = "x86_64"))]
        return std::is_x86_feature_detected!("bmi2");
        #[cfg(not(any(target_arch = "x86", target_arch = "x86_64")))]
        false
    }

    pub(super) fn new(hands: [crate::Hand; 4]) -> Option<Self> {
        #[cfg(any(target_arch = "x86", target_arch = "x86_64"))]
        let packed = Self::available().then(|| {
            Self(std::array::from_fn(|suit| {
                let ranks =
                    |bits: u64| (((bits >> (13 * suit)) & 8191) as u32).reverse_bits() >> 19;
                let lo = ranks(hands[1].0 | hands[3].0);
                let hi = ranks(hands[2].0 | hands[3].0);
                spread(lo) | (spread(hi) << 1)
            }))
        });
        #[cfg(not(any(target_arch = "x86", target_arch = "x86_64")))]
        let packed = {
            let _ = hands;
            None
        };
        packed
    }

    #[cfg(any(target_arch = "x86", target_arch = "x86_64"))]
    pub(super) fn relative(&self, suit: usize, bits: usize) -> u32 {
        #[cfg(target_arch = "x86")]
        use core::arch::x86::_pext_u32;
        #[cfg(target_arch = "x86_64")]
        use core::arch::x86_64::_pext_u32;
        // Construction checks BMI2 support. Extract complete two-bit
        // owners, in the same order as the portable append loop.
        let owners = unsafe { _pext_u32(self.0[suit], SELECTION[bits]) };
        (1 << (2 * bits.count_ones())) | owners
    }

    #[cfg(not(any(target_arch = "x86", target_arch = "x86_64")))]
    pub(super) fn relative(&self, _suit: usize, _bits: usize) -> u32 {
        unreachable!("packed owner keys require BMI2")
    }
}

#[test]
fn matches_portable_keys_for_every_live_suit_subset() {
    for rotation in 0..4 {
        let hands = std::array::from_fn(|seat| {
            crate::Hand(
                (0..52)
                    .filter(|&i| (i + rotation) % 4 == seat)
                    .fold(0, |mask, i| mask | (1 << i)),
            )
        });
        let Some(packed) = Owners::new(hands) else {
            return;
        };
        for s in 0..4 {
            for bits in 0..8192 {
                let mut expected = 1;
                for r in 0..13 {
                    if bits & (1 << r) != 0 {
                        expected = (expected << 2) | ((s * 13 + r + rotation) % 4) as u32;
                    }
                }
                assert_eq!(packed.relative(s, bits), expected);
            }
        }
    }
}
