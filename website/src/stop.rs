//! Taking back control. Everything rushes past, until the reader moves, and then it all hangs in the air.

use rune::{Color, El, PointerEvent, Shape, Tx, canvas, col, el, row, text};

use crate::State;
use crate::ghost::{Pt, carrier, pointer};
use crate::outlines;
use crate::scene::{Pose, Spot, Track, ramp};
use crate::tokens::*;
use crate::ui::{Player, para};

/// How far the mouse has to move, in points, before it counts.
const NUDGE: f32 = 6.0;
/// It has to be seen rushing before it can be stopped.
const ARM: f64 = 1.1;

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum By {
    Mouse,
    Esc,
    Touch,
}

pub struct Stop {
    pub player: Player,
    pub by: Option<By>,
    /// How long it has been rushing.
    running: f64,
    from: Option<Pt>,
}

impl Default for Stop {
    fn default() -> Self {
        Self { player: Player::at(3.1), by: None, running: 0.0, from: None }
    }
}

impl Stop {
    pub fn tick(&mut self, dt: f64) -> bool {
        let on = self.player.tick(dt);
        self.running = if on { self.running + dt } else if self.player.visible { self.running } else { 0.0 };
        if !self.player.visible && self.by.is_some() {
            self.carry_on();
        }
        on
    }
    fn stop(&mut self, by: By) {
        if self.by.is_none() && self.player.running() {
            self.by = Some(by);
            self.player.paused = true;
        }
    }
    pub fn esc(&mut self) -> bool {
        let can = self.player.running();
        self.stop(By::Esc);
        can
    }
    pub fn carry_on(&mut self) {
        self.by = None;
        self.from = None;
        self.running = 0.0;
        self.player.paused = false;
    }
}

/// How big the scene is: the whole screen on the live page.
fn size(s: &State, bp: Bp) -> Pt {
    if s.scene.live { [s.scene.size[0], s.scene.size[1].clamp(520.0, 1000.0)] } else { [bp.0.max(320).into(), 560.0] }
}

/// A figure of eight at a run, for something to interrupt.
fn eight(t: f64, [w, h]: Pt) -> Pt {
    let (s, c) = (t as f32 * 2.6).sin_cos();
    [w * 0.5 + w.min(1100.0) * 0.32 * c, h * 0.70 + h * 0.30 * s * c]
}

fn chance(i: usize, n: usize) -> f32 {
    let x = ((i * 7 + n * 131 + 3) as f32 * 12.9898).sin() * 43758.547;
    x - x.floor()
}

/// Where the i-th thing is at a time, how big, and how it is turned.
fn thing(i: usize, t: f64, [w, h]: Pt) -> (Pt, f32, f32) {
    let near = 0.45 + 0.9 * chance(i, 1) * chance(i, 1);
    let along = (chance(i, 2) + t as f32 * (0.10 + 0.20 * near) * if i.is_multiple_of(5) { -1.0 } else { 1.0 }).rem_euclid(1.0);
    let y = h * (0.47 + 0.50 * chance(i, 3)) + (t as f32 * (1.1 + chance(i, 4)) + i as f32).sin() * h * 0.05;
    ([along * (w + 240.0) - 120.0, y], near, (t as f32 * (0.8 + chance(i, 5)) + i as f32) * if i.is_multiple_of(2) { 1.0 } else { -1.0 } * 0.5)
}

/// Pointers, files, windows and keys, all on the move.
fn rush(t: f64, size: Pt, stopped: bool) -> Shape {
    let mut shape = Shape::new().view_box(size[0], size[1]);
    let count = if size[0] < 560.0 { 20 } else { 44 };
    for i in 0..count {
        let (at, k, turn) = thing(i, t, size);
        let (sin, cos) = (turn * if stopped { 1.0 } else { 0.8 }).sin_cos();
        let spin = |p: Pt| [at[0] + (p[0] * cos - p[1] * sin) * k, at[1] + (p[0] * sin + p[1] * cos) * k];
        let quad = |x: f32, y: f32, w: f32, h: f32| vec![spin([x, y]), spin([x + w, y]), spin([x + w, y + h]), spin([x, y + h]), spin([x, y])];
        if !stopped {
            let (back, ..) = thing(i, t - 0.09, size);
            if (back[0] - at[0]).abs() < size[0] * 0.5 {
                shape = shape.stroke(vec![back, at], 2.5 * k, TRAIL.alpha(0.28 * k.min(1.0)));
            }
        }
        // Nearer things are lighter.
        let face = RAISED.mix(SOFT, (0.10 + 0.30 * k).min(0.5));
        let line = NIGHT.mix(face, 0.25);
        shape = match i % 4 {
            0 => shape.fill([[0.0, 0.0], [0.0, 22.0], [5.2, 17.4], [8.6, 25.2], [12.2, 23.6], [8.8, 16.0], [15.8, 16.0]].map(spin).to_vec(), Color::WHITE.mix(NIGHT, 0.75 - 0.5 * k.min(1.2))),
            1 => {
                let mut s = shape.fill(quad(-15.0, -20.0, 30.0, 40.0), face);
                for n in 0..4 {
                    s = s.fill(quad(-9.0, -11.0 + 7.0 * n as f32, if n == 3 { 10.0 } else { 18.0 }, 2.5), line);
                }
                s
            }
            2 => shape.fill(quad(-42.0, -28.0, 84.0, 56.0), face).fill(quad(-42.0, -28.0, 84.0, 11.0), line).fill(quad(-32.0, -8.0, 40.0, 5.0), line).fill(quad(-32.0, 4.0, 60.0, 5.0), line),
            _ => shape.fill(quad(-14.0, -14.0, 28.0, 28.0), face).fill(quad(-9.0, -11.0, 18.0, 18.0), line),
        };
    }
    shape
}

pub fn pose(s: &State) -> Pose {
    let [x, y, w, h] = s.scene.place(Spot::StopStage);
    let at = eight(s.stop.player.t, [w, h]);
    let behind = eight(s.stop.player.t - 0.05, [w, h]);
    let mut p = Pose::ghost([x + behind[0] + 44.0, y + behind[1] + 40.0], 38.0);
    let _ = at;
    p.startled = f32::from(u8::from(s.stop.by.is_some()));
    p
}

pub fn scene(s: &State, bp: Bp) -> El {
    let whole = size(s, bp);
    let [w, h] = whole;
    let t = s.stop.player.t;
    let at = eight(t, whole);
    let stopped = s.stop.player.paused;
    let words = match s.stop.by {
        None if stopped => "Waiting, because you asked for less motion.",
        None => "Move your mouse, tap, or press Esc.",
        Some(By::Mouse) => "Stopped. You moved the mouse.",
        Some(By::Esc) => "Stopped. You pressed Esc.",
        Some(By::Touch) => "Stopped. You touched it.",
    };
    let em = crate::letters::h2(bp);
    let inner = col().key("stop").role("region").label("Stop it cold.").w_full().max_w(CONTENT + 2.0 * bp.gutter()).px(bp.gutter()).pt(if h < 640.0 { 28.0 } else { h * 0.09 }).items_start()
        .child(crate::letters::metal(&s.scene, "stop-h", &outlines::STOP, em, false, 0.24, 2, Spot::Stop))
        .child(para("stop-p", "Whatever it\u{2019}s doing, the real app stops the moment you move the mouse or press Esc, and lets go of any button it held.", BODY, SOFT).max_w(MEASURE).mt(14.0))
        .child(row().key("say").mt(16.0).gap(16.0).center_y().flex_wrap()
            .child(text(words).key("words").font(TITLE).color(if s.stop.by.is_some() { INK } else { AMBER }).wrap().max_w(w - 2.0 * bp.gutter()))
            .child(crate::ui::chip("again", "Let it carry on").opacity(if stopped { 1.0 } else { 0.0 }).disabled(!stopped)
                .on_press(|s: &mut State| s.stop.carry_on())));
    let room = el().key("stop-stage").w_full().h(h).clip_rounded(0.0).role("group").label("Pointers, files and windows rushing past, until you stop them")
        .on_pointer_move_local(|s: &mut State, p: PointerEvent, tx: &mut Tx| {
            let [x, y, ..] = s.scene.place(Spot::StopStage);
            let now = [p.x + x, p.y + y];
            s.scene.point(now);
            if s.stop.running < ARM {
                s.stop.from = Some(now);
            }
            let from = *s.stop.from.get_or_insert(now);
            if s.stop.by.is_none() && s.stop.player.running() && (now[0] - from[0]).hypot(now[1] - from[1]) > NUDGE {
                s.stop.stop(By::Mouse);
            } else {
                tx.live_only();
            }
        })
        .on_press(|s: &mut State, tx: &mut Tx| s.stop.stop(if tx.touch_tap() { By::Touch } else { By::Mouse }))
        .child(canvas(rush(t, whole, stopped)).key("rush").size(w, h).absolute(0.0, 0.0).a11y_hidden())
        .child(carrier(s.scene.live, at, eight(t - 0.1, whole), t, s.stop.by.is_some()))
        .child(pointer(at, false))
        .child(el().key("stop-over").w_full().absolute(0.0, 0.0).items_center().child(inner));
    s.scene.track(Track::Stop, 0.9, 520.0, s.scene.spot(room, Spot::StopStage))
}

/// How cold the light is: firelight drains out when it stops.
pub fn cold(s: &State) -> f32 {
    let [_, y, _, h] = s.scene.place(Spot::StopStage);
    let here = ramp((y + h * 0.5 - s.scene.size[1] * 0.5).abs(), h * 0.7, h * 0.3);
    if s.stop.by.is_some() { here } else { 0.0 }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn it_stops_and_carries_on() {
        let mut s = Stop::default();
        s.player.visible = true;
        assert!(s.tick(0.1) && s.esc());
        let t = s.player.t;
        assert!(!s.tick(0.1) && s.player.t == t && s.by == Some(By::Esc));
        s.carry_on();
        assert!(s.tick(0.1) && s.player.t > t);
    }
}
