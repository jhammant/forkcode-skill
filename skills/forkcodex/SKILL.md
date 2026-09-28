---
name: forkcodex
description: Split a tangent out of the current Claude Code session the way /forkcode does, but open the new session in Codex instead of Claude, on Codex's separate quota pool. Use for "/forkcodex", "fork this to codex", "fork this out and give it to codex", "split this out and hand it to codex", "hand this to codex as its own project", or when Claude quota is tight and the tangent is self-contained coding work.
---

# forkcodex — fork a tangent out and give it to Codex

`/forkcode` with a different destination: same split into its own directory, repo or
worktree, same `FORK.md` handoff, same birth transcript, but the new window runs
`codex` rather than `claude`. Codex has its own quota pool, so the fork costs nothing
from Claude's budget and both sessions run at once.

Everything in `/forkcode` applies. This file only covers what Codex changes. Read
`~/.claude/skills/forkcode/SKILL.md` for the parts that are the same.

```bash
FORKCODE=~/.claude/skills/forkcode/scripts/forkcode   # or just `forkcode` if on PATH
```

## 0. Is Codex the right home for this fork?

Decide this first, before naming anything. Codex cannot see this conversation, cannot
be asked a follow-up cheaply, and works sandboxed to one directory.

**Fork to Codex when** the tangent is self-contained coding work that can be specified
in writing: implement a module, write the tests, refactor a file, make a failing suite
green. It needs a clear acceptance check the fork can run itself. Good reasons to
choose Codex over Claude: Claude's quota is constrained, or the work is long-horizon
grinding that should not hold up this window.

**Keep it on Claude (`/forkcode`) when** the work needs this conversation's context or
tight back-and-forth, is exploratory rather than specified, spans more than one
repository, or has no test or command that says whether it worked. Also keep it on
Claude when the fork will mostly be a conversation with the user: Codex is a worker,
not an interlocutor.

If the user asked for Codex and the work is in the second list, say so in one line and
offer `/forkcode` instead. Do not silently switch.

**Quota check.** If the `/codex` skill is installed, run
`node ~/.claude/skills/codex/scripts/codex-quota.mjs` first. If it warns that the
weekly Codex budget is nearly spent, tell the user before forking: an empty pool is
the one thing that makes this worse than forking to Claude. Codex must also be signed
in (`codex login`).

## 1. Name the tangent

As in `/forkcode`: one sentence for what the second thing is and where its boundary
with the original work lies. Wait for any subagents working on it to finish first.

## 2. Find its files

```bash
$FORKCODE inspect
```

Pick the files that belong to the tangent. A Codex fork wants **everything it needs
inside one directory**, because the sandbox is the directory: a file left behind in
the origin is a file the fork cannot read. If the tangent depends on something that
must stay in the origin, copy it in with `--copy` rather than referring to it.

## 3. Ask the questions (one AskUserQuestion, all at once)

- **Name**: kebab-case repo name (skills follow `<name>-skill`).
- **Where**: new repo, or a **worktree** in this repo? Prefer a **new repo** for a
  Codex fork. A worktree's git directory lives inside the origin's `.git`, which is
  outside a `workspace-write` sandbox, so Codex can edit the files but cannot commit
  them. If the user wants a worktree anyway, add `--add-dir <origin>/.git` to the
  agent command (step 5) so commits work.
- **Visibility**: public (MIT) / private / local only.
- **Reasoning effort**: the lowest that fits the work, because `~/.codex/config.toml`
  usually pins a high default and every forked session inherits it. `low` for
  mechanical work (obvious tests, a rename-scale refactor), `medium` for a contained
  module or a few files with clear structure, `high` for genuinely hard work (tricky
  algorithms, subtle bugs, a wide refactor), `xhigh` only when `high` has already
  fallen short. Suggest one and say why; most forks are `medium`.

The agent question from `/forkcode` is not asked here. It is Codex by definition.

## 4. Write the handoff (FORK.md)

Same template as `/forkcode`, held to a higher bar: **Codex has none of this
conversation.** Claude forks can lean on the exported transcript in `.sessions/`;
Codex will not read it, and cannot be asked what was meant. So:

- Every path **absolute or repo-relative and spelled out**. No `@file` shorthand, no
  "the file we changed earlier", no references to things said in this conversation.
- **Acceptance criteria as a command.** "Done" must be something the fork can run:
  `python3 -m pytest tests/`, `npm test`, a script with expected output. A fork with
  no runnable check is a fork that will report success on nothing.
- **Next steps as instructions, not reminders.** Each one must be actionable by
  someone who has never seen this code.
- **Say what not to touch.** Codex will happily rewrite anything in its sandbox.
- Add the effort chosen in step 3 to the handoff so the next person knows what it was
  run at:

```markdown
## How this is being run
Codex, sandboxed to this directory (`--sandbox workspace-write`), reasoning effort
`<effort>`. Run the acceptance command yourself and report the real output.
```

Write it to the scratchpad and pass it with `--spec`. The script appends a Provenance
section (origin path, birth session id, files moved).

## 5. Create it

```bash
$FORKCODE create --name my-thing --spec /path/FORK.md \
  --file src/my_thing --file tests/test_my_thing.py \
  --visibility private --agent codex \
  --agent-cmd 'codex --sandbox workspace-write -c model_reasoning_effort=medium {prompt}'
```

Always pass `--agent-cmd` with an explicit `model_reasoning_effort`. Without it the
fork inherits whatever `~/.codex/config.toml` pins, which is the most expensive
setting for most work. `{prompt}` is shell-quoted by the script; leave it as a literal.

For a worktree fork, add the origin's git directory so commits are possible:

```bash
--agent-cmd 'codex --sandbox workspace-write --add-dir /path/to/origin/.git {prompt}'
```

Show the user the file list before running: moving is a real change to the origin.
`--dry-run` prints the plan. The other options are the same as `/forkcode` (`--copy`,
`--tab`, `--launch print`, `--no-launch`, `--org`, `--layout skill`, `--license none`,
`--no-sessions`).

Codex takes the opening prompt as a positional argument, so the new window reads
`FORK.md` on its own, exactly as a Claude fork does. Nothing needs typing by hand.

## 6. Report and carry on

Tell the user: where it went, the repo URL, that the Codex window is open and at what
reasoning effort, and that `.sessions/` holds the Claude conversation this came out of.

Two things worth adding that `/forkcode` does not need:

- **Verify it really started.** A Codex window that failed to launch looks like an
  empty terminal. If the fork matters, check within a minute or two that files have
  changed (`git -C <fork> status`) rather than assuming.
- **Nothing verifies Codex but you.** Green tests inside the fork are its own claim.
  When the fork reports done, come back with `/mergecode` and run the acceptance
  command yourself before folding it in.

Then return to the original work in this window. `forkcode sessions list` inside the
fork lists its Codex transcripts, and `/closecode` there exports them into
`.sessions/codex/`, so the fork's conversations come home with it.
