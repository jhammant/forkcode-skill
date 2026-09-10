# forkcode-skill — state as of 2026-09-10

## What this is

Three Claude Code skills (`/forkcode`, `/closecode`, `/mergecode`) and one stdlib-only
Python script that split a tangent out of a drifting session, close a window without
losing the conversation, and merge forks back. See `README.md` and `FORK.md`. Two
sessions worked on it today: the origin session in `~/dev/skills` that built and forked
it, and the session `/forkcode` opened here, which dogfooded and polished it.

## Where it stands

Done:
- Hook installed and verified: the `<forkcode-here>` block appears at session start.
- Worktree round trip dogfooded for real (fork → close in the worktree → merge). Found and
  fixed three bugs: moved paths nested inside the checkout, modify/delete conflicts on
  merge (and untouched forked paths vanishing), and the fork's FORK.md/STATE.md replacing
  the origin's. Merge now files the fork's notes under `.sessions/forks/<name>/`.
- `close-window` exercised on a real iTerm2 window: it closes, but a few seconds late when
  many windows are open (the AppleScript walks every session).
- iTerm2 detection fixed (the first fork opened Terminal; `pgrep` cannot see iTerm2).
- `close --session <id>` added: the origin session's window sat in `~/dev/skills`, not a
  git repo, while its work lived here. Resume commands now `cd` to the session's own
  directory first, since Claude and Codex look sessions up per directory.
- Ship-polish: `docs/forkcode.gif` (vhs, tape in the session scratchpad only), README has
  real `forkcode here` output. LinkedIn draft written; not posted, not tracked.
- 17 tests pass in about 6s.

Not exercised for real: `merge --archive-repo`, Terminal.app, Kimi launch, weave idea
drafting (no `.weave/` store here).

## Next steps

1. Post the LinkedIn draft (video or the GIF as media, link in first comment, Sun 21:00 or
   Tue 06:00 slot). Tracked post #16 (claude-sessions) in LinkedInStatMaker is still
   marked planned; decide its order. Fix the README's dead weave link first.
2. `forkcode overview` as a TUI or web page reading `events.jsonl` plus every
   `.sessions/INDEX.md`, instead of leaning on claude-sessions.
3. Capture subagent transcripts alongside the main one.
4. Speed up `ITERM_CLOSE` when many windows are open, or say "closes shortly" instead of
   a fixed delay.
5. `forkcode here` lists untitled Codex subagent sessions in busy dirs; consider hiding
   untitled ones.
6. `/closecode` from a non-git directory: offer to pick the repo the work went to instead
   of needing `--session` by hand.

## Open questions

- Gitignore `.sessions/` by default for public repos, or ask every time?
- Aliases `/closeproject` and `/mergeproject`?

## Ideas worth keeping

- **Conversations as code assets**: export the agent transcript next to the code it
  produced, raw plus readable, scrubbed, indexed; forks inherit their birth conversation,
  merges carry transcripts along. `git log` says who, `.sessions/` says why.
- **The directory is the memory, not the window**: a SessionStart hook that injects what
  was being done here (STATE.md next steps, FORK.md, recent sessions with resume commands)
  removes the reason to keep windows open.
- **Fork-with-handoff**: a `FORK.md` written for a reader with no access to the
  conversation (why, decisions with reasons, done, next steps, open questions) as the
  contract between the session that spawns work and the session that continues it.
- A worktree fork removes its paths from the origin branch so the origin session cannot
  keep editing them; the merge restores them from the fork-removal commit. Worth writing
  up as a pattern for agent-driven worktrees.

---
_Updated by `forkcode close` on 2026-09-11T00:07+01:00_
