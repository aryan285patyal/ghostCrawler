//! Where the ghost is. Each section says where it wants the ghost, and between two sections it melts,
//! pours along a curve and sets again. It is all worked out from how far the page has scrolled, so
//! scrolling back runs it backwards.

use crate::State;
use crate::scene::{Pose, Scene, Spot, Track, V2, ramp};

/// A section that has the ghost while the page is scrolled between two places.
struct Station {
    from: f32,
    to: f32,
    pose: Pose,
}

/// Along a curve that swings out to one side of the screen, so that the ghost doesn't cross the words.
fn curve(a: V2, b: V2, side: f32, h: f32, u: f32) -> V2 {
    let v = 1.0 - u;
    let (c, d) = ([side, a[1] + h * 0.10], [side, b[1] - h * 0.12]);
    std::array::from_fn(|i| v * v * v * a[i] + 3.0 * v * v * u * c[i] + 3.0 * v * u * u * d[i] + u * u * u * b[i])
}

/// Where the drops behind a bead are: close enough together to run into one another, and further apart
/// in the middle of the way, where it is fastest.
fn tail(on: impl Fn(f32) -> V2, run: f32, bead: f32) -> [V2; 4] {
    let fast = (run * (1.0 - run) * 4.0).sqrt();
    let mut u = run;
    let mut last = on(run);
    std::array::from_fn(|k| {
        let gap = bead * (1.0 - 0.14 * k as f32) * (0.15 + 0.85 * fast);
        for _ in 0..60 {
            let p = on(u);
            if u <= 0.0 || (p[0] - last[0]).hypot(p[1] - last[1]) >= gap {
                break;
            }
            u = (u - 0.002).max(0.0);
        }
        last = on(u);
        last
    })
}

/// How big the ghost is on the first screen, and where. The loading screen casts it in the same place.
pub fn first(w: f32, h: f32) -> (V2, f32) {
    ([w * 0.5, h * 0.33], (w * 0.27).min(h * 0.21))
}

/// The first screen: it hovers, melts, pours past the headline and gets into the button.
fn opening(s: &mut Scene) -> (Pose, [V2; 4]) {
    let [w, h] = s.size;
    let (home, r) = first(w, h);
    let p = if s.calm { 0.0 } else { s.through(Track::Hero) };
    let (melt, run) = (ramp(p, 0.04, 0.22), ramp(p, 0.12, 0.56));
    let took = if s.calm { 1.0 } else { ((p - 0.53) / 0.38).clamp(0.0, 1.0) };
    let bob = if s.calm { 0.0 } else { (s.time as f32 * 1.1).sin() * r * 0.05 * (1.0 - melt) };
    let [x, y, bw, bh] = s.place(Spot::Download);
    s.plates[0].took.set([took, if s.calm { 1.0 } else { ramp(p, 0.90, 0.98) }, bw * 0.86, 0.0]);
    let end = [x + bw * 0.86, y + bh * 0.1];
    let at = |u: f32| {
        let v = 1.0 - u;
        let (c, d) = ([w * 0.98, h * 0.05], [w * 1.02, h * 0.86]);
        std::array::from_fn(|i| v * v * v * home[i] + 3.0 * v * v * u * c[i] + 3.0 * v * u * u * d[i] + u * u * u * end[i])
    };
    let size = r * (1.0 - 0.30 * melt);
    let here: V2 = at(run);
    // It drains into the button as the button fills.
    let bead = size * 0.34 * (1.0 - ramp(took, 0.0, 0.62)).max(0.02);
    (Pose { at: [here[0], here[1] + bob], size, melt, bead, seen: if took > 0.62 && !s.calm { 0.0 } else { 1.0 }, startled: 0.0 }, tail(at, run, bead))
}

/// Moves the ghost to where it should be now.
pub fn tick(s: &mut State) {
    let [w, h] = s.scene.size;
    let (open, open_past) = opening(&mut s.scene);
    let mut stations = vec![Station { from: f32::MIN, to: s.scene.held(Track::Hero)[1], pose: open }];
    for (spot, pose) in crate::sections::poses(s) {
        // It has arrived by the time a section's middle is a little below the middle of the screen.
        let [_, y, _, tall] = s.scene.place(spot);
        let middle = y + s.scene.scroll + tall.min(h) * 0.5;
        let (mut from, mut to) = (middle - h * 0.74, middle - h * 0.34 + (tall - h).max(0.0));
        if let Some(track) = match spot { Spot::PlayStage => Some(Track::Play), Spot::StopStage => Some(Track::Stop), _ => None } {
            let [a, b] = s.scene.held(track);
            if b > a { (from, to) = (a - h * 0.12, b + h * 0.10) }
        }
        let last = stations.last().map_or(0.0, |l| l.to);
        from = from.max(last + h * 0.12);
        stations.push(Station { from, to: to.max(from), pose });
    }
    let at = s.scene.eased;
    let next = stations.iter().position(|x| at < x.from).unwrap_or(stations.len());
    let a = &stations[next - 1];
    if at <= a.to || next == stations.len() {
        let past = if next == 1 { open_past } else { [a.pose.at; 4] };
        s.scene.show(a.pose, past);
        return;
    }
    let b = &stations[next];
    let u = (at - a.to) / (b.from - a.to).max(1.0);
    if s.scene.calm {
        // No pouring: it fades from one place to the next.
        let mut pose = if u < 0.5 { a.pose } else { b.pose };
        pose.seen *= (2.0 * u - 1.0).abs();
        s.scene.show(pose, [pose.at; 4]);
        return;
    }
    let side = if next % 2 == 1 { w * 0.965 } else { w * 0.035 };
    let run = ramp(u, 0.08, 0.92);
    let on = |u: f32| curve(a.pose.at, b.pose.at, side, h, u);
    let blend = |x: f32, y: f32| x + (y - x) * run;
    let melt = (ramp(u, 0.0, 0.22) * (1.0 - ramp(u, 0.80, 1.0))).max(if u < 0.5 { a.pose.melt } else { b.pose.melt });
    let bead = blend(a.pose.bead, b.pose.bead).max(17.0 * ramp(u, 0.0, 0.15) * (1.0 - ramp(u, 0.85, 1.0)));
    let pose = Pose { at: on(run), size: blend(a.pose.size, b.pose.size), melt, bead, seen: 1.0, startled: 0.0 };
    s.scene.show(pose, tail(on, run, bead));
}
