//! The page's colours, type and breakpoints: a near-black desk, silver words, and one colour of light,
//! which is fire.

use rune::{Color, TextStyle};

pub const SANS: &str = "Bricolage Grotesque";
pub const MONO: &str = "JetBrains Mono";

/// Colours are linear light inside Rune, so these are worked out from the hex beside each.
const fn lin(r: f32, g: f32, b: f32) -> Color {
    Color { r, g, b, a: 1.0 }
}

pub const NIGHT: Color = lin(0.00152, 0.00212, 0.00402); // #05070d
pub const PANEL: Color = lin(0.00368, 0.00518, 0.01033); // #0c101a
pub const RAISED: Color = lin(0.01033, 0.01444, 0.02956); // #1a2030
pub const LINE: Color = lin(0.02519, 0.03434, 0.06480); // #2c3448
pub const INK: Color = lin(0.87962, 0.88792, 0.93869); // #f1f2f8
pub const SOFT: Color = lin(0.45079, 0.49102, 0.59720); // #b3bacb
pub const TRAIL: Color = lin(1.00000, 0.32314, 0.08438); // #ff9a52
pub const GREEN: Color = lin(0.15896, 0.67244, 0.35153); // #6fd6a0
pub const RED: Color = lin(1.00000, 0.25818, 0.29614); // #ff8b94
pub const AMBER: Color = lin(1.00000, 0.54572, 0.10702); // #ffc35c
/// Paper, for the made-up windows on the desk, and the ink on it.
pub const PAPER: Color = lin(0.69387, 0.70838, 0.76815); // #d9dbe3
pub const PAPER_INK: Color = lin(0.00700, 0.00913, 0.01521); // #141821
pub const PAPER_SOFT: Color = lin(0.07227, 0.08650, 0.12744); // #4c5364

pub const R: f32 = 14.0;
pub const CONTENT: f32 = 1120.0;
pub const MEASURE: f32 = 560.0;

pub const BODY: TextStyle = TextStyle::new(17.0, 400.0).lh(27.0);
pub const SMALL: TextStyle = TextStyle::new(15.0, 400.0).lh(22.0);
pub const STRONG: TextStyle = TextStyle::new(16.0, 650.0).lh(24.0);
pub const TITLE: TextStyle = TextStyle::new(20.0, 700.0).lh(26.0).tracking(-0.2);
pub const CODE: TextStyle = TextStyle::new(13.0, 450.0).lh(20.0).mono();

/// The widest breakpoint at or under the page's width.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub struct Bp(pub u16);

impl Bp {
    pub const STEPS: [u16; 8] = [0, 360, 390, 430, 560, 760, 1000, 1168];

    pub fn of(width: f32) -> Bp {
        Bp(Self::STEPS.iter().copied().rfind(|&s| width >= f32::from(s)).unwrap_or(0))
    }
    /// The breakpoint whose stages are this wide.
    pub fn of_stage(w: f32) -> Bp {
        Bp(Self::STEPS.into_iter().find(|&s| (Bp(s).stage() - w).abs() < 1.0).unwrap_or(1168))
    }
    pub fn phone(self) -> bool {
        self.0 < 560
    }
    /// Demos put their controls under the stage instead of beside it.
    pub fn stack(self) -> bool {
        self.0 < 1000
    }
    pub fn gutter(self) -> f32 {
        if self.phone() { 16.0 } else { 24.0 }
    }
    /// How wide a demo's stage is. Fixed per breakpoint, so the static page can say it in CSS.
    pub fn stage(self) -> f32 {
        match self.0 {
            0 => 288.0,
            360 => 328.0,
            390 => 358.0,
            430 => 398.0,
            560 => 512.0,
            760 => 712.0,
            1000 => 640.0,
            _ => 740.0,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn contrast(a: Color, b: Color) -> f32 {
        let light = |c: Color| 0.2126 * c.r + 0.7152 * c.g + 0.0722 * c.b + 0.05;
        (light(a) / light(b)).max(light(b) / light(a))
    }

    #[test]
    fn words_can_be_read_wherever_they_are_put() {
        // The desk at its brightest: under the lamp, and at the foot of the page at dawn.
        let (lamplit, dawn) = (lin(0.135, 0.048, 0.012), lin(0.10, 0.045, 0.06));
        for back in [NIGHT, PANEL, RAISED, lamplit, dawn] {
            assert!(contrast(INK, back) >= 4.5 && contrast(SOFT, back) >= 4.5, "{back:?}: {} {}", contrast(INK, back), contrast(SOFT, back));
        }
        for ink in [TRAIL, GREEN, RED, AMBER] {
            assert!(contrast(ink, PANEL) >= 4.5 && contrast(ink, NIGHT) >= 4.5);
        }
        assert!(contrast(PAPER_INK, PAPER) >= 7.0 && contrast(PAPER_SOFT, PAPER) >= 4.5 && contrast(NIGHT, TRAIL) >= 4.5);
    }
}
