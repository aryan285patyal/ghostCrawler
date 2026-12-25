//! The parts of the page that aren't demos: the header, the opening, the app's window, the goal and
//! how far it has got, contact, and the footer.

use rune::{Cx, El, ImageCache, PointerEvent, SurfaceFit, Tx, col, el, row, text};

use crate::contact::{EMAIL, WHO, issue_link};
use crate::ghost::{Mood, ghost};
use crate::progress::{STEPS, Standing};
use crate::tokens::*;
use crate::ui::{beside, choice, link_button, para, quiet_link, section, soon_button};
use crate::{PROFILE, REPO, State, stop};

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

/// What pressing the download button says.
fn soon_note(s: &State, key: &str) -> El {
    let on = s.asked_download;
    text(if on { "Not yet! There is no installer so far. Until then, the code on GitHub runs on Windows 10 and 11." } else { "For Windows 10 and 11. Until then, it runs from the code." })
        .key(key.to_owned()).font(SMALL).color(if on { AMBER } else { SOFT }).wrap().max_w(400.0)
}

pub fn hero(s: &State, bp: Bp) -> El {
    let h1 = bp.h1();
    let title = text("Your mouse is haunted.").key("hero-h").role("heading").level(1).font(h1).color(INK).wrap().selectable(true).max_w(h1.size * 6.2);
    let words = col().key("hero-words").gap(22.0)
        .child(para("hero-p", "GhostCrawler drives the real mouse and keyboard of a Windows PC, and moves them the way a hand does. One day you will say what you want in plain English, and watch it get done.", BODY, SOFT))
        .child(row().key("hero-actions").flex_wrap().gap(12.0)
            .child(soon_button("download"))
            .child(quiet_link("hero-code", "See the code", REPO)))
        .child(soon_note(s, "soon"));
    let top = if bp.stack() { col().gap(24.0) } else { row().gap(40.0).items_end().justify_between() };
    col().key("hero").w_full().pt(if bp.phone() { 20.0 } else { 36.0 }).pb(if bp.phone() { 40.0 } else { 64.0 })
        .child(top.key("hero-top").w_full()
            .child(title)
            .child(if bp.stack() { words.w_full().max_w(MEASURE) } else { words.w(410.0).pb(8.0) }))
        .child(crate::desk::demo(s, bp))
}

/// The one light section: the app's real window, at work.
pub fn app(cx: &Cx<State>, images: Option<&ImageCache>, bp: Bp) -> El {
    let w = match bp.0 {
        1168 => GIF[0],
        1000 => 952.0,
        _ => bp.stage(),
    };
    let h = w * GIF[1] / GIF[0];
    let mut window = el().key("gui").role("image").size(w, h).radius(R).clip_rounded(R).fill(INK)
        .label("The GhostCrawler window. A click, a typed text and a Move are added to a list, then run, and each is marked as done.");
    if let Some(images) = images {
        window = window.pixels_fit(images.url("img/gui.gif", w, cx.env().scale.max(1.0)).pixels(), SurfaceFit::Fill);
    }
    section("window", "Build a list. Press Run all.", "No code needed. Add clicks, Moves and typing, fill in only what you care about, and run the lot. Save the list and it will do the same again tomorrow.", bp, DAWN_INK, DAWN_SOFT)
        .child(el().key("gui-frame").mt(36.0).size(w, h).radius(R).shadow(18.0, 50.0, DAWN_SOFT.alpha(0.35)).child(window))
        .child(text("The app\u{2019}s real window, recorded with a stand-in mouse and keyboard.").key("gui-note").font(SMALL).color(DAWN_SOFT).wrap().mt(16.0))
}

/// The recording's size.
const GIF: [f32; 2] = [1000.0, 652.0];

pub fn progress(s: &State, bp: Bp) -> El {
    let quote = "\u{201c}Open Chrome in my ASU profile, open my Workday, and give me the latest 10 jobs listed there.\u{201d}";
    let big = if bp.phone() { rune::TextStyle::new(24.0, 500.0).lh(32.0).tracking(-0.4) } else { rune::TextStyle::new(34.0, 500.0).lh(44.0).tracking(-0.8) };
    let mut steps = col().key("steps").role("list").label("What is built, and what comes next").w_full();
    let front = STEPS.iter().rposition(|p| p.standing != Standing::ToCome).unwrap_or(0);
    for (i, step) in STEPS.iter().enumerate() {
        let (colour, word) = match step.standing {
            Standing::Built => (GREEN, "Built"),
            Standing::Partly => (AMBER, "Partly built"),
            Standing::ToCome => (SOFT, "To come"),
        };
        let bob = (s.progress.t * 2.2).sin() as f32 * 3.0;
        let last = i + 1 == STEPS.len();
        let line = if i < front { TRAIL } else { LINE };
        let rail = el().key("rail").w(44.0).h_full()
            .child(el().key("line").w(3.0).pin(Some(20.5), Some(18.0), None, Some(-18.0)).fill(line).opacity(if last { 0.0 } else { 1.0 }))
            .child(el().key("dot").size(16.0, 16.0).radius(8.0).fill(if step.standing == Standing::ToCome { NIGHT } else { colour }).border(3.0, colour).absolute(14.0, 6.0))
            .child(ghost(40.0, s.progress.t, [0.0, 0.8], Mood::Calm).absolute(2.0, -12.0 + bob).opacity(if i == front { 1.0 } else { 0.0 }))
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
    section("progress", "Where it\u{2019}s going", "The goal is to say something like this, once:", bp, INK, SOFT)
        .on_visible(|s: &mut State, on, _tx: &mut Tx| s.progress.visible = on)
        .child(para("quote", quote, big, INK).max_w(860.0).mt(20.0))
        .child(para("goal-p", "It should then look at the screen, work out the steps and hand back the ten jobs. The steps that worked should be saved, so that the next time needs little or no AI. It can\u{2019}t do any of that yet. Today it has the hands and the start of the eyes, and this is the way there.", BODY, SOFT).max_w(MEASURE).mt(20.0))
        .child(steps.mt(48.0))
}

pub fn contact(s: &State, bp: Bp) -> El {
    let who = &WHO[s.contact.who];
    let cw = match bp.0 {
        1168 | 1000 => 460.0,
        _ => bp.stage(),
    };
    let mut actions = row().key("contact-actions").flex_wrap().gap(12.0);
    if let Some(address) = EMAIL {
        actions = actions.child(stop::email_button(address));
    }
    actions = actions
        .child(link_button("write", "Write to me on GitHub", &issue_link(who)))
        .child(quiet_link("profile", "My GitHub profile", PROFILE));
    let form = col().key("contact-form").gap(20.0)
        .child(choice("who", "You are", &[WHO[0].name, WHO[1].name], s.contact.who, cw, |s, i| s.contact.who = i))
        .child(para("who-says", who.says, BODY, INK).max_w(cw))
        .child(actions)
        .child(text("Writing opens a public GitHub issue with a first line filled in, so leave out anything private.").key("contact-note").font(SMALL).color(SOFT).wrap().max_w(cw));
    let body = if bp.stack() { col().gap(40.0) } else { row().gap(40.0).items_center() };
    section("contact", "Let\u{2019}s build something together", "I\u{2019}m building GhostCrawler in the open. If you want to work on it, have a project of your own in mind, or are hiring, I\u{2019}d like to hear from you.", bp, INK, SOFT)
        .on_visible(|s: &mut State, on, _tx: &mut Tx| s.contact.player.visible = on)
        .on_pointer_move_local(|s: &mut State, p: PointerEvent, _tx: &mut Tx| s.contact.look = Some([p.x / p.w.max(1.0), p.y / p.h.max(1.0)]))
        .child(body.key("contact-body").w_full().mt(32.0)
            .child(if bp.stack() { form.w_full() } else { form.w(460.0) })
            .child(beside(col().key("contact-ghosts").items_center(), bp).child(stop::audience(s, bp))))
}

/// Said again at the end, for whoever has read this far.
pub fn last(s: &State, bp: Bp) -> El {
    let h2 = bp.h2();
    col().key("last").w_full().items_center().gap(20.0).py(if bp.phone() { 56.0 } else { 80.0 })
        .child(text("Want to be haunted?").key("last-h").role("heading").level(2).font(h2).color(INK).wrap().align(rune::Align::Center))
        .child(row().key("last-actions").flex_wrap().gap(12.0).justify_center()
            .child(soon_button("download-2"))
            .child(quiet_link("last-code", "See the code", REPO)))
        .child(soon_note(s, "soon-2").align(rune::Align::Center))
}

pub fn footer() -> El {
    let link = |key: &str, label: &str, href: &str| row().key(key.to_owned()).href(href).h(44.0).center_y().child(text(label).key("label").font(SMALL).color(TRAIL));
    row().key("footer").role("contentinfo").w_full().py(28.0).justify_between().flex_wrap().gaps(4.0, 28.0).center_y()
        .child(el().key("rule").h(1.0).fill(LINE).pin(Some(0.0), Some(0.0), Some(0.0), None).a11y_hidden())
        .child(text("GhostCrawler is in development. This page is drawn live by Rune.").key("made").font(SMALL).color(SOFT).wrap().shrink().max_w_full())
        .child(row().key("footer-links").gap(22.0)
            .child(link("foot-guide", "Guide", GUIDE))
            .child(link("foot-roadmap", "Roadmap", ROADMAP))
            .child(link("foot-rune", "Rune", "https://github.com/anomalyco/rune")))
}

const GUIDE: &str = "https://github.com/aryan285patyal/ghostCrawler/blob/main/docs/guide.md";
const ROADMAP: &str = "https://github.com/aryan285patyal/ghostCrawler/issues/9";

