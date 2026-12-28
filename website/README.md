# The GhostCrawler showcase page

One [Rune](https://github.com/anomalyco/rune) app that is also a web page. The app writes itself out as plain HTML, which shows at once and stays where WebGPU is missing. Then the live version takes over and draws it on the GPU, with the lamp, the metal and the ghost.

What it should look like and why is in [`docs/site`](../docs/site/BRIEF.md).

Every pointer on it moves by GhostCrawler's own path planner, ported to Rust in `src/path.rs`. A test checks the port against paths made by the Python.

## Look at it without a browser

From `website/public`, so that the pictures are found:

```sh
SITE_LIVE=1 SITE_W=1138 SITE_H=711 SITE_SCROLL=4.2 cargo run --manifest-path ../Cargo.toml -- --snap page.png --size 1138x711 --at 1.5
```

`SITE_SCROLL` is how far down the page to look, in screens. Without `SITE_LIVE` you get the static page.

`cargo test` checks the paths, that nothing sticks out at any width, that every demo plays to its end, that words can be read against what is behind them, and that the progress shown agrees with the main README. If that last one fails, correct `src/progress.rs`.

## Build it

You need Rust 1.99 or later with the `wasm32-unknown-unknown` target, the `wasm-bindgen` CLI at the version in `Cargo.lock`, and, for a smaller file, `wasm-opt` from binaryen.

```sh
website/build.sh          # for publishing, into website/dist
website/build.sh --dev    # quicker to build, and much larger
```

`dist` works on any static host that serves `.wasm` as `application/wasm`. Set `SITE_URL` to the page's address, which link previews need.

## Publish it

Merge to `main`. `.github/workflows/site.yml` tests, builds and publishes the page whenever something in `website/` changes, and leaves the old page up if a step fails. Pull requests are tested and built, not published. To go back to an earlier version, revert the pull request.

## Change it

| To change | Edit |
|---|---|
| How people can contact you | `src/contact.rs` |
| What is built and what is to come | `src/progress.rs` |
| A metal heading | `HEADINGS` in `tools/outlines.py`, then run it as it says at its top |
| The light, the chrome, the ghost | `src/shaders/`. `common.wgsl` is the room that all metal reflects |
| Where the ghost goes | `poses` in `src/sections.rs`, and `src/journey.rs` |
| The loading screen and eased scrolling | `index.html` |
| Colours, type and widths | `src/tokens.rs` |

`src/bench_data.rs` comes from `docs/assets/bench-run.json`, and the numbers in `src/see.rs` from `docs/assets/vision-answers.json`. Both are real recordings, so don't tidy them.

The fonts are Bricolage Grotesque and JetBrains Mono, under the SIL Open Font License in `public/fonts`.
