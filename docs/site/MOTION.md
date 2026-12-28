# Motion

Heavy, liquid and unhurried. Metal never bounces.

| What | How |
|---|---|
| Lamp follows the pointer | eases at 7 a second, 14 while the ghost has it |
| Scrolling with a wheel | eased at 7.5 a second in `website/index.html`. Touch, keys, links and the scroll bar are the browser's own |
| The ghost follows the scroll | eased at 9 a second |
| The ghost hovers | 5% of its size, once in 5.7 s |
| Presses and small changes | spring, 0.3 s, bounce 0.15 (`QUICK`) |

An ease "at 7 a second" covers `1 - e^(-7t)` of what's left in `t` seconds.

## Signature: pouring and possession

1. **Melt.** The ghost softens to a bead about a third of its size.
2. **Pour.** The bead runs along one curve that swings to the side of the screen, with four drops behind it that merge into a tail. Drops are spaced by their size, so they never separate.
3. **Get in.** The bead drains into the thing it reaches. Chrome spreads from that spot behind a glowing edge, and the letters appear with it. On the first screen this takes about 0.65 of a screen of scrolling; on the desk, 1.5 s.
4. **Look out.** Two hollow eyes open, last.

Between sections all of it is worked out from the scroll position in `website/src/journey.rs`, so it runs backwards too.

## Rules

- What the reader does wins at once: a press ends the pointer-borrowing, and any movement ends the rush.
- Demos run only while they are on the screen.
- What stays put on the screen must not slip against what moves. See [BUILD.md](BUILD.md).

## Reduced motion

No pouring, no pinned scenes, no drifting lamp, no eased wheel, no hovering. The ghost fades from place to place, the button is already chrome, and demos wait to be played.
