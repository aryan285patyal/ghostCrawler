//! The playground: press anywhere, and the ghost goes there the way your settings say.

use rune::{Drag, El, Phase, Shape, Tx, canvas, col, el, row, text};

use crate::State;
use crate::ghost::{Pt, beside_pointer, carrier, pointer, pt, ripple, trail};
use crate::scene::{Pose, Spot, Track};
use crate::path::{Draws, Figure, P, Plan, Rng, Settings, dist};
use crate::tokens::*;
use crate::ui::{Player, beside, choice, slider, split, stage};

const FIGURES: [(&str, Figure); 3] = [("None", Figure::None), ("Circle", Figure::Circle), ("Triangle", Figure::Triangle)];
/// Until someone presses, the ghost wanders by itself, resting this long between Moves.
const REST: f64 = 1.1;

pub struct Play {
    pub player: Player,
    pub settings: Settings,
    pub seconds: f64,
    plan: Option<Plan>,
    /// When the Move began, on the player's clock.
    began: f64,
    /// How long it takes. Changing the Duration changes the next Move, not this one.
    lasts: f64,
    /// A setting has changed, and no Move has shown it yet.
    changed: bool,
    at: P,
    /// The stage's size at the last frame.
    size: Pt,
    rng: Rng,
    /// Someone has pressed, so it no longer wanders.
    pub led: bool,
    /// It has the reader's pointer, and their lamp with it.
    pub taken: bool,
    /// What it drew before this Move.
    drawn: Vec<Vec<Pt>>,
    pub refused: bool,
    said: P,
}

impl Default for Play {
    fn default() -> Self {
        let mut play = Play {
            player: Player::at(0.0), settings: Settings { figure: Figure::Circle, figure_px: 90.0, ..Settings::default() }, seconds: 1.6,
            plan: None, began: 0.0, lasts: 1.6, changed: false, at: [60.0, 300.0], size: [320.0, 360.0], rng: Rng::new(11), led: false, taken: false, drawn: Vec::new(), refused: false, said: [250.0, 90.0],
        };
        // The static page shows a Move that is nearly there.
        play.go([250.0, 90.0]);
        play.player.t = 1.35;
        play
    }
}

/// The stage gives way on a short screen, so that all of the section can stay on it.
fn stage_size(s: &State, bp: Bp) -> Pt {
    let tall = if s.scene.live && !bp.stack() { (s.scene.size[1] - 296.0).clamp(350.0, 440.0) } else { 440.0 };
    [bp.stage(), if bp.phone() { 360.0 } else { tall }]
}

impl Play {
    /// Sets off for `to`, or says that there is no room for the Figure, as the app does.
    fn go(&mut self, to: P) {
        let from = self.now().0;
        if dist(from, to) < 1.0 {
            return;
        }
        let bounds = [0.0, 0.0, f64::from(self.size[0]), f64::from(self.size[1])];
        // The app tries fifty random places for a Figure before it gives up.
        let plan = (0..50).find_map(|_| {
            let draws = Draws::random(from, to, &self.settings, &mut self.rng);
            Plan::new(from, to, &self.settings, draws, Some(bounds))
        });
        self.refused = plan.is_none();
        if plan.is_some() {
            if let Some(last) = &self.plan {
                self.drawn.push((0..=120).map(|k| pt(last.at(f64::from(k) / 120.0))).collect());
                let extra = self.drawn.len().saturating_sub(if self.taken { 5 } else { 0 });
                self.drawn.drain(..extra);
            }
            self.at = from;
            self.said = to;
            self.plan = plan;
            self.began = self.player.t;
            self.lasts = self.seconds;
            self.changed = false;
        }
    }

    fn part(&self, t: f64) -> f64 {
        ((t - self.began) / self.lasts).clamp(0.0, 1.0)
    }

    /// Where the pointer is, and where it was a moment ago.
    fn now(&self) -> (P, P) {
        match &self.plan {
            Some(p) => (p.at(self.part(self.player.t)), p.at(self.part(self.player.t - 0.1))),
            None => (self.at, self.at),
        }
    }

    /// Whether there is still something to watch.
    pub fn busy(&self) -> bool {
        self.changed || self.player.t - self.began < self.lasts + 1.0
    }

    pub fn tick(&mut self, dt: f64) -> bool {
        let on = self.player.tick(dt);
        let still = self.player.t - self.began - self.lasts;
        if on && (still > REST && !self.led || still > 0.25 && self.changed) {
            let (w, h) = (f64::from(self.size[0]), f64::from(self.size[1]));
            let mut to = self.at;
            for _ in 0..20 {
                to = [self.rng.uniform(30.0, w - 60.0).round(), self.rng.uniform(30.0, h - 70.0).round()];
                if dist(to, self.now().0) > w * 0.4 {
                    break;
                }
            }
            self.go(to);
        }
        on
    }

    /// The stage changed size: bring the pointer back inside it.
    fn resize(&mut self, size: Pt) -> bool {
        let changed = size != self.size;
        if changed {
            self.size = size;
            let at = self.now().0;
            self.plan = None;
            self.drawn.clear();
            self.at = [at[0].min(f64::from(size[0]) - 60.0), at[1].min(f64::from(size[1]) - 60.0)];
            self.said = self.at;
            self.began = self.player.t - self.lasts;
        }
        changed
    }

    fn command(&self) -> String {
        let s = &self.settings;
        let figure = FIGURES.iter().find(|f| f.1 == s.figure).map_or("none", |f| f.0).to_lowercase();
        let mut c = format!("ghostcrawler mouse move {} {} --duration {:.1} --curve {:.2} --jitter {:.0}", self.said[0], self.said[1], self.seconds, s.curve_std, s.jitter_px);
        if !s.natural {
            c.push_str(" --speed constant");
        }
        if s.figure != Figure::None {
            c.push_str(&format!(" --figure {figure} --figure-size {:.0}", s.figure_px));
        }
        c
    }
}

/// Changes a setting. The ghost shows it with a new Move as soon as it has finished this one.
fn change(s: &mut State, f: impl FnOnce(&mut Play)) {
    f(&mut s.play);
    s.play.changed = true;
    s.play.refused = false;
}

/// Whether the ghost has the reader's pointer now: as the section arrives, until they have scrolled
/// halfway through it or pressed somewhere.
pub fn takes(s: &State) -> bool {
    let [_, y, _, h] = s.scene.place(Spot::PlayStage);
    let middle = (y + h * 0.5) / s.scene.size[1];
    let [from, to] = s.scene.held(Track::Play);
    s.scene.live && !s.scene.calm && !s.play.led && (0.2..0.8).contains(&middle) && if to > from { s.scene.through(Track::Play) < 0.55 } else { middle > 0.42 }
}

/// Where its pointer is on the screen.
pub fn lamp(s: &State) -> [f32; 2] {
    let [x, y, ..] = s.scene.place(Spot::PlayStage);
    let at = pt(s.play.now().0);
    [x + at[0], y + at[1]]
}

pub fn pose(s: &State) -> Pose {
    let (at, behind) = s.play.now();
    beside_pointer(&s.scene, Spot::PlayStage, pt(at), pt(behind), s.play.refused)
}

pub fn demo(s: &State, bp: Bp) -> El {
    let p = &s.play;
    let size = stage_size(s, bp);
    let [w, h] = size;
    let (at, behind) = p.now();
    let mut line: Vec<Pt> = Vec::new();
    let mut dots: Vec<Pt> = Vec::new();
    if let Some(plan) = &p.plan {
        let part = p.part(p.player.t);
        line = (0..=160).map(|k| pt(plan.at(part * f64::from(k) / 160.0))).collect();
        // Sixty dots at most, all the same time apart.
        let count = (p.lasts * 24.0).min(60.0);
        dots = (0..=(part * count) as usize).map(|k| pt(plan.at(k as f64 / count))).collect();
    }
    let arrived = p.plan.as_ref().filter(|_| p.part(p.player.t) >= 1.0).map(|_| p.player.t - p.began - p.lasts);
    let mut grid = Shape::new().view_box(w, h);
    for x in 1..(w / 40.0) as i32 + 1 {
        for y in 1..(h / 40.0) as i32 + 1 {
            grid = grid.rounded_rect([x as f32 * 40.0 - 1.0, y as f32 * 40.0 - 1.0, 2.0, 2.0], 1.0, LINE);
        }
    }
    let mut old = Shape::new().view_box(w, h);
    for (i, line) in p.drawn.iter().rev().enumerate() {
        old = trail(old, line, &[], 0.8 - 0.14 * i as f32);
    }
    let target = pt(p.said);
    let place = stage("play-stage", w, h).role("button").label("The playground. Press anywhere to send the ghost there.").focusable(true)
        .cursor(if p.taken { rune::Cursor::Hidden } else { rune::Cursor::Crosshair })
        .touch_drag_axis(true)
        .on_drag(|s: &mut State, d: &mut Drag, _tx: &mut Tx| {
            if d.phase == Phase::Up && !d.cancelled() && d.dx.hypot(d.dy) < 10.0 {
                s.play.led = true;
                let [w, h] = s.play.size;
                s.play.go([f64::from(d.x.clamp(2.0, w - 2.0)).round(), f64::from(d.y.clamp(2.0, h - 2.0)).round()]);
            }
        })
        .child(canvas(grid).key("grid").size(w, h).absolute(0.0, 0.0).a11y_hidden())
        .child(el().key("target").size(26.0, 26.0).radius(13.0).border(1.5, AMBER).absolute(target[0] - 13.0, target[1] - 13.0).a11y_hidden())
        .child(canvas(old).key("drawn").size(w, h).absolute(0.0, 0.0).a11y_hidden())
        .child(canvas(trail(Shape::new().view_box(w, h), &line, &dots, 1.0)).key("trail").size(w, h).absolute(0.0, 0.0).a11y_hidden())
        .child(ripple(pt(at), arrived))
        .child(carrier(s.scene.live, pt(at), pt(behind), p.player.t, p.refused))
        .child(pointer(pt(at), false))
        .child(text(if p.refused { "No room for that shape there, so it stays put. So does the real one." } else if p.taken { "It has your pointer." } else if p.led { "" } else { "It\u{2019}s yours again. Click anywhere." })
            .key("hint").font(TITLE).color(if p.refused || p.taken { AMBER } else { INK }).wrap().max_w(w - 40.0).absolute(20.0, 18.0));
    // The controls are as wide as what's left beside the stage.
    let cw = match bp.0 {
        1000 => 280.0,
        1168 => 348.0,
        _ => bp.stage(),
    };
    let set = &p.settings;
    let controls = beside(col().key("play-controls").gap(18.0), bp)
        .child(slider("curve", "Curve", &format!("{:.2}", set.curve_std), set.curve_std, (0.0, 0.3), cw, |s, v| change(s, |p| p.settings.curve_std = v)))
        .child(slider("jitter", "Jitter", &format!("{:.0} px", set.jitter_px), set.jitter_px, (0.0, 12.0), cw, |s, v| change(s, |p| p.settings.jitter_px = v.round())))
        .child(slider("time", "Duration", &format!("{:.1} s", p.seconds), p.seconds, (0.2, 4.0), cw, |s, v| change(s, |p| p.seconds = (v * 10.0).round() / 10.0)))
        .child(choice("speed", "Speed", &["Like a hand", "Constant"], usize::from(!set.natural), cw, |s, i| change(s, |p| p.settings.natural = i == 0)))
        .child(choice("figure", "Shape on the way", &["None", "Circle", "Triangle"], FIGURES.iter().position(|f| f.1 == set.figure).unwrap_or(0), cw,
            |s, i| change(s, |p| p.settings.figure = FIGURES[i].1)));
    split("play-split", bp).child(s.scene.spot(place, Spot::PlayStage)).child(controls)
}

pub fn resize(s: &mut State, bp: Bp) -> bool {
    let size = stage_size(s, bp);
    s.play.resize(size)
}

/// The same Move as the app's own command.
pub fn command(s: &State) -> El {
    col().key("play-command").w_full()
        .child(row().key("command").w_full().px(18.0).py(14.0).radius(R).fill(PANEL)
            .child(text(s.play.command()).key("command-text").font(CODE).color(INK).wrap().selectable(true).w(0.0).grow(1.0)))
        .child(text("The same Move as a command. The dots are equal steps of time, so they bunch up where the pointer is slow.").key("play-note").font(SMALL).color(SOFT).wrap().mt(12.0))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn it_wanders_until_it_is_led() {
        let mut p = Play::default();
        p.player.visible = true;
        let first = p.said;
        for _ in 0..240 {
            p.tick(1.0 / 60.0);
        }
        assert_ne!(p.said, first);
        p.led = true;
        p.go([40.0, 40.0]);
        for _ in 0..600 {
            p.tick(1.0 / 60.0);
        }
        assert_eq!(p.now().0, [40.0, 40.0]);
    }

    #[test]
    fn a_shape_with_no_room_is_refused() {
        let mut p = Play::default();
        p.settings.figure_px = 5000.0;
        p.go([40.0, 40.0]);
        assert!(p.refused);
    }
}
