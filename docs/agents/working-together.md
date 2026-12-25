# Working alongside other agents

Several agents work on this project at the same time. Each one follows these rules.

## Your own worktree and branch

- Work only in a worktree of your own, on a branch of your own. A separate clone, such as a cloud session's, counts as one. To make one: `git worktree add ../ghostCrawler-<topic> -b claude/<topic> origin/main`.
- Never switch branches, edit files or run a formatter in a worktree that another agent or the user is using. `git worktree list` shows them all.
- Take one ticket at a time, and check that no other branch or open pull request covers it. If your work would overlap with another agent's, ask the user who takes it.

## Fewer merge conflicts

- Put new features in new files. Most conflicts come from the files that everyone adds to: `docs/guide.md` (how to use each feature), `README.md` (the landing page: only update its progress lists), `pyproject.toml`, `src/ghostcrawler/__init__.py` and `src/ghostcrawler/cli.py`. Keep changes there small, and next to the related lines rather than at the end of the file.
- Do not rename, move, reformat or tidy code outside your ticket.
- Merge `origin/main` into your branch before you start, before you ask for a review and before you merge. Keep pull requests small and merge them soon.
- When a conflict happens, keep what both sides meant, then run every check again. Never drop another agent's work, and never force-push a branch that is not yours.

## Stick to the contract

The contract is what the other agents build on:

- **The ticket and its parent issue:** what to build, the shared design, the names of settings and their defaults.
- **The public Python API:** what `ghostcrawler/__init__.py` exports. Every Action, whether from the command line, an Action file, Python or a model, goes through `perform` and returns an `ActionResult`.
- **The Action format, setting names, command-line options and exit codes** that are already on `main`.
- **The vocabulary** in `CONTEXT.md` and the decisions in `docs/adr/`.

Adding to the contract is fine when your ticket says so. To change or remove any part of it, ask the user first, then update the issue and the docs in the same pull request.

## One PC

There is only one real mouse, keyboard and screen. Before running the Bench, or any test marked `real_...`:

- Check that no other `pytest` or `ghostcrawler` is running on that PC, and do not stop one that you did not start.
- Tell the user to take their hands off the mouse and keyboard.
- Check that nothing is sharing the mouse with another computer, such as Deskflow. Its pointer leaves this PC at the edge of the screen, and the clicks and keys that follow go to the other one.
