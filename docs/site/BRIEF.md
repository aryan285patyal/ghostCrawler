# Brief: the GhostCrawler site

**One night shift.** A chrome ghost is cast in molten metal while the page loads, then hovers in a black room lit only by the lamp you carry. It melts, pours into a button and turns it to chrome. It works, borrows your pointer, shows its real test results, and freezes the moment you move. Then you ask it for something, the way Claude will one day. Dawn comes up over what is built and how to get in touch.

- **For:** people who might want the app, and people who might want to build with its author or hire them. Both matter equally.
- **Believe:** software can use your computer like a person does, and you stay in charge of it.
- **Do:** press "Message me on LinkedIn".
- **Feeling:** a lamp-lit desk at night, with something friendly and strange on it.
- **Must never feel like:** a generic AI start-up, hacker malware, or a tech demo.

## What must stay true

The page never claims more than is built. The Claude connection, recording, and a vision model that decides what to do are all to come, and the page says so beside them. The Bench run and the vision answers are real recordings, the miss included. `website/src/progress.rs` must agree with the main README, and a test checks it.

No email address goes on the page or in the repo.

## What there is to work with

The app's window (`docs/assets/gui.gif`, `gui-actions.png`), a recorded Bench run (`bench-run.json`), a vision model's answers (`vision-answers.json`), and the app's path planner, ported to `website/src/path.rs`.

How it looks: [DESIGN.md](DESIGN.md). How it moves: [MOTION.md](MOTION.md). What happens: [STORYBOARD.md](STORYBOARD.md). What draws it: [KIT.md](KIT.md). Limits and checks: [BUILD.md](BUILD.md).
