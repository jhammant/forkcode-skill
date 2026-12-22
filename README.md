# forkcode

Claude Code sessions drift. You open a window to build one thing, and an hour later
you are also building a skill, a helper tool, or a second feature in the same
conversation. Both go slowly. You keep the window open because closing it feels
like losing the plot, and by Friday there are eighteen windows and no idea which
one was doing what.

`forkcode` splits the second thing out into its own project and session, closes
windows without losing anything, merges forks back, and treats the agent
conversations as assets that live in the repo next to the code they produced.

![forkcode: fork a tangent into a worktree, resume it with `forkcode here`, merge it back](docs/forkcode.gif)

Four Claude Code skills and one dependency-free Python script:

| skill | what it does |
|---|---|
| `/forkcode` | Move the tangent into its own directory, git repo or worktree, GitHub repo if wanted, with a `FORK.md` handoff and the birth transcript. Opens a new Claude / Codex / Kimi session on it. |
| `/forkcodex` | The same fork, but the new window is Codex: sandboxed to the fork's directory, on a quota pool of its own. Adds the judgement Codex needs — when to hand work over, a handoff self-contained enough for an agent that cannot see the conversation, and an explicit reasoning effort. |
| `/closecode` | Wrap this window up: `STATE.md`, transcript exported into `.sessions/`, ideas drafted into [weave](https://github.com/jhammant/weave), commit, push, session archived, tab closed. `/closecode all` shows what every open window is doing. |
| `/mergecode` | Fold a fork back into its origin with its git history (`git subtree`) and its conversations. Worktree forks merge as branches. Into a repo others can read, only the work goes. |

```mermaid
flowchart LR
    A[Session drifts into a second thing] -->|/forkcode| B[New dir + repo or worktree<br/>FORK.md + .sessions/]
    B --> C[New agent window<br/>reads FORK.md]
    C -->|/closecode| D[STATE.md + transcript<br/>commit + push + tab closed]
    D -->|forkcode here / hook| C
    C -->|/mergecode| A
```

## Install

```bash
git clone https://github.com/jhammant/forkcode-skill.git ~/dev/skills/forkcode-skill
~/dev/skills/forkcode-skill/install.sh            # symlinks the skills, puts `forkcode` on PATH
~/dev/skills/forkcode-skill/install.sh --hook     # also: every new Claude session starts with `forkcode here`
```

Requirements: Python 3.9+, git, [`gh`](https://cli.github.com) for creating GitHub
repos, macOS with iTerm2 or Terminal for opening and closing windows (elsewhere the
command to run is printed instead). [claude-sessions](https://github.com/jhammant/claude-sessions)
is optional and powers the per-window overview.

## Usage

Inside a Claude Code session:

```text
/forkcode            fork the second thing out (it asks name, repo-or-worktree, visibility, agent)
/forkcodex           the same fork, handed to Codex (it asks name, repo-or-worktree, visibility, effort)
/closecode           wrap this window up and close it
/closecode all       what is every open window doing?
/mergecode           merge a fork back into this repo
```

From the shell:

```bash
forkcode inspect                                   # candidate files for a fork
forkcode create --name my-thing --spec FORK.md --file src/my_thing --visibility public
forkcode create --name my-feature --spec FORK.md --file src/feature --worktree
forkcode close --state STATE.md                    # ...and close this tab
forkcode merge --from ~/dev/my-thing
forkcode here                                      # what was being done in this directory + resume commands
forkcode sessions list|export|render               # the repo's transcripts
forkcode readers                                   # who can read this repo, and so whether its notes go into git
forkcode overview                                  # open windows, recent forks and closes
forkcode list
forkcode config set agent codex
```

### What `forkcode here` shows

Real output from this repository, which was itself forked out of a session in
`~/dev/skills` with `/forkcode`:

```text
here: ~/dev/skills/forkcode-skill

FORK.md: forkcode-skill — fork, close and merge Claude Code work without losing the conversation
  1. Run `./install.sh --hook` if not already done, open a new Claude session somewhere with
     history and confirm the `<forkcode-here>` block appears in context.
  2. Dogfood `/closecode` on a real window and `/mergecode` on a worktree fork; fix what
     is awkward.
  3. Ship-polish: README example output from a real run, a short GIF of `/forkcode`, then
     a LinkedIn post.

recent sessions here (1 shown, newest first):
  2026-09-10 13:03  claude Read FORK.md in this directory. It is the handoff from the session that forked … (this session)
                      claude --resume 115fd686-5f39-4844-ba5e-b3668a3391fa
```

With the hook installed this lands in Claude's context at the start of every
session in that directory, so "carry on" is a complete first message.

## Conversations as code assets

Every fork and close exports the transcript into `.sessions/`, and commits it when the repo is private:

```text
.sessions/
  INDEX.md                      date · agent · id · title · note
  claude/2026-09-10-354003c2.jsonl   raw, lossless
  claude/2026-09-10-354003c2.md      readable: user/assistant turns, tool calls as one-liners
  codex/2026-09-09-01a07df1.jsonl
  codex/2026-09-09-01a07df1.md
```

A fork starts life with the conversation it was born from. A close adds the session
that just ended. A merge indexes the fork's transcripts in the origin. `git log`
tells you who changed the code; `.sessions/` tells you why.

What gets removed on export, in order:

- `attachment` records: the harness's injected files (your CLAUDE.md, memories, skill
  bodies, hook output) travel in these, not in the conversation. Dropped whole.
- `<system-reminder>` blocks and hook output inside turns: replaced with a marker.
- Common secret shapes: API keys, GitHub and Slack tokens, AWS keys, private key blocks,
  bearer tokens, `password=` style assignments. Replaced with `[REDACTED]`.
- Email addresses, replaced with `[EMAIL]`.
- Your own terms: one per line in `~/.config/forkcode/private.txt`, literal or `/regex/`,
  case-insensitive. Private repo names, people, clients. Replaced with `[PRIVATE]`.

That is a net, not a guarantee: a transcript is everything the agent saw, including
tool output. So it is only committed to a repo nobody else can read.

### Repos other people can read

Before notes go into git, forkcode finds out who can read each remote. It asks `gh` about
GitHub and `glab` about GitLab. A remote that is a folder on your computer counts as private.
An address can't show whether a server is yours alone or your team's, so list the ones that
only you can read:

```bash
git config --global --add forkcode.privateHosts my-server
```

Give the `hostname` that `ssh -G` prints. An alias from `~/.ssh/config` doesn't count, because it
can lead somewhere else for another user or port.

If any remote is public, open to your whole organisation or can't be checked:

- `FORK.md`, `STATE.md`, the carried conventions and the transcripts stay on your computer in
  `.sessions/`. Git ignores new files there through `.git/info/exclude`, so the repo's own files
  don't change. That does nothing for a session file git already tracks: it stays in the repo, and
  `close` leaves your changes to it uncommitted. `forkcode here` still reads them.
- `create --visibility public` starts the README with the project's name and nothing else, and
  refuses a note given with `--file`. So does `--layout skill`, whoever can read it.
- `close` commits changes to files git already tracks, except notes. It lists new files instead of
  adding them.
- `close` asks the remote what it already has. It doesn't push new commits that hold notes, even
  if a later commit deleted them, or that have a message in which forkcode named a conversation
  or another project.
- `merge` leaves the fork's notes out, and the fork's name out of its commit message. If the fork's
  commits hold any notes, a worktree fork comes back as one commit and a separate repo is copied in
  without its history. It refuses while a note is staged in the origin, or staged in the worktree in
  another version than the one on disk.
- `merge` of a separate repo also leaves out a `README.md` that repeats a line of the handoff (older
  versions wrote the first one there) and links that lead out of the fork. It names what it left out.
- `create` refuses to take the handoff itself along: a `--spec` file that lies in a folder you give. In a
  worktree it may be there if the last commit has it with the same content.
- `create` refuses to move a folder with links that lead out of it, or that have a full path, because
  git would commit those paths. So does `--layout skill`, whoever can read it.

forkcode can't check a server when git has an ssh command of its own (`core.sshCommand`,
`GIT_SSH_COMMAND`), unless the address is a GitHub or GitLab one, or when `insteadOf` settings
change an address twice.

`close` only ever pushes the branch you are on: no tags and no other branches. It goes to the
branch of the same name, even when `push.default` is `upstream`, unless a push refspec you have set
sends it elsewhere.

`--commit-notes` commits notes anyway, and is remembered for that repo (`git config
forkcode.commitNotes true`). If you make a private repo public later, its old notes are still in
its history. Notes a repo already publishes stay there until you take them out with
`git rm --cached`, and even then its history keeps them.

forkcode knows a note by its name (`FORK.md`, `STATE.md`, anything in `.sessions/`) or by the
lines it writes into one. If you copy a note into a file with another name, that file is work
like any other.

## Worktree or new repo?

`--worktree` forks inside the same repository: a new branch checked out in
`../<repo>--<name>`, so two sessions edit the same project without touching each
other's files. The forked paths are removed from the origin branch until the merge,
so the origin session cannot keep editing them by accident. `forkcode merge` brings
them back with a `--no-ff` merge, taking the fork's version of those paths, and files
the fork's `FORK.md` and `STATE.md` under `.sessions/forks/<name>/` so the origin's
own notes are never overwritten. It refuses when a file that git doesn't track in the origin is
where the fork's version would be written.

The worktree's folder and branch are then removed. If the folder has files the origin has no equal
copy of, such as a local database that git ignores, the folder stays where it is. `merge` names them
(a dozen at most, and a count) and prints the command that removes the folder. Folders that tools
fill again by themselves, such as `node_modules`, `.venv` and `__pycache__`, don't count. `merge --dry-run`
says beforehand what happens to the folder and the branch. Use a worktree for a
sub-feature of the same product. Use a new repo when the thing is independently useful or
will be published.

## Config

`~/.config/forkcode/config.json`, shown and set with `forkcode config`:

| key | default | meaning |
|---|---|---|
| `base_dir` | `~/dev` | where new projects go |
| `org` | your `gh` login | GitHub owner for new repos |
| `agent` | `claude` | `claude`, `codex`, `kimi`, `none` |
| `launch` | `window` | `window`, `tab`, `print` |
| `license` | `mit` | `mit` or `none` |
| `close_delay` | `6` | seconds between the close summary and the tab closing |

Every fork, close and merge is appended to `~/.config/forkcode/events.jsonl`.

## Tests

```bash
python3 -m pytest tests/
```

They run in temporary folders without your git settings, and with stand-ins for `gh`, `glab`,
`ssh`, `bt` and `claude-sessions`.

## License

MIT
