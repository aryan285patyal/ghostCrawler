"""Write src/outlines.rs: the outlines of the page's metal headings, from the page's own font.

Run from website/:  uv run --no-project --with fonttools --with uharfbuzz --with skia-pathops tools/outlines.py
Run it again after changing a heading in HEADINGS. A test compares them with the page's text.
"""

import io

import uharfbuzz as hb
from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTFont
from fontTools.ttLib.removeOverlaps import removeOverlaps
from fontTools.varLib.instancer import instantiateVariableFont

# Each is given as it breaks on a phone. A wide page puts it on one line.
HEADINGS = [
    ("HERO", "Your mouse\nis haunted."),
    ("DESK", "It clocks in."),
    ("PLAY", "It takes\nyour pointer."),
    ("PROOF", "It proves\nwhat it did."),
    ("WINDOW", "Build a list.\nPress Run all."),
    ("SEE", "It’s learning\nto see."),
    ("STOP", "Stop it cold."),
    ("ASK", "Ask it\nyourself."),
    ("PROGRESS", "Where it’s\ngoing."),
    ("CONTACT", "Let’s build\nsomething."),
]
TRACKING = 0.018
LINE = 1.04
STEPS = 10


class Flat(BasePen):
    """Curves as short straight lines."""

    def __init__(self, glyphs):
        super().__init__(glyphs)
        self.loops = []

    def _moveTo(self, p):
        self.loops.append([p])

    def _lineTo(self, p):
        self.loops[-1].append(p)

    def _qCurveToOne(self, c, p):
        a = self.loops[-1][-1]
        for i in range(1, STEPS + 1):
            t = i / STEPS
            self.loops[-1].append(tuple((1 - t) ** 2 * a[k] + 2 * t * (1 - t) * c[k] + t * t * p[k] for k in (0, 1)))

    def _curveToOne(self, b, c, p):
        a = self.loops[-1][-1]
        for i in range(1, STEPS + 1):
            t = i / STEPS
            self.loops[-1].append(tuple((1 - t) ** 3 * a[k] + 3 * t * (1 - t) ** 2 * b[k] + 3 * t * t * (1 - t) * c[k] + t**3 * p[k] for k in (0, 1)))


font = TTFont("public/fonts/bricolage.ttf")
axes = {a.axisTag: a.defaultValue for a in font["fvar"].axes}
axes["wght"] = 800
font = instantiateVariableFont(font, axes)
removeOverlaps(font)
raw = io.BytesIO()
font.save(raw)
shaper = hb.Font(hb.Face(raw.getvalue()))
em = font["head"].unitsPerEm
glyphs = font.getGlyphSet()
ascent, descent = font["hhea"].ascent / em, -font["hhea"].descent / em
top = (LINE - ascent - descent) / 2 + ascent

used, lines = {}, []
for name, words in HEADINGS:
    rows = []
    for row in words.split("\n"):
        buffer = hb.Buffer()
        buffer.add_str(row)
        buffer.guess_segment_properties()
        hb.shape(shaper, buffer)
        x, places = 0.0, []
        for info, at in zip(buffer.glyph_infos, buffer.glyph_positions):
            glyph = font.getGlyphName(info.codepoint)
            used.setdefault(glyph, len(used))
            places.append((used[glyph], round((x + at.x_offset) / em * 1000)))
            x += at.x_advance + TRACKING * em
        rows.append(f"Row {{ width: {round(x / em * 1000)}, glyphs: &{places} }}")
    said = words.replace("\n", "\\n").replace("’", "\\u{2019}")
    lines.append(f'pub const {name}: Heading = Heading {{ text: "{said}", rows: &[{", ".join(rows)}] }};')

shapes = []
for glyph in used:
    pen = Flat(glyphs)
    glyphs[glyph].draw(pen)
    loops = ", ".join("&[" + ", ".join(f"[{round(x / em * 1000)}, {round((top - y / em) * 1000)}]" for x, y in loop) + "]" for loop in pen.loops if len(loop) > 2)
    shapes.append(f"    &[{loops}], // {glyph}")

with open("src/outlines.rs", "w", encoding="utf-8", newline="\n") as out:
    out.write("//! The outlines of the metal headings, in thousandths of the letters' size. Made by tools/outlines.py.\n\n")
    out.write("use crate::letters::{Heading, Row};\n\n")
    out.write("\n".join(lines))
    out.write("\n\n#[rustfmt::skip]\npub const GLYPHS: &[&[&[[i16; 2]]]] = &[\n" + "\n".join(shapes) + "\n];\n")
