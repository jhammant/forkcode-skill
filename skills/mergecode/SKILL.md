---
name: mergecode
description: Fold a project that was forked out with /forkcode back into its origin repo, keeping its git history and its conversations. Use for "/mergecode", "merge the fork back", "bring <project> back into this repo", "fold X in", "the fork is done, merge it", or to finish a worktree fork.
---

# mergecode — bring a fork back home

The inverse of `/forkcode`. Run it from the origin repository. A worktree fork
becomes a normal branch merge; a repo fork comes in with `git subtree add`, so its
commit history and its `.sessions/` transcripts survive the merge and are indexed in
the origin's `.sessions/INDEX.md`.

```bash
FORKCODE=~/.claude/skills/forkcode/scripts/forkcode
```

## Steps

1. **Find the fork.** `$FORKCODE list` shows every fork with its path. Read the fork's
   `FORK.md` and `STATE.md` (in `.sessions/` if the repo is public) so you can say what
   is coming back and whether it is finished.
2. **Both sides clean.** Merge refuses if either repo has uncommitted changes. If the
   fork is dirty, suggest `/closecode` in its window, or commit it here.
3. **Dry run, then confirm the destination.**

   ```bash
   $FORKCODE merge --from ~/dev/my-thing --dry-run
   $FORKCODE merge --from ~/dev/my-thing --dest packages/my-thing   # default dest is the fork's name
   ```

   Worktrees are detected automatically: `--no-ff` merge of the branch, then the
   worktree and branch are removed. The paths the fork took with it come back in the
   fork's version, and the fork's `FORK.md`/`STATE.md` are filed under
   `.sessions/forks/<name>/`; the origin keeps its own notes. Any other conflict aborts
   the merge and tells you to run `git merge` by hand.

   If others can read the origin, the fork's notes are filed in the same place but not
   committed, and a repo fork whose history holds notes is copied in without that history.
4. **Repo forks**: `--archive-repo` archives the GitHub repository afterwards (read-only,
   still visible). Ask before using it. `--copy` merges without history if subtree is
   unavailable or unwanted.
5. **Tidy the origin.** Mention the merged component in the origin README or docs where
   it belongs, and note the merge in STATE.md if the origin keeps one.
6. **Report**: what was merged, into which path, whether history was kept, that the fork
   directory is untouched until the user deletes it.
