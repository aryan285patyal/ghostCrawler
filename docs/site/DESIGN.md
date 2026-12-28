# Design

A desk at night. Liquid chrome is the only material that shines, fire the only light, and everything else stays dark and flat so that it can be read.

## Light

- One lamp, fire orange, 135 points above the desk. It follows the reader's pointer. Until there is one, and on a phone, it drifts.
- Its pool is tight: most of the screen is near-black.
- Everything metal reflects the same room: the lamp, a cool window that turns slowly, a dark horizon, and later the dawn. That room is `room()` in `website/src/shaders/common.wgsl`. Nothing metal has a light of its own.
- The light turns cold blue only when the reader stops the ghost.

## Metal

- **The ghost** is liquid chrome with hollow eyes: holes with a cut edge, dark inside. Never painted-on eyes.
- **Headings** are solid chrome. Faces swell and mirror like the ghost, sides run back towards a point below the page. Sides are one smooth surface with no visible layers. The first heading is 0.34 em deep, the others 0.24 em.
- **Things the ghost gets into** turn to chrome from where it went in, and hollow eyes open in them. Their letters come up white-hot behind the front and cool to silver.
- Body text, lists and controls are never metal.

## Colour

Values are in `website/src/tokens.rs`, which also tests their contrast.

| Name | Hex | For |
|---|---|---|
| NIGHT | `#05070d` | the desk |
| PANEL | `#0c101a` | smoked glass, 42% opaque where the lamp should show through |
| RAISED | `#1a2030` | quiet buttons, the made-up desktop |
| LINE | `#2c3448` | hairlines |
| INK | `#f1f2f8` | words |
| SOFT | `#b3bacb` | quieter words |
| TRAIL | `#ff9a52` | firelight: paths, what is chosen, what is happening |
| AMBER | `#ffc35c` | to come, or not finished |
| GREEN, RED | `#6fd6a0`, `#ff8b94` | passed or built, and missed |
| PAPER | `#d9dbe3` | made-up windows |

Dawn is painted by `room.wgsl` and never gets brighter than SOFT text can stand (4.5 to 1).

## Type

Bricolage Grotesque for words, JetBrains Mono for Actions and commands. Section headings are 82, 72, 58, 47 or 42 points, by width. Body is 17 on 27, small 15 on 22. Text is at most 560 points wide.

## Layout

1120 points of content, left-aligned, except the first screen. A demo has its controls beside it from 1000 points and below it under that. Breakpoints: 360, 390, 430, 560, 760, 1000, 1168.

## Turned down

- Night blue with a pale blue trail: the first version of this page. Pleasant, and like everything else.
- Black glass, and brushed steel: chrome shows the lamp better.
- A wide pool of light: it flattened the room.
- Flat eyes: they looked like stickers.
- Letters made of stacked slices: the slices showed.
- A bright section for the app's window: it broke the night.
