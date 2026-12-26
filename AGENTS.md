# GhostCrawler

Claude Code and Codex share these instructions. Before editing, read [Working alongside other agents](docs/agents/working-together.md). Use your own branch and worktree. Only one session may use the real desktop at a time.

## Agent skills

Use Matt Pocock's skills for the current task. Claude Code uses the mattpocock-skills plugin. Codex uses the installed skills in ~/.codex/skills. If a skill is missing from the menu, read its SKILL.md directly when available.

- For planning, use `grill-with-docs`, then `to-spec` and `to-tickets` as needed. Keep drafts local until the user requests publication.
- For implementation, use `diagnosing-bugs` for defects, `tdd` for behavior changes and `code-review` before handoff.
- When switching agents, use `handoff` and follow the linked worktree instructions.

### Issue tracker

Issues and specs live as GitHub issues in `aryan285patyal/ghostCrawler`. See `docs/agents/issue-tracker.md`.

### Triage labels

The five default roles are `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Use `CONTEXT.md` when a skill asks for `GLOSSARY.md`. Architectural decisions live in `docs/adr/`. See `docs/agents/domain.md`.
