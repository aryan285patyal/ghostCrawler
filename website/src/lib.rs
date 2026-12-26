//! GhostCrawler's showcase page: one Rune app in web document mode. The browser scrolls a semantic
//! copy of the page, and the canvas draws what is in view. `--html` writes the same page as static
//! HTML, which is what shows before the app has loaded, and all there is where it can't run.

use std::cell::Cell;
use std::time::Duration;

use rune::{AppSpec, Cx, El, ImageCache, Key, KeyEvent, Tx, col};

mod ask;
mod bench;
mod bench_data;
mod contact;
mod desk;
mod ghost;
#[cfg(test)]
mod golden;
mod journey;
mod letters;
mod outlines;
mod path;
mod play;
mod progress;
mod sections;
mod scene;
mod see;
mod stop;
mod tokens;
mod ui;

use scene::{Spot, Track};
use tokens::*;
use ui::section;

pub const TITLE: &str = "GhostCrawler \u{b7} Your mouse is haunted";
pub const REPO: &str = "https://github.com/aryan285patyal/ghostCrawler";

#[derive(Default)]
pub struct State {
    images: Option<ImageCache>,
    clock: f64,
    scene: scene::Scene,
    desk: desk::Desk,
    play: play::Play,
    bench: bench::Bench,
    see: see::See,
    stop: stop::Stop,
    ask: ask::Ask,
    asked_download: bool,
    /// The reader asked their computer for less motion, so the demos wait to be played. The view
    /// sees that setting, and the next frame acts on it.
    calm: Cell<bool>,
    /// The page's breakpoint when it was last built.
    bp: Cell<Bp>,
    /// Every metal can be drawn, so the loading screen can go.
    ready: Cell<bool>,
    told: bool,
}

impl Default for Bp {
    fn default() -> Self {
        Bp(1168)
    }
}

fn poll(s: &mut State, t: f64, tx: &mut Tx) -> bool {
    // A hidden tab stops frames: carry on from where it was, rather than jump.
    let dt = (t - s.clock).clamp(0.0, 0.1);
    s.clock = t;
    let calm = s.calm.get();
    if calm && !s.scene.calm {
        s.scene.calm = true;
        for p in [&mut s.desk.player, &mut s.bench.player, &mut s.stop.player, &mut s.ask.player] {
            p.paused = true;
        }
        s.play.led = true;
    }
    let mut changed = false;
    if s.scene.live {
        if !calm {
            s.scene.time += dt;
        }
        changed |= s.scene.tick(dt as f32);
        let h = s.scene.size[1];
        let seen = |spot| {
            let [_, y, _, tall] = s.scene.place(spot);
            y < h - 40.0 && y + tall > 40.0
        };
        let on = [Spot::DeskStage, Spot::PlayStage, Spot::BenchStage, Spot::SeeStage, Spot::StopStage, Spot::AskStage].map(seen);
        for (p, on) in [&mut s.desk.player, &mut s.play.player, &mut s.bench.player, &mut s.see.player, &mut s.stop.player, &mut s.ask.player].into_iter().zip(on) {
            p.visible = on;
        }
    }
    // Asked for by a press, so these two still move, but stop when they are there.
    s.see.player.paused = calm && !s.see.busy();
    s.play.player.paused = calm && !s.play.busy();
    changed |= play::resize(s, s.bp.get());
    ask::resize(s, s.bp.get());
    for p in [&mut s.desk.player, &mut s.bench.player, &mut s.see.player] {
        changed |= p.tick(dt);
    }
    changed |= s.play.tick(dt) | s.stop.tick(dt) | s.ask.tick(dt);
    if s.scene.live {
        let taken = play::takes(s);
        changed |= taken != s.play.taken;
        s.play.taken = taken;
        s.scene.borrowed = taken.then(|| play::lamp(s));
        let near = 1.0 - (-dt as f32 * 9.0).exp();
        s.scene.cold += (stop::cold(s) - s.scene.cold) * near;
        s.scene.dawn = sections::dawn(s);
        s.scene.plates[1].took.set([1.0, 0.0, 0.0, 0.0]);
        journey::tick(s);
        if s.ready.get() && !s.told {
            s.told = true;
            scene::page::ready();
        }
        if !changed {
            tx.live_only();
        }
        tx.wake_after(Duration::ZERO);
        return true;
    }
    if changed {
        tx.wake_after(Duration::ZERO);
    }
    changed
}

fn on_key(s: &mut State, e: &KeyEvent, _tx: &mut Tx) -> bool {
    e.key == Key::Escape && s.stop.esc()
}

fn view(s: &State, cx: &mut Cx<State>) -> El {
    let bp = cx.layout_with("page", |r| Bp::of(r[2])).unwrap_or(Bp(1168));
    s.bp.set(bp);
    s.calm.set(cx.is_reduced_motion());
    s.ready.set(s.scene.ready(cx));
    let images = s.images.as_ref();
    let framed = |e: El| col().w_full().items_center().child(e.max_w(CONTENT + 2.0 * bp.gutter()).px(bp.gutter()));
    let lead = "GhostCrawler drives the real mouse and keyboard of a Windows PC, the way a hand does. Give it a list of Actions and it gets on with them. Some things it has to get right into.";
    let play = section(s, "play", &outlines::PLAY, Spot::Play, "It speeds up, slows down, bows and wanders like a hand, then lands on the exact pixel.", bp)
        .pt(if bp.stack() { 56.0 } else { 34.0 }).pb(0.0)
        .child(play::demo(s, bp).mt(18.0));
    let main = col().key("main").role("main").w_full()
        .child(framed(sections::hero(s, bp)).key("f-hero"))
        .child(framed(section(s, "desk", &outlines::DESK, Spot::Desk, lead, bp).child(desk::demo(s, bp))).key("f-desk"))
        .child(s.scene.track(Track::Play, 1.1, if bp.stack() { f32::MAX } else { 640.0 }, framed(play).key("f-play")))
        .child(framed(play::command(s).pt(28.0)).key("f-command"))
        .child(framed(section(s, "proof", &outlines::PROOF, Spot::Proof, "The Bench is a test page that GhostCrawler opens and works on, while the page writes down what really arrived. This is a recorded run on a real PC, played back.", bp)
            .child(bench::demo(s, bp))).key("f-proof"))
        .child(framed(sections::app(s, cx, images, bp)).key("f-app"))
        .child(framed(section(s, "see", &outlines::SEE, Spot::See, "Describe a thing and a vision model on your own PC says where it is. It is good, but not perfect: the last answer here is a real miss.", bp)
            .child(see::demo(s, cx, images, bp))).key("f-see"))
        .child(stop::scene(s, bp))
        .child(framed(section(s, "ask", &outlines::ASK, Spot::Ask, "This is where it\u{2019}s going, and it isn\u{2019}t built yet. You say what you want, and it finds its own way by looking. Here is a mock-up, on a window that won\u{2019}t keep still.", bp)
            .child(ask::demo(s, bp)).child(ask::planned(bp))).key("f-ask"))
        .child(framed(sections::progress(s, bp)).key("f-progress"))
        .child(framed(sections::contact(s, bp)).key("f-contact"));
    let page = col().key("page").w_full()
        .child(framed(sections::topbar(s, bp)).key("f-top").absolute(0.0, 0.0))
        .child(main)
        .child(framed(sections::footer()).key("f-foot"));
    s.scene.around(page)
}

pub fn spec() -> AppSpec<State> {
    AppSpec {
        families: (SANS, MONO),
        // In a browser the page's own CSS has already fetched them, and `font_url` shares them.
        #[cfg(not(target_arch = "wasm32"))]
        fonts: &[include_bytes!("../public/fonts/bricolage.ttf"), include_bytes!("../public/fonts/jetbrains-mono.ttf")],
        setup: Some(|s, waker| s.images = Some(ImageCache::new(waker))),
        poll: Some(poll),
        on_key: Some(on_key),
        ..AppSpec::new(TITLE, (1280.0, 900.0), State::default, view)
    }
}

pub fn app() -> rune::App<State> {
    let app = rune::App::new(spec()).web_document();
    #[cfg(target_arch = "wasm32")]
    let app = app.font_url("fonts/bricolage.ttf").font_url("fonts/jetbrains-mono.ttf");
    app
}

#[cfg(target_arch = "wasm32")]
#[wasm_bindgen::prelude::wasm_bindgen(start)]
pub fn start() {
    if let Err(error) = app().try_run() {
        log_error(&error.to_string());
    }
}

#[cfg(target_arch = "wasm32")]
#[wasm_bindgen::prelude::wasm_bindgen]
extern "C" {
    #[wasm_bindgen(js_namespace = console, js_name = error)]
    fn log_error(message: &str);
}

#[cfg(test)]
mod tests;
