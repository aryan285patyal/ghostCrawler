//! What the whole page shares: the lamp, the room it lights, where the reader has scrolled to, and the
//! one ghost that travels between the sections. All of it moves through `Live` values, so a frame of it
//! never builds the page again.

use std::cell::RefCell;

use rune::{El, ElementShader, Live, Pixels, PointerEvent, ShaderPending, ShaderSpec, Tx, el};

use crate::letters::Heading;

pub type V2 = [f32; 2];
pub type V4 = [f32; 4];

/// An element that has to know where on the screen it is.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
#[repr(usize)]
pub enum Spot { Hero, Desk, Play, Proof, Window, See, Stop, Ask, Progress, Contact, Download, LinkedIn, DeskStage, PlayStage, BenchStage, WindowStage, SeeStage, StopStage, AskStage, Step, Search, File }
const SPOTS: usize = Spot::File as usize + 1;

/// A stretch of page during which what is in it stays put.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
#[repr(usize)]
pub enum Track { Hero, Play, Stop }
const TRACKS: usize = Track::Stop as usize + 1;

pub struct Shaders {
    room: ShaderSpec,
    ghost: ShaderSpec,
    pub letters: ShaderSpec,
    chrome: ShaderSpec,
}

macro_rules! shader {
    ($name:literal) => { ShaderSpec::new(concat!(include_str!("shaders/common.wgsl"), include_str!(concat!("shaders/", $name, ".wgsl")))) };
}

/// Where the ghost is and what it looks like.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Pose {
    pub at: V2,
    pub size: f32,
    /// 0 for a ghost, 1 for a bead of metal.
    pub melt: f32,
    pub bead: f32,
    pub seen: f32,
    pub startled: f32,
}

impl Pose {
    pub fn ghost(at: V2, size: f32) -> Pose {
        Pose { at, size, melt: 0.0, bead: (size * 0.34).clamp(9.0, 34.0), seen: 1.0, startled: 0.0 }
    }
}

/// A plate the ghost can get into.
#[derive(Clone, Debug)]
pub struct Plate {
    /// How much is taken, how open the eyes are, and where the ghost went in.
    pub took: Live<V4>,
}

impl Default for Plate {
    fn default() -> Self {
        Plate { took: Live::new([0.0; 4]) }
    }
}

pub struct Scene {
    /// The screen, in points.
    pub size: V2,
    pub scroll: f32,
    /// The scroll with its steps smoothed out, which is what the ghost follows.
    pub eased: f32,
    pub time: f64,
    /// The reader asked their computer for less motion.
    pub calm: bool,
    /// Whether this is the live page. The static one has no tracks to scroll through.
    pub live: bool,
    lamp_now: V2,
    aim: V2,
    pub moved: bool,
    /// While the ghost has the reader's pointer, the lamp is where it says, by this much.
    pub borrowed: Option<V2>,
    borrow: f32,
    pub cold: f32,
    pub dawn: f32,
    lamp: Live<V4>,
    air: Live<V4>,
    pub lit: Live<f32>,
    shadow: Live<V4>,
    body: Live<V4>,
    look: Live<V4>,
    tail: [Live<V4>; 2],
    past: [V2; 4],
    /// Keeps the room and the ghost on the screen while the page scrolls under them.
    fixed: Live<V2>,
    flow: Live<V2>,
    pins: [Live<V2>; TRACKS],
    pinned: [f32; TRACKS],
    tracks: [V4; TRACKS],
    places: [V4; SPOTS],
    spots: [Live<V2>; SPOTS],
    owner: [Option<Track>; SPOTS],
    pub plates: [Plate; 4],
    pub shaders: Shaders,
    maps: RefCell<Vec<(*const Heading, bool, Pixels)>>,
}

impl Default for Scene {
    fn default() -> Self {
        let v4 = || Live::new([0.0; 4]);
        let v2 = || Live::new([0.0; 2]);
        let mut owner = [None; SPOTS];
        for (spot, track) in [(Spot::Hero, Track::Hero), (Spot::Download, Track::Hero), (Spot::Play, Track::Play), (Spot::PlayStage, Track::Play), (Spot::Stop, Track::Stop), (Spot::StopStage, Track::Stop)] {
            owner[spot as usize] = Some(track);
        }
        Scene {
            size: [1280.0, 800.0], scroll: 0.0, eased: 0.0, time: 0.0, calm: false, live: page::LIVE || set("SITE_LIVE").is_some(),
            lamp_now: [0.0; 2], aim: [0.0; 2], moved: false, borrowed: None, borrow: 0.0, cold: 0.0, dawn: 0.0,
            lamp: Live::new([380.0, 300.0, 135.0, 1.0]), air: v4(), lit: Live::new(1.0), shadow: v4(), body: Live::new([-900.0, 0.0, 1.0, 1.0]), look: v4(), tail: [v4(), v4()], past: [[-900.0; 2]; 4],
            fixed: v2(), flow: v2(), pins: std::array::from_fn(|_| v2()), pinned: [0.0; TRACKS], tracks: [[0.0; 4]; TRACKS],
            places: [[0.0; 4]; SPOTS], spots: std::array::from_fn(|_| v2()), owner, plates: Default::default(),
            shaders: Shaders { room: shader!("room"), ghost: shader!("ghost"), letters: shader!("letters"), chrome: shader!("chrome") },
            maps: RefCell::default(),
        }
    }
}

/// Things to set when looking at the page without a browser.
fn set(name: &str) -> Option<f32> {
    std::env::var(name).ok()?.parse().ok()
}

impl Scene {
    pub fn maps(&self, heading: &'static Heading, broken: bool) -> Option<Pixels> {
        if !self.live {
            return None;
        }
        let mut maps = self.maps.borrow_mut();
        if let Some(m) = maps.iter().find(|m| std::ptr::eq(m.0, heading) && m.1 == broken) {
            return Some(m.2.clone());
        }
        let made = heading.maps(broken);
        maps.push((heading, broken, made.clone()));
        Some(made)
    }

    /// The reader's pointer is here, on the screen, and the lamp follows it.
    pub fn point(&mut self, at: V2) {
        self.moved = true;
        self.aim = at;
    }

    /// Gives a shader the light, which every one of them starts with.
    pub fn lit(&self, shader: ElementShader) -> ElementShader {
        shader.live_vec4(&self.lamp).live_vec4(&self.air)
    }

    pub fn at(&self, spot: Spot) -> &Live<V2> {
        &self.spots[spot as usize]
    }

    /// Has an element report where it is.
    pub fn spot(&self, e: El, spot: Spot) -> El {
        e.on_layout_tx(move |s: &mut crate::State, r, tx: &mut Tx| {
            s.scene.places[spot as usize] = r;
            tx.live_only();
        })
    }

    /// Where a spot is on the screen now: its corner and its size.
    pub fn place(&self, spot: Spot) -> V4 {
        self.place_of(spot as usize)
    }

    fn place_of(&self, spot: usize) -> V4 {
        let [x, y, w, h] = self.places[spot];
        let pin = self.owner[spot].map_or(0.0, |t| self.pinned[t as usize]);
        [x, y + pin - self.scroll, w, h]
    }

    /// How far through a track the reader is, from 0 to 1.
    pub fn through(&self, track: Track) -> f32 {
        let [_, y, _, h] = self.tracks[track as usize];
        ((self.eased - y) / (h - self.size[1]).max(1.0)).clamp(0.0, 1.0)
    }

    /// The scroll at which a track starts and stops holding.
    pub fn held(&self, track: Track) -> V2 {
        let [_, y, _, h] = self.tracks[track as usize];
        [y, y + (h - self.size[1]).max(0.0)]
    }

    /// What's inside stays on the screen for `screens` more screens of scrolling, if there is `need` room for it.
    pub fn track(&self, track: Track, screens: f32, need: f32, e: El) -> El {
        let h = self.size[1];
        let holds = self.live && !self.calm && h >= need;
        let outer = el().key(format!("track-{}", track as usize)).w_full()
            .on_layout_tx(move |s: &mut crate::State, r, tx: &mut Tx| {
                s.scene.tracks[track as usize] = if holds { r } else { [r[0], r[1], r[2], s.scene.size[1]] };
                tx.live_only();
            });
        if holds { outer.h(h * (1.0 + screens)).child(e.h(h).live_offset(&self.pins[track as usize])) } else { outer.child(e) }
    }

    /// The desk under everything, and the ghost over it.
    pub fn around(&self, page: El) -> El {
        let [w, h] = self.size;
        let hold = |key: &str| el().key(key.to_owned()).size(w, h).absolute(0.0, 0.0).live_offset(&self.fixed).inert().a11y_hidden();
        let (mut room, mut ghost) = (hold("room"), hold("the-ghost"));
        if self.live {
            // A shader needs something to work on, however little.
            let speck = || el().key("speck").size(1.0, 1.0).fill(rune::Color::BLACK);
            room = room.child(speck()).shader(self.lit(ElementShader::new(&self.shaders.room)).live_vec4(&self.shadow).pending(ShaderPending::Hidden));
            ghost = ghost.child(speck()).shader(self.lit(ElementShader::new(&self.shaders.ghost)).live_vec4(&self.body).live_vec4(&self.look).live_vec4(&self.tail[0]).live_vec4(&self.tail[1]).pending(ShaderPending::Hidden));
        }
        el().key("world").w_full()
            .on_pointer_move_local(|s: &mut crate::State, p: PointerEvent, tx: &mut Tx| {
                let y = p.y - if page::LIVE { s.scene.scroll } else { 0.0 };
                s.scene.point([p.x, y]);
                tx.live_only();
            })
            .child(room).child(page.live_offset(&self.flow)).child(ghost)
    }

    /// Makes an element a plate that the ghost can get into. `eyes` is how far along they open.
    pub fn plate(&self, e: El, spot: Spot, plate: usize, eyes: V2, shown: bool, radius: f32) -> El {
        if !self.live {
            return e;
        }
        self.spot(e, spot).shader(self.lit(ElementShader::new(&self.shaders.chrome)).live_vec2(self.at(spot)).uniform_vec2([0.0; 2])
            .live_vec4(&self.plates[plate].took).uniform_vec2(eyes).uniform_vec2([f32::from(u8::from(shown)), radius]))
    }

    /// Moves everything on by `dt` seconds. Says whether the screen changed size.
    pub fn tick(&mut self, dt: f32) -> bool {
        let size = page::size().or_else(|| Some([set("SITE_W")?, set("SITE_H")?])).unwrap_or(self.size);
        let resized = size != self.size;
        self.size = size;
        let [w, h] = size;
        let t = self.time as f32;
        self.scroll = page::scroll().or_else(|| set("SITE_SCROLL").map(|s| s * h)).unwrap_or(0.0);
        let first = self.lamp_now == [0.0; 2];
        let toward = |rate: f32| if first { 1.0 } else { 1.0 - (-dt * rate).exp() };
        self.eased += (self.scroll - self.eased) * if self.calm { 1.0 } else { toward(9.0) };
        if page::LIVE {
            page::hold(self.scroll);
            self.fixed.set([0.0, self.scroll]);
        } else {
            self.flow.set([0.0, -self.scroll]);
        }
        for (i, r) in self.tracks.iter().enumerate() {
            self.pinned[i] = (self.scroll - r[1]).clamp(0.0, (r[3] - h).max(0.0));
            self.pins[i].set([0.0, self.pinned[i]]);
        }
        for i in 0..SPOTS {
            let [x, y, _, _] = self.place_of(i);
            self.spots[i].set([x, y]);
        }
        if !self.moved {
            // Until a pointer arrives the lamp drifts by itself.
            let a = if self.calm { 2.4 } else { t * 0.55 + 2.4 };
            self.aim = [w * (0.5 + 0.30 * a.cos()), h * (0.36 + 0.20 * (a * 1.3).sin())];
        }
        self.borrow += (f32::from(u8::from(self.borrowed.is_some())) - self.borrow) * toward(4.0);
        let aim = self.borrowed.map_or(self.aim, |b| std::array::from_fn(|i| self.aim[i] + (b[i] - self.aim[i]) * self.borrow.sqrt()));
        let k = toward(if self.borrowed.is_some() { 14.0 } else { 7.0 });
        for (now, aim) in self.lamp_now.iter_mut().zip(aim) {
            *now += (aim - *now) * k;
        }
        let flicker = if self.calm { 1.0 } else { 1.0 + 0.05 * (t * 7.3).sin() * (t * 2.9).sin() + 0.03 * (t * 13.7).sin() };
        self.lamp.set([self.lamp_now[0], self.lamp_now[1], 135.0, flicker]);
        self.air.set([t, if self.calm { 0.6 } else { t * 0.07 + self.eased / h * 0.9 }, self.dawn, self.cold]);
        resized
    }

    /// Puts the ghost somewhere. Its tail is where it was a moment ago.
    pub fn show(&mut self, p: Pose, past: [V2; 4]) {
        self.past = past;
        let hidden = p.seen < 0.01;
        self.shadow.set([p.at[0], p.at[1], p.size.max(1.0), if hidden { 1.18 } else { p.melt }]);
        self.body.set([p.at[0], p.at[1], p.size.max(1.0), p.bead.max(0.5)]);
        self.look.set([p.melt, p.seen, p.startled, 0.0]);
        let [a, b, c, d] = self.past;
        self.tail[0].set([a[0], a[1], b[0], b[1]]);
        self.tail[1].set([c[0], c[1], d[0], d[1]]);
    }

    /// Whether every shader has been made, or has failed and will be done without.
    pub fn ready(&self, cx: &mut rune::Cx<crate::State>) -> bool {
        [&self.shaders.room, &self.shaders.ghost, &self.shaders.letters, &self.shaders.chrome].iter().all(|s| !cx.shader_status(s).is_pending())
    }
}

pub fn ramp(x: f32, a: f32, b: f32) -> f32 {
    let x = ((x - a) / (b - a)).clamp(0.0, 1.0);
    x * x * (3.0 - 2.0 * x)
}

/// What the page around the app does for it: see `ghostPage` in index.html.
#[cfg(target_arch = "wasm32")]
pub mod page {
    use wasm_bindgen::prelude::wasm_bindgen;
    pub const LIVE: bool = true;
    #[wasm_bindgen]
    extern "C" {
        #[wasm_bindgen(js_namespace = ghostPage, js_name = scroll)]
        fn scroll_y() -> f32;
        #[wasm_bindgen(js_namespace = ghostPage)]
        fn width() -> f32;
        #[wasm_bindgen(js_namespace = ghostPage)]
        fn height() -> f32;
        #[wasm_bindgen(js_namespace = ghostPage, js_name = hold)]
        fn hold_at(y: f32);
        #[wasm_bindgen(js_namespace = ghostPage, js_name = ready)]
        fn is_ready();
    }
    pub fn scroll() -> Option<f32> { Some(scroll_y()) }
    pub fn size() -> Option<[f32; 2]> { Some([width(), height()]) }
    pub fn hold(y: f32) { hold_at(y) }
    pub fn ready() { is_ready() }
}
#[cfg(not(target_arch = "wasm32"))]
pub mod page {
    pub const LIVE: bool = false;
    pub fn scroll() -> Option<f32> { None }
    pub fn size() -> Option<[f32; 2]> { None }
    pub fn hold(_: f32) {}
    pub fn ready() {}
}
