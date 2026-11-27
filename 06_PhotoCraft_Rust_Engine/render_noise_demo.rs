//! Standalone renderer for the procedural-noise primitives in `photocraft-ops`: builds a 400x400
//! fBm texture with `ProceduralNoise::new(2026)` (5 octaves), smooths it with `BoxBlur::new(5)`,
//! and writes the result as a PNG.

use photocraft_codecs::{ChannelLayout, EncodeOptions, Format, Image};
use photocraft_ops::noise::{BoxBlur, ProceduralNoise};

const WIDTH: usize = 400;
const HEIGHT: usize = 400;
const OCTAVES: u32 = 5;
const PERSISTENCE: f32 = 0.5;
const LACUNARITY: f32 = 2.0;
const BLUR_RADIUS: u32 = 5;
const OUT: &str = "noise_blur_demo.png";

fn main() -> std::io::Result<()> {
    let noise = ProceduralNoise::new(2026);
    let mut pixels: Vec<u8> = vec![0u8; (WIDTH * HEIGHT) * 4];
    for y in 0..HEIGHT {
        for x in 0..WIDTH {
            // Scale UVs so multiple noise features fit nicely on the canvas
            let u = (x as f32 / WIDTH as f32) * 6.0;
            let v = (y as f32 / HEIGHT as f32) * 6.0;
            let value = noise.fbm(u, v, OCTAVES, PERSISTENCE, LACUNARITY) * 255.0;
            let idx = (y * WIDTH + x) * 4;
            pixels[idx] = (value * 0.85).round().clamp(0.0, 255.0) as u8;
            pixels[idx + 1] = (value * 0.88).round().clamp(0.0, 255.0) as u8;
            pixels[idx + 2] = (value * 0.95).round().clamp(0.0, 255.0) as u8;
            pixels[idx + 3] = 255u8;
        }
    }
    // Smooth the texture with the custom box blur.
    BoxBlur::new(BLUR_RADIUS).apply(&mut pixels, WIDTH, HEIGHT);

    let image = Image::from_u8(WIDTH as u32, HEIGHT as u32, ChannelLayout::Rgba, pixels).map_err(std::io::Error::other)?;
    let bytes = photocraft_codecs::encode(&image, Format::Png, &EncodeOptions::default()).map_err(std::io::Error::other)?;
    std::fs::write(OUT, &bytes)?;
    println!("wrote {} ({} bytes)", OUT, bytes.len());
    Ok(())
}
