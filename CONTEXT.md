# GhostCrawler

GhostCrawler takes plain-English instructions and carries them out on a Windows PC by seeing the screen and driving the real mouse and keyboard, returning whatever information the instruction asked for.

## Language

**Instruction**:
A plain-English request from the user, such as "open Chrome in my ASU profile, open my Workday, and give me the latest 10 jobs."
_Avoid_: command, prompt, task

**Outcome**:
What an **Instruction** hands back: a report of what was done plus any information it asked for (e.g. the 10 job titles).
_Avoid_: result, output

**Action**:
One thing done on the real desktop: a physical input, such as a mouse move, click, hold, scroll or keystroke sequence, or opening, switching to or closing an **App**.
_Avoid_: step, command

**Move**:
An **Action** that takes the mouse pointer from where it is to a target point, over a chosen duration.
_Avoid_: jump, travel

**Curve**:
The gentle bow of a **Move** to one side of the straight line, by a normally distributed random amount. It never changes where the **Move** ends.
_Avoid_: arc, bend

**Jitter**:
Normally distributed random wandering to either side of a **Move**'s path. It never changes where the **Move** ends.
_Avoid_: noise, wobble

**Click**:
An **Action** that presses and releases a mouse button, either where the pointer is or at a point it goes to first.
_Avoid_: tap

**Hold**:
Keeping a mouse button pressed, either for a set time or for the length of a **Move**. The brief press inside a **Click** is not one.
_Avoid_: long press, drag

**Type**:
An **Action** that enters a text into the window in front, one character at a time.
_Avoid_: write, input

**App**:
A program as the user knows it, by its name in the Start menu, such as Notepad. It can have several windows.
_Avoid_: application, program, process

**Working window**:
The one window that the **Actions** are meant for, from an **Open** or **Switch** until the next one or its **Close**. Its own dialogs and menus count as part of it. Without one, **Actions** go to whatever is there.
_Avoid_: active window, target window, focus

**Open**:
An **Action** that starts an **App** in a new window, which becomes the **Working window**. An **App** that allows only one window gives that one.
_Avoid_: launch, start, run

**Switch**:
An **Action** that makes a window that is already there the **Working window**, and brings it to the front.
_Avoid_: focus, activate, select

**Close**:
An **Action** that asks the **Working window** to close, as its X button does. It never forces it, and never answers a question about unsaved changes.
_Avoid_: quit, kill, exit

**Figure**:
A closed shape, such as a circle or triangle, traced part-way through a **Move** before the pointer carries on to the target.
_Avoid_: pattern, gesture

**Stop**:
The user taking the mouse back while GhostCrawler is using it or the keyboard, by pressing Esc or moving the mouse by hand. It ends everything that was going to follow, and is not a failure.
_Avoid_: abort, cancel, kill switch

**Sighting**:
Where a described thing was found in one particular image. It was true when the image was taken, and may not be now.
_Avoid_: location, detection, coordinates

**Calibration**:
A measured correction that turns one vision model's answers into true positions on one monitor. Finding things works without it.
_Avoid_: mapping, alignment

**Marker**:
A labelled shape shown at an exactly known place on the screen, used to measure a **Calibration**.
_Avoid_: target, dot

**Action file**:
A list of **Actions** written by hand or by a program, carried out in order. Unlike a **Procedure**, nothing says that it achieves a goal.
_Avoid_: script, macro, sequence

**Procedure**:
A saved, replayable sequence of **Actions** that is known to achieve a goal, so it can run again later with little or no model reasoning.
_Avoid_: script, macro, recipe

**Escalation**:
Handing control back to Claude when a **Procedure** no longer matches the screen (the UI changed or something broke), so Claude can re-plan and remap the affected **Actions**.
_Avoid_: fallback, retry

**Test set**:
A folder of screenshots in which the user has marked what a vision model should find, and what is not there. It stays on the user's PC, and out of git.
_Avoid_: benchmark, dataset, samples

**Bench**:
A web page that records the pointer's trail, button presses and typing while **Actions** are carried out on it, to confirm that they did what was asked.
_Avoid_: test page, harness

**View**:
One section of the graphical interface, such as the one for building a list of **Actions**. Only one shows at a time.
_Avoid_: screen, page, tab, window

## Relationships

- An **Instruction** is achieved either by Claude planning fresh **Actions** or by replaying a matching **Procedure**
- A **Sighting** supplies the target of a **Move** or **Click**, but never carries one out
- A **Move** or **Click** can describe its target instead, and gets a **Sighting** of it just before it is carried out
- An **App** has any number of windows, and at most one window at a time is the **Working window**
- A successful fresh run of an **Instruction** can be saved as a **Procedure**
- A **Procedure** that fails triggers an **Escalation**; the remapped version replaces the old **Procedure**

## Example dialogue

> **User:** "Open Chrome in my ASU profile and get the latest 10 Workday jobs."
> **Claude:** "First time through, I plan each **Action**. Once it works, it's saved as a **Procedure**, so next time it replays without me, and I only get an **Escalation** if Workday's layout changes."

## Flagged ambiguities

- "Task" was used loosely for both the user's request and one UI interaction: resolved as **Instruction** (the request) vs **Action** (one input).
