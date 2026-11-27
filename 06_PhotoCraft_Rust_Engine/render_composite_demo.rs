//! Dynamic layer compositing demo using `photocraft-ops::noise`:
//! Generates a multi-layer composition ($800 \times 800$) combining:
//! 1. Deep radial gradient background.
//! 2. Procedural fBm smoke / nebula texture via `ProceduralNoise`.
//! 3. Box blur pass via `BoxBlur`.
//! 4. Noise-driven alpha mask blending for organic weather/erosion stencil.

use photocraft_codecs::{ChannelLayout, EncodeOptions, Format, Image};
use photocraft_ops::noise::{BoxBlur, ProceduralNoise};

const WIDTH: usize = 800;
const HEIGHT: usize = 800;
const OUT: &str = "noise_composite_poster.png";

fn main() -> std::io::Result<()> {
    println!("Generating procedural multi-layer composition {}x{}...", WIDTH, HEIGHT);

    let noise = ProceduralNoise::new(54321);
    let mut comp: Vec<u8> = vec![0u8; (WIDTH * HEIGHT) * 4];

    let cx = WIDTH as f32 / 2.0;
    let cy = HEIGHT as f32 / 2.0;
    let max_radius = (cx * cx + cy * cy).sqrt();

    // 1. Generate Noise Texture Buffer (Smoke / Clouds)
    let mut smoke_buf = vec![0u8; (WIDTH * HEIGHT) * 4];
    for y in 0..HEIGHT {
        for x in 0..WIDTH {
            // Normalized UV coordinates
            let u = x as f32 / WIDTH as f32 * 3.5;
            let v = y as f32 / HEIGHT as f32 * 3.5;
            let n_val = noise.fbm(u, v, 6, 0.52, 2.1); // 0.0 ..= 1.0

            let idx = (y * WIDTH + x) * 4;
            // Golden-amber / flame tint: R high, G medium, B low
            smoke_buf[idx] = (n_val * 240.0).clamp(0.0, 255.0) as u8;
            smoke_buf[idx + 1] = (n_val * 165.0).clamp(0.0, 255.0) as u8;
            smoke_buf[idx + 2] = (n_val * 60.0).clamp(0.0, 255.0) as u8;
            smoke_buf[idx + 3] = (n_val * 220.0).clamp(0.0, 255.0) as u8;
        }
    }

    // Apply 2-pass separable BoxBlur to soften the smoke
    BoxBlur::new(4).apply(&mut smoke_buf, WIDTH, HEIGHT);

    // 2. Composite: Base Gradient + Smoke (Screen Blend) + Masked Emblem
    for y in 0..HEIGHT {
        for x in 0..WIDTH {
            let dx = x as f32 - cx;
            let dy = y as f32 - cy;
            let dist = (dx * dx + dy * dy).sqrt();
            let norm_dist = (dist / max_radius).clamp(0.0, 1.0);

            // Layer 1: Background radial vignette (deep navy #0b1021 to obsidian #030408)
            let bg_r = (20.0 * (1.0 - norm_dist) + 5.0) as f32;
            let bg_g = (28.0 * (1.0 - norm_dist) + 7.0) as f32;
            let bg_b = (55.0 * (1.0 - norm_dist) + 14.0) as f32;

            // Layer 2: Smoke overlay using Screen Blending: 1 - (1-A)*(1-B)
            let idx = (y * WIDTH + x) * 4;
            let s_r = smoke_buf[idx] as f32 / 255.0;
            let s_g = smoke_buf[idx + 1] as f32 / 255.0;
            let s_b = smoke_buf[idx + 2] as f32 / 255.0;
            let s_a = smoke_buf[idx + 3] as f32 / 255.0;

            let mut out_r = 1.0 - (1.0 - bg_r / 255.0) * (1.0 - s_r * s_a);
            let mut out_g = 1.0 - (1.0 - bg_g / 255.0) * (1.0 - s_g * s_a);
            let mut out_b = 1.0 - (1.0 - bg_b / 255.0) * (1.0 - s_b * s_a);

            // Layer 3: Geometric Ring & Star Emblem with Procedural Erosion Mask
            // Ring: dist between 220 and 240
            let is_ring = dist >= 220.0 && dist <= 240.0;
            let is_inner_ring = dist >= 170.0 && dist <= 175.0;
            let is_core = dist <= 40.0;

            if is_ring || is_inner_ring || is_core {
                // Erosion mask: thresholded by the underlying noise
                let noise_mask = smoke_buf[idx] as f32 / 255.0;
                if noise_mask > 0.28 {
                    // Weathered glowing cyan/white stencil
                    let intensity = ((noise_mask - 0.28) / 0.72).clamp(0.0, 1.0);
                    out_r = out_r * (1.0 - intensity) + 0.95 * intensity;
                    out_g = out_g * (1.0 - intensity) + 0.90 * intensity;
                    out_b = out_b * (1.0 - intensity) + 1.00 * intensity;
                }
            }

            comp[idx] = (out_r.clamp(0.0, 1.0) * 255.0).round() as u8;
            comp[idx + 1] = (out_g.clamp(0.0, 1.0) * 255.0).round() as u8;
            comp[idx + 2] = (out_b.clamp(0.0, 1.0) * 255.0).round() as u8;
            comp[idx + 3] = 255u8;
        }
    }

    let image = Image::from_u8(WIDTH as u32, HEIGHT as u32, ChannelLayout::Rgba, comp).map_err(std::io::Error::other)?;
    let bytes = photocraft_codecs::encode(&image, Format::Png, &EncodeOptions::default()).map_err(std::io::Error::other)?;

    std::fs::write(OUT, &bytes)?;
    println!("Successfully rendered composite poster to {} ({} bytes)", OUT, bytes.len());
    Ok(())
}
