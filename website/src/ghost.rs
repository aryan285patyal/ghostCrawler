//! The ghost and its pointer.

use rune::{Color, El, LineCap, Shape, canvas, el};

use crate::path::P;
use crate::scene::{Pose, Scene, Spot};
use crate::tokens::*;

pub type Pt = [f32; 2];

pub fn pt(p: P) -> Pt {
    [p[0] as f32, p[1] as f32]
}

/// What the ghost is doing with its face.
#[derive(Clone, Copy, PartialEq)]
pub enum Mood {
    Calm,
    /// Someone took the mouse back.
    Startled,
}

/// The ghost, `size` wide. `t` waves its hem, and it looks along `look` (each part -1 to 1).
pub fn ghost(size: f32, t: f64, look: Pt, mood: Mood) -> El {
    canvas(shape(t, look, mood)).size(size, size * 1.16).a11y_hidden()
}

fn shape(t: f64, look: Pt, mood: Mood) -> Shape {
    let t = t as f32;
    let mut body: Vec<Pt> = Vec::with_capacity(60);
    for i in 0..=24 {
        let a = std::f32::consts::PI * (1.0 + i as f32 / 24.0);
        body.push([50.0 + 44.0 * a.cos(), 48.0 + 44.0 * a.sin()]);
    }
    // The hem: three waves that drift along as it floats.
    for i in 0..=28 {
        let part = i as f32 / 28.0;
        let wave = (part * std::f32::consts::TAU * 3.0 + t * 4.0).sin();
        body.push([94.0 - 88.0 * part, 102.0 + 6.5 * wave]);
    }
    let blink = if mood == Mood::Calm && (t + 2.0).rem_euclid(4.3) < 0.13 { 0.12 } else { 1.0 };
    let (rx, ry) = if mood == Mood::Startled { (9.5, 12.0) } else { (6.5, 8.5 * blink) };
    let (dx, dy) = (look[0].clamp(-1.0, 1.0) * 9.0, look[1].clamp(-1.0, 1.0) * 7.0);
    let mut s = Shape::new().view_box(100.0, 116.0).fill(body.clone(), INK).stroke_with(body, true, 2.6, LineCap::Round, NIGHT.alpha(0.55));
    for x in [35.0, 65.0] {
        s = s.fill(oval([x + dx, 50.0 + dy], rx, ry), NIGHT);
    }
    if mood == Mood::Startled {
        s = s.fill(oval([50.0 + dx, 76.0 + dy], 5.5, 7.0), NIGHT);
    }
    s
}

fn oval(c: Pt, rx: f32, ry: f32) -> Vec<Pt> {
    (0..20).map(|i| {
        let (sin, cos) = (i as f32 / 20.0 * std::f32::consts::TAU).sin_cos();
        [c[0] + rx * cos, c[1] + ry * sin]
    }).collect()
}

/// A Windows-like pointer, its tip at `p` of the parent.
pub fn pointer(p: Pt, down: bool) -> El {
    const ARROW: [Pt; 7] = [[0.0, 0.0], [0.0, 22.0], [5.2, 17.4], [8.6, 25.2], [12.2, 23.6], [8.8, 16.0], [15.8, 16.0]];
    let outline: Vec<Pt> = ARROW.iter().chain(&ARROW[..1]).map(|q| [q[0] + 2.0, q[1] + 2.0]).collect();
    let shape = Shape::new().view_box(20.0, 30.0).fill(outline.clone(), if down { TRAIL } else { Color::WHITE }).stroke(outline, 1.6, NIGHT);
    canvas(shape).key("pointer").size(20.0, 30.0).absolute(p[0] - 2.0, p[1] - 2.0).a11y_hidden()
}

/// The ghost that carries a pointer: a little behind it, looking where it's going. On the live page the
/// one metal ghost does this, so there it is only an empty place.
pub fn carrier(live: bool, p: Pt, before: Pt, t: f64, startled: bool) -> El {
    let look = [(p[0] - before[0]) / 24.0, (p[1] - before[1]) / 24.0];
    ghost(40.0, t, look, if startled { Mood::Startled } else { Mood::Calm }).key("ghost").absolute(before[0] + 14.0, before[1] + 12.0).opacity(if live { 0.0 } else { 1.0 })
}

/// Where the metal ghost goes when it carries a pointer that is at `p` on a stage.
pub fn beside_pointer(scene: &Scene, stage: Spot, p: Pt, before: Pt, startled: bool) -> Pose {
    let [x, y, ..] = scene.place(stage);
    let bob = if scene.calm { 0.0 } else { (scene.time as f32 * 2.4).sin() * 2.5 };
    let mut pose = Pose::ghost([x + before[0].min(p[0] + 60.0).max(p[0] - 60.0) + 36.0, y + before[1].min(p[1] + 60.0).max(p[1] - 60.0) + 34.0 + bob], 20.0);
    pose.startled = f32::from(u8::from(startled));
    pose
}

/// A tick for what is done, or a dot for what isn't.
pub fn tick_mark(done: bool, now: bool) -> El {
    let mark = if done { Shape::new().stroke(vec![[3.0, 8.5], [6.8, 12.0], [13.0, 4.5]], 2.2, GREEN) } else { Shape::new().rounded_rect([5.5, 5.5, 5.0, 5.0], 2.5, if now { TRAIL } else { LINE }) };
    canvas(mark.view_box(16.0, 16.0)).key("mark").size(16.0, 16.0).mt(3.0).a11y_hidden()
}

/// The ring that spreads from a click, `age` seconds old.
pub fn ripple(p: Pt, age: Option<f64>) -> El {
    let k = age.map_or(1.0, |a| (a / 0.55).clamp(0.0, 1.0)) as f32;
    let r = 6.0 + 26.0 * (1.0 - (1.0 - k) * (1.0 - k));
    el().key("ripple").size(2.0 * r, 2.0 * r).radius(r).border(2.5, INK).absolute(p[0] - r, p[1] - r).opacity(1.0 - k).a11y_hidden()
}

/// A path so far: a line, and a dot for each equal step of time.
pub fn trail(shape: Shape, line: &[Pt], dots: &[Pt], strength: f32) -> Shape {
    let mut shape = shape;
    if line.len() > 1 {
        // A line of light: a glow, and the hot wire in it.
        shape = shape.stroke_with(line.to_vec(), false, 9.0, LineCap::Round, TRAIL.alpha(0.13 * strength)).stroke_with(line.to_vec(), false, 2.0, LineCap::Round, TRAIL.alpha(0.75 * strength));
    }
    for d in dots {
        shape = shape.rounded_rect([d[0] - 2.6, d[1] - 2.6, 5.2, 5.2], 2.6, TRAIL.alpha(strength));
    }
    shape
}
