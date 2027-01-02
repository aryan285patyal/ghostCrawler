<p align="center">
  <img src="docs/assets/hero.svg" width="100%" alt="GhostCrawler: an AI that will use your Windows PC the way you do, by looking and clicking. A small ghost follows a curved path to a Search button and clicks it.">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Windows-10%20%7C%2011-4a66d8" alt="Windows 10 and 11">
  <img src="https://img.shields.io/badge/Python-3.12-4a66d8" alt="Python 3.12">
  <a href="https://github.com/aryan285patyal/ghostCrawler/issues/9"><img src="https://img.shields.io/badge/status-in%20development-e0a526" alt="Status: in development"></a>
  <a href="https://github.com/aryan285patyal/ghostCrawler/issues?q=is%3Aissue+is%3Aclosed"><img src="https://img.shields.io/github/issues-closed/aryan285patyal/ghostCrawler?color=18794e" alt="Closed issues"></a>
</p>

<p align="center">
  <a href="#the-goal">The goal</a> ·
  <a href="#progress">Progress</a> ·
  <a href="#see-it-work">See it work</a> ·
  <a href="#try-it">Try it</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="docs/guide.md">Full guide</a>
</p>

GhostCrawler is being built to take an instruction in plain English and carry it out on a Windows PC, by seeing the screen and driving the real mouse and keyboard. **Today it is the hands and the start of the eyes:** it moves, clicks, types, takes screenshots, and can ask an AI model on your own PC where something is. It can't follow a plain-English instruction yet.

## The goal

> "Open Chrome in my ASU profile, open my Workday, and give me the latest 10 jobs listed there."

You say that once. Claude looks at the screen, works out the steps, carries them out, and hands back the ten jobs. The steps that worked are saved, so next time they replay with little or no AI. Claude is only called back when something on the screen has changed.

## Progress

```mermaid
flowchart LR
    A["Mouse"]:::done --> B["Keyboard"]:::done --> C["Vision"]:::doing --> D["Checking"]:::todo --> E["Record and<br/>replay"]:::todo --> F["Claude<br/>connection"]:::todo
    G["Window (GUI)"]:::done
    classDef done fill:#18794e,stroke:#18794e,color:#fff
    classDef doing fill:#e0a526,stroke:#e0a526,color:#1b2330
    classDef todo fill:#5d6878,stroke:#5d6878,color:#fff
```

<p align="center">🟢 built &nbsp;&nbsp; 🟡 partly built &nbsp;&nbsp; ⚪ not started</p>

### Works now

| Feature | What it does |
|---|---|
| **Move** | To any pixel on any monitor, over a time you choose, along a slightly curved and uneven path |
| **Click and hold** | Left or right, in place, at a point, or held down for a whole Move to drag |
| **Type** | Any text, emoji included, at a chosen speed with uneven gaps and corrected typos. Use `--typos 0` for passwords and boxes that react to every key. Stops if another window comes to the front |
| **Keys and shortcuts** | Press a key or a shortcut such as Ctrl+S, once or several times. Esc is kept for stopping GhostCrawler |
| **Take back control** | Press Esc or move the mouse, and everything stops and lets go |
| **Work in one App** | Opens an App, or goes to a window that is already there, keeps to that window, and closes it |
| **Action files** | List several Actions in YAML or JSON, and run them in order |
| **Window** | Build, run and save lists of Actions without the command line |
| **Screenshot** | Any monitor, at full resolution |
| **Find things** | A vision model finds what you describe. It can still be wrong. Find saves images, numbered marks and a record under `%LOCALAPPDATA%\ghostcrawler\sightings`. These can contain private screenshots and window titles. Use `--no-save` to skip this |
| **Chrome buttons, links and fields** | In a separate Chrome, without AI: finds a button or link by its name, and can click it from an Action file. Also lists buttons, links and form fields, leaving out what is typed in them; from Python, one can be clicked by its ID. Keep one tab, with that window in front. It does not scroll, and can't read some pages with embedded frames. While it is open, other programs on the PC can control it. [How to use it](docs/guide.md#find-a-button-or-link-in-chrome) |
| **Use another computer's graphics card** | The vision model can run on another computer of yours. GhostCrawler reaches it through SSH, and only the image and the question go there |
| **Compare models** | See which vision model finds the most in screenshots you marked yourself |
| **Bench** | A test page that checks that Moves, clicks, typing and key presses really did what was asked |

With a vision model set up, save what it finds to an Action file and inspect it before running it.

```powershell
uv run ghostcrawler find "the Search button" "the Sign in link" --as click --output found.yaml
uv run ghostcrawler run found.yaml
```

The file uses fixed desktop pixels. Run `find` again if a window moves before you run the file.

### Being built

- **Vision:** [measure and correct](https://github.com/aryan285patyal/ghostCrawler/issues/19) how far off a model's answers are.

### Still to come

- **Checking** that each Action did what was intended.
- **Record and replay** of steps that worked.
- **Claude connection:** an MCP server through which Claude uses all of the above. This is what makes plain-English instructions possible.

The [Roadmap](https://github.com/aryan285patyal/ghostCrawler/issues/9) has the full list, in build order.

## See it work

### It moves like a hand, not a teleport

The same Move four ways, in real time. The dots are equal steps of time, so they bunch up where the pointer is slow. All of them land on the exact pixel.

<img src="docs/assets/moves.gif" width="100%" alt="Four pointers cross the screen together: one straight at constant speed, one that speeds up and slows down, one that also curves and wanders, and one that traces a circle on the way.">

### Build a list and run it, without code

Add Actions, fill in only what you care about, and press **Run all**. Fields left blank show in grey what will be used.

<img src="docs/assets/gui.gif" width="100%" alt="The GhostCrawler window. A click, a typed text and a Move are added to a list, then run, and each is marked as done with the time it took.">

<details>
<summary><b>Tune the movement by eye</b></summary>
<br>

The Settings view draws five sample paths, which change as you edit.

<img src="docs/assets/gui-settings.png" width="100%" alt="The Settings view: mouse and keyboard settings on the left, five sample paths on the right.">

</details>

### It keeps to one window

Say which App to work in, and GhostCrawler opens it, brings it back to the front before each Action, and closes it at the end:

```yaml
actions:
  - {type: open, app: Notepad, size: {width: 1200, height: 800}}
  - {type: click, from: window, x: 600, y: 400}
  - {type: type, text: "Milk, eggs"}
  - {type: close}
```

`from: window` measures the point from the window, so it still fits after the window has moved. If something else is in the way, nothing is pressed. Closing never throws away your work: here Notepad may ask whether to save, and that question is left for you. See [the guide](docs/guide.md#work-in-one-app).

### It proves what it did

`ghostcrawler bench` opens a web page and works on it, while the page records what really arrived. This is a replay of a recorded run on a real PC, with the pauses shortened. The Bench has since gained checks for typing.

<img src="docs/assets/bench.gif" width="100%" alt="A replay of a Bench run. The pointer moves between boxes, clicks and holds, and all ten checks pass.">

### It is learning to see

Four questions about the window above, asked once each of `qwen3.5:9b` running on the PC itself. Three answers were right. The fourth landed one row too high, on **Duplicate** instead of **Run all**.

<img src="docs/assets/vision.png" width="100%" alt="The GhostCrawler window with four marked answers: Settings, Save as and Pick were hit, and Run all was missed by one row.">

That miss is why finding, measuring and checking come before anything clicks by itself.

## Try it

You need Windows 10 (version 1703) or later, [Git](https://git-scm.com/downloads) and [uv](https://docs.astral.sh/uv/getting-started/installation/), which fetches the right Python for you.

```powershell
git clone https://github.com/aryan285patyal/ghostCrawler.git
cd ghostCrawler
uv sync --extra gui
```

Watch the pointer trace a circle on its way across the screen:

```powershell
uv run ghostcrawler mouse move 800 400 --figure circle --duration 3
```

Then open the window, or let it test itself:

```powershell
uv run ghostcrawler gui
uv run ghostcrawler bench
```

> [!IMPORTANT]
> This drives your real mouse and keyboard. **Press Esc or move the mouse to stop it** at any time.

The [guide](docs/guide.md) covers every command and option, and [setting up a vision model](docs/guide.md#ask-a-model-where-something-is).

## How it works

Everything goes through one door. Whatever asks for an **Action**, it is checked the same way, carried out by the same function, and gives back a result.

```mermaid
flowchart LR
    CLI["Command line"] --> P
    GUI["Window"] --> P
    File["Action file"] --> P
    Py["Python"] --> P
    AI["Claude and<br/>saved steps"] -. later .-> P
    P["perform(action)"] --> M["Mouse"] --> W["Windows input"]
    P --> K["Keyboard"] --> W
    P --> R["ActionResult"]
```

So an Action file, for example, is just a list of the same Actions:

```yaml
actions:
  - {type: click, x: 800, y: 400}
  - {type: type, text: "Hello"}
  - {type: move, x: 1200, y: 300, duration_s: 1.5}
```

and from Python it is one call:

```python
from ghostcrawler import MoveAction, perform

result = perform(MoveAction(x=800, y=400, duration_s=1.5))
```

- **Real input.** It uses the same Windows input system as a physical mouse and keyboard, so programs need no plug-in or special support. Programs running as administrator ignore it unless GhostCrawler does too.
- **Private by default.** The vision model runs on your PC, and a remote one is refused unless you allow it. Typed text never appears in results or errors.
- **Safe to test.** Path planning is separate from Windows, and there is a fake mouse, keyboard and screen, so most tests touch nothing real.

## Learn more

| Page | What is in it |
|---|---|
| [Guide](docs/guide.md) | Every command, option and setting |
| [Vocabulary](CONTEXT.md) | What Action, Move, Sighting, Procedure and the rest mean here |
| [Roadmap](https://github.com/aryan285patyal/ghostCrawler/issues/9) | What is next, and what is still undecided |
| [Development](docs/guide.md#develop) | How to run the tests |
