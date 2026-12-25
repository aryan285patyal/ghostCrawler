//! The hero's stage: a small made-up desktop, and an Action list that runs on it. Every Move is
//! planned by the same maths as the app's.

use rune::{Color, El, Shape, canvas, col, el, row, text};

use crate::State;
use crate::ghost::{Mood, Pt, carrier, pointer, pt, ripple, trail};
use crate::path::{Draws, P, Plan, Rng, Settings};
use crate::tokens::*;
use crate::ui::{Player, beside, chip, split, stage};

const QUERY: &str = "pumpkin soup";
/// Seconds for each character at the app's own 80 words a minute.
const KEY: f64 = 0.15;
const PRESS: f64 = 0.08;
/// Where the demo stands on the static page: the ghost is on its way with the file.
pub const POSTER: f64 = 7.62;

pub struct Desk {
    pub player: Player,
}

impl Default for Desk {
    fn default() -> Self {
        Self { player: Player::at(POSTER) }
    }
}

/// Where everything is, for a stage this wide.
struct Places {
    size: Pt,
    window: [f32; 4],
    field: [f32; 4],
    button: [f32; 4],
    file: Pt,
    folder: Pt,
    start: P,
}

fn places(bp: Bp) -> Places {
    let w = bp.stage();
    if bp.phone() {
        let win = [12.0, 14.0, w - 24.0, 218.0];
        Places {
            size: [w, 400.0], window: win,
            field: [win[0] + 14.0, win[1] + 52.0, win[2] - 28.0 - 84.0, 42.0],
            button: [win[0] + win[2] - 14.0 - 76.0, win[1] + 52.0, 76.0, 42.0],
            file: [62.0, 312.0], folder: [w - 70.0, 312.0], start: [f64::from(w) * 0.5, 262.0],
        }
    } else {
        let win = [28.0, 30.0, w * 0.66, 320.0];
        Places {
            size: [w, 460.0], window: win,
            field: [win[0] + 20.0, win[1] + 62.0, win[2] - 40.0 - 102.0, 46.0],
            button: [win[0] + win[2] - 20.0 - 92.0, win[1] + 62.0, 92.0, 46.0],
            file: [w - 78.0, 82.0], folder: [w - 78.0, 370.0], start: [f64::from(w) * 0.4, 420.0],
        }
    }
}

struct Step {
    label: String,
    from: P,
    to: P,
    travel: f64,
    typing: bool,
    click: bool,
    hold: bool,
}

fn steps(at: &Places) -> Vec<Step> {
    let field = [f64::from(at.field[0] + at.field[2] * 0.4), f64::from(at.field[1] + 25.0)].map(f64::round);
    let button = [f64::from(at.button[0] + at.button[2] * 0.55), f64::from(at.button[1] + 24.0)].map(f64::round);
    let (file, folder) = (at.file.map(f64::from).map(f64::round), at.folder.map(f64::from).map(f64::round));
    let step = |label: String, from, to, travel| Step { label, from, to, travel, typing: false, click: false, hold: false };
    vec![
        Step { click: true, ..step(format!("{{type: click, x: {}, y: {}}}", field[0], field[1]), at.start, field, 0.9) },
        Step { typing: true, ..step(format!("{{type: type, text: \"{QUERY}\"}}"), field, field, KEY * QUERY.len() as f64) },
        Step { click: true, ..step(format!("{{type: click, x: {}, y: {}}}", button[0], button[1]), field, button, 0.7) },
        step(format!("{{type: move, x: {}, y: {}}}", file[0], file[1]), button, file, 0.9),
        Step { hold: true, ..step(format!("{{type: move, x: {}, y: {}, hold: left}}", folder[0], folder[1]), file, folder, 1.3) },
    ]
}

/// The gap between two Actions, long enough to follow.
const GAP: f64 = 0.45;
const LEAD: f64 = 0.7;
const REST: f64 = 2.6;

fn length(s: &Step) -> f64 {
    s.travel + if s.click { PRESS } else { 0.0 }
}

/// How the desktop looks at one moment.
struct Now {
    at: P,
    behind: P,
    line: Vec<Pt>,
    dots: Vec<Pt>,
    down: bool,
    click: Option<(P, f64)>,
    typed: usize,
    searched: bool,
    file: P,
    filed: bool,
    /// Which step is running, and which have finished.
    active: Option<usize>,
    done: usize,
    focused: bool,
}

fn moment(at: &Places, steps: &[Step], t: f64) -> Now {
    let whole = LEAD + steps.iter().map(|s| length(s) + GAP).sum::<f64>() + REST;
    let round = (t / whole).floor();
    let mut left = t - round * whole - LEAD;
    let file = at.file.map(f64::from);
    let mut now = Now {
        at: at.start, behind: at.start, line: Vec::new(), dots: Vec::new(), down: false, click: None, typed: 0,
        searched: false, file, filed: false, active: None, done: 0, focused: false,
    };
    for (i, s) in steps.iter().enumerate() {
        if left < 0.0 {
            break;
        }
        let set = Settings::default();
        let mut rng = Rng::new((round as u64 + 1) * 31 + i as u64 + 7);
        let Some(plan) = Plan::new(s.from, s.to, &set, Draws::random(s.from, s.to, &set, &mut rng), None) else { break };
        let part = |t: f64| (t / s.travel).clamp(0.0, 1.0);
        let arrived = left >= s.travel;
        now.at = if s.typing { s.to } else { plan.at(part(left)) };
        now.behind = if s.typing { s.to } else { plan.at(part(left - 0.1)) };
        if s.typing {
            now.typed = ((left / KEY) as usize + 1).min(QUERY.len());
        } else {
            now.line = (0..=70).map(|k| pt(plan.at(part(left) * f64::from(k) / 70.0))).collect();
            let every = 1.0 / 24.0;
            now.dots = (0..=(left.min(s.travel) / every) as usize).map(|k| pt(plan.at(part(k as f64 * every)))).collect();
        }
        if s.click && arrived {
            now.click = Some((s.to, left - s.travel));
            now.down = left < s.travel + PRESS;
            now.focused |= i == 0;
        }
        if s.hold {
            now.down = !arrived;
            now.file = now.at;
            now.filed = arrived;
        }
        if left < length(s) {
            now.active = Some(i);
        } else {
            now.done = i + 1;
            now.searched |= i == 2;
        }
        left -= length(s) + GAP;
    }
    now
}

fn wallpaper(size: Pt) -> El {
    let moon = size[1] * 0.62;
    el().key("wallpaper").size(size[0], size[1]).fill(RAISED).a11y_hidden()
        .child(el().key("moon").size(moon, moon).radius(moon / 2.0).fill(LINE.mix(TRAIL, 0.16)).absolute(size[0] - moon * 0.78, size[1] - moon * 0.72))
        .child(el().key("crater-1").size(46.0, 46.0).radius(23.0).fill(LINE).absolute(size[0] - moon * 0.5, size[1] - moon * 0.52))
        .child(el().key("crater-2").size(22.0, 22.0).radius(11.0).fill(LINE).absolute(size[0] - moon * 0.24, size[1] - moon * 0.3))
}

fn browser(p: &Places, now: &Now) -> El {
    let [x, y, w, h] = p.window;
    let rel = |r: [f32; 4]| (r[0] - x, r[1] - y, r[2], r[3]);
    let (fx, fy, fw, fh) = rel(p.field);
    let (bx, by, bw, bh) = rel(p.button);
    let typed: String = QUERY.chars().take(now.typed).collect();
    let empty = now.typed == 0;
    let pressing = now.down && now.done == 2;
    let mut window = el().key("window").size(w, h).radius(12.0).fill(DAWN).absolute(x, y).clip_rounded(12.0)
        .child(el().key("bar").size(w, 34.0).fill(INK).absolute(0.0, 0.0))
        .child(text("Recipes").key("title").font(SMALL).color(DAWN_INK).absolute(16.0, 6.0))
        .child(row().key("field").size(fw, fh).radius(8.0).fill(Color::WHITE).border(if now.focused { 2.0 } else { 1.0 }, if now.focused { TRAIL } else { SOFT })
            .absolute(fx, fy).px(12.0).center_y().gap(1.0)
            .child(text(if empty { "Find a recipe".to_owned() } else { typed }).key("typed").font(SMALL).color(if empty { DAWN_SOFT } else { DAWN_INK }))
            .child(el().key("caret").size(1.5, 20.0).fill(DAWN_INK).opacity(if now.focused && !now.searched { 1.0 } else { 0.0 })))
        .child(el().key("search").size(bw, bh).radius(8.0).center().absolute(bx, by).fill(if pressing { TRAIL } else { DAWN_INK })
            .child(text("Search").key("word").font(SMALL).color(if pressing { DAWN_INK } else { INK })));
    // Results: only lines, as it doesn't matter what they say.
    for i in 0..3 {
        let top = fy + fh + 22.0 + 54.0 * i as f32;
        let wide = [0.72, 0.6, 0.66][i];
        window = window.child(row().key(format!("result-{i}")).gap(12.0).absolute(fx, top + if now.searched { 0.0 } else { 14.0 })
            .opacity(if now.searched { 1.0 } else { 0.0 }).motion(crate::ui::QUICK)
            .child(el().key("dish").size(38.0, 38.0).radius(19.0).fill([AMBER, GREEN, TRAIL][i]))
            .child(col().key("lines").gap(8.0).pt(6.0)
                .child(el().key("a").size((w - 90.0) * wide, 9.0).radius(4.5).fill(DAWN_SOFT))
                .child(el().key("b").size((w - 90.0) * wide * 0.6, 7.0).radius(3.5).fill(SOFT))));
    }
    window.a11y_hidden()
}

fn icon(key: &str, name: &str, at: Pt, shape: Shape, faded: bool) -> El {
    col().key(key.to_owned()).size(100.0, 84.0).items_center().gap(4.0).absolute(at[0] - 50.0, at[1] - 28.0).opacity(if faded { 0.0 } else { 1.0 }).a11y_hidden()
        .child(canvas(shape.view_box(56.0, 56.0)).key("picture").size(56.0, 56.0))
        .child(text(name).key("name").font(SMALL).color(INK))
}

fn file_shape() -> Shape {
    let mut s = Shape::new().fill(vec![[12.0, 4.0], [36.0, 4.0], [46.0, 14.0], [46.0, 52.0], [12.0, 52.0]], INK).fill(vec![[36.0, 4.0], [36.0, 14.0], [46.0, 14.0]], SOFT);
    for i in 0..4 {
        s = s.rounded_rect([18.0, 22.0 + 7.0 * i as f32, if i == 3 { 12.0 } else { 22.0 }, 3.0], 1.5, SOFT);
    }
    s
}

fn folder_shape(open: bool) -> Shape {
    let lid = if open { 22.0 } else { 16.0 };
    Shape::new().rounded_rect([4.0, 8.0, 22.0, 12.0], 4.0, AMBER.mix(NIGHT, 0.3)).rounded_rect([4.0, 13.0, 48.0, 36.0], 5.0, AMBER.mix(NIGHT, 0.3))
        .rounded_rect([4.0, lid, 48.0, 49.0 - lid], 5.0, AMBER)
}

/// The Action list beside the desktop, as an Action file would say it.
fn list(steps: &[Step], now: &Now) -> El {
    let mut rows = col().key("rows").role("list").label("The Actions it runs").w_full().gap(6.0);
    for (i, s) in steps.iter().enumerate() {
        let (running, done) = (now.active == Some(i), i < now.done);
        let mark = if done { Shape::new().stroke(vec![[3.0, 8.5], [6.8, 12.0], [13.0, 4.5]], 2.2, GREEN) } else { Shape::new().rounded_rect([5.5, 5.5, 5.0, 5.0], 2.5, if running { TRAIL } else { LINE }) };
        rows = rows.child(row().key(format!("action-{i}")).role("listitem").w_full().gap(10.0).px(12.0).py(9.0).radius(8.0)
            .fill(if running { RAISED } else { PANEL }).motion(crate::ui::QUICK)
            .child(canvas(mark.view_box(16.0, 16.0)).key("mark").size(16.0, 16.0).mt(2.0).a11y_hidden())
            .child(text(s.label.as_str()).key("words").font(CODE).color(if running { INK } else { SOFT }).wrap().w(0.0).grow(1.0)));
    }
    rows
}

pub fn demo(s: &State, bp: Bp) -> El {
    let p = places(bp);
    let steps = steps(&p);
    let now = moment(&p, &steps, s.desk.player.t);
    let at = pt(now.at);
    let shape = trail(Shape::new().view_box(p.size[0], p.size[1]), &now.line, &now.dots, 1.0);
    let desktop = stage("desk", p.size[0], p.size[1]).role("image")
        .label("A small desktop. The ghost clicks a search field, types pumpkin soup, clicks Search, and drags a file into a folder.")
        .on_visible(|s: &mut State, on, _tx: &mut rune::Tx| s.desk.player.visible = on)
        .child(wallpaper(p.size))
        .child(browser(&p, &now))
        .child(icon("folder", "Sorted", p.folder, folder_shape(now.active == Some(4)), false))
        .child(icon("file", "notes.txt", pt(now.file), file_shape(), now.filed))
        .child(canvas(shape).key("trail").size(p.size[0], p.size[1]).absolute(0.0, 0.0).a11y_hidden())
        .child(ripple(now.click.map_or(at, |c| pt(c.0)), now.click.map(|c| c.1)))
        .child(carrier(at, pt(now.behind), s.desk.player.t, Mood::Calm))
        .child(pointer(at, now.down));
    let words = beside(col().key("desk-list").gap(14.0), bp)
        .child(text("An Action list, running").key("desk-h").role("heading").level(2).font(TITLE).color(INK).wrap())
        .child(list(&steps, &now))
        .child(row().key("desk-foot").w_full().gap(14.0).center_y().flex_wrap()
            .child(chip("desk-pause", if s.desk.player.paused { "Play" } else { "Pause" }).on_press(|s: &mut State| s.desk.player.paused ^= true))
            .child(text("A made-up desktop. The paths are real.").key("note").font(SMALL).color(SOFT).wrap().w(0.0).grow(1.0)));
    split("desk-split", bp).child(desktop).child(words)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_list_runs_to_the_end_and_starts_again() {
        for bp in Bp::STEPS.map(Bp) {
            let p = places(bp);
            let steps = steps(&p);
            let whole = LEAD + steps.iter().map(|s| length(s) + GAP).sum::<f64>() + REST;
            let end = moment(&p, &steps, whole - 0.1);
            assert_eq!((end.done, end.typed, end.searched, end.filed), (5, QUERY.len(), true, true));
            assert_eq!(pt(end.at), p.folder.map(f32::round));
            let again = moment(&p, &steps, whole + 0.1);
            assert_eq!((again.done, again.typed, again.filed), (0, 0, false));
            assert_eq!(moment(&p, &steps, POSTER).active, Some(4), "the static page shows the drag");
        }
    }
}
