//! How far GhostCrawler has got. `tests.rs` compares this with the README, which is kept up to date
//! by itself, so a stale page fails its tests.

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Standing {
    Built,
    Partly,
    ToCome,
}

pub struct Step {
    pub name: &'static str,
    pub standing: Standing,
    pub does: &'static str,
}

use Standing::{Built, Partly, ToCome};

pub const STEPS: [Step; 7] = [
    Step { name: "Window (GUI)", standing: Built, does: "Build, run and save lists of Actions without the command line." },
    Step { name: "Mouse", standing: Built, does: "Move, click, hold and drag, to any pixel on any monitor." },
    Step { name: "Keyboard", standing: Partly, does: "Types any text, emoji included, and presses shortcuts. A person\u{2019}s typing rhythm is being built." },
    Step { name: "Vision", standing: Partly, does: "A model on your own PC finds what you describe, and an Action can click it. It can still be wrong." },
    Step { name: "Checking", standing: ToCome, does: "Did each Action do what was intended?" },
    Step { name: "Record and replay", standing: ToCome, does: "Keep the steps that worked, and run them again without AI." },
    Step { name: "Claude connection", standing: ToCome, does: "Claude uses all of the above. This is what makes plain English possible." },
];
