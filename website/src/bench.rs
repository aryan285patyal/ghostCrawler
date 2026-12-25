//! The Bench: a replay of a run recorded on a real PC. Nothing here is made up but the pauses
//! between the checks, which are shortened.

use rune::{El, LineCap, Shape, canvas, col, row, text};

use crate::State;
use crate::bench_data::CHECKS;
use crate::ghost::{Pt, beside_pointer, carrier, pointer, ripple, tick_mark};
use crate::scene::{Pose, Spot};
use crate::tokens::*;
use crate::ui::{Player, QUICK, beside, split, stage};

/// The Bench page as it was recorded, without its list of checks.
const PAGE: Pt = [798.0, 712.0];
const BOXES: [(&str, [f32; 4]); 6] = [
    ("Move A", [7.0, 12.0, 20.0, 18.0]), ("Move B", [70.0, 68.0, 22.0, 20.0]), ("Left click", [62.0, 14.0, 30.0, 20.0]),
    ("Right click", [36.0, 44.0, 26.0, 18.0]), ("Long click", [9.0, 74.0, 26.0, 16.0]), ("Edge", [0.0, 42.0, 9.0, 16.0]),
];
const PAUSE: f64 = 0.5;
const REST: f64 = 3.5;
/// The static page shows the second check, part-way.
pub const POSTER: f64 = PAUSE + 0.62;

pub struct Bench {
    pub player: Player,
}

impl Default for Bench {
    fn default() -> Self {
        Self { player: Player::at(POSTER) }
    }
}

fn lasts(i: usize) -> f64 {
    CHECKS[i].trail.last().map_or(0.0, |e| f64::from(e.3) / 1000.0)
}

fn starts(i: usize) -> f64 {
    (0..i).map(|k| lasts(k) + PAUSE).sum()
}

/// The check that is running at `t` and how far into it that is. Past the last one, all are done.
fn running(t: f64) -> (usize, f64) {
    let t = t % (starts(CHECKS.len()) + REST);
    let i = (0..CHECKS.len()).rfind(|&i| t >= starts(i)).unwrap_or(0);
    (i, t - starts(i))
}

/// The pointer's place `t` seconds into a check, between the events either side of it.
fn place(i: usize, t: f64) -> Pt {
    let trail = CHECKS[i].trail;
    if trail.is_empty() {
        // The refused click: nothing moved, so it is where the check before left it.
        return if i == 0 { [0.0, 0.0] } else { place(i - 1, f64::MAX) };
    }
    let ms = (t * 1000.0).min(1e9) as f32;
    let next = trail.partition_point(|e| e.3 as f32 <= ms);
    if next == 0 {
        return [trail[0].1, trail[0].2];
    }
    let a = trail[next - 1];
    let Some(b) = trail.get(next) else { return [a.1, a.2] };
    let part = (ms - a.3 as f32) / (b.3 - a.3).max(1) as f32;
    [a.1 + (b.1 - a.1) * part, a.2 + (b.2 - a.2) * part]
}

pub fn pose(s: &State) -> Pose {
    let (now, into) = running(s.bench.player.t);
    let [_, _, w, _] = s.scene.place(Spot::BenchStage);
    let scaled = |p: Pt| p.map(|v| v * w / PAGE[0]);
    beside_pointer(&s.scene, Spot::BenchStage, scaled(place(now, into)), scaled(place(now, (into - 0.1).max(0.0))), false)
}

pub fn demo(s: &State, bp: Bp) -> El {
    let t = s.bench.player.t;
    let (now, into) = running(t);
    let passed = if into >= lasts(now) { now + 1 } else { now };
    let w = bp.stage();
    let k = w / PAGE[0];
    let h = PAGE[1] * k;
    let scaled = |p: Pt| [p[0] * k, p[1] * k];
    let at = place(now, into);
    let events = CHECKS[now].trail;
    let ms = into * 1000.0;
    let press = events.iter().find(|e| e.0 == 1).filter(|e| f64::from(e.3) <= ms);
    let down = press.is_some() && !events.iter().any(|e| e.0 == 2 && f64::from(e.3) <= ms);

    let mut lines = Shape::new().view_box(PAGE[0], PAGE[1]);
    for (i, check) in CHECKS.iter().enumerate().take(now + 1) {
        let points: Vec<Pt> = check.trail.iter().filter(|e| i < now || f64::from(e.3) <= ms).map(|e| [e.1, e.2]).collect();
        if points.len() > 1 {
            lines = lines.stroke_with(points, false, if i == now { 3.0 } else { 1.6 }, LineCap::Round, TRAIL.alpha(if i == now { 1.0 } else { 0.35 }));
        }
        for e in check.trail.iter().filter(|e| e.0 == 1 && (i < now || f64::from(e.3) <= ms)) {
            lines = lines.rounded_rect([e.1 - 5.0, e.2 - 5.0, 10.0, 10.0], 5.0, AMBER);
        }
    }
    let mut page = stage("bench-stage", w, h).role("image").label("A replay of a Bench run: the pointer goes from box to box and clicks, and every check passes.");
    for (name, [x, y, bw, bh]) in BOXES {
        let r = [x * PAGE[0] / 100.0, y * PAGE[1] / 100.0, bw * PAGE[0] / 100.0, bh * PAGE[1] / 100.0];
        let inside = at[0] >= r[0] && at[0] <= r[0] + r[2] && at[1] >= r[1] && at[1] <= r[1] + r[3];
        page = page.child(row().key(name).center().radius(8.0).size(r[2] * k, r[3] * k).absolute(r[0] * k, r[1] * k)
            .fill(if inside && down { TRAIL } else { RAISED }).border(1.0, if inside { TRAIL } else { LINE }).motion(QUICK).a11y_hidden()
            .child(text(name).key("name").font(SMALL).color(if inside && down { NIGHT } else { SOFT }).wrap().align(rune::Align::Center).max_w(r[2] * k - 4.0)));
    }
    let tiny = scaled([638.4, 356.0]);
    let p = scaled(at);
    page = page
        .child(row().key("tiny").size(10.0 * k, 10.0 * k).absolute(tiny[0], tiny[1]).fill(INK).a11y_hidden())
        .child(text("Tiny").key("tiny-name").font(SMALL).color(SOFT).absolute(tiny[0] + 14.0, tiny[1] - 7.0).a11y_hidden())
        .child(canvas(lines).key("lines").size(w, h).absolute(0.0, 0.0).a11y_hidden())
        .child(ripple(press.map_or(p, |e| scaled([e.1, e.2])), press.map(|e| into - f64::from(e.3) / 1000.0)))
        .child(carrier(s.scene.live, p, scaled(place(now, (into - 0.1).max(0.0))), t, false))
        .child(pointer(p, down));

    let mut list = col().key("bench-list").w_full().gap(2.0);
    for (i, check) in CHECKS.iter().enumerate() {
        let done = i < passed;
        list = list.child(row().key(format!("check-{i}")).role("button").label(format!("Replay: {}", check.name)).focusable(true)
            .w_full().gap(10.0).px(12.0).py(8.0).radius(8.0).fill(if i == now { RAISED } else { PANEL }).hover(RAISED)
            .on_press(move |s: &mut State| {
                s.bench.player.t = starts(i);
                s.bench.player.paused = false;
            })
            .child(tick_mark(done, i == now))
            .child(col().key("words").w(0.0).grow(1.0)
                .child(text(check.name).key("name").font(SMALL).color(INK).wrap())
                .child(text(check.asks).key("asks").font(SMALL).color(SOFT).wrap())));
    }
    let side = beside(col().key("bench-side").gap(12.0), bp)
        .child(row().key("bench-top").w_full().justify_between().center_y()
            .child(text(format!("{passed} of {} checks passed", CHECKS.len())).key("score").font(TITLE).color(if passed == CHECKS.len() { GREEN } else { INK }))
            .child(crate::ui::chip("bench-pause", if s.bench.player.paused { "Play" } else { "Pause" }).on_press(|s: &mut State| s.bench.player.paused ^= true)))
        .child(list);
    split("bench-split", bp).child(s.scene.spot(page, Spot::BenchStage)).child(side)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn every_check_gets_its_turn() {
        for i in 0..CHECKS.len() {
            assert_eq!(running(starts(i) + 1e-6).0, i);
        }
        let (last, into) = running(starts(CHECKS.len()) + 1.0);
        assert!(last == CHECKS.len() - 1 && into > lasts(last), "all are done during the rest");
        assert!(CHECKS.iter().all(|c| c.trail.iter().all(|e| e.1 <= PAGE[0] && e.2 <= PAGE[1])));
    }
}
