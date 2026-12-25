//! Metal headings. Each is an outline (see `outlines.rs`), from which this works out the two maps that
//! `letters.wgsl` turns into solid chrome. The heading's own text lies under it, for search, for screen
//! readers, and for wherever the shader can't run.

use rune::{Color, El, ElementShader, Pixels, TextStyle, el, text};

use crate::outlines::GLYPHS;
use crate::scene::{Scene, Spot};
use crate::tokens::Bp;

pub struct Row {
    pub width: i16,
    /// Which outline, and how far along the row, in thousandths of the letters' size.
    pub glyphs: &'static [(usize, i16)],
}

pub struct Heading {
    /// As it breaks on a phone. A wide page puts it on one line.
    pub text: &'static str,
    pub rows: &'static [Row],
}

/// Room around the letters, in ems: left and right, above, and below, where the sides run to.
const SIDE: f32 = 0.22;
const ABOVE: f32 = 0.10;
const BELOW: f32 = 0.46;
const LINE: f32 = 1.04;
const SPACE: f32 = 0.24;
/// Map texels to an em. `letters.wgsl` has the same number.
const DENSITY: f32 = 56.0;

type P2 = [f32; 2];

impl Heading {
    fn size(&self, broken: bool) -> P2 {
        let widths = self.rows.iter().map(|r| f32::from(r.width) / 1000.0);
        let (w, lines) = if broken { (widths.fold(0.0, f32::max), self.rows.len()) } else { (widths.sum::<f32>() + SPACE * (self.rows.len() - 1) as f32, 1) };
        [w + 2.0 * SIDE, lines as f32 * LINE + ABOVE + BELOW]
    }

    /// The letters' outlines, closed, in ems from the box's corner.
    fn loops(&self, broken: bool) -> Vec<Vec<P2>> {
        let mut out = Vec::new();
        let mut at = [SIDE, ABOVE];
        for row in self.rows {
            for &(glyph, x) in row.glyphs {
                out.extend(GLYPHS[glyph].iter().map(|l| l.iter().map(|p| [at[0] + f32::from(x + p[0]) / 1000.0, at[1] + f32::from(p[1]) / 1000.0]).collect()));
            }
            if broken { at[1] += LINE } else { at[0] += f32::from(row.width) / 1000.0 + SPACE }
        }
        out
    }

    /// How far each texel is inside the letters, over a softened copy of them. Sixteen bits each, in red and green.
    pub fn maps(&self, broken: bool) -> Pixels {
        let size = self.size(broken);
        let (w, h) = ((size[0] * DENSITY).round() as usize, (size[1] * DENSITY).round() as usize);
        // Letters' sides hang below them, so the search goes that far and no further.
        const REACH: f32 = 0.5;
        let mut near = vec![REACH * REACH; w * h];
        let mut inside = vec![false; w * h];
        for l in self.loops(broken) {
            for (a, b) in l.iter().zip(l.iter().cycle().skip(1)) {
                let (dx, dy) = (b[0] - a[0], b[1] - a[1]);
                let long = (dx * dx + dy * dy).max(1e-12);
                let cell = |v: f32, max: usize| ((v * DENSITY) as isize).clamp(0, max as isize) as usize;
                let (x0, x1) = (cell(a[0].min(b[0]) - REACH, w), cell(a[0].max(b[0]) + REACH + 0.02, w));
                let (y0, y1) = (cell(a[1].min(b[1]) - REACH, h), cell(a[1].max(b[1]) + REACH + 0.02, h));
                for y in y0..y1 {
                    let py = (y as f32 + 0.5) / DENSITY;
                    let line = &mut near[y * w + x0..y * w + x1];
                    for (x, d) in line.iter_mut().enumerate() {
                        let px = ((x + x0) as f32 + 0.5) / DENSITY;
                        let t = (((px - a[0]) * dx + (py - a[1]) * dy) / long).clamp(0.0, 1.0);
                        let (ex, ey) = (a[0] + dx * t - px, a[1] + dy * t - py);
                        *d = d.min(ex * ex + ey * ey);
                    }
                    // Even-odd: crossing an edge to the left of a texel puts it in or out.
                    if (a[1] <= py) != (b[1] <= py) {
                        let cross = a[0] + dx * (py - a[1]) / dy;
                        let first = ((cross * DENSITY - 0.5).ceil().max(0.0) as usize).min(w);
                        inside[y * w + first..(y + 1) * w].iter_mut().for_each(|i| *i = !*i);
                    }
                }
            }
        }
        let depth: Vec<f32> = near.iter().zip(&inside).map(|(d, &i)| if i { d.sqrt() } else { -d.sqrt() }).collect();
        let mut soft: Vec<f32> = depth.iter().map(|d| (0.5 + d * DENSITY).clamp(0.0, 1.0)).collect();
        for _ in 0..3 {
            soft = blurred(&blurred(&soft, w, h), h, w);
        }
        let mut rgba = Vec::with_capacity(w * h * 8);
        for v in depth.iter().map(|d| d * 0.5 + 0.5).chain(soft) {
            let v = (v.clamp(0.0, 1.0) * 65535.0).round() as u16;
            rgba.extend([(v >> 8) as u8, v as u8, 0, 255]);
        }
        Pixels::from_rgba(w as u32, 2 * h as u32, rgba)
    }
}

/// A box blur along the rows, turned on its side, so that doing it twice blurs both ways.
fn blurred(v: &[f32], w: usize, h: usize) -> Vec<f32> {
    const R: usize = 3;
    let mut out = vec![0.0; v.len()];
    for y in 0..h {
        let row = &v[y * w..(y + 1) * w];
        for x in 0..w {
            let part = &row[x.saturating_sub(R)..(x + R + 1).min(w)];
            out[x * h + y] = part.iter().sum::<f32>() / (2 * R + 1) as f32;
        }
    }
    out
}

/// How big a section's metal heading is.
pub fn h2(bp: Bp) -> f32 {
    match bp.0 {
        0 => 42.0,
        ..560 => 47.0,
        560 => 58.0,
        760 => 72.0,
        _ => 82.0,
    }
}

/// A metal heading, `em` points high and `depth` ems deep. Its left edge is the letters', so it lines up with text.
pub fn metal(scene: &Scene, id: &str, heading: &'static Heading, em: f32, broken: bool, depth: f32, level: u32, spot: Spot) -> El {
    let [w, h] = heading.size(broken).map(|v| v * em);
    let style = TextStyle::new(em, 800.0).lh(em * LINE).tracking(em * 0.018);
    let mut face = el().key("metal").size(w, h).absolute(-SIDE * em, -ABOVE * em)
        .child(text(heading.text.replace('\n', " ")).key("words").role("heading").level(level).font(style).color(Color::WHITE).wrap().w(w - SIDE * em).absolute(SIDE * em, ABOVE * em));
    if let Some(maps) = scene.maps(heading, broken) {
        let screen = [scene.size[0], scene.size[1]];
        face = scene.spot(face, spot).shader(scene.lit(ElementShader::new(&scene.shaders.letters)).live_vec2(scene.at(spot)).uniform_vec2([em, depth]).uniform_vec2(screen).live_f32(&scene.lit).texture(&maps));
    }
    el().key(id.to_owned()).size(w - 2.0 * SIDE * em, h - (ABOVE + BELOW - 0.12) * em).child(face)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_map_knows_inside_from_outside() {
        let h = &crate::outlines::HERO;
        let maps = h.maps(false);
        let (w, rows, rgba) = maps.to_rgba().unwrap();
        let read = |x: f32, y: f32| {
            let i = 4 * (((y * DENSITY) as usize) * w as usize + (x * DENSITY) as usize);
            f32::from(u16::from_be_bytes([rgba[i], rgba[i + 1]])) / 65535.0 - 0.5
        };
        // Down the stem of the h of "haunted", and in the gap between two words.
        let mut row = (0..w).map(|x| read((x as f32 + 0.5) / DENSITY, ABOVE + 0.6));
        assert!(row.any(|d| d > 0.02));
        assert!(read(0.02, ABOVE + 0.5) < 0.0 && read(1.0, rows as f32 / DENSITY / 2.0 - 0.02) < 0.0);
    }
}
