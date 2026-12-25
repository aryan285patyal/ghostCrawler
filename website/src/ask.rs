//! Where GhostCrawler is going: say what you want, and it finds its own way by looking. None of this is
//! built, and the page says so. The window's parts keep changing places, so a script of fixed clicks
//! would miss.

use rune::{Color, El, col, el, row, text};

use crate::State;
use crate::ghost::{Pt, carrier, pointer, pt, ripple, tick_mark};
use crate::path::{Draws, P, Plan, Rng, Settings, dist};
use crate::scene::{Pose, Spot, ramp};
use crate::tokens::*;
use crate::ui::{Player, QUICK, beside, chip, split, stage};

enum Does {
    Click,
    Type(&'static str),
}

struct Step {
    /// What it looks for, which is a part of the window.
    part: usize,
    does: Does,
    says: &'static str,
}

struct Part {
    name: &'static str,
    field: bool,
}

struct Request {
    ask: &'static str,
    window: &'static str,
    parts: [Part; 4],
    steps: &'static [Step],
    done: &'static str,
}

const fn field(name: &'static str) -> Part {
    Part { name, field: true }
}
const fn button(name: &'static str) -> Part {
    Part { name, field: false }
}

const REQUESTS: [Request; 3] = [
    Request {
        ask: "Message my professor", window: "New message", done: "Sent.",
        parts: [field("Message"), button("Send"), button("Attach"), field("Subject")],
        steps: &[
            Step { part: 3, does: Does::Type("Thursday"), says: "Fill in the subject" },
            Step { part: 0, does: Does::Type("Free at 3 pm?"), says: "Write the message" },
            Step { part: 1, does: Does::Click, says: "Press Send" },
        ],
    },
    Request {
        ask: "Rename these screenshots", window: "Screenshots", done: "Renamed.",
        parts: [button("Select all"), field("New name"), button("Delete"), button("Rename")],
        steps: &[
            Step { part: 0, does: Does::Click, says: "Select them all" },
            Step { part: 1, does: Does::Type("lab-setup"), says: "Type the new name" },
            Step { part: 3, does: Does::Click, says: "Press Rename, not Delete" },
        ],
    },
    Request {
        ask: "Fill in this form", window: "Book a room", done: "Booked.",
        parts: [field("Name"), button("Clear"), field("Room"), button("Book")],
        steps: &[
            Step { part: 0, does: Does::Type("Sam Rivera"), says: "Fill in the name" },
            Step { part: 2, does: Does::Type("B-204"), says: "Fill in the room" },
            Step { part: 3, does: Does::Click, says: "Press Book, not Clear" },
        ],
    },
];

const LOOK: f64 = 0.65;
const TRAVEL: f64 = 0.7;
const KEY: f64 = 0.07;
/// How often the parts change places, and how long they take to.
const SHUFFLE: f64 = 2.3;
const SLIDE: f64 = 0.45;

#[derive(Clone, Copy, Debug, PartialEq)]
enum Phase {
    Look,
    Go,
    Act,
    Done,
}

pub struct Ask {
    pub player: Player,
    asked: usize,
    step: usize,
    phase: Phase,
    began: f64,
    from: P,
    aim: P,
    /// It has just missed, because what it was going to had moved.
    missed: bool,
    size: Pt,
    seed: u64,
}

impl Default for Ask {
    fn default() -> Self {
        let mut a = Ask { player: Player::at(0.9), asked: 0, step: 1, phase: Phase::Look, began: 0.5, from: [120.0, 90.0], aim: [0.0; 2], missed: false, size: [740.0, 420.0], seed: 5 };
        a.from = a.place(3, 0.0);
        a
    }
}

fn size(bp: Bp) -> Pt {
    [bp.stage(), if bp.phone() { 360.0 } else { 420.0 }]
}

/// The window, on a stage this big.
fn window([w, h]: Pt) -> [f32; 4] {
    let m = if w < 500.0 { 12.0 } else { 34.0 };
    [m, m, w - 2.0 * m, h - 2.0 * m]
}

impl Ask {
    fn request(&self) -> &'static Request {
        &REQUESTS[self.asked]
    }

    /// The order the parts are in after `n` changes. Every change moves every part.
    fn slot(part: usize, n: i64) -> usize {
        (part + [0, 1, 3, 2, 0, 3, 1, 2][n.rem_euclid(8) as usize] + n.div_euclid(8).rem_euclid(4) as usize) % 4
    }

    /// The middle of a part on the stage, at a time.
    fn place(&self, part: usize, t: f64) -> P {
        let [x, y, w, h] = window(self.size);
        let at = |slot: usize| {
            let (c, r) = ((slot % 2) as f32, (slot / 2) as f32);
            pt([f64::from(x + w * (0.27 + 0.46 * c)), f64::from(y + 34.0 + (h - 34.0) * (0.27 + 0.36 * r))]).map(f64::from)
        };
        let n = (t / SHUFFLE).floor();
        let k = f64::from(ramp((t - n * SHUFFLE) as f32, (SHUFFLE - SLIDE) as f32, SHUFFLE as f32));
        let (a, b) = (at(Self::slot(part, n as i64)), at(Self::slot(part, n as i64 + 1)));
        [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k]
    }

    fn target(&self) -> P {
        self.request().steps.get(self.step).map_or(self.aim, |s| self.place(s.part, self.player.t))
    }

    fn enter(&mut self, phase: Phase) {
        self.from = self.pointer(self.player.t).0;
        self.phase = phase;
        self.began = self.player.t;
    }

    pub fn ask(&mut self, i: usize) {
        self.from = self.pointer(self.player.t).0;
        (self.asked, self.step, self.phase, self.began, self.missed) = (i, 0, Phase::Look, self.player.t, false);
        self.seed += 1;
        self.player.paused = false;
    }

    fn acts_for(&self) -> f64 {
        match self.request().steps.get(self.step).map(|s| &s.does) {
            Some(Does::Type(words)) => 0.35 + KEY * words.chars().count() as f64,
            _ => 0.4,
        }
    }

    pub fn tick(&mut self, dt: f64) -> bool {
        if !self.player.tick(dt) {
            return false;
        }
        let into = self.player.t - self.began;
        match self.phase {
            Phase::Look if into >= LOOK => {
                let seen = self.target();
                self.enter(Phase::Go);
                self.aim = seen;
                self.seed += 1;
            }
            Phase::Go if into >= TRAVEL => {
                self.missed = dist(self.target(), self.aim) > 12.0;
                self.enter(if self.missed { Phase::Look } else { Phase::Act });
            }
            Phase::Act if into >= self.acts_for() => {
                self.aim = self.target();
                self.enter(Phase::Look);
                self.missed = false;
                self.step += 1;
                if self.step == self.request().steps.len() {
                    self.phase = Phase::Done;
                }
            }
            Phase::Done if into > 4.0 => self.ask((self.asked + 1) % REQUESTS.len()),
            _ => {}
        }
        true
    }

    /// Where the pointer is, and which way it was a moment ago.
    fn pointer(&self, t: f64) -> (P, P) {
        let into = t - self.began;
        match self.phase {
            Phase::Look | Phase::Done => (self.from, self.from),
            Phase::Act => {
                let p = self.request().steps.get(self.step).map_or(self.aim, |s| self.place(s.part, t));
                (p, p)
            }
            Phase::Go => {
                let set = Settings::default();
                let draws = Draws::random(self.from, self.aim, &set, &mut Rng::new(self.seed * 7 + 3));
                let part = |t: f64| (t / TRAVEL).clamp(0.0, 1.0);
                Plan::new(self.from, self.aim, &set, draws, None).map_or((self.aim, self.aim), |p| (p.at(part(into)), p.at(part(into - 0.1))))
            }
        }
    }

    fn typed(&self, part: usize) -> String {
        let steps = self.request().steps;
        let Some(i) = steps.iter().position(|s| s.part == part) else { return String::new() };
        let Does::Type(words) = steps[i].does else { return String::new() };
        if self.step > i {
            return words.to_owned();
        }
        if self.step == i && self.phase == Phase::Act {
            return words.chars().take(((self.player.t - self.began - 0.2).max(0.0) / KEY) as usize).collect();
        }
        String::new()
    }
}

pub fn pose(s: &State) -> Pose {
    let (at, before) = s.ask.pointer(s.ask.player.t);
    crate::ghost::beside_pointer(&s.scene, Spot::AskStage, pt(at), pt(before), s.ask.missed && s.ask.phase == Phase::Look)
}

pub fn demo(s: &State, bp: Bp) -> El {
    let a = &s.ask;
    let [w, h] = size(bp);
    let t = a.player.t;
    let request = a.request();
    let [wx, wy, ww, wh] = window([w, h]);
    let (at, before) = a.pointer(t);
    let (at, before) = (pt(at), pt(before));
    let acting = a.phase == Phase::Act;
    let mut win = el().key("ask-window").size(ww, wh).radius(12.0).fill(PAPER).absolute(wx, wy).clip_rounded(12.0)
        .child(el().key("bar").size(ww, 34.0).fill(INK).absolute(0.0, 0.0))
        .child(text(request.window).key("title").font(SMALL).color(PAPER_INK).absolute(16.0, 6.0))
        .child(text(if a.phase == Phase::Done { request.done } else { "" }).key("done").font(TITLE).color(PAPER_INK).absolute(24.0, wh - 48.0));
    let (pw, ph) = (ww * 0.40, 46.0);
    for (i, part) in request.parts.iter().enumerate() {
        let p = pt(a.place(i, t));
        let on = acting && request.steps.get(a.step).is_some_and(|s| s.part == i);
        let typed = a.typed(i);
        let (fill, ink) = if part.field { (Color::WHITE, if typed.is_empty() { PAPER_SOFT } else { PAPER_INK }) } else if on { (TRAIL, NIGHT) } else { (PAPER_INK, INK) };
        win = win.child(row().key(format!("part-{i}")).size(pw, ph).radius(8.0).fill(fill).border(if on { 2.0 } else { 1.0 }, if on { TRAIL } else { PAPER_SOFT }).center_y().px(12.0)
            .absolute(p[0] - wx - pw * 0.5, p[1] - wy - ph * 0.5)
            .child(text(if typed.is_empty() { part.name.to_owned() } else { typed }).key("name").font(SMALL).color(ink)));
    }
    // The part it has its eye on.
    let looking = a.phase == Phase::Look && a.step < request.steps.len();
    let seen = pt(a.target());
    let close = 1.0 - ramp((t - a.began) as f32, 0.0, LOOK as f32);
    let (rw, rh) = (pw + 14.0 + 60.0 * close, ph + 14.0 + 60.0 * close);
    let desk = stage("ask-stage", w, h).role("image").label("A made-up window whose fields and buttons keep changing places. The ghost looks for each one, goes to it and uses it.")
        .child(win.a11y_hidden())
        .child(el().key("eye").size(rw, rh).radius(12.0).border(2.5, TRAIL.mix(NIGHT, 0.35)).absolute(seen[0] - rw * 0.5, seen[1] - rh * 0.5).opacity(if looking { 1.0 - close * 0.7 } else { 0.0 }).a11y_hidden())
        .child(ripple(at, (acting || a.phase == Phase::Done).then_some(t - a.began)))
        .child(carrier(s.scene.live, at, before, t, a.missed))
        .child(pointer(at, acting && t - a.began < 0.12));
    let desk = s.scene.spot(desk, Spot::AskStage);

    let mut asks = col().key("requests").role("radiogroup").label("Ask it for something").w_full().gap(8.0);
    for (i, r) in REQUESTS.iter().enumerate() {
        let on = i == a.asked;
        asks = asks.child(row().key(format!("request-{i}")).role("radio").checked(on).label(r.ask).focusable(true)
            .w_full().min_h(48.0).px(16.0).py(11.0).center_y().radius(R).fill(if on { TRAIL } else { PANEL }).hover(if on { TRAIL } else { RAISED }).press_scale(0.98).motion(QUICK)
            .on_press(move |s: &mut State| s.ask.ask(i))
            .child(text(format!("\u{201c}{}\u{201d}", r.ask)).key("words").font(STRONG).color(if on { NIGHT } else { INK }).wrap().w(0.0).grow(1.0)));
    }
    let mut plan = col().key("plan").w_full().gap(4.0);
    for i in 0..3 {
        let done = i < a.step;
        plan = plan.child(row().key(format!("plan-{i}")).w_full().gap(10.0).py(5.0)
            .child(tick_mark(done, i == a.step))
            .child(text(request.steps[i].says).key("says").font(SMALL).color(if i == a.step { INK } else { SOFT }).wrap().w(0.0).grow(1.0)));
    }
    let word = match a.phase {
        Phase::Look if a.missed => "It moved. Looking again.",
        Phase::Look => "Looking\u{2026}",
        Phase::Go => "Going there",
        Phase::Act => "Got it",
        Phase::Done => request.done,
    };
    let side = beside(col().key("ask-side").gap(16.0), bp).child(asks).child(plan)
        .child(row().key("ask-foot").w_full().gap(14.0).center_y()
            .child(chip("ask-pause", if a.player.paused { "Play" } else { "Pause" }).on_press(|s: &mut State| s.ask.player.paused ^= true))
            .child(text(word).key("word").font(STRONG).color(if a.missed { AMBER } else { SOFT }).wrap().w(0.0).grow(1.0)));
    split("ask-split", bp).child(desk).child(side)
}

/// What has to be built before that is true.
pub fn planned(bp: Bp) -> El {
    const PLANS: [(&str, &str); 3] = [
        ("Claude at the wheel", "An MCP connection, so that Claude can use the mouse and keyboard to do a whole task for you."),
        ("Eyes that decide", "A vision model picks each next move from what is on the screen, so a button that has moved is still found."),
        ("Show it once", "Record yourself doing something, and it does the same from then on."),
    ];
    let mut out = if bp.stack() { col().gap(20.0) } else { row().gap(32.0) }.key("planned").role("list").label("What has to be built first").w_full().mt(40.0);
    for (name, what) in PLANS {
        let c = col().key(name).role("listitem").gap(6.0);
        out = out.child(if bp.stack() { c.w_full() } else { c.w(0.0).grow(1.0) }
            .child(text("To come").key("when").font(SMALL).color(AMBER))
            .child(text(name).key("name").font(TITLE).color(INK).wrap())
            .child(text(what).key("what").font(BODY).color(SOFT).wrap()));
    }
    out
}

pub fn resize(s: &mut State, bp: Bp) {
    s.ask.size = size(bp);
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn every_request_gets_done_though_everything_moves() {
        let mut missed = false;
        for (i, r) in REQUESTS.iter().enumerate() {
            let mut a = Ask::default();
            a.player.visible = true;
            a.ask(i);
            let mut spent = 0.0;
            while a.phase != Phase::Done {
                a.tick(1.0 / 60.0);
                missed |= a.missed;
                spent += 1.0 / 60.0;
                assert!(spent < 40.0, "{} takes too long", r.ask);
            }
            for s in r.steps {
                if let Does::Type(words) = s.does {
                    assert_eq!(a.typed(s.part), words);
                }
            }
        }
        assert!(missed, "at least one button got away once");
    }

    #[test]
    fn no_two_parts_are_in_one_place() {
        for n in -3..40 {
            let mut slots = [0, 1, 2, 3].map(|p| Ask::slot(p, n));
            slots.sort_unstable();
            assert_eq!(slots, [0, 1, 2, 3]);
        }
    }
}
