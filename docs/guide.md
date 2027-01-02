# GhostCrawler guide

How to use everything that works today. For what GhostCrawler is and where it is going, see the [README](../README.md).

## Install

You need Windows 10 (version 1703) or later and [uv](https://docs.astral.sh/uv/getting-started/installation/), which fetches the right Python for you. In a clone of this repository:

```powershell
uv sync
```

To use it in a [window](#use-the-window) as well as from the terminal, add the GUI, which is a download of about 80 MB:

```powershell
uv sync --extra gui
```

## Use

Take the mouse back at any time while a command is using it or the keyboard:

- **Press Esc,** whichever window is in front.
- **Move the mouse yourself,** by more than a small knock.

Either one stops it at once, releases any button it was holding, and ends a whole Action file, not just the current Action. The command says what stopped it, and its exit code is 3. If the program in front runs as administrator, Windows may hide Esc, so move the mouse instead.

Moving the mouse only counts once the command has started to use it, so you can still move it during a `--wait-before`. In an Action file that is only before the first Action, but Esc always works. From Python, a Stop raises `MouseStopped`.

Print where the pointer is now, as `X Y`. Hover over something first to find the coordinates to use for it:

```powershell
uv run ghostcrawler mouse position
```

Move the pointer to a coordinate, along a slightly curved, slightly wandering path:

```powershell
uv run ghostcrawler mouse move 800 400
```

A Move takes 0.5 seconds unless you say otherwise. You can [save](#save-your-settings) another value for this and the other defaults below. `--duration 0` goes straight there:

```powershell
uv run ghostcrawler mouse move 800 400 --duration 1.5
```

The pointer speeds up from rest and slows down into the target, as a hand does. `--speed constant` keeps one speed throughout. Either way the Move takes the same time.

Each Move follows a Curve that bows gently to one side, and Jitter makes it wander a little to either side of that Curve. Neither changes where the Move ends or how long it takes:

| Option | Meaning | Default |
|---|---|---|
| `--curve` | how far the path typically bows to one side, as a fraction of its length; 0 turns it off | 0.03 |
| `--jitter` | how far the path typically wanders, in pixels; 0 turns it off | 2 |
| `--jitter-spacing` | distance between random offsets, in pixels; larger is a gentler wander, smaller is shakier | 40 |
| `--seed` | any whole number from 0 up; the same one repeats the same path | different every time |

To tune these by eye, save a picture of five sample paths, with a mark at every 5% of the time: the further apart the marks, the faster the pointer. The pointer doesn't move, and the picture is `preview.png` unless you choose another with `--output`. It doesn't know where your screen ends, so near an edge it can show wander that a real Move would keep on the screen, or a Figure on the side with no room:

```powershell
uv run ghostcrawler mouse preview 200 200 1200 600 --jitter 5 --jitter-spacing 80
```

A Move can trace a Figure part-way, then carry on to the target:

```powershell
uv run ghostcrawler mouse move 1200 500 --figure circle --duration 3
```

| Option | Meaning | Default |
|---|---|---|
| `--figure` | `circle`, `triangle`, `none`, or `random` for a different one each time | none |
| `--figure-size` | how wide it is, in pixels | 100 |
| `--figure-at` | how far along to trace it, from 0 to 1 | random, 0.2 to 0.8 |

The Move still takes the same time, so the pointer moves faster to fit the Figure in. Give it a second or more to look right: a very quick Move cuts corners, and `--duration 0` skips the Figure. If there is no room for the Figure on one side of the path, it goes on the other. If there is none on either, a random place moves to where there is room, and otherwise the Move is refused and the pointer stays where it is. `mouse preview` shows Figures too, and with `--hold left` a drawing app draws them.

Click where the pointer is, or move somewhere and click there:

```powershell
uv run ghostcrawler mouse click
uv run ghostcrawler mouse click 800 400 --button right
```

`mouse click X Y` takes the same options as `mouse move`, and clicks only once the pointer has arrived. The button is `left` unless you choose `right`. `left` always means the main button, even if you have swapped them in Windows settings. The button stays down for 0.08 seconds, which `--click-hold` changes. From Python, use `ClickAction`.

Keep a button pressed for a time, or for a whole Move to drag something or select text:

```powershell
uv run ghostcrawler mouse hold --button left --for 2
uv run ghostcrawler mouse move 800 400 --hold left
```

The button is released when the time is up or the pointer has arrived, and also after an error, Esc, Ctrl+C, Ctrl+Break or closing the terminal. Only ending the program from Task Manager can leave it pressed; clicking that button yourself releases it. From Python, use `HoldAction` and `MoveAction(hold=...)`, or `press` and `release` on their own.

`mouse move`, `mouse click` and `mouse hold` can also wait, for example to give you time to switch windows:

```powershell
uv run ghostcrawler mouse move 800 400 --wait-before 2 --wait-after 1
```

Waiting never lengthens the Move, Click or Hold itself, and nothing is pressed meanwhile.

Windows blocks simulated input to programs running as administrator and doesn't report it: the command says it clicked, but nothing happens in that program. To control such a program, run the terminal as administrator too.

Carry out several Actions in order from a file:

```powershell
uv run ghostcrawler run examples/moves.yaml
```

```yaml
actions:
  - type: move
    x: 800
    y: 400
    duration_s: 1.5
  - type: click
    button: right
  - type: hold
    hold_s: 2
```

Each Action has a `type` and its own fields, and any that are left out use your saved settings, or the defaults:

- `move` needs `x` and `y`. It can `hold` a button, `left` or `right`.
- `click` can have `x` and `y`, `button` and `click_hold_s`.
- `hold` needs `hold_s`, and can have `button`.
- `type` needs `text`, and can have `words_per_minute`, `gap_variation`, `typos` and `seed`.
- `open`, `switch` and `close` say [which App to work in](#work-in-one-app).
- `move` and `click` can also have `duration_s`, `speed`, `curve_std`, `jitter_std_px`, `jitter_spacing_px`, `figure`, `figure_size_px`, `figure_at` and `seed`.
- All of them can have `wait_before_s` and `wait_after_s`. A wait after one Action and a wait before the next add together.

The whole file is checked before anything moves, and every mistake is listed with its Action's number and field. Only whether a Figure fits is left until its Move, because that depends on where the pointer is. If an Action fails while running, the ones after it are not carried out and the command exits with a non-zero code. `--check` only looks for mistakes. The file can also be JSON, `run -` reads it from another program, and `--json` prints each result as a line of JSON. From Python, use `for result in perform_all(actions):`, which carries out each Action as the loop reaches it.

Coordinates are physical pixels, whatever the display scaling. `(0, 0)` is the top-left of the primary monitor, so monitors to its left or above have negative coordinates, such as `mouse move -100 200`. A point that is on no monitor is refused and the pointer stays where it is. A failed command prints the reason and exits with a non-zero code.

The same Move from Python:

```python
from ghostcrawler import MoveAction, perform

result = perform(MoveAction(x=800, y=400, duration_s=1.5))
print(result.ok, result.start, result.end, result.duration_s, result.error)
```

Leave out `duration_s` to use the default. The speed is `speed`, the Curve is `curve_std`, and the Jitter options are `jitter_std_px`, `jitter_spacing_px` and `seed`. Figures use `figure`, `figure_size_px` and `figure_at`. To change the defaults, including how often the pointer is updated, pass `settings=MouseSettings(duration_s=1, sample_rate_hz=60)` to `perform`.

### Work in one App

An Open or a Switch says which window the Actions after it are meant for. That window is brought back to the front before each of them, and a Close ends it:

```yaml
actions:
  - {type: open, app: Google Chrome, profile: Work, with: "https://example.com/form", size: maximised}
  - {type: click, from: window, x: 640, y: 400}
  - {type: type, text: "Hello"}
  - {type: close}
```

- **`open`** starts an App in a new window and waits until it can be used.
- **`switch`** goes to a window that is already there. If the App has several, `title` chooses one by any part of its title.
- **`close`** asks the window to close, as its X button does. It has no fields of its own.

An App is called by its name in the Start menu, and capitals do not matter. This lists the names, or only those with some text in them:

```powershell
uv run ghostcrawler app list
uv run ghostcrawler app list note
```

If several Apps have the same name, give the location that the message shows instead.

These fields can be left out:

| Field | For | Meaning |
|---|---|---|
| `size` | `open`, `switch` | `maximised`, or a `width` and `height` in physical pixels, measured as you see the window. It is moved if a part of it would be off the screen. Without it, the window stays as it is |
| `title` | `switch` | part of the title, to choose between several windows |
| `profile` | `open` | for Chrome and Edge: a profile, by the name that the browser shows |
| `with` | `open` | one thing to open in the App: an `http` or `https` address, or the full path of a file |
| `timeout_s` | `open` | how long to wait for the window. The default is 30 seconds, which the setting `apps.open_timeout_s` changes |
| `from` | `move`, `click` | `window` measures `x` and `y` from the top-left corner of the window instead of the primary monitor |

**What keeps it in the right place:**

- **Nothing is pressed outside the window.** Its own dialogs and menus count as part of it. Another App in the way does not, and neither does another window of the same App. The Action then fails, says what was there, and the run stops.
- **The whole list is checked first.** An unknown App or profile, a file that is not there, or a Click straight after a Close is refused before anything starts.
- **Without an Open or Switch,** Actions go to whatever is there, as before.

**Good to know:**

- **An App that allows only one window** gives the one it has, and the result says so. If no new window comes within a few seconds, the one that the App brings to the front is used.
- **A Close never forces anything.** If the App asks something, such as whether to save, it stays open with its question and the Action fails after 5 seconds. You can answer with the keyboard meanwhile. Moving the mouse stops the run, as always.
- **Apps stay open** when a run ends without a Close, also after a Stop.
- **A size has to be reached exactly.** If the App does not allow it, the Action fails and says what size the window has.
- **Apps that run as administrator** are refused, unless GhostCrawler does too. If Windows asks for permission to start one, that is left for you.
- **An address can have a sign-in code in it.** Messages and lists only show its site, and only the name of a file. In an Action file it is plain text, as text to type is.
- **Not every App can be given something to open.** Only browsers get an address. Files on another computer, such as `\\server\list.txt`, are refused, but those on a drive with a letter work.

The same from the terminal, for one window at a time. `close` finds a window as `switch` does, and closes it:

```powershell
uv run ghostcrawler app open "Google Chrome" --profile Work --with "https://example.com/form"
uv run ghostcrawler app switch Notepad --title shopping --size 1280x800
uv run ghostcrawler app close Notepad --title shopping
```

From Python, use `OpenAction`, `SwitchAction` and `CloseAction` in one `perform_all`, because the window is forgotten after it. Python has its own meaning for two of the words, so there they are `with_` and `from_`:

```python
from ghostcrawler import ClickAction, CloseAction, OpenAction, perform_all

actions = [
    OpenAction(app="Google Chrome", profile="Work", with_="https://example.com/form"),
    ClickAction(from_="window", x=640, y=400),
    CloseAction(),
]
for result in perform_all(actions):
    print(result.ok, result.note, result.error)
```

### Use the window

```powershell
uv run ghostcrawler gui
```

The list on the left of the window that opens switches between four Views:

- **Actions:** build a list of Actions with a form, open and save it as an Action file, and run it.
- **Settings:** change your [saved settings](#save-your-settings), beside a live picture of the paths they give.
- **Screenshot:** take a screenshot of a monitor, look at it, and save it if you want to keep it.
- **Bench:** run the [Bench](#confirm-that-it-works) and see which checks passed.

To build a list, press **Add** and fill in the form. For an Open or Switch, type part of the App's name, or press Down to see them all. A name that is not on this PC is marked, but you can still save it for another one. A field that you leave blank shows in grey what will be used instead. **Pick...** hides the window, takes a screenshot, and lets you click the point you want on it. Zoom in first for an exact pixel.

Below an Open or Switch, the point you pick counts from that App's window, which has to be open already and is outlined on the screenshot. The Action then still works after the window has moved. If there is no such window, or several fit, you are told why and can pick a point on the desktop instead. **From** shows which of the two a point counts from. Changing it keeps the numbers.

**Run all** and **Run selected** minimise the window and count down, 3 seconds unless you change it, so that you can bring the right window to the front. That is not needed for a list that starts with an Open or Switch. Its Apps are checked first, which takes about a second. The window comes back when the run ends, and shows how each Action went.

- **While the Apps are checked and during the countdown,** Esc cancels the run. You can still move the mouse.
- **During the run,** Esc or moving the mouse yourself stops it, as from the terminal. There is no Stop button, because reaching for it would already stop the run.
- **Closing the window** during a run stops it first, and releases any button it was holding.

Three things to know about saving an Action file:

- **Comments are dropped.** You are asked first if the file you save over has any.
- **JSON files can be opened, but are saved as YAML,** under a new name. The JSON file stays as it was.
- **Text to type is saved as plain text,** so anyone who can open the file can read a password in it. The list of Actions shows only how many characters there are, and **Hide** also hides the text in the form.

| Keys | What they do |
|---|---|
| Ctrl+N, Ctrl+O | start a new list, or open an Action file |
| Ctrl+S, Ctrl+Shift+S | save, or save under another name |
| Delete | remove the selected Action, while you are in the list |
| Alt+Up, Alt+Down | move the selected Action, while you are in the list |
| Ctrl+Tab | enter a tab in the text to type; Tab alone goes to the next field |
| Ctrl and the mouse wheel | zoom a screenshot |

### Type text

Type into the window that is in front. That is usually the terminal you run it from, so give yourself time to click where the text should go:

```powershell
uv run ghostcrawler keyboard type "Hello, José 🙂" --wait-before 3
```

- **Any text works,** whatever your keyboard layout. A new line presses Enter and a tab presses Tab.
- **`--speed`** is in words per minute, from the first character to the last, counting five characters as a word. The default is 80.
- **`--variation`** controls how uneven the gaps are, from 0 for steady typing to 1. The default is 0.35. The pauses after words, sentences and new lines count toward the overall speed. Save this as `keyboard.gap_variation`. For identical gaps throughout, use `--variation 0 --typos 0`. A correction includes its own pause before Backspace.
- **`--typos`** sets the expected number of mistakes per 100 QWERTY letters, from 0 to 100. The default is 1. A neighbouring letter is erased with Backspace and corrected before Enter, Tab or the end. Use `--typos 0` for passwords and boxes that react to every key. Save the rate as `keyboard.typos`.
- **`--seed`** repeats the timing and mistakes for the same text and settings.
- **Another window coming to the front stops it,** so that the text does not go to the wrong place. If it appears at the very moment of a key press, that one character can still reach it.
- **Your own typing does not stop it.** Letters you press meanwhile end up among its own. Only Esc and moving the mouse stop it.
- **A text that starts with a dash** needs `--` just before it, after any options.
- **Windows running as administrator ignore it,** and GhostCrawler cannot tell that they did.

The [typing study by Dhakal and colleagues](https://userinterfaces.aalto.fi/136Mkeystrokes/resources/chi-18-analysis.pdf#page=5) shows a long tail of slower key intervals. GhostCrawler models this with a lognormal distribution and scales the gaps to the requested duration.

What was typed never appears in results or errors, only how many characters. The command itself stays in your terminal's history though, so pipe in anything private instead. The first line here keeps accents intact in older versions of PowerShell:

```powershell
$OutputEncoding = [System.Text.UTF8Encoding]::new()
Get-Content secret.txt -Raw -Encoding utf8 | uv run ghostcrawler keyboard type - --typos 0 --wait-before 3
```

### Press keys and shortcuts

```powershell
uv run ghostcrawler keyboard press ctrl+s --wait-before 3
uv run ghostcrawler keyboard press tab --times 3 --wait-before 3
```

Join key names with `+`. Use `plus` for the plus key, as in `ctrl+plus`. Key names are case insensitive. Modifiers go first and release in reverse order. Esc is reserved for stopping GhostCrawler.

In an Action file, use `type: press` and `keys`. Set `times` to repeat the whole shortcut. Add a wait before typing if the shortcut opens another window.

```yaml
actions:
  - type: press
    keys: win+r
  - type: type
    wait_before_s: 0.5
    text: notepad
```

From Python, use `perform(PressAction(keys="ctrl+s"))`. Press and Type both use the saved keyboard wait settings.

In an Action file, click the box and then type into it:

```yaml
actions:
  - {type: click, x: 800, y: 400}
  - {type: type, text: "Hello"}
```

Keep the quotes, because YAML gives some characters a meaning of their own. If a click opens something slowly, add `wait_before_s` to the typing, which goes to whichever window is in front when it starts.

### Save your settings

Keep the values you prefer, instead of typing them each time:

```powershell
uv run ghostcrawler settings set mouse.duration_s 0.8
uv run ghostcrawler settings show
uv run ghostcrawler settings reset
```

`show` lists every setting, whether it is saved or a default, and where the file is: `%APPDATA%\ghostcrawler\settings.toml` on Windows. Saved settings apply to every `mouse`, `keyboard` and `app` command and to Action files, in every copy of GhostCrawler you run. An option such as `--duration`, or a field in an Action file, still beats the saved value for that run only. `reset` forgets everything that was saved. The Bench always uses the defaults. From Python, pass `settings=load_settings()` to `perform` or `perform_all` to use them, `keyboard_settings=load_keyboard_settings()` for typing, and `apps_settings=load_apps_settings()` for Apps.

### Take a screenshot

Save a picture of one whole monitor, with one pixel for each physical pixel of the screen:

```powershell
uv run ghostcrawler screen capture
uv run ghostcrawler screen capture --monitor 2 --output left.png
```

Monitor 1 is the primary one, and the others follow from left to right. These can differ from the numbers in Windows settings; asking for a monitor that doesn't exist lists them. The picture is a PNG named `screenshot.png` unless you choose another file with `--output`, and it replaces any file already there. Screenshots can show private things, so be careful where you save and share them.

From Python, `capture` also gives the `Area` of the desktop that the image covers, so a position in the image can be turned into one for the mouse:

```python
from ghostcrawler import MoveAction, capture, perform

screenshot = capture(monitor=2)
x, y = 120, 45  # a pixel of screenshot.image
perform(MoveAction(x=screenshot.area.left + x, y=screenshot.area.top + y))
```

### Find things on the screen

Describe what to find, and get its position in desktop pixels, as the mouse uses them. This needs a model on your PC, as set up in the next section. Nothing is moved or clicked:

```powershell
uv run ghostcrawler find "the Search button" "the Sign in link"
uv run ghostcrawler find "the Search button" --monitor 2
```

It takes one screenshot and looks for everything in it. For each answer, the model is then asked up to four short questions about close-ups, such as whether a yellow dot at the position is really on the thing. Three of them must be answered yes. An answer it does not confirm counts as not found, so it is more likely to miss something than to point at the wrong thing. It can still be wrong.

Things that were not found are named, with what the model said, and the exit code is then 1.

| Option | Meaning | Default |
|---|---|---|
| `--monitor` | which monitor to look at | 1, the primary one |
| `--image` | look in an image file instead. Positions are then in pixels of the image, unless `--monitor` says which whole monitor it shows | |
| `--full-size` | send the model the whole image instead of half the size, which is slower | off |
| `--no-check` | skip the extra questions, which is faster but lets mistakes through | off |
| `--json` | print everything, for programs: also the time, the window at each position and the model's own answer | off |
| `--no-save` | skip saving the Find record and images | off |
| `--output FILE` | write an Action file when every description is found | off |
| `--as move\|click` | choose the type of Action saved by `--output` | `move` |

Each Action has its description in a comment. Read and edit the file before running it. The coordinates are fixed, so run `find` again if a window moves. If anything is missing, `find` leaves the output file alone. When using `--image` with `--output`, pass `--monitor` to identify the whole monitor the image shows.

In Python, call `find(...).to_actions()` for Moves or `find(...).to_actions("click")` for Clicks. Pass the list to `perform_all` when you are ready to act. `to_actions` raises `FindError` for a missing Sighting or an image without desktop coordinates.

Each Find request that gets a result saves `image.png`, `marked.png` and `request.json` in a new
folder under `%LOCALAPPDATA%\ghostcrawler\sightings` on Windows. On other systems, image-file
requests use `$XDG_DATA_HOME/ghostcrawler/sightings` or `~/.local/share/ghostcrawler/sightings`.
The path is printed to stderr so `--json` remains readable on stdout. Reports include missing
descriptions. These files can contain private screenshots and window titles. They stay on this
computer and are kept until you remove them. This is separate from choosing a remote model with
`--allow-remote`.

Load `request.json` in Python with `ghostcrawler.find_record.FindRecord.model_validate_json`.

The options for choosing the model are the same as in the next section, from `--model` to `--allow-remote`.

From Python, `find` returns the same as validated data:

```python
from ghostcrawler import find

result = find(["the Search button", "the Sign in link"])
for sighting in result.sightings:
    print(sighting.description, sighting.desktop_position)
for missing in result.not_found:
    print(missing.description, missing.reason)
```

#### Click what you describe

In an Action file, a Move or a Click can say what to `find` instead of `x` and `y`:

```yaml
actions:
  - {type: click, find: "the Search button"}
  - {type: type, text: "red shoes"}
  - {type: click, find: "the first result", monitor: 2, wait_before_s: 3}
```

Each thing is looked for just before its own Action, after any wait before it, so it is found even if a window has moved or an earlier click opened a new page. Give a page time to load with `wait_before_s`. `monitor` says which monitor to look at, and is the primary one if you leave it out.

> **Nobody sees the position before it is clicked.** The extra questions are always asked here, and three must be answered yes, but the model can still be wrong. Don't use this where a wrong click could do harm, such as next to a button that buys or deletes something.

- If something is not found, that Action fails and the run stops there. The Actions before it have already been carried out.
- Esc or moving the mouse stops it while it is still looking. On a laptop RTX 4060, looking takes about 7 seconds for each Action.
- `run --check` lists what will be looked for, without looking.
- `run` has the same options for choosing the model as `find`, such as `--model`.
- Keep the terminal and the Action file off the monitor it looks at. The model can take the words "the Search button" there for the button itself.

From Python, use `perform(ClickAction(find="the Search button"))`. To use another model, add `finder=target_finder(ModelSettings(...))`.

### Find a button or link in Chrome

On Windows, install the optional browser extra and start a dedicated Chrome window.

```powershell
uv sync --extra browser
uv run ghostcrawler browser open https://example.com/
uv run ghostcrawler browser find "the More information link"
```

Use `uv sync --extra browser --extra gui` to keep the GUI too. Chrome uses
`%LOCALAPPDATA%\ghostcrawler\chrome` for this separate profile. Chrome requires a
non-default profile for remote debugging, and this keeps your regular browser separate.
Sign in yourself if needed. Keep one tab open and the dedicated Chrome window in front.

**Close this Chrome when you finish.** Chrome chooses a free port on `127.0.0.1`
at startup and closes it when the browser exits. Any program on this PC can use
that port to control this browser, including signed-in sites. GhostCrawler uses
the connection to read control names and positions. It does not ask for cookies,
passwords or password-field contents.

For an Action file, use `uv run ghostcrawler run actions.yaml --chrome` and name
the button or link by its accessible name. For example, use
`{type: click, find: "the Search button"}`. In Python, pass
`finder=chrome_finder()` from `ghostcrawler.chrome` to `perform` or `perform_all`.
Use `monitor: 2` for a control on the second monitor. The Finder checks the point
again when the pointer arrives. A changed position, ambiguous name, hidden or covered
control, or a point beyond the viewport stops the Action. GhostCrawler does not scroll
or fall back to a model. A frame that Chrome cannot expose to the page reader also
stops the lookup. Esc still stops a run. Clicks and typing use the real mouse and keyboard.

### List Chrome controls

With the dedicated Chrome window in front, run:

```powershell
uv run ghostcrawler browser list
uv run ghostcrawler browser list --json --limit 50
```

The listing includes the page title, address without credentials, query or fragment,
and the time of the reading. Each control has an ID, role, accessible name, context,
state and its visible bounds in physical desktop pixels. Hidden controls are skipped.
Off-screen controls have no area. The list includes frames and open shadow roots
that Chrome can inspect. Checkboxes and selections include their state. Text entered
in form fields is excluded. The default limit is 100, with a maximum of 500.
The output reports the number of controls omitted by the limit.

Use the live Python listing to resolve an ID. The JSON output is for inspection.

```python
from ghostcrawler import ClickAction, list_elements, perform

listing = list_elements()
button = next(item for item in listing.elements if item.name == "Search" and item.role == "button")
result = perform(ClickAction(find=button.id), finder=listing.finder())
```

IDs belong to one listing. `listing.position(id)` reads the page again and refuses
an ID if the document or control changed. The Finder also checks the position at
arrival, before the click. List the page again after navigation or a reload.

### Ask a model where something is

An AI model that can see images finds things from a plain-English description. It runs on your own PC, so your screenshots stay there. Ollama also offers models that run on its own servers, with names ending in `cloud`; those are refused unless you add `--allow-remote`. With [Ollama](https://ollama.com/download) installed:

1. Download a model. This one takes 5.6 GB, so it fits a graphics card with 8 GB of memory, such as a laptop RTX 4060. For a smaller card, use `qwen3.5:4b` and add `--model qwen3.5:4b` to each command:

   ```powershell
   ollama pull qwen3.5:9b
   ```

2. In the Ollama app's settings, raise the context length to at least 8k. The usual 4k is slightly too small for a screenshot of 2560 by 1600 pixels.

3. Optionally, keep the model loaded, so that no answer waits about 15 seconds for it to load. Ollama otherwise unloads it after 5 minutes unused. It then holds its graphics card memory until Ollama quits, which matters if you also play games on that card. Run this, then quit Ollama from its tray icon and start it again:

   ```powershell
   [Environment]::SetEnvironmentVariable('OLLAMA_KEEP_ALIVE', '-1', 'User')
   ```

   `ollama ps` then shows `Forever` under `UNTIL`. To undo it, run the same with `$null` in place of `'-1'`.

Then ask. Without `--image`, it takes a screenshot of the primary monitor, or of the one chosen with `--monitor`:

```powershell
uv run ghostcrawler model ask "the Search button"
uv run ghostcrawler model ask "the Search button" --image screenshot.png
```

This prints the two numbers exactly as the model gave them, and never touches the mouse. They are not a position for the mouse yet: most models answer on a scale of 0 to 1000 across the image, so `500 500` is its middle. A model can be wrong, and may point somewhere even when the thing isn't there.

On a laptop RTX 4060, `qwen3.5:9b` took 12 to 35 seconds to answer about a whole 2560 by 1440 screenshot, nearly all of it reading the image. `find` sends half the size and took about 7 seconds for each thing, with its extra questions. On battery it was about three times slower.

| Option | Meaning | Default |
|---|---|---|
| `--model` | which model to use | `qwen3.5:9b` |
| `--address` | where the model server is listening; any OpenAI-compatible one works | `http://localhost:11434/v1` (Ollama) |
| `--answer-scale` | what the model's numbers mean: `0-1000` or `pixels` | `0-1000` |
| `--prompt` | the question to ask; `{description}` is replaced by what to find, and `{scale}` by what the numbers mean | |
| `--timeout` | how many seconds to wait; the first answer is slow, while the model loads | 120 |
| `--allow-remote` | allow a model that is not on this PC, which will be sent the image | off |
| `--ssh-host` | use the model server on this computer, through SSH; `none` turns a saved one off | `none` |
| `--fall-back` | use the same model on this PC if the SSH host or its model can't be used; `--no-fall-back` turns a saved one off | off |
| `--json` | print everything about the answer, for programs | off |

To use other values every time, [save them](#save-your-settings) as `model.name`, `model.address`, `model.answer_scale`, `model.timeout_s`, `model.ssh_host` and `model.fall_back`. They then apply to `find`, `model ask`, `model compare`, `run` and the window. Options still win, and a saved answer scale is only used for the saved model. From Python, give `perform` and `perform_all` `finder=target_finder(load_model_settings())`, as with the other saved settings. `--address` on its own means a server that this PC can reach, so it also turns off a saved `ssh_host`.

llama.cpp works too. Start it with `llama-server`, a vision model and its `mmproj` file, and `-c 8192`, then use `--address http://localhost:8080/v1`.

To use the graphics card of another computer, see [the next section](#use-a-model-on-another-computer).

Without a tunnel, an address on another computer is refused unless you add `--allow-remote`, because the image is sent there, and over plain `http` anyone on the network could see it.

From Python, use `ask(image, "the Search button", ModelSettings(...))`, or `load_model_settings()` for the saved ones. It raises `NoPositionError`, which holds the model's reply, when the reply doesn't give exactly one position, and `ModelError` for any other problem.

### Use a model on another computer

A stronger graphics card in another computer of yours can answer instead. This PC still takes the screenshots and moves the mouse. Only the image and the question go there, encrypted by SSH, and GhostCrawler opens and closes the connection itself.

**1. Log in with a key.** `ssh my-pc` has to work from this PC without asking for a password. `my-pc` stands for an alias in your `~/.ssh/config`, or for `user@computer`:

```text
Host my-pc
    HostName 192.0.2.10
    User me
```

**2. Set up Ollama there.** These steps are for Ubuntu with an NVIDIA card, and need no `sudo`. Run them on that computer. They put Ollama in your home folder:

```bash
mkdir -p ~/.local/opt/ollama ~/.config/systemd/user
curl -fL https://ollama.com/download/ollama-linux-amd64.tar.zst | tar --zstd -x -C ~/.local/opt/ollama
nvidia-smi -L   # shows the UUID of each card
```

Save this as `~/.config/systemd/user/ollama.service`. `CUDA_VISIBLE_DEVICES` is only needed to choose one of several cards:

```ini
[Unit]
Description=Ollama, for this computer only

[Service]
ExecStart=%h/.local/opt/ollama/bin/ollama serve
Environment=OLLAMA_HOST=127.0.0.1:11434
Environment=OLLAMA_CONTEXT_LENGTH=8192
Environment=LLAMA_ARG_CACHE_RAM=0
Environment=LLAMA_ARG_CTX_CHECKPOINTS=0
Environment=CUDA_VISIBLE_DEVICES=GPU-the-UUID-from-above
Restart=always
RestartSec=3

[Install]
WantedBy=default.target
```

Then start it, now and after every restart, and download a model:

```bash
systemctl --user daemon-reload
systemctl --user enable --now ollama
loginctl enable-linger   # so that it starts before you log in
~/.local/opt/ollama/bin/ollama pull qwen3.5:9b
```

The two `LLAMA_ARG_` lines stop it from keeping up to 8 GB of earlier questions in ordinary memory. GhostCrawler gains nothing from them, and a computer with 16 GB became very slow.

`127.0.0.1` keeps the server closed to your network, so SSH is the only way in. If Ollama was installed there with its own installer instead, set the same `Environment` lines with `sudo systemctl edit ollama.service`.

**3. Save it on this PC:**

```powershell
uv run ghostcrawler settings set model.ssh_host my-pc
uv run ghostcrawler settings set model.timeout_s 600
uv run ghostcrawler find "the Search button"
```

- **The first answer** waits until the model has loaded, which takes a minute or more from a hard disk. That is why the timeout is longer here. Ollama unloads the model again after 5 minutes unused. To keep it loaded, add `Environment=OLLAMA_KEEP_ALIVE=-1` to the service, but then nothing else can use that part of the card's memory.
- **`model.address`** is as the other computer sees it. The default is right for Ollama. For `llama-server`, use `http://localhost:8080/v1`.
- **If it fails,** the message says whether the computer can't be reached, SSH was refused, no model server is running there, or the model isn't there. A connection that drops is made again once.
- **To use this PC instead when that happens,** run `settings set model.fall_back true`, and have the same model in Ollama here. GhostCrawler says so each time it does this. `model compare` never does it, because it would mix up the results.
- **Is it on the graphics card?** `ollama ps` on that computer should say `100% GPU`.
- **Make the tunnel this way** and not by hand with `ssh -L`. GhostCrawler takes a tunnel made by hand for a model on this PC, so `model compare` would unload other models on that computer.
- **What stays there:** GhostCrawler asks for nothing to be kept. In its usual setting, Ollama's log has the time and length of each question, but not the image or the words.

### Compare models on your own screenshots

This shows which model finds the most on your own screens, before you rely on one.

1. **Collect screenshots** in a folder that you use for nothing else. Git ignores `vision-tests` in this project:

   ```powershell
   mkdir vision-tests
   uv run ghostcrawler screen capture --output vision-tests/shop.png
   ```

2. **Mark what should be found.** This needs the [window](#use-the-window) installed:

   ```powershell
   uv run ghostcrawler model mark vision-tests
   ```

   Type what to find, such as "the Search button", and drag a box around it. If several things match, draw a box around each. For something that isn't there, press **Not in this image**; a good model then finds nothing. Everything is saved as you go.

3. **Compare.** Download each model first, with `ollama pull`:

   ```powershell
   uv run ghostcrawler model compare vision-tests --model qwen3.5:9b --model qwen3.5:4b
   ```

Each model gets the same questions, asked as `find` asks them. The table shows, for each model:

| Row | Meaning |
|---|---|
| One match | how many positions were in your box, how many were elsewhere, and how many things were not found |
| from the middle | how far the positions were from the middle of the box: half were at most the first number |
| Missing: pointed anyway | how often it pointed at something that isn't there |
| Several | whether it chose one of the matches, pointed elsewhere, gave many positions, which `find` can't use, or found nothing |
| Failed to answer, Not asked | how many questions got no reply, or were left out after the model failed. Neither is counted in the rows above |
| Time for each | the usual and longest time for one thing, once the model has loaded |
| Video memory | the most that the model's server used, if it runs on this PC |

- A few screenshots say little. Use at least 20 or so things, like those you want to click, before you choose a model by it.
- `--no-check` leaves out the extra questions. If a model does much better with it, the checks are turning away right answers.
- For a model that answers in pixels, add `=pixels` to its name, such as `--model some-model=pixels`.
- If a model can't be loaded, or fails 3 times in a row, the next one gets its turn. Ctrl+C keeps the models that were done.
- Ollama on this PC unloads its other models before each one, so that they don't slow it down. It loads them again when they are next used. On another computer, reached with `--ssh-host`, nothing is unloaded and the video memory isn't known.

Every answer is saved in `vision-tests/results`, with the settings, so that you can compare runs later. The folder gets a `.gitignore` that keeps everything in it out of git. A folder that has git settings of its own, or files that are already in git, is refused.

From Python, use `for report in compare(Path("vision-tests"), [FindSettings(...), ...]):`.

## Confirm that it works

```powershell
uv run ghostcrawler bench
```

This opens a web page in your browser. Press Start, then keep your hands off the mouse and keyboard until the checks finish. The page goes full screen and records GhostCrawler's mouse movement, clicks, typing and key presses. Each check passes only if what the page saw matches what was asked. Esc or moving the mouse stops the run.

The results are on the page and in the terminal, and the command exits with a non-zero code if a check fails. `--output bench.json` also saves the full recording.

The page can only tell positions apart to about one of its own pixels, so at 225% scaling it confirms a landing to about 3 physical pixels. GhostCrawler itself checks for the exact pixel. The bench tests the monitor that the page is on.

## Develop

Programs that share one mouse between computers, such as Deskflow, Synergy or Mouse Without Borders, switch when the pointer reaches the edge of the screen. The tests go to every edge, so pause that sharing first. Otherwise the clicks and keys that follow go to the other computer.

```powershell
uv run pytest                   # any OS, uses a fake mouse, keyboard and screen
uv run pytest -m real_pointer   # Windows only, moves the real pointer, and clicks in a test window and in the GUI
uv run pytest -m real_keyboard  # Windows only, types into its own window and into the GUI, and moves the real pointer
uv run pytest -m real_screen    # Windows only, shows test windows and the GUI on each monitor, which they cover for a moment
uv run --extra browser pytest -m real_apps tests/test_real_chrome.py  # Windows, with Chrome installed
uv run pytest -m real_model -s  # Windows only, asks qwen3.5:9b in Ollama to find buttons on each monitor, and clicks one in its own window
uv run pytest -m real_lab       # asks a model on another computer; set GHOSTCRAWLER_TEST_SSH_HOST to its ssh alias first
uv run mypy
```

The pictures in the README are made from this code, without touching the real mouse, keyboard or screen:

```powershell
uv run --extra gui python tools/readme_media.py
```
