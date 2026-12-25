//! The page's small parts: text, buttons, sliders, switches between choices, and the clock that
//! every demo runs on.

use rune::{Color, Drag, El, Phase, Spring, TextStyle, Tx, col, el, row, text};

use crate::State;
use crate::tokens::*;

pub const QUICK: Spring = Spring::new(0.3, 0.15);

pub fn para(key: &str, s: &str, style: TextStyle, color: Color) -> El {
    text(s).key(key.to_owned()).font(style).color(color).wrap().selectable(true)
}

/// A section, with its heading and a paragraph. Its key is the anchor that links go to.
pub fn section(id: &str, title: &str, lead: &str, bp: Bp, ink: Color, soft: Color) -> El {
    let h2 = bp.h2();
    col().key(id.to_owned()).role("region").label(title).w_full().py(if bp.phone() { 56.0 } else { 88.0 })
        .child(text(title).key([id, "-h"].concat()).role("heading").level(2).font(h2).color(ink).wrap().selectable(true).max_w(h2.size * 15.0))
        .child(para(&[id, "-p"].concat(), lead, BODY, soft).max_w(MEASURE).mt(16.0))
}

/// Side by side on a wide page, one under the other on a narrow one.
pub fn split(key: &str, bp: Bp) -> El {
    if bp.stack() { col().gap(24.0) } else { row().gap(32.0) }.key(key.to_owned()).w_full().mt(36.0)
}

/// What goes beside a stage: the rest of the row, or all of the column.
pub fn beside(e: El, bp: Bp) -> El {
    if bp.stack() { e.w_full() } else { e.w(0.0).grow(1.0).min_w(0.0) }
}

/// The dark box that a demo plays in.
pub fn stage(key: &str, w: f32, h: f32) -> El {
    el().key(key.to_owned()).size(w, h).radius(R).fill(PANEL).clip_rounded(R)
}

fn pill(key: &str, label: &str, fill: Color, hover: Color, ink: Color) -> El {
    row().key(key.to_owned()).h(48.0).px(22.0).gap(10.0).center().radius(24.0).fill(fill).hover(hover).press_scale(0.97)
        .child(text(label).key("label").font(STRONG).color(ink))
}

/// The main button of the page: a link.
pub fn link_button(key: &str, label: &str, href: &str) -> El {
    pill(key, label, INK, Color::WHITE, NIGHT).href(href)
}

/// A quieter link.
pub fn quiet_link(key: &str, label: &str, href: &str) -> El {
    pill(key, label, RAISED, LINE, INK).href(href)
}

/// The download button. There is nothing to download yet, so pressing it says that.
pub fn soon_button(key: &str) -> El {
    pill(key, "Download coming soon", AMBER, AMBER.mix(Color::WHITE, 0.25), NIGHT).role("button").focusable(true)
        .on_press(|s: &mut State| s.asked_download = true)
}

/// A small button inside a demo.
pub fn chip(key: &str, label: &str) -> El {
    row().key(key.to_owned()).role("button").focusable(true).h(40.0).px(16.0).center().radius(20.0).fill(RAISED).hover(LINE).press_scale(0.97)
        .child(text(label).key("label").font(SMALL).color(INK))
}

/// A slider from `lo` to `hi`, `w` wide, with its name and value above it.
pub fn slider(key: &'static str, name: &str, shown: &str, value: f64, range: (f64, f64), w: f32, set: fn(&mut State, f64)) -> El {
    const KNOB: f32 = 24.0;
    let (lo, hi) = range;
    let part = (((value - lo) / (hi - lo)) as f32).clamp(0.0, 1.0);
    let travel = w - KNOB;
    let step = (hi - lo) / 20.0;
    let track = el().key("track").role("slider").label(name).range_value(value, lo, hi).range_step(step).focusable(true)
        .on_step(move |s: &mut State, steps, _| set(s, (value + step * f64::from(steps)).clamp(lo, hi)))
        .size(w, 36.0).touch_drag_axis(true)
        .on_drag(move |s: &mut State, d: &mut Drag, tx: &mut Tx| {
            if d.phase != Phase::Up {
                let at = f64::from(((d.x - KNOB / 2.0) / travel).clamp(0.0, 1.0));
                set(s, lo + (hi - lo) * at);
                tx.instant();
            }
        })
        .child(el().key("rail").size(w, 4.0).radius(2.0).fill(LINE).absolute(0.0, 16.0).a11y_hidden())
        .child(el().key("lit").size(KNOB / 2.0 + travel * part, 4.0).radius(2.0).fill(TRAIL).absolute(0.0, 16.0).a11y_hidden())
        .child(el().key("knob").size(KNOB, KNOB).radius(KNOB / 2.0).fill(INK).absolute(travel * part, 6.0).a11y_hidden());
    col().key(key).w(w)
        .child(row().key("top").w_full().justify_between()
            .child(text(name).key("name").font(SMALL).color(SOFT))
            .child(text(shown).key("value").font(CODE).color(INK)))
        .child(track)
}

/// One of a few choices.
pub fn choice(key: &'static str, name: &str, names: &[&'static str], at: usize, w: f32, set: fn(&mut State, usize)) -> El {
    let part = (w - 6.0) / names.len() as f32;
    let mut options = row().key("options").absolute(3.0, 3.0);
    for (i, option) in names.iter().enumerate() {
        options = options.child(el().key(*option).role("radio").label(*option).checked(i == at).focusable(true).size(part, 36.0).center()
            .on_press(move |s: &mut State| set(s, i))
            .child(text(*option).font(SMALL).color(if i == at { NIGHT } else { INK })));
    }
    col().key(key).w(w).gap(6.0)
        .child(text(name).key("name").font(SMALL).color(SOFT))
        .child(el().key("track").role("radiogroup").label(name).size(w, 42.0).radius(21.0).fill(RAISED)
            .child(el().key("thumb").size(part, 36.0).radius(18.0).fill(TRAIL).absolute(3.0 + part * at as f32, 3.0).motion(QUICK))
            .child(options))
}

/// A demo's clock. It runs only while the demo is on screen and isn't paused.
#[derive(Clone, Copy, Debug)]
pub struct Player {
    pub t: f64,
    pub visible: bool,
    pub paused: bool,
}

impl Player {
    /// `t` is where it stands before it runs: what the static page shows.
    pub const fn at(t: f64) -> Player {
        Player { t, visible: false, paused: false }
    }
    pub fn running(&self) -> bool {
        self.visible && !self.paused
    }
    pub fn tick(&mut self, dt: f64) -> bool {
        if self.running() {
            self.t += dt;
        }
        self.running()
    }
}
