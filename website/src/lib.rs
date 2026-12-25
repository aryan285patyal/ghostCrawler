//! GhostCrawler's showcase page: one Rune app in web document mode. The browser scrolls a semantic
//! copy of the page, and the canvas draws what is in view. `--html` writes the same page as static
//! HTML, which is what shows before the app has loaded, and all there is where it can't run.

use std::cell::Cell;
use std::time::Duration;

use rune::{AppSpec, Cx, El, ImageCache, Key, KeyEvent, Tx, col};

mod bench;
mod bench_data;
mod contact;
mod desk;
mod ghost;
#[cfg(test)]
mod golden;
mod path;
mod play;
mod progress;
mod sections;
mod see;
mod stop;
mod tokens;
mod ui;

use tokens::*;
use ui::{Player, section};

pub const TITLE: &str = "GhostCrawler \u{b7} Your mouse is haunted";
pub const REPO: &str = "https://github.com/aryan285patyal/ghostCrawler";
pub const PROFILE: &str = "https://github.com/aryan285patyal";

#[derive(Default)]
pub struct State {
    images: Option<ImageCache>,
    clock: f64,
    desk: desk::Desk,
    play: play::Play,
    bench: bench::Bench,
    see: see::See,
    stop: stop::Stop,
    progress: Player,
    contact: contact::Contact,
    asked_download: bool,
    /// The reader asked their computer for less motion, so the demos wait to be played. The view
    /// sees that setting, and the next frame acts on it.
    calm: Cell<bool>,
    calmed: bool,
}

impl Default for Player {
    fn default() -> Self {
        Player::at(0.4)
    }
}

fn poll(s: &mut State, t: f64, tx: &mut Tx) -> bool {
    // A hidden tab stops frames: carry on from where it was, rather than jump.
    let dt = (t - s.clock).clamp(0.0, 0.1);
    s.clock = t;
    let calm = s.calm.get();
    if calm && !s.calmed {
        s.calmed = true;
        for p in [&mut s.desk.player, &mut s.bench.player, &mut s.stop.player, &mut s.progress, &mut s.contact.player] {
            p.paused = true;
        }
        s.play.led = true;
    }
    // Asked for by a press, so these two still move, but stop when they are there.
    s.see.player.paused = calm && !s.see.busy();
    s.play.player.paused = calm && !s.play.busy();
    let mut moving = false;
    for p in [&mut s.desk.player, &mut s.bench.player, &mut s.see.player, &mut s.stop.player, &mut s.progress, &mut s.contact.player] {
        moving |= p.tick(dt);
    }
    moving |= s.play.tick(dt);
    if moving {
        tx.wake_after(Duration::ZERO);
    }
    moving
}

fn on_key(s: &mut State, e: &KeyEvent, _tx: &mut Tx) -> bool {
    e.key == Key::Escape && s.stop.esc()
}

fn view(s: &State, cx: &mut Cx<State>) -> El {
    let bp = cx.layout_with("page", |r| Bp::of(r[2])).unwrap_or(Bp(1168));
    s.calm.set(cx.is_reduced_motion());
    let images = s.images.as_ref();
    let framed = |e: El| col().w_full().items_center().child(e.max_w(CONTENT + 2.0 * bp.gutter()).px(bp.gutter()));
    let main = col().key("main").role("main").w_full()
        .child(framed(sections::hero(s, bp)).key("f-hero"))
        .child(framed(section("play", "Send it somewhere", "It doesn\u{2019}t jump. It speeds up, slows down, bows a little and wanders a little, then lands on the exact pixel. This is the app\u{2019}s own path planner, ported to run in your browser.", bp, INK, SOFT)
            .child(play::demo(s, bp))).key("f-play"))
        .child(framed(sections::app(cx, images, bp)).key("f-app").fill(DAWN))
        .child(framed(section("proof", "It proves what it did", "The Bench is a test page that GhostCrawler opens and works on, while the page writes down what really arrived. This is a recorded run on a real PC, played back.", bp, INK, SOFT)
            .child(bench::demo(s, bp))).key("f-proof"))
        .child(framed(section("see", "It\u{2019}s learning to see", "Describe a thing and a vision model on your own PC says where it is. It is good, but not perfect: the last answer here is a real miss.", bp, INK, SOFT)
            .child(see::demo(s, cx, images, bp))).key("f-see"))
        .child(framed(section("stop", "You\u{2019}re always in charge", "Move the mouse or press Esc and everything stops, whatever it was doing, and any button it held is let go.", bp, INK, SOFT)
            .child(stop::demo(s, bp))).key("f-stop"))
        .child(framed(sections::progress(s, bp)).key("f-progress"))
        .child(framed(sections::contact(s, bp)).key("f-contact").fill(PANEL))
        .child(framed(sections::last(s, bp)).key("f-last"));
    col().key("page").w_full().fill(NIGHT)
        .child(framed(sections::topbar(s, bp)).key("f-top"))
        .child(main)
        .child(framed(sections::footer()).key("f-foot"))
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
