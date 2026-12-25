//! The page's colours, type and breakpoints. Night blue with the pale blue of a pointer's trail, as
//! in the README, and one warm colour for what isn't finished.

use rune::{Color, TextStyle};

pub const SANS: &str = "Bricolage Grotesque";
pub const MONO: &str = "JetBrains Mono";

/// Colours are linear light inside Rune, so these are worked out from the hex beside each.
const fn lin(r: f32, g: f32, b: f32) -> Color {
    Color { r, g, b, a: 1.0 }
}

pub const NIGHT: Color = lin(0.00478, 0.00750, 0.01764); // #0f1524
pub const PANEL: Color = lin(0.00913, 0.01444, 0.03689); // #182036
pub const RAISED: Color = lin(0.01681, 0.02624, 0.06848); // #232d4a
pub const LINE: Color = lin(0.02843, 0.04374, 0.11697); // #2f3b60
pub const INK: Color = lin(0.85499, 0.88792, 1.00000); // #eef2ff
pub const SOFT: Color = lin(0.40198, 0.46208, 0.67244); // #aab5d6
pub const TRAIL: Color = lin(0.27050, 0.39157, 1.00000); // #8ea8ff
pub const GREEN: Color = lin(0.11444, 0.65837, 0.32314); // #5fd49a
pub const RED: Color = lin(1.00000, 0.25818, 0.29614); // #ff8b94
pub const AMBER: Color = lin(1.00000, 0.54572, 0.10702); // #ffc35c
/// The one light section, and the ink on it.
pub const DAWN: Color = lin(0.73791, 0.79130, 1.00000); // #dfe6ff
pub const DAWN_INK: Color = lin(0.00700, 0.01096, 0.03310); // #141b33
pub const DAWN_SOFT: Color = lin(0.05286, 0.07227, 0.17465); // #414c74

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
    pub fn h1(self) -> TextStyle {
        match self.0 {
            0 => TextStyle::new(44.0, 800.0).lh(46.0).tracking(-1.0),
            ..560 => TextStyle::new(52.0, 800.0).lh(53.0).tracking(-1.3),
            560 | 760 => TextStyle::new(80.0, 800.0).lh(78.0).tracking(-2.0),
            _ => TextStyle::new(104.0, 800.0).lh(98.0).tracking(-2.8),
        }
    }
    pub fn h2(self) -> TextStyle {
        if self.phone() { TextStyle::new(32.0, 750.0).lh(36.0).tracking(-0.6) } else { TextStyle::new(48.0, 750.0).lh(52.0).tracking(-1.0) }
    }
}
