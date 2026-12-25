//! Taking back control. The reader's own mouse stops the ghost, as it does in the app.

use rune::{El, PointerEvent, Shape, Tx, canvas, col, row, text};

use crate::State;
use crate::ghost::{Mood, Pt, carrier, ghost, pointer, trail};
use crate::tokens::*;
use crate::ui::{Player, link_button, stage};

/// How far the mouse has to move, in points, before it counts.
const NUDGE: f32 = 6.0;

#[derive(Clone, Copy, PartialEq)]
pub enum By {
    Mouse,
    Esc,
    Touch,
}

pub struct Stop {
    pub player: Player,
    pub by: Option<By>,
    from: Option<Pt>,
}

impl Default for Stop {
    fn default() -> Self {
        Self { player: Player::at(3.1), by: None, from: None }
    }
}

impl Stop {
    fn stop(&mut self, by: By) {
        if self.by.is_none() {
            self.by = Some(by);
            self.player.paused = true;
        }
    }
    pub fn esc(&mut self) -> bool {
        let can = self.player.visible && self.by.is_none();
        if can {
            self.stop(By::Esc);
        }
        can
    }
    fn carry_on(&mut self) {
        self.by = None;
        self.from = None;
        self.player.paused = false;
    }
}

/// A lazy figure of eight, for something to interrupt.
fn eight(t: f64, w: f32, h: f32) -> Pt {
    let (s, c) = (t as f32 * 1.5).sin_cos();
    [w * 0.5 + w * 0.36 * c, h * 0.6 + h * 0.38 * s * c]
}

pub fn demo(s: &State, bp: Bp) -> El {
    // As wide as the page's content.
    let w = match bp.0 {
        1168 => CONTENT,
        1000 => 952.0,
        _ => bp.stage(),
    };
    let h = 340.0;
    let t = s.stop.player.t;
    let (at, behind) = (eight(t, w, h), eight(t - 0.1, w, h));
    let line: Vec<Pt> = (0..=90).map(|k| eight(t - 1.6 + 1.6 * f64::from(k) / 90.0, w, h)).collect();
    let dots: Vec<Pt> = line.iter().step_by(4).copied().collect();
    let stopped = s.stop.player.paused;
    let words = match s.stop.by {
        None if s.stop.player.paused => "Waiting, because you asked for less motion.",
        None => "Move your mouse or tap in here, or press Esc.",
        Some(By::Mouse) => "Stopped. You moved the mouse.",
        Some(By::Esc) => "Stopped. You pressed Esc.",
        Some(By::Touch) => "Stopped. You touched it.",
    };
    let room = stage("stop-stage", w, h).role("group").label("A ghost moving in a figure of eight, until you stop it")
        .on_visible(|s: &mut State, on, _tx: &mut Tx| s.stop.player.visible = on)
        .on_pointer_move_local(|s: &mut State, p: PointerEvent, tx: &mut Tx| {
            let from = *s.stop.from.get_or_insert([p.x, p.y]);
            if s.stop.by.is_none() && (p.x - from[0]).hypot(p.y - from[1]) > NUDGE {
                s.stop.stop(By::Mouse);
            } else {
                tx.live_only();
            }
        })
        .on_press(|s: &mut State, tx: &mut Tx| s.stop.stop(if tx.touch_tap() { By::Touch } else { By::Mouse }))
        .child(canvas(trail(Shape::new().view_box(w, h), &line, &dots, if stopped { 0.4 } else { 1.0 })).key("trail").size(w, h).absolute(0.0, 0.0).a11y_hidden())
        .child(carrier(at, behind, t, if stopped { Mood::Startled } else { Mood::Calm }))
        .child(pointer(at, false))
        .child(col().key("say").absolute(20.0, 18.0).items_start().gap(14.0)
            .child(text(words).key("words").font(TITLE).color(if stopped { AMBER } else { INK }).wrap().max_w(w - 40.0))
            .child(crate::ui::chip("again", "Let it carry on").opacity(if stopped { 1.0 } else { 0.0 }).disabled(!stopped)
                .on_press(|s: &mut State| s.stop.carry_on())));
    col().key("stop-demo").w_full().mt(36.0).child(room)
}

/// The last thing on the page: three ghosts that look at the reader's pointer.
pub fn audience(s: &State, bp: Bp) -> El {
    let size = if bp.phone() { 64.0 } else { 104.0 };
    let mut out = row().key("audience").gap(size * 0.24).a11y_hidden();
    for i in 0..3 {
        let look = s.contact.look.map_or([0.0, 0.0], |p| [(p[0] - 0.5) * 2.4 - (i as f32 - 1.0) * 0.4, (p[1] - 0.3) * 2.0]);
        let t = s.contact.player.t + f64::from(i) * 1.37;
        let bob = (t * 1.9).sin() as f32 * 7.0;
        out = out.child(ghost(size, t, look, Mood::Calm).key(format!("ghost-{i}")).mt(10.0 + bob + if i == 1 { 0.0 } else { size * 0.16 }));
    }
    out
}

pub fn email_button(address: &str) -> El {
    link_button("email", "Email me", &format!("mailto:{address}"))
}
