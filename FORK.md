# forkcode-skill — fork, close and merge Claude Code work without losing the conversation

## Why this exists

Jon's Claude Code sessions drift: a window opened to build one thing ends up also
building a skill or a second feature. Both go slowly and the context muddles. He keeps
windows open because the window is the only memory of what was being done, so by the
end of the week there are eighteen windows and no overview. This project splits the
tangent out (`/forkcode`), lets a window close without losing anything (`/closecode`),
folds forks back (`/mergecode`), and treats the agent conversations as repo assets.
It was built inside a session in `~/dev/skills` and forked out with itself.

## What it is

Three Claude Code skills (`skills/forkcode`, `skills/closecode`, `skills/mergecode`,
symlinked into `~/.claude/skills/`) and one dependency-free Python script
(`skills/forkcode/scripts/forkcode`, Python 3.9+) with subcommands `inspect`, `create`
(`--worktree` for in-repo forks, `--layout skill` for skills), `close`, `close-window`,
`merge`, `sessions`, `here`, `install-hook`, `overview`, `list`, `config`. `install.sh`
links the skills and puts `forkcode` on PATH; `--hook` adds a SessionStart hook that
injects `forkcode here` into every new session. Tests in `tests/` (pytest, 16 cases,
all in temp dirs; no GitHub or window calls).

## Decisions made

- Files are **moved** out of the origin (with a `chore: fork …` commit removing tracked
  ones); `--copy` is the exception. Jon chose move so the origin is left clean.
- GitHub org defaults to the `gh` login (`jhammant`) unless stated; visibility is asked
  every time. Public repos get MIT.
- New session opens in a **new iTerm2 window** by default; `--tab` for a tab; falls back
  to printing the command.
- Shape: SKILL.md + script, so the deterministic parts are testable and Codex users
  can use it too.
- In-repo sub-features use a **git worktree** on `feat/<name>`, not a shared working tree.
- Conversations are assets: transcripts are exported into `.sessions/` (raw jsonl plus
  a readable md), secrets scrubbed by regex, indexed in `.sessions/INDEX.md`. Public
  repos: ask before committing them. This repo was forked with `--no-sessions` for that
  reason; the birth session is Claude session `354003c2` in `~/dev/skills`.
- The window closes itself after the summary via a detached `osascript` (iTerm2 session
  id from `ITERM_SESSION_ID`, Terminal via tty); `/closecode` runs `close --keep-open`,
  writes its final message, then `close-window`.
- Ideas go to weave via the same flow as the `/weave` command (draft in `.weave/ideas/`,
  `weave propose`); with no store they stay in STATE.md.

## Done so far

- Script, three skills, README (problem-first, mermaid flow), install.sh, LICENSE, tests:
  all written and the suite passes locally.
- Verified by hand: `forkcode here` on `~/dev/recos/recos` in 0.15s, Codex titles parsed from
  `response_item` user messages, hook mode silent in an empty directory.
- Not yet exercised for real: `merge --archive-repo`, Terminal.app (only iTerm2 was
  used), Kimi launch (kimi has no opening-prompt flag, so it is started bare).

## Next steps

1. Run `./install.sh --hook` if not already done, open a new Claude session somewhere with
   history and confirm the `<forkcode-here>` block appears in context.
2. Dogfood `/closecode` on a real window and `/mergecode` on a worktree fork; fix what
   is awkward.
3. Ship-polish: README example output from a real run, a short GIF of `/forkcode`, then
   a LinkedIn post (use the `linkedin-post` skill).
4. Consider: `forkcode overview` as a TUI or web page that reads `events.jsonl` plus every
   `.sessions/INDEX.md`, rather than leaning on claude-sessions.
5. Consider capturing subagent transcripts (Claude Code stores them under the session's
   directory) alongside the main one.

## Constraints and conventions

- Conventional Commits; never commit scratchpads; label every code fence.
- No dependencies beyond the standard library in the script.
- `data/`-style personal content never ships in a public repo; that is why `.sessions/`
  is opt-in for public repos.

## Open questions

- Should `.sessions/` be gitignored by default for public repos, or asked every time?
- Naming aliases: does Jon also want `/closeproject` and `/mergeproject` as symlinks?

## How to test

```bash
python3 -m pytest tests/
forkcode create --name demo --spec FORK.md --file some/dir --dry-run
```

---

## Provenance

- Forked by `forkcode` on 2026-09-10T12:47+01:00
- Origin: `/Users/jhammant/dev/skills`
- Resume the origin conversation with `cd /Users/jhammant/dev/skills && claude -r`
- Files moved here: `skills`, `tests`, `README.md`, `LICENSE`, `install.sh`, `.gitignore`
