# The GhostCrawler showcase page

One [Rune](https://github.com/anomalyco/rune) app that is also a web page. The app writes itself out as plain HTML, which shows at once and stays where WebGPU is missing. Then the live version takes over and draws the same page on the GPU.

Every pointer on it moves by GhostCrawler's own path planner, ported to Rust in `src/path.rs`. A test checks the port against paths made by the Python.

## Look at it without a browser

From `website/public`, so that the pictures are found:

```sh
cargo run --manifest-path ../Cargo.toml -- --snap page.png --size 1280x900 --at 1 --settle
cargo run --manifest-path ../Cargo.toml -- --strip motion.png --size 1280x900 --scale 0.5 --frames 600 --every 50 --cols 4
```

`cargo test` checks the paths, that nothing sticks out at any width, that every demo plays to its end, and that the progress shown agrees with the main README. If that last one fails, correct `src/progress.rs`.

## Build it

You need Rust 1.99 or later with the `wasm32-unknown-unknown` target, the `wasm-bindgen` CLI at the version in `Cargo.lock`, and, for a smaller file, `wasm-opt` from binaryen.

```sh
website/build.sh          # for publishing, into website/dist
website/build.sh --dev    # quicker to build, and much larger
```

`dist` works on any static host that serves `.wasm` as `application/wasm`. Set `SITE_URL` to the page's address, which link previews need.

## Change it

| To change | Edit |
|---|---|
| How people can contact you | `src/contact.rs`. Set `EMAIL` to show an "Email me" button |
| What is built and what is to come | `src/progress.rs` |
| The download buttons | `soon_button` in `src/ui.rs` and `soon_note` in `src/sections.rs` |
| Colours, type and widths | `src/tokens.rs` |

`src/bench_data.rs` comes from `docs/assets/bench-run.json`, and the numbers in `src/see.rs` from `docs/assets/vision-answers.json`. Both are real recordings, so don't tidy them.

The fonts are Bricolage Grotesque and JetBrains Mono, under the SIL Open Font License in `public/fonts`.
