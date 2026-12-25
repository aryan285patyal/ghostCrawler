//! The parts of the page that aren't demos: the header, the first screen, the app's window, the goal
//! and how far it has got, contact, and the footer.

use rune::{Cx, El, ImageCache, SurfaceFit, TextStyle, col, el, row, text};

use crate::contact::LINKEDIN;
use crate::ghost::{Mood, ghost};
use crate::letters::metal;
use crate::outlines;
use crate::progress::{STEPS, Standing};
use crate::scene::{Pose, Spot, Track, ramp};
use crate::tokens::*;
use crate::ui::{chrome_link, para, quiet_link, section, soon_button};
use crate::{REPO, State, ask, bench, desk, play, see, stop};

/// What each section wants of the ghost, from the top of the page to the bottom.
pub fn poses(s: &mut State) -> Vec<(Spot, Pose)> {
    let desk = desk::pose(s);
    let bob = |k: f32| if s.scene.calm { 0.0 } else { (s.scene.time as f32 * 1.7).sin() * k };
    let window = s.scene.place(Spot::WindowStage);
    let step = s.scene.place(Spot::Step);
    let button = s.scene.place(Spot::LinkedIn);
    let [w, h] = s.scene.size;
    // At the end it hovers beside the way to get in touch: to the right of it, or over it on a phone.
    let last = if w >= 760.0 { {
        let r = (h * 0.15).min(110.0);
        Pose::ghost([(w * 0.5 + CONTENT * 0.5 - r).min(w - r * 1.3), button[1] - 10.0 + bob(7.0)], r)
    } } else { Pose::ghost([w - 74.0, button[1] - 66.0 + bob(4.0)], 38.0) };
    vec![
        (Spot::DeskStage, desk),
        (Spot::PlayStage, play::pose(s)),
        (Spot::BenchStage, bench::pose(s)),
        (Spot::WindowStage, Pose::ghost([window[0] + window[2] - 74.0, window[1] - 32.0 + bob(4.0)], 32.0)),
        (Spot::SeeStage, see::pose(s)),
        (Spot::StopStage, stop::pose(s)),
        (Spot::AskStage, ask::pose(s)),
        (Spot::Step, Pose::ghost([step[0] + step[2] * 0.5, step[1] + step[3] * 0.5 + bob(3.0)], 21.0)),
        (Spot::LinkedIn, last),
    ]
}

pub fn topbar(s: &State, bp: Bp) -> El {
    let link = |key: &str, label: &str, href: &str| row().key(key.to_owned()).href(href).h(44.0).center_y().hover_group()
        .child(text(label).key("label").font(SMALL).color(SOFT).group_color(INK));
    // Phones have the sections one swipe away, so there only the two that matter are kept.
    let some = |e: El| if bp.phone() { e.w(0.0).h(0.0).opacity(0.0).inert().a11y_hidden() } else { e };
    row().key("top").role("banner").w_full().h(72.0).justify_between().center_y()
        .child(row().key("brand").gap(10.0).center_y()
            .child(ghost(24.0, s.clock, [0.3, 0.0], Mood::Calm).key("mark"))
            .child(text("GhostCrawler").key("name").font(STRONG).color(INK)))
        .child(row().key("nav").role("navigation").label("Page").gap(if bp.phone() { 18.0 } else { 26.0 })
            .child(some(link("nav-try", "Try it", "#play")))
            .child(some(link("nav-progress", "Progress", "#progress")))
            .child(link("nav-contact", "Contact", "#contact"))
            .child(link("nav-github", "GitHub", REPO)))
}

/// The first screen: the ghost, the headline, and a button that is blank until the ghost gets into it.
pub fn hero(s: &State, bp: Bp) -> El {
    let live = s.scene.live;
    let h = if live { s.scene.size[1].max(480.0) } else { 720.0 };
    let w = if live { s.scene.size[0] } else { bp.0.max(320).into() };
    let em = if bp.0 < 760 { w * 0.135 } else { (w * 0.080).min(108.0) };
    let inner = w - 2.0 * bp.gutter();
    let on = s.asked_download;
    let note = text(if on { "Not yet! There is no installer so far. Until then, the code on GitHub runs on Windows 10 and 11." } else { "For Windows 10 and 11" })
        .key("soon").font(SMALL).color(if on { AMBER } else { SOFT }).wrap().align(rune::Align::Center).max_w(inner.min(460.0));
    // Where the ghost goes, which the static page draws flat.
    let ([_, y], r) = crate::journey::first(w, h);
    let mark = el().key("hero-ghost").absolute(w * 0.5 - bp.gutter() - r, y - r).opacity(if live { 0.0 } else { 1.0 }).a11y_hidden()
        .child(ghost(r * 2.0, s.clock, [0.0, 0.0], Mood::Calm));
    let body = el().key("hero").w_full().h(h)
        .child(mark)
        .child(col().key("hero-words").w_full().h(h * 0.885 + 29.0).items_center().justify_end().absolute(0.0, 0.0)
            .child(metal(&s.scene, "hero-h", &outlines::HERO, em, bp.0 < 760, 0.34, 1, Spot::Hero))
            .child(soon_button(s, "download", 304.0).mt(em * 0.34 + h * 0.022)))
        .child(col().key("hero-note").w_full().items_center().absolute(0.0, h * 0.885 + 37.0).child(note));
    s.scene.track(Track::Hero, 1.7, 0.0, body)
}

/// The app's real window, at work.
pub fn app(s: &State, cx: &Cx<State>, images: Option<&ImageCache>, bp: Bp) -> El {
    let w = match bp.0 {
        1168 => GIF[0],
        1000 => 952.0,
        _ => bp.stage(),
    };
    let h = w * GIF[1] / GIF[0];
    let mut window = el().key("gui").role("image").size(w, h).radius(R).clip_rounded(R).fill(PAPER)
        .label("The GhostCrawler window. A click, a typed text and a Move are added to a list, then run, and each is marked as done.");
    if let Some(images) = images {
        window = window.pixels_fit(images.url("img/gui.gif", w, cx.env().scale.max(1.0)).pixels(), SurfaceFit::Fill);
    }
    let frame = el().key("gui-frame").mt(if bp.phone() { 64.0 } else { 40.0 }).size(w, h).radius(R).border(1.0, LINE).shadow(18.0, 60.0, TRAIL.alpha(0.10)).child(window);
    section(s, "window", &outlines::WINDOW, Spot::Window, "No code needed. Add clicks, Moves and typing, fill in only what you care about, and run the lot. Save the list and it will do the same again tomorrow.", bp)
        .child(s.scene.spot(frame, Spot::WindowStage))
        .child(text("The app\u{2019}s real window, recorded with a stand-in mouse and keyboard.").key("gui-note").font(SMALL).color(SOFT).wrap().mt(16.0))
}

/// The recording's size.
const GIF: [f32; 2] = [1000.0, 652.0];

pub fn progress(s: &State, bp: Bp) -> El {
    let quote = "\u{201c}Open Chrome in my ASU profile, open my Workday, and give me the latest 10 jobs listed there.\u{201d}";
    let big = if bp.phone() { TextStyle::new(24.0, 500.0).lh(32.0).tracking(-0.4) } else { TextStyle::new(34.0, 500.0).lh(44.0).tracking(-0.8) };
    let mut steps = col().key("steps").role("list").label("What is built, and what comes next").w_full();
    let front = STEPS.iter().rposition(|p| p.standing != Standing::ToCome).unwrap_or(0);
    for (i, step) in STEPS.iter().enumerate() {
        let (colour, word) = match step.standing {
            Standing::Built => (GREEN, "Built"),
            Standing::Partly => (AMBER, "Partly built"),
            Standing::ToCome => (SOFT, "To come"),
        };
        let last = i + 1 == STEPS.len();
        let line = if i < front { TRAIL } else { LINE };
        let dot = el().key("dot").size(16.0, 16.0).radius(8.0).fill(if step.standing == Standing::ToCome { NIGHT } else { colour }).border(3.0, colour).absolute(14.0, 6.0);
        let rail = el().key("rail").w(44.0).h_full()
            .child(el().key("line").w(3.0).pin(Some(20.5), Some(18.0), None, Some(-18.0)).fill(line).opacity(if last { 0.0 } else { 1.0 }))
            .child(if i == front { s.scene.spot(dot, Spot::Step) } else { dot })
            .child(ghost(40.0, 0.4, [0.0, 0.8], Mood::Calm).absolute(2.0, -12.0).opacity(if i == front && !s.scene.live { 1.0 } else { 0.0 }))
            .a11y_hidden();
        let state = text(word).key("state").font(SMALL).color(colour);
        let name = text(step.name).key("name").font(TITLE).color(INK).wrap();
        let does = text(step.does).key("does").font(BODY).color(SOFT).wrap();
        let words = if bp.stack() { col().gap(2.0) } else { row().gap(24.0) };
        steps = steps.child(row().key(format!("step-{i}")).role("listitem").w_full().gap(14.0)
            .child(rail)
            .child(words.key("words").w(0.0).grow(1.0).pb(30.0)
                .child(if bp.stack() { name } else { name.w(220.0) })
                .child(if bp.stack() { state } else { state.w(110.0).pt(2.0) })
                .child(if bp.stack() { does.w_full() } else { does.w(0.0).grow(1.0) })));
    }
    section(s, "progress", &outlines::PROGRESS, Spot::Progress, "The goal is to say something like this, once:", bp)
        .child(para("quote", quote, big, INK).max_w(860.0).mt(20.0))
        .child(para("goal-p", "It should then look at the screen, work out the steps and hand back the ten jobs. It can\u{2019}t do that yet. Today it has the hands and the start of the eyes, and this is the way there.", BODY, SOFT).max_w(MEASURE).mt(20.0))
        .child(steps.mt(48.0))
}

pub fn contact(s: &State, bp: Bp) -> El {
    section(s, "contact", &outlines::CONTACT, Spot::Contact, "I\u{2019}m building GhostCrawler in the open, and I\u{2019}d like to hear from you: to work on it together, about a project of yours, or because you\u{2019}re hiring.", bp)
        .child(row().key("contact-actions").flex_wrap().gap(18.0).center_y().mt(if bp.phone() { 96.0 } else { 36.0 })
            .child(chrome_link(s, "linkedin", "Message me on LinkedIn", LINKEDIN, if bp.phone() { 262.0 } else { 304.0 }))
            .child(quiet_link("contact-code", "See the code", REPO)))
        .child(text("The Windows app isn\u{2019}t ready to download yet. This page will say when it is.").key("contact-note").font(SMALL).color(SOFT).wrap().max_w(MEASURE).mt(22.0))
}

/// How far dawn has come: it starts under the progress, and is up by the end.
pub fn dawn(s: &State) -> f32 {
    let [_, h] = s.scene.size;
    let [_, y, ..] = s.scene.place(Spot::Progress);
    let [_, end, ..] = s.scene.place(Spot::LinkedIn);
    0.45 * ramp(-y, -h * 0.8, h * 0.2) + 0.55 * ramp(-end, -h * 1.3, -h * 0.6)
}

pub fn footer() -> El {
    let link = |key: &str, label: &str, href: &str| row().key(key.to_owned()).href(href).h(44.0).center_y().child(text(label).key("label").font(SMALL).color(INK));
    row().key("footer").role("contentinfo").w_full().py(28.0).justify_between().flex_wrap().gaps(4.0, 28.0).center_y()
        .child(el().key("rule").h(1.0).fill(LINE).pin(Some(0.0), Some(0.0), Some(0.0), None).a11y_hidden())
        .child(text("GhostCrawler is in development. This page is drawn live by Rune.").key("made").font(SMALL).color(INK).wrap().shrink().max_w_full())
        .child(row().key("footer-links").gap(22.0)
            .child(link("foot-guide", "Guide", GUIDE))
            .child(link("foot-roadmap", "Roadmap", ROADMAP))
            .child(link("foot-rune", "Rune", "https://github.com/anomalyco/rune")))
}

const GUIDE: &str = "https://github.com/aryan285patyal/ghostCrawler/blob/main/docs/guide.md";
const ROADMAP: &str = "https://github.com/aryan285patyal/ghostCrawler/issues/9";
