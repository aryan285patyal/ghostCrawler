# The graphical interface is a PySide6 desktop window

GhostCrawler needs a graphical interface that can get out of the way of the Actions it runs, come back afterwards, and later draw over the screen. We build it in PySide6 (Qt), in Python, in the same process as `perform`, and install it only when asked for, so that the command line stays light.

## Considered Options

- **A local web page, like the Bench.** Easier to make look good and adds no large dependency, but needs JavaScript and a local server that can drive the mouse, which has to be kept safe from other web pages. A browser tab cannot minimise itself.
- **pywebview.** Controls its own window, but leaves both Python and JavaScript to maintain.

## Consequences

- The optional install is a large download, about 80 MB on Windows.
- Qt measures in scaled units, while every Action uses physical pixels. Positions must never be taken from Qt's own coordinates without converting them.
