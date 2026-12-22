# GhostCrawler

GhostCrawler takes plain-English instructions and carries them out on a Windows PC by seeing the screen and driving the real mouse and keyboard. It is being built one section at a time. So far it can read and move the mouse pointer.

## Install

You need Windows 10 (version 1703) or later and [uv](https://docs.astral.sh/uv/getting-started/installation/), which fetches the right Python for you. In a clone of this repository:

```powershell
uv sync
```

## Use

Print where the pointer is now, as `X Y`. Hover over something first to find the coordinates to use for it:

```powershell
uv run ghostcrawler mouse position
```

Put the pointer on a coordinate:

```powershell
uv run ghostcrawler mouse move 800 400
```

Coordinates are physical pixels, whatever the display scaling. `(0, 0)` is the top-left of the primary monitor, so monitors to its left or above have negative coordinates, such as `mouse move -100 200`. A point that is on no monitor is refused and the pointer stays where it is. A failed command prints the reason and exits with code 1.

The same Move from Python:

```python
from ghostcrawler import MoveAction, perform

result = perform(MoveAction(x=800, y=400))
print(result.ok, result.start, result.end, result.duration_s, result.error)
```

## Develop

```powershell
uv run pytest                  # any OS, uses a fake mouse
uv run pytest -m real_pointer  # Windows only, moves the real pointer on every monitor
uv run mypy
```
