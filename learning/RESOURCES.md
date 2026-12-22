# GhostCrawler mouse control resources

## Knowledge

- [Python docs: `time.sleep` and `time.perf_counter`](https://docs.python.org/3/library/time.html#time.sleep)
  Why a sleep can overrun, and which clock to measure with. Use for: how timed Moves stay on time.
- [Microsoft: MOUSEINPUT structure](https://learn.microsoft.com/en-us/windows/win32/api/winuser/ns-winuser-mouseinput)
  The 0 to 65,535 scale, the whole-desktop flag, and how pointer speed affects relative motion. Use for: coordinate conversion.
- [Microsoft: SendInput function](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-sendinput)
  How input is injected and when Windows blocks it. Use for: failures involving programs run as administrator.
- [Microsoft: The Virtual Screen](https://learn.microsoft.com/en-us/windows/win32/gdi/the-virtual-screen)
  How several monitors share one coordinate system. Use for: negative coordinates.
- [Microsoft: High DPI desktop development](https://learn.microsoft.com/en-us/windows/win32/hidpi/high-dpi-desktop-application-development-on-windows)
  What display scaling does to programs. Use for: clicks landing in the wrong place at 125% or 150%.

## Wisdom (Communities)

- [Microsoft Q&A](https://learn.microsoft.com/en-us/answers/)
  Windows developers' questions, including SendInput ones. Use for: behaviour the docs do not explain.

## Gaps

- No community for desktop automation in Python has been vetted yet.
