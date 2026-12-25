//! GhostCrawler's own path planner, ported from `src/ghostcrawler/path.py`, so that every pointer
//! on the page moves the way the real one does. `tests.rs` checks it against paths the Python made.
//!
//! The random draws come from the caller: the two languages draw different random numbers.

use std::f64::consts::TAU;

pub type P = [f64; 2];

const CURVE_STEPS: usize = 100;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Figure {
    None,
    Circle,
    Triangle,
}

#[derive(Clone, Copy, Debug)]
pub struct Settings {
    pub natural: bool,
    pub curve_std: f64,
    pub jitter_px: f64,
    pub spacing_px: f64,
    pub figure: Figure,
    pub figure_px: f64,
}

impl Default for Settings {
    /// The app's defaults (`settings.py`).
    fn default() -> Self {
        Self { natural: true, curve_std: 0.03, jitter_px: 2.0, spacing_px: 40.0, figure: Figure::None, figure_px: 100.0 }
    }
}

/// What is random about a Move.
#[derive(Clone, Debug, Default)]
pub struct Draws {
    /// How far to stray at each control point, `spacing_px` apart.
    pub offsets: Vec<f64>,
    pub bow: f64,
    pub lean: f64,
    /// Where along the line the Figure starts.
    pub figure_at: f64,
}

/// A small random number generator (xorshift64*), so the page needs no crate for one.
pub struct Rng(u64);

impl Rng {
    pub fn new(seed: u64) -> Rng {
        Rng(seed.wrapping_mul(0x9E37_79B9_7F4A_7C15) | 1)
    }
    pub fn uniform(&mut self, lo: f64, hi: f64) -> f64 {
        self.0 ^= self.0 >> 12;
        self.0 ^= self.0 << 25;
        self.0 ^= self.0 >> 27;
        let unit = (self.0.wrapping_mul(0x2545_F491_4F6C_DD1D) >> 11) as f64 / (1u64 << 53) as f64;
        lo + (hi - lo) * unit
    }
    pub fn gauss(&mut self, std: f64) -> f64 {
        let radius = (-2.0 * self.uniform(1e-12, 1.0).ln()).sqrt();
        std * radius * (TAU * self.uniform(0.0, 1.0)).cos()
    }
}

impl Draws {
    pub fn random(start: P, target: P, s: &Settings, rng: &mut Rng) -> Draws {
        let length = dist(start, target);
        let count = if length > 0.0 && s.jitter_px > 0.0 { (length / s.spacing_px).ceil() as usize + 1 } else { 0 };
        Draws {
            offsets: (0..count).map(|_| rng.gauss(s.jitter_px)).collect(),
            bow: rng.gauss(s.curve_std),
            lean: rng.uniform(0.1, 0.9),
            figure_at: rng.uniform(0.2, 0.8),
        }
    }
}

/// A Move, ready to be followed.
#[derive(Clone, Debug)]
pub struct Plan {
    start: P,
    target: P,
    length: f64,
    natural: bool,
    spacing: f64,
    draws: Draws,
    curve_lengths: Vec<f64>,
    figure: Option<(Vec<P>, Vec<f64>)>,
    /// How far along the line the Figure is, and along the path before it.
    joint: f64,
    before: f64,
    line: f64,
    bounds: Option<[f64; 4]>,
}

impl Plan {
    /// `None` when the Figure doesn't fit inside `bounds` (left, top, right, bottom) on either
    /// side of the line, which is when the real planner refuses too.
    pub fn new(start: P, target: P, s: &Settings, draws: Draws, bounds: Option<[f64; 4]>) -> Option<Plan> {
        let length = dist(start, target);
        let at = draws.figure_at;
        let curve: Vec<P> = (0..=CURVE_STEPS).map(|i| bezier(draws.bow, draws.lean, i as f64 / CURVE_STEPS as f64)).collect();
        let curve_lengths = lengths(&curve);
        let relative = if draws.bow == 0.0 { 1.0 } else { curve_lengths[CURVE_STEPS] };
        let line = length * relative;
        let mut plan = Plan {
            start, target, length, natural: s.natural, spacing: s.spacing_px, draws, curve_lengths,
            figure: None, joint: 0.0, before: at * line, line, bounds,
        };
        if s.figure != Figure::None {
            let [along, aside] = plan.on_curve(at);
            let joint = plan.pixel(along, aside);
            let direction = if length > 0.0 { [(target[0] - start[0]) / length, (target[1] - start[1]) / length] } else { [1.0, 0.0] };
            let outline = [1.0, -1.0].into_iter().map(|side| place(s.figure, s.figure_px, joint, direction, side))
                .find(|o| bounds.is_none_or(|b| o.iter().all(|p| p[0] >= b[0] && p[0] < b[2] && p[1] >= b[1] && p[1] < b[3])))?;
            let around = lengths(&outline);
            plan.joint = length * along;
            plan.figure = Some((outline, around));
        }
        Some(plan)
    }

    /// The pixel to be on when this fraction (0 to 1) of the time has passed.
    pub fn at(&self, time: f64) -> P {
        let covered = if self.natural { minimum_jerk(time) } else { time };
        let Some((outline, around)) = &self.figure else { return self.on_line(covered) };
        let extra = around[around.len() - 1];
        let covered = covered * (self.line + extra);
        if covered < self.before {
            self.on_line(covered / self.line)
        } else if covered <= self.before + extra {
            let p = along(outline, around, covered - self.before);
            [p[0].round_ties_even(), p[1].round_ties_even()]
        } else {
            self.on_line(((covered - extra) / self.line).min(1.0))
        }
    }

    fn on_curve(&self, progress: f64) -> P {
        if self.draws.bow == 0.0 {
            return [progress, 0.0];
        }
        let wanted = progress * self.curve_lengths[CURVE_STEPS];
        let (i, part) = locate(wanted, &self.curve_lengths);
        bezier(self.draws.bow, self.draws.lean, (i as f64 + part) / CURVE_STEPS as f64)
    }

    fn on_line(&self, progress: f64) -> P {
        let [along, mut aside] = self.on_curve(progress);
        if !self.draws.offsets.is_empty() {
            let covered = self.length * along;
            let (begin, end) = match self.figure {
                Some(_) if covered > self.joint => (self.joint, self.length),
                Some(_) => (0.0, self.joint),
                None => (0.0, self.length),
            };
            aside += spline(&self.draws.offsets, covered / self.spacing) * fade(covered - begin, end - begin, self.spacing) / self.length;
        }
        self.pixel(along, aside)
    }

    fn pixel(&self, along: f64, aside: f64) -> P {
        let (across, down) = (self.target[0] - self.start[0], self.target[1] - self.start[1]);
        let p = [
            self.start[0] + (across * along - down * aside).round_ties_even(),
            self.start[1] + (down * along + across * aside).round_ties_even(),
        ];
        match self.bounds {
            Some([l, t, r, b]) => [p[0].clamp(l, r - 1.0), p[1].clamp(t, b - 1.0)],
            None => p,
        }
    }
}

/// Minimum-jerk movement (Flash and Hogan, 1985): slow, fast, slow, as a hand is.
fn minimum_jerk(t: f64) -> f64 {
    t * t * t * (10.0 - 15.0 * t + 6.0 * t * t)
}

fn bezier(bow: f64, lean: f64, t: f64) -> P {
    [2.0 * lean * t * (1.0 - t) + t * t, 4.0 * bow * t * (1.0 - t)]
}

fn place(figure: Figure, size: f64, joint: P, direction: P, side: f64) -> Vec<P> {
    let outline: Vec<P> = match figure {
        Figure::Triangle => {
            let height = 3f64.sqrt() / 2.0;
            vec![[0.0, 0.0], [0.5, height], [-0.5, height], [0.0, 0.0]]
        }
        _ => (0..=360).map(|i| {
            let turn = TAU * f64::from(i) / 360.0;
            [turn.sin() / 2.0, (1.0 - turn.cos()) / 2.0]
        }).collect(),
    };
    let [across, down] = direction;
    outline.into_iter().map(|[along, aside]| [
        joint[0] + size * (across * along - down * aside * side),
        joint[1] + size * (down * along + across * aside * side),
    ]).collect()
}

pub fn dist(a: P, b: P) -> f64 {
    (a[0] - b[0]).hypot(a[1] - b[1])
}

fn lengths(points: &[P]) -> Vec<f64> {
    let mut total = 0.0;
    let mut out = vec![0.0];
    out.extend(points.windows(2).map(|w| {
        total += dist(w[0], w[1]);
        total
    }));
    out
}

/// The last point at or before a distance, and the fraction of the way on to the next one.
fn locate(wanted: f64, lengths: &[f64]) -> (usize, f64) {
    let i = lengths.partition_point(|&l| l <= wanted).min(lengths.len() - 1).max(1) - 1;
    (i, (wanted - lengths[i]) / (lengths[i + 1] - lengths[i]))
}

fn along(points: &[P], lengths: &[f64], covered: f64) -> P {
    let (i, part) = locate(covered.max(0.0), lengths);
    let (a, b) = (points[i], points[i + 1]);
    [a[0] + part * (b[0] - a[0]), a[1] + part * (b[1] - a[1])]
}

/// A Catmull-Rom spline through `values`, read at a fractional index.
fn spline(values: &[f64], position: f64) -> f64 {
    let index = position.floor();
    let t = position - index;
    let last = values.len() as i64 - 1;
    let v = |i: i64| values[(index as i64 + i).clamp(0, last) as usize];
    let (a, b, c, d) = (v(-1), v(0), v(1), v(2));
    b + t / 2.0 * (c - a + t * (2.0 * a - 5.0 * b + 4.0 * c - d + t * (3.0 * (b - c) + d - a)))
}

/// 0 at both ends of a part of the line, rising smoothly to 1 within one spacing of them.
fn fade(covered: f64, length: f64, spacing: f64) -> f64 {
    if length <= 0.0 {
        return 0.0;
    }
    let reach = spacing.min(length / 2.0);
    let t = (covered / reach).min((length - covered) / reach).clamp(0.0, 1.0);
    t * t * (3.0 - 2.0 * t)
}
