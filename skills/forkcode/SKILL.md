---
name: forkcode
description: Split the second thing you drifted into building out of the current Claude Code session into its own project, repo (or git worktree) and agent session, with a handoff doc and the conversation that produced it. Use for "/forkcode", "fork this out", "this should be its own project/repo", "split this off", "spin this out", "I've started building something else in here", or when a session is clearly juggling two unrelated pieces of work.
---

# forkcode — split a tangent into its own project and session

A session that started on one thing has grown a second thing: a skill, a tool, a
sub-feature. Building both in one window means both go slowly and the context is
muddled. `/forkcode` moves the second thing out: its own directory, git repo or
worktree, GitHub repo if wanted, a `FORK.md` handoff written for a reader who was
not in this conversation, the transcript that gave birth to it, and a fresh agent
session opened on it. Then this window carries on with the original work.

The script does the deterministic parts. You (the agent) do the judgement: what
the tangent is, which files belong to it, and the handoff prose.

```bash
FORKCODE=~/.claude/skills/forkcode/scripts/forkcode   # or just `forkcode` if on PATH
```

## 1. Name the tangent

From the conversation, state in one sentence what the second thing is and where its
boundary with the original work lies. If subagents are still working on it, wait
for them to finish and collect their results first; never fork mid-flight.

## 2. Find its files

```bash
$FORKCODE inspect
```

Lists untracked and modified files (or recently touched ones outside git). Pick the
ones that belong to the tangent. Leave anything the original project needs. Files
are moved by default (the origin gets a commit removing tracked ones); `--copy`
leaves the originals.

## 3. Ask the questions (one AskUserQuestion, all at once)

- **Name**: suggest a kebab-case repo name (skills follow `<name>-skill`).
- **Where**: new repo, or a **worktree** in this repo? Worktree when it is a
  sub-feature of the same product that will merge back (`git worktree` gives it its
  own branch and checkout, so both sessions edit without colliding). New repo when it
  is independently useful or will be published.
- **Visibility**: public (MIT) / private / local only. Org defaults to the user's
  GitHub login; only ask about the org if they mentioned another one.
- **Agent and window**: claude / codex / kimi, new window (default) or `--tab`.
  Claude forks launch with `--dangerously-skip-permissions` (Jon's default: forks run unattended); pass `--agent-cmd 'claude {prompt}'` for a supervised one.
  If the answer is codex, use `/forkcodex` instead: same fork, plus the sandbox, quota
  and reasoning-effort judgement a Codex session needs.

## 4. Write the handoff (FORK.md)

Write it to the scratchpad, then pass it with `--spec`. Quality bar: someone with
no access to this conversation can continue the work from it. Template:

```markdown
# <name> — <one line: what it is>

## Why this exists
The problem, in the user's terms. Where it came from (what we were doing when it appeared).

## What it is
Two or three paragraphs. Interfaces, commands, shape of the code.

## Decisions made
- Decision — why. (Every one the user actually made in the conversation, verbatim where possible.)

## Done so far
- Files and what state each is in. Subagent results, summarised, with what was verified.

## Next steps
1. The first step is concrete enough to start on immediately.
2. …

## Constraints and conventions
Anything from the origin's CLAUDE.md or the user's habits that applies here.

## Open questions
What the user has not decided yet. Do not decide for them.

## How to test
```

The script appends a Provenance section (origin path, birth session id, files moved).

## 5. Create it

```bash
# new repo
$FORKCODE create --name my-thing --spec /path/FORK.md \
  --file src/my_thing --file docs/my-thing.md \
  --visibility public --agent claude            # add --layout skill for a Claude skill
# sub-feature in the same repo
$FORKCODE create --name my-feature --spec /path/FORK.md --file src/feature --worktree
```

Show the user the file list before running (moving is a real change to the origin).
`--dry-run` prints the plan. Options: `--copy`, `--tab`, `--launch print`, `--no-launch`,
`--org`, `--license none`, `--no-sessions` (skip exporting the birth transcript),
`--agent-cmd 'tool {prompt}'` for other agents.

What it does: creates the directory and repo (or worktree + branch `feat/<name>`), moves
the files, writes `FORK.md`, `README.md`, `LICENSE`, `.gitignore`, exports the current
Claude transcript (secrets scrubbed) into `.sessions/`, commits, creates and pushes the
GitHub repo, symlinks skills into `~/.claude/skills/`, opens a new terminal window
running the agent with an opening prompt that reads `FORK.md`.

In a new public project, or a worktree of a repo others can read, `FORK.md`, `STATE.md`, the
carried conventions and the transcript are not committed. They stay in `.sessions/`, which git
ignores, and the opening prompt points there. A public project and `--layout skill` refuse
notes given with `--file`. `--copy` leaves out links that lead out of the folder you copy, and
lists them. Without `--copy`, a public project, a skill, or a worktree of a repo others can read
refuses a folder with such links. The first push goes through the same check as `close`: if it prints `not pushed`,
pass the reason on. No README gets text from the handoff: write a real one from the code.

## 6. Report and carry on

Tell the user: where it went, the repo URL, that the new window is open, and that
`.sessions/` holds the birth transcript. Then return to the original work in this
window. The companion skills are `/closecode` (wrap a window up) and `/mergecode`
(fold a fork back in; a worktree's folder stays if it has files the origin has no equal copy
of). `forkcode here` in any directory shows what was being done
there; `forkcode install-hook` makes every new session start with that.
