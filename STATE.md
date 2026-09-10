# forkcode-skill — state as of 2026-09-10

## What this is

Three Claude Code skills (`/forkcode`, `/closecode`, `/mergecode`) and one stdlib-only
Python script that split a tangent out of a drifting session, close a window without
losing the conversation, and merge forks back. See `README.md` and `FORK.md`.

## Where it stands

Done:
- Hook installed and verified: the `<forkcode-here>` block appears at session start.
- Worktree round trip dogfooded for real (fork → close in the worktree → merge). Found and
  fixed three bugs: moved paths nested inside the checkout, modify/delete conflicts on
  merge (and untouched forked paths vanishing), and the fork's FORK.md/STATE.md replacing
  the origin's. Merge now files the fork's notes under `.sessions/forks/<name>/`.
- `close-window` exercised on a real iTerm2 window: it closes, but a few seconds late when
  many windows are open (the AppleScript walks every session).
- Ship-polish: `docs/forkcode.gif` (vhs, tape in the session scratchpad only), README has
  real `forkcode here` output. LinkedIn draft written; not posted, not tracked.
- 17 tests pass in about 6s.

Not exercised for real: `merge --archive-repo`, Terminal.app, Kimi launch.

## Next steps

1. Push the two commits made today, then post the LinkedIn draft (video or the GIF as
   media, link in first comment, Sun 21:00 or Tue 06:00 slot). Tracked post #16
   (claude-sessions) in LinkedInStatMaker is still marked planned; decide its order.
2. `forkcode overview` as a TUI or web page reading `events.jsonl` plus every
   `.sessions/INDEX.md`, instead of leaning on claude-sessions.
3. Capture subagent transcripts alongside the main one.
4. Speed up `ITERM_CLOSE` when many windows are open, or say "closes shortly" instead of
   a fixed delay.
5. `forkcode here` lists untitled Codex subagent sessions in busy dirs; consider hiding
   untitled ones.

## Open questions

- Gitignore `.sessions/` by default for public repos, or ask every time?
- Aliases `/closeproject` and `/mergeproject`?

## Ideas worth keeping

- A worktree fork removes its paths from the origin branch so the origin session cannot
  keep editing them; the merge restores them from the fork-removal commit. Worth writing
  up as a pattern for agent-driven worktrees.

---
_Updated by `forkcode close` on 2026-09-10T13:14+01:00_
