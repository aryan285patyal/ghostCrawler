//! The hero's stage: a small made-up desktop, and an Action list that runs on it. Every Move is
//! planned by the same maths as the app's.

use rune::{Color, El, Shape, canvas, col, el, row, text};

use crate::State;
use crate::ghost::{Pt, beside_pointer, carrier, pointer, pt, ripple, tick_mark, trail};
use crate::scene::{Pose, Spot, ramp};
use crate::path::{Draws, P, Plan, Rng, Settings};
use crate::tokens::*;
use crate::ui::{Player, beside, chip, split, stage};

const QUERY: &str = "pumpkin soup";
/// Seconds for each character at the app's own 80 words a minute.
const KEY: f64 = 0.15;
const PRESS: f64 = 0.08;
/// Where the demo stands on the static page: the ghost is on its way with the file.
pub const POSTER: f64 = 10.4;
/// How long the ghost takes to get into a thing, and to get out again.
const ENTER: f64 = 1.5;
const LEAVE: f64 = 0.7;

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
            field: [win[0] + 14.0, win[1] + 52.0, win[2] - 28.0 - 104.0, 42.0],
            button: [win[0] + win[2] - 14.0 - 96.0, win[1] + 52.0, 96.0, 42.0],
            file: [62.0, 312.0], folder: [w - 70.0, 312.0], start: [f64::from(w) * 0.5, 262.0],
        }
    } else {
        let win = [28.0, 30.0, w * 0.66, 320.0];
        Places {
            size: [w, 460.0], window: win,
            field: [win[0] + 20.0, win[1] + 62.0, win[2] - 40.0 - 126.0, 46.0],
            button: [win[0] + win[2] - 20.0 - 116.0, win[1] + 62.0, 116.0, 46.0],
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
    /// It gets into the thing it is going to press or carry.
    enters: bool,
}

fn steps(at: &Places) -> Vec<Step> {
    let field = [f64::from(at.field[0] + at.field[2] * 0.4), f64::from(at.field[1] + 25.0)].map(f64::round);
    let button = [f64::from(at.button[0] + at.button[2] * 0.55), f64::from(at.button[1] + 24.0)].map(f64::round);
    let (file, folder) = (at.file.map(f64::from).map(f64::round), at.folder.map(f64::from).map(f64::round));
    let step = |label: String, from, to, travel| Step { label, from, to, travel, typing: false, click: false, hold: false, enters: false };
    vec![
        Step { click: true, ..step(format!("{{type: click, x: {}, y: {}}}", field[0], field[1]), at.start, field, 0.9) },
        Step { typing: true, ..step(format!("{{type: type, text: \"{QUERY}\"}}"), field, field, KEY * QUERY.len() as f64) },
        Step { click: true, enters: true, ..step(format!("{{type: click, x: {}, y: {}}}", button[0], button[1]), field, button, 0.7) },
        step(format!("{{type: move, x: {}, y: {}}}", file[0], file[1]), button, file, 0.9),
        Step { hold: true, enters: true, ..step(format!("{{type: move, x: {}, y: {}, hold: left}}", folder[0], folder[1]), file, folder, 1.3) },
    ]
}

/// The gap between two Actions, long enough to follow.
const GAP: f64 = 0.45;
const LEAD: f64 = 0.7;
const REST: f64 = 2.6;

fn length(s: &Step) -> f64 {
    s.travel + if s.click { PRESS } else { 0.0 } + if s.enters { ENTER } else { 0.0 }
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
    /// How much of the Search button and of the file the ghost has taken.
    search: f32,
    carried: f32,
}

fn moment(at: &Places, steps: &[Step], t: f64) -> Now {
    let whole = LEAD + steps.iter().map(|s| length(s) + GAP).sum::<f64>() + REST;
    let round = (t / whole).floor();
    let mut left = t - round * whole - LEAD;
    let file = at.file.map(f64::from);
    let mut now = Now {
        at: at.start, behind: at.start, line: Vec::new(), dots: Vec::new(), down: false, click: None, typed: 0,
        searched: false, file, filed: false, active: None, done: 0, focused: false, search: 0.0, carried: 0.0,
    };
    for (i, s) in steps.iter().enumerate() {
        if left < 0.0 {
            break;
        }
        let set = Settings::default();
        let mut rng = Rng::new((round as u64 + 1) * 31 + i as u64 + 7);
        let Some(plan) = Plan::new(s.from, s.to, &set, Draws::random(s.from, s.to, &set, &mut rng), None) else { break };
        // It gets into a button when it reaches it, and into a file before it leaves with it.
        let wait = if s.enters && s.hold { ENTER } else { 0.0 };
        let press = s.travel + if s.enters && s.click { ENTER } else { 0.0 };
        let part = |t: f64| ((t - wait) / s.travel).clamp(0.0, 1.0);
        let arrived = left >= if s.hold { wait + s.travel } else { press };
        if s.enters {
            let (from, to) = if s.hold { (0.0, wait + s.travel) } else { (s.travel, press + PRESS) };
            let taken = ((left - from) / ENTER).clamp(0.0, 1.0) as f32 * (1.0 - ramp((left - to) as f32, 0.0, LEAVE as f32));
            if s.hold { now.carried = taken } else { now.search = taken }
        }
        now.at = if s.typing { s.to } else { plan.at(part(left)) };
        now.behind = if s.typing { s.to } else { plan.at(part(left - 0.1)) };
        if s.typing {
            now.typed = ((left / KEY) as usize + 1).min(QUERY.len());
        } else {
            now.line = (0..=70).map(|k| pt(plan.at(part(left) * f64::from(k) / 70.0))).collect();
            let every = 1.0 / 24.0;
            now.dots = (0..=((left - wait).clamp(0.0, s.travel) / every) as usize).map(|k| pt(plan.at(part(wait + k as f64 * every)))).collect();
        }
        if s.click && arrived {
            now.click = Some((s.to, left - press));
            now.down = left < press + PRESS;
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
    el().key("wallpaper").size(size[0], size[1]).fill(RAISED.alpha(0.6)).a11y_hidden()
        .child(el().key("moon").size(moon, moon).radius(moon / 2.0).fill(LINE.mix(SOFT, 0.10)).absolute(size[0] - moon * 0.78, size[1] - moon * 0.72))
        .child(el().key("crater-1").size(46.0, 46.0).radius(23.0).fill(LINE).absolute(size[0] - moon * 0.5, size[1] - moon * 0.52))
        .child(el().key("crater-2").size(22.0, 22.0).radius(11.0).fill(LINE).absolute(size[0] - moon * 0.24, size[1] - moon * 0.3))
}

fn browser(s: &State, p: &Places, now: &Now) -> El {
    let [x, y, w, h] = p.window;
    let rel = |r: [f32; 4]| (r[0] - x, r[1] - y, r[2], r[3]);
    let (fx, fy, fw, fh) = rel(p.field);
    let (bx, by, bw, bh) = rel(p.button);
    let typed: String = QUERY.chars().take(now.typed).collect();
    let empty = now.typed == 0;
    let pressing = now.down && now.done == 2;
    let mut window = el().key("window").size(w, h).radius(12.0).fill(PAPER).absolute(x, y).clip_rounded(12.0)
        .child(el().key("bar").size(w, 34.0).fill(INK).absolute(0.0, 0.0))
        .child(text("Recipes").key("title").font(SMALL).color(PAPER_INK).absolute(16.0, 6.0))
        .child(row().key("field").size(fw, fh).radius(8.0).fill(Color::WHITE).border(if now.focused { 2.0 } else { 1.0 }, if now.focused { TRAIL } else { SOFT })
            .absolute(fx, fy).px(12.0).center_y().gap(1.0)
            .child(text(if empty { "Find a recipe".to_owned() } else { typed }).key("typed").font(SMALL).color(if empty { PAPER_SOFT } else { PAPER_INK }))
            .child(el().key("caret").size(1.5, 20.0).fill(PAPER_INK).opacity(if now.focused && !now.searched { 1.0 } else { 0.0 })))
        .child({
            let button = row().key("search").size(bw, bh).radius(8.0).center_y().pl(38.0).absolute(bx, by)
                .child(text("Search").key("word").font(SMALL).color(if pressing && !s.scene.live { PAPER_INK } else { INK }));
            if s.scene.live { s.scene.plate(button, Spot::Search, 2, [19.0, 0.75], true, 8.0) } else { button.fill(if pressing { TRAIL } else { PAPER_INK }) }
        });
    // Results: only lines, as it doesn't matter what they say.
    for i in 0..3 {
        let top = fy + fh + 22.0 + 54.0 * i as f32;
        let wide = [0.72, 0.6, 0.66][i];
        window = window.child(row().key(format!("result-{i}")).gap(12.0).absolute(fx, top + if now.searched { 0.0 } else { 14.0 })
            .opacity(if now.searched { 1.0 } else { 0.0 }).motion(crate::ui::QUICK)
            .child(el().key("dish").size(38.0, 38.0).radius(19.0).fill([AMBER, GREEN, RED][i]))
            .child(col().key("lines").gap(8.0).pt(6.0)
                .child(el().key("a").size((w - 90.0) * wide, 9.0).radius(4.5).fill(PAPER_SOFT))
                .child(el().key("b").size((w - 90.0) * wide * 0.6, 7.0).radius(3.5).fill(SOFT))));
    }
    window.a11y_hidden()
}

fn icon(key: &str, name: &str, at: Pt, shape: Shape) -> El {
    col().key(key.to_owned()).size(100.0, 84.0).items_center().gap(4.0).absolute(at[0] - 50.0, at[1] - 28.0).a11y_hidden()
        .child(canvas(shape.view_box(56.0, 56.0)).key("picture").size(56.0, 56.0))
        .child(text(name).key("name").font(SMALL).color(INK))
}

/// The file: a plate with lines on it, which the ghost gets into to carry.
fn file(s: &State, at: Pt, faded: bool) -> El {
    let mut lines = Shape::new().view_box(46.0, 56.0);
    for i in 0..3 {
        lines = lines.rounded_rect([9.0, 34.0 + 6.0 * i as f32, if i == 2 { 16.0 } else { 28.0 }, 2.5], 1.2, INK);
    }
    let sheet = el().key("picture").size(46.0, 56.0).radius(7.0).child(canvas(lines).key("lines").size(46.0, 56.0));
    let sheet = if s.scene.live { s.scene.plate(sheet, Spot::File, 3, [23.0, 0.8], true, 7.0) } else { sheet.fill(PAPER_SOFT) };
    col().key("file").size(100.0, 84.0).items_center().gap(4.0).absolute(at[0] - 50.0, at[1] - 28.0).opacity(if faded { 0.0 } else { 1.0 }).a11y_hidden()
        .child(sheet)
        .child(text("notes.txt").key("name").font(SMALL).color(INK))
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
        rows = rows.child(row().key(format!("action-{i}")).role("listitem").w_full().gap(10.0).px(12.0).py(9.0).radius(8.0)
            .fill(if running { RAISED } else { PANEL }).motion(crate::ui::QUICK)
            .child(tick_mark(done, running))
            .child(text(s.label.as_str()).key("words").font(CODE).color(if running { INK } else { SOFT }).wrap().w(0.0).grow(1.0)));
    }
    rows
}

/// What the ghost is doing on the desk, and how much of each thing it is in.
pub fn pose(s: &mut State) -> Pose {
    let [_, _, w, _] = s.scene.place(Spot::DeskStage);
    let p = places(Bp::of_stage(w));
    let now = moment(&p, &steps(&p), s.desk.player.t);
    let eyes = |k: f32| ramp(k, 0.55, 0.85);
    s.scene.plates[2].took.set([now.search, eyes(now.search), p.button[2] * 0.7, 0.0]);
    s.scene.plates[3].took.set([now.carried, eyes(now.carried), 23.0, 0.0]);
    let mut pose = beside_pointer(&s.scene, Spot::DeskStage, pt(now.at), pt(now.behind), false);
    let inside = now.search.max(now.carried);
    if inside > 0.0 {
        // It melts, runs down to the thing, and is gone into it.
        let [x, y, ..] = s.scene.place(Spot::DeskStage);
        let k = ramp(inside, 0.05, 0.4);
        let to = [x + now.at[0] as f32, y + now.at[1] as f32 - 8.0];
        pose.at = std::array::from_fn(|i| pose.at[i] + (to[i] - pose.at[i]) * k);
        pose.melt = ramp(inside, 0.0, 0.25);
        pose.bead *= (1.0 - ramp(inside, 0.3, 0.75)).max(0.02);
        pose.seen = if inside > 0.75 { 0.0 } else { 1.0 };
    }
    pose
}

pub fn demo(s: &State, bp: Bp) -> El {
    let p = places(bp);
    let steps = steps(&p);
    let now = moment(&p, &steps, s.desk.player.t);
    let at = pt(now.at);
    let shape = trail(Shape::new().view_box(p.size[0], p.size[1]), &now.line, &now.dots, 1.0);
    let desktop = stage("desk-stage", p.size[0], p.size[1]).role("image")
        .label("A small desktop. The ghost clicks a search field, types pumpkin soup, clicks Search, and drags a file into a folder.")
        .child(wallpaper(p.size))
        .child(browser(s, &p, &now))
        .child(icon("folder", "Sorted", p.folder, folder_shape(now.active == Some(4))))
        .child(file(s, pt(now.file), now.filed && now.carried < 0.05))
        .child(canvas(shape).key("trail").size(p.size[0], p.size[1]).absolute(0.0, 0.0).a11y_hidden())
        .child(ripple(now.click.map_or(at, |c| pt(c.0)), now.click.map(|c| c.1)))
        .child(carrier(s.scene.live, at, pt(now.behind), s.desk.player.t, false))
        .child(pointer(at, now.down));
    let words = beside(col().key("desk-list").gap(14.0), bp)
        .child(text("An Action list, running").key("desk-list-h").role("heading").level(3).font(TITLE).color(INK).wrap())
        .child(list(&steps, &now))
        .child(row().key("desk-foot").w_full().gap(14.0).center_y().flex_wrap()
            .child(chip("desk-pause", if s.desk.player.paused { "Play" } else { "Pause" }).on_press(|s: &mut State| s.desk.player.paused ^= true))
            .child(text("A made-up desktop. The paths are real.").key("note").font(SMALL).color(SOFT).wrap().w(0.0).grow(1.0)));
    split("desk-split", bp).child(s.scene.spot(desktop, Spot::DeskStage)).child(words)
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
