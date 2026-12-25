# Build

Rust and Rune, built to WebAssembly by `website/build.sh`, served as plain files from GitHub Pages. No server, no tracking, no other site's scripts. How to run it is in [`website/README.md`](../../website/README.md).

## Limits

| | Limit | Measured 2026-12-25 |
|---|---|---|
| Real frames a second, 1138 by 711 points at 2.25 scale, RTX 4060 laptop, 7.3 of 8 GB of graphics memory in use | 60 | 68 to 119, by section, over two runs |
| Download as GitHub Pages sends it (gzip) | 7 MB | about 6.1 MB |
| First visit, local, before the network | 10 s | 9 s, most of it the graphics driver making Rune's shaders |
| Later visits, local | 3 s | 2.1 s |
| Slip of pinned scenes while scrolling | 0 px | 0 px |

Count frames by `GPUQueue.submit`. `requestAnimationFrame` keeps running at full rate while the picture stutters.

The page draws at 1.5 pixels a point at most. If it gets under 48 frames a second for two seconds it draws a fifth fewer, down to 0.7.

`Needs test`: integrated graphics, a mid-range phone, Safari, Firefox.

## When things are missing

- **No WebGPU:** the static page, all of it readable, with a note at the top.
- **It won't load, or takes over 9 s:** a button on the loading screen shows the static page.
- **Reduced motion:** see [MOTION.md](MOTION.md).

## Before publishing

- [ ] `cargo test` in `website/`.
- [ ] No console errors at 1138 and 390 wide, with reduced motion, and without WebGPU.
- [ ] Moving the mouse, a tap and Esc each stop the rush. Every link in the header lands on its section.
- [ ] Focus can be seen, and Tab reaches every control.
- [ ] No email address or personal folder names in `dist/`.
- [ ] The author has seen it and said yes.
