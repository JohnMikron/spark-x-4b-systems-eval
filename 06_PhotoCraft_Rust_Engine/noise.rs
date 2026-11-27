//! Procedural graphics primitives: a deterministic value-noise / fBm generator and a custom
//! separable box-blur image filter.
//!
//! Both are pure `std` and have no image-format or pixel-buffer dependency, so they can be reused
//! by any layer or filter pipeline. The noise is seeded and coordinate-range independent, so
//! repeated calls with the same seed return the same values (stable gradients, masks, …). The
//! filter is a custom, separable box blur with clamped edge handling.

/// A box-blur radius in pixels: the number of input pixels each output pixel averages over.
pub const DEFAULT_BOX_BLUR_RADIUS: u32 = 3;

/// A custom separable box blur.
///
/// Each output pixel is the mean of the input pixels it covers, with the input clamped at the
/// image edges. The blur is applied as two passes (horizontal, then vertical), which is exact for
/// a box kernel and avoids the O(n^2) cost of a full convolution.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct BoxBlur {
    radius: u32,
}

impl BoxBlur {
    /// Create a blur with the given radius (at least 1 pixel).
    pub fn new(radius: u32) -> Self {
        Self { radius: radius.max(1) }
    }

    /// The radius in pixels.
    pub fn radius(&self) -> u32 {
        self.radius
    }

    /// Apply the box blur to a flat interleaved RGBA pixel buffer.
    ///
    /// `width` and `height` are the image dimensions, and the buffer holds `width * height * 4`
    /// bytes in row-major order.
    /// All 4 channels (R, G, B, A) are blurred independently without cross-channel bleeding.
    /// Uses a 2-pass separable convolution with an intermediate buffer to prevent in-place feedback artifacts.
    pub fn apply(&self, pixels: &mut [u8], width: usize, height: usize) {
        let radius = self.radius as usize;
        if width == 0 || height == 0 || pixels.len() < width * height * 4 {
            return;
        }
        if width <= 1 && height <= 1 {
            return;
        }

        let mut temp = vec![0u8; width * height * 4];
        let r = radius as i32;
        let w = width as i32;
        let h = height as i32;

        // Horizontal pass: pixels -> temp
        for y in 0..h {
            let row_offset = (y as usize) * width * 4;
            for x in 0..w {
                let x_min = (x - r).max(0);
                let x_max = (x + r).min(w - 1);
                let count = (x_max - x_min + 1) as u32;

                let mut sum = [0u32; 4];
                for k in x_min..=x_max {
                    let src_idx = row_offset + (k as usize) * 4;
                    for c in 0..4 {
                        sum[c] += pixels[src_idx + c] as u32;
                    }
                }
                let dst_idx = row_offset + (x as usize) * 4;
                for c in 0..4 {
                    temp[dst_idx + c] = ((sum[c] + count / 2) / count) as u8;
                }
            }
        }

        // Vertical pass: temp -> pixels
        let stride = width * 4;
        for x in 0..w {
            let col_offset = (x as usize) * 4;
            for y in 0..h {
                let y_min = (y - r).max(0);
                let y_max = (y + r).min(h - 1);
                let count = (y_max - y_min + 1) as u32;

                let mut sum = [0u32; 4];
                for k in y_min..=y_max {
                    let src_idx = (k as usize) * stride + col_offset;
                    for c in 0..4 {
                        sum[c] += temp[src_idx + c] as u32;
                    }
                }
                let dst_idx = (y as usize) * stride + col_offset;
                for c in 0..4 {
                    pixels[dst_idx + c] = ((sum[c] + count / 2) / count) as u8;
                }
            }
        }
    }
}

/// A deterministic, continuous 2D value-noise generator with fractional Brownian motion (fBm).
///
/// Uses a 256x256 toroidal value lattice with smooth Hermite interpolation (smoothstep / S-curve),
/// eliminating discontinuities and grid-snapping artifacts.
#[derive(Clone, Debug)]
pub struct ProceduralNoise {
    grid: Vec<f32>,
    seed: u32,
}

impl ProceduralNoise {
    const GRID_SIZE: usize = 256;

    /// Create a noise generator with the given seed.
    pub fn new(seed: u32) -> Self {
        Self { grid: Self::generate_grid(seed), seed }
    }

    /// The seed used to generate the grid.
    pub fn seed(&self) -> u32 {
        self.seed
    }

    /// Evaluate 2D continuous noise in range [0.0, 1.0].
    pub fn value2d(&self, x: f32, y: f32) -> f32 {
        let (ix, fx) = Self::floor_frac(x);
        let (iy, fy) = Self::floor_frac(y);

        let i0 = (ix.rem_euclid(Self::GRID_SIZE as i32)) as usize;
        let i1 = (i0 + 1) % Self::GRID_SIZE;
        let j0 = (iy.rem_euclid(Self::GRID_SIZE as i32)) as usize;
        let j1 = (j0 + 1) % Self::GRID_SIZE;

        // Smooth cubic Hermite interpolation curve: 3t^2 - 2t^3
        let sx = fx * fx * (3.0 - 2.0 * fx);
        let sy = fy * fy * (3.0 - 2.0 * fy);

        // Fetch 4 grid corners in 2D
        let g00 = self.grid[j0 * Self::GRID_SIZE + i0];
        let g10 = self.grid[j0 * Self::GRID_SIZE + i1];
        let g01 = self.grid[j1 * Self::GRID_SIZE + i0];
        let g11 = self.grid[j1 * Self::GRID_SIZE + i1];

        let top = g00 + (g10 - g00) * sx;
        let bot = g01 + (g11 - g01) * sx;

        (top + (bot - top) * sy).clamp(0.0, 1.0)
    }

    /// Multi-octave Fractal Brownian Motion (fBm) normalized to [0.0, 1.0].
    /// Uses an orthogonal rotation between octaves to eliminate directional Cartesian lattice alignment.
    pub fn fbm(&self, x: f32, y: f32, octaves: u32, persistence: f32, lacunarity: f32) -> f32 {
        if octaves == 0 {
            return 0.0;
        }
        let mut total = 0.0f32;
        let mut amp = 1.0f32;
        let mut sum_amp = 0.0f32;
        let mut px = x;
        let mut py = y;

        // 2D rotation to decorrelate octaves from cardinal axes (cos 37°, sin 37°)
        let (rot_cos, rot_sin) = (0.80f32, 0.60f32);

        for _ in 0..octaves {
            total += amp * self.value2d(px, py);
            sum_amp += amp;
            amp *= persistence;
            let nx = (px * rot_cos - py * rot_sin) * lacunarity;
            let ny = (px * rot_sin + py * rot_cos) * lacunarity;
            px = nx;
            py = ny;
        }

        if sum_amp > 0.0 { (total / sum_amp).clamp(0.0, 1.0) } else { 0.0 }
    }

    #[inline]
    fn floor_frac(v: f32) -> (i32, f32) {
        let f = v.floor();
        (f as i32, v - f)
    }

    /// Build a 256x256 toroidal pseudo-random float grid in [0.0, 1.0] using a 64-bit mixer.
    fn generate_grid(seed: u32) -> Vec<f32> {
        let total = Self::GRID_SIZE * Self::GRID_SIZE;
        let mut grid = vec![0.0f32; total];
        let mut state = (seed as u64) ^ 0x517cc1b727220a95;

        for val in &mut grid {
            // SplitMix64 PRNG step
            state = state.wrapping_add(0x9e3779b97f4a7c15);
            let mut z = state;
            z = (z ^ (z >> 30)).wrapping_mul(0xbf58476d1ce4e5b9);
            z = (z ^ (z >> 27)).wrapping_mul(0x94d049bb133111eb);
            z ^= z >> 31;
            *val = (z as u32) as f32 / (u32::MAX as f32);
        }
        grid
    }
}
