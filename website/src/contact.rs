//! Who can get in touch, and how.

use crate::REPO;
use crate::ui::Player;

/// Set this to show an "Email me" button. It is public once the page is.
pub const EMAIL: Option<&str> = None;

pub struct Who {
    pub name: &'static str,
    pub says: &'static str,
    title: &'static str,
    body: &'static str,
}

pub const WHO: [Who; 2] = [
    Who {
        name: "A collaborator",
        says: "Tell me what you\u{2019}d like to build, and which part you\u{2019}d enjoy. Mouse, vision, design, testing: there is room in all of it.",
        title: "Let's build something together",
        body: "Hi! I'd like to work with you on: ",
    },
    Who {
        name: "A recruiter",
        says: "Tell me about the team and the role. The code, the design decisions and the tests behind this page are all there to read first.",
        title: "An opportunity for you",
        body: "Hi! I'm hiring for: ",
    },
];

#[derive(Debug)]
pub struct Contact {
    pub player: Player,
    pub who: usize,
    /// Where the reader's pointer is over the section, from 0 to 1 each way.
    pub look: Option<[f32; 2]>,
}

impl Default for Contact {
    fn default() -> Self {
        Self { player: Player::at(0.6), who: 0, look: None }
    }
}

/// A new issue with its title and first line filled in.
pub fn issue_link(who: &Who) -> String {
    format!("{REPO}/issues/new?title={}&body={}", encoded(who.title), encoded(who.body))
}

fn encoded(s: &str) -> String {
    s.bytes().map(|b| if b.is_ascii_alphanumeric() { char::from(b).to_string() } else { format!("%{b:02X}") }).collect()
}
