# Kit: Rune

[Rune](https://github.com/anomalyco/rune), pinned at `fe9b5cfd5409a32d66958d3ecad4645197ae2c75`. The page is one Rune app in web document mode: the browser scrolls a see-through HTML copy of the page, and a canvas draws what is in view. The same app writes the static HTML that shows without WebGPU.

**Fit:** good. It gives real text for search and screen readers, and shaders on any element. It is young and its web document mode has gaps, listed below.

| Used | For |
|---|---|
| `ElementShader` with `live_vec2`, `live_vec4` | all the metal. Values change each frame without building the page again |
| `ElementShader::texture`, `Pixels::from_rgba` | the headings' depth maps |
| `El::live_offset` | what stays on the screen |
| `Cx::shader_status` | knowing when the loading screen can go |
| `Tx::live_only`, `Tx::wake_after` | frames without a rebuild |
| `El::inert` | drawing the ghost over everything without catching presses |
| `--html`, `--snap` | the static page, and looking at it without a browser |

| Left out | Why |
|---|---|
| `rune-fx` liquid metal | it reflects a fixed studio, so the lamp can't move in it |
| `rune-light` | rounded rectangles only |
| `sticky_top` | doesn't hold to the browser's own scrolling |
| `jspi` | with it, only Chrome 137 and later can load the page |

## Found out by trying

- **The canvas lags the scroll by a frame.** On a busy PC, pinned things slipped by up to 173 pixels in a test. So `ghostPage.hold` fixes the canvas to the screen and shifts it by the scroll position that the frame was drawn with. The same test then measured 0.
- `Cx::window_size()` is the whole page's height in this mode. The screen's comes from `ghostPage.height`.
- Before a shader is ready, Rune draws the element without it. The page's loading screen covers that.
- `on_layout` rectangles don't include `live_offset`. `Scene::place` adds it.

Needs test: Safari, Firefox, and a real phone.
