//! What a vision model really answered about a picture of the app's window, its miss included.
//! The numbers are from docs/assets/vision-answers.json.

use rune::{Cx, El, ImageCache, SurfaceFit, canvas, col, el, row, text};

use crate::State;
use crate::ghost::{Pt, beside_pointer, carrier, pointer, pt, ripple, trail};
use crate::scene::{Pose, Spot};
use crate::path::{Draws, P, Plan, Rng, Settings};
use crate::tokens::*;
use crate::ui::{Player, QUICK, beside, split};

struct Answer {
    asked: &'static str,
    /// On the model's own scale: 0 to 1000 across the picture.
    at: P,
    hit: bool,
    verdict: &'static str,
}

const ANSWERS: [Answer; 4] = [
    Answer { asked: "the Settings item in the sidebar", at: [48.0, 136.0], hit: true, verdict: "Hit: that is Settings." },
    Answer { asked: "the Pick button", at: [928.0, 167.0], hit: true, verdict: "Hit: that is Pick." },
    Answer { asked: "the Save as button", at: [482.0, 97.0], hit: true, verdict: "Hit: that is Save as." },
    Answer { asked: "the Run all button", at: [296.0, 874.0], hit: false, verdict: "Miss: that is Duplicate, one row too high." },
];
const ASPECT: f32 = 1502.0 / 980.0;
const TRAVEL: f64 = 0.8;

pub struct See {
    pub player: Player,
    asked: usize,
    before: P,
    began: f64,
}

impl Default for See {
    fn default() -> Self {
        // The static page shows the miss: it's why the checking exists.
        Self { player: Player::at(2.0), asked: 3, before: [620.0, 500.0], began: 0.0 }
    }
}

impl See {
    /// Whether there is still something to watch.
    pub fn busy(&self) -> bool {
        self.player.t - self.began < TRAVEL + 1.0
    }
    fn ask(&mut self, i: usize) {
        self.before = ANSWERS[self.asked].at;
        self.asked = i;
        self.began = self.player.t;
    }
}

impl See {
    /// Where the pointer is on a stage this wide, where it was a moment ago, and its way so far.
    fn pointer(&self, w: f32) -> (Pt, Pt, Vec<Pt>) {
        let on_stage = |p: P| [p[0] / 1000.0 * f64::from(w), p[1] / 1000.0 * f64::from(w / ASPECT)];
        let (from, to) = (on_stage(self.before), on_stage(ANSWERS[self.asked].at));
        let into = self.player.t - self.began;
        let set = Settings::default();
        let draws = Draws::random(from, to, &set, &mut Rng::new(self.asked as u64 + 5));
        let part = |t: f64| (t / TRAVEL).clamp(0.0, 1.0);
        Plan::new(from, to, &set, draws, None).map_or((pt(to), pt(to), Vec::new()), |plan| {
            (pt(plan.at(part(into))), pt(plan.at(part(into - 0.1))), (0..=60).map(|k| pt(plan.at(part(into) * f64::from(k) / 60.0))).collect())
        })
    }
    fn landed(&self) -> bool {
        self.player.t - self.began >= TRAVEL
    }
}

pub fn pose(s: &State) -> Pose {
    let [_, _, w, _] = s.scene.place(Spot::SeeStage);
    let (at, behind, _) = s.see.pointer(w.max(1.0));
    beside_pointer(&s.scene, Spot::SeeStage, at, behind, s.see.landed() && !ANSWERS[s.see.asked].hit)
}

pub fn demo(s: &State, cx: &Cx<State>, images: Option<&ImageCache>, bp: Bp) -> El {
    let w = bp.stage();
    let h = w / ASPECT;
    let a = &ANSWERS[s.see.asked];
    let into = s.see.player.t - s.see.began;
    let (at, behind, line) = s.see.pointer(w);
    let landed = s.see.landed();
    let colour = if a.hit { GREEN } else { RED };
    let mut picture = el().key("window-picture").role("image").label("The GhostCrawler window, with a list of three Actions, their results and the settings of one").size(w, h);
    if let Some(images) = images {
        picture = picture.pixels_fit(images.url("img/gui-actions.png", w, cx.env().scale.max(1.0)).pixels(), SurfaceFit::Fill);
    }
    let shot = el().key("see-stage").size(w, h).radius(R).fill(INK).clip_rounded(R)
        .child(picture)
        .child(canvas(trail(rune::Shape::new().view_box(w, h), &line, &[], 1.0)).key("trail").size(w, h).absolute(0.0, 0.0).a11y_hidden())
        .child(el().key("mark").size(28.0, 28.0).radius(14.0).border(3.0, if a.hit { GREEN.mix(NIGHT, 0.45) } else { RED.mix(NIGHT, 0.2) }).absolute(at[0] - 14.0, at[1] - 14.0).opacity(if landed { 1.0 } else { 0.0 }).a11y_hidden())
        .child(ripple(at, landed.then_some(into - TRAVEL)))
        .child(carrier(s.scene.live, at, behind, s.see.player.t, landed && !a.hit))
        .child(pointer(at, false));
    let mut asks = col().key("asks").role("radiogroup").label("Ask it where something is").w_full().gap(8.0);
    for (i, answer) in ANSWERS.iter().enumerate() {
        let on = i == s.see.asked;
        asks = asks.child(row().key(format!("ask-{i}")).role("radio").checked(on).label(answer.asked).focusable(true)
            .w_full().min_h(48.0).px(16.0).py(11.0).center_y().radius(R).fill(if on { TRAIL } else { PANEL }).hover(if on { TRAIL } else { RAISED }).press_scale(0.98).motion(QUICK)
            .on_press(move |s: &mut State| s.see.ask(i))
            .child(text(format!("\u{201c}{}\u{201d}", answer.asked)).key("words").font(SMALL).color(if on { NIGHT } else { INK }).wrap().w(0.0).grow(1.0)));
    }
    let side = beside(col().key("see-side").gap(16.0), bp)
        .child(text("Ask it where to find").key("ask-h").font(TITLE).color(INK).wrap())
        .child(asks)
        .child(text(if landed { a.verdict } else { "Looking\u{2026}" }).key("verdict").font(TITLE).color(if landed { colour } else { SOFT }).wrap())
        .child(text("Real answers from qwen3.5:9b, running on the PC itself, asked once each.").key("see-note").font(SMALL).color(SOFT).wrap());
    split("see-split", bp).child(s.scene.spot(shot, Spot::SeeStage)).child(side)
}
