---
name: closecode
description: Wrap up the Claude Code window you are in without losing anything — write STATE.md, export the conversation into the repo as an asset, draft reusable ideas into weave, commit, push, archive the session and close the terminal tab. Also gives an overview of every open window. Use for "/closecode", "close this", "wrap this up", "I'm done here for now", "park this", "checkpoint and close", "I have too many windows open", "what am I doing everywhere", or "which of these can I close".
---

# closecode — close a window without losing what was being done

People keep windows open because the window is the memory. `/closecode` moves the
memory into the directory instead, so the window can go: a `STATE.md` that says where
things stand, the transcript exported next to the code, ideas captured, everything
committed and pushed, and a one-line resume command. `forkcode here` (and the
SessionStart hook) brings it all back the next time Claude opens in that directory.

```bash
FORKCODE=~/.claude/skills/forkcode/scripts/forkcode   # shared with /forkcode
```

## "What am I doing everywhere?" (`/closecode all`, "too many windows")

```bash
$FORKCODE overview          # open windows with titles (via claude-sessions), recent forks/closes
$FORKCODE overview --open   # the claude-sessions HTML page of every conversation
```

Present the list, suggest which windows look finished (STATE.md present, no changes
since), and let the user pick. A window can only be closed from inside itself, so for
each one they choose, they run `/closecode` there.

## Closing this window

### 1. Write STATE.md

From the conversation, write to the scratchpad (under ~60 lines):

```markdown
# <project> — state as of <date>

## What this is
## Where it stands
Done · in progress (and exactly how far) · broken or blocked
## Next steps
1. Concrete first step.
## Open questions
Decisions the user has not made. Do not make them.
## Ideas worth keeping
Reusable design ideas that came up (see step 2).
```

### 2. Ideas into weave

If `weave` is installed and the repo has a `.weave/` store, draft each reusable
design idea (0–3, be picky) as a catalog idea the way the `/weave` command does:
`weave catalog search <terms>` first; if nothing matches, write
`.weave/ideas/<id>.json` and run `weave propose <id>`. If there is no store or no
`weave`, the ideas stay in STATE.md's "Ideas worth keeping" — nothing is lost, and
`/weave` can pick them up later.

### 3. Transcript policy

The transcript is exported into `.sessions/` (raw `.jsonl` plus a readable `.md`,
common secret shapes redacted).

**Notes and transcripts never go into a repo others can read. This is not a question
to ask, and `close` enforces it.** It checks every remote. Unless all of them are
private, `STATE.md` and the transcript stay on this computer in `.sessions/`, which git
ignores, and the `notes:` line says why. If it can't tell who can read the repo, pass on what
it says would settle that. Adding a host to `forkcode.privateHosts` is for the user to do:
only they know who else can read that server. Redaction catches common secret shapes, not
everything a session says (unreleased drafts, third-party names, internal reasoning),
and a public repo is forever. So don't add them by hand, and use `--commit-notes` only
if the user asks for it. Private or local repos: export and commit by default.

In a repo others can read, or that it can't check, `close` also leaves new files alone and
lists them. Before you close, read the ones that belong in the repo and commit them by name.
In a private or local repo it commits new files too.

`--sessions all` also exports every earlier Claude and Codex session for this repo.

**Backup.** Local export is lost with the machine, so transcripts are mirrored to
a private store instead of the project repo:

```bash
~/.claude/skills/closecode/scripts/backup-sessions        # mirror + push
~/.claude/skills/closecode/scripts/backup-sessions --status
```

It syncs `~/.claude/projects` into a private git repo, scrubbing secrets on the
way. It refuses if others can read that repo, by the same rule as `close`, and it fails if
the push does. Run it as part of every close, and report what it said.

### 4. Close

```bash
$FORKCODE close --state /path/STATE.md --keep-open     # STATE.md, export, commit, push, archive
```

`close` also runs `bt sync-state` when `bt` is installed: each "Next steps" item becomes a
ticket on the project's board (home BugTrack, area = project slug), already-filed steps are
skipped, and tickets whose step has left STATE.md are labelled `state-md-dropped` for Jon to
close. The `board:` line says what it did; mention it in the final message.

Then write the final message, three or four lines: what was saved, the resume
command the script printed, and the repo URL. Then, as the very last action:

```bash
$FORKCODE close-window          # closes this tab 2s later
```

If it prints `git: not pushed`, put the reason in the final message. When commits hold notes,
or a message that names a conversation, what to do is the user's call. Don't rewrite history,
push by hand or use `--commit-notes` without asking.

Flags: `--no-push`, `--sessions current|all|none`, `--commit-notes`, `--dry-run`. Outside a git repo
nothing can be kept, so say so and only archive the session.
