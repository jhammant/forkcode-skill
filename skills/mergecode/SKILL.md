---
name: mergecode
description: Fold a project that was forked out with /forkcode back into its origin repo, keeping its git history and its conversations. Use for "/mergecode", "merge the fork back", "bring <project> back into this repo", "fold X in", "the fork is done, merge it", or to finish a worktree fork.
---

# mergecode — bring a fork back home

The inverse of `/forkcode`. Run it from the origin repository. A worktree fork
becomes a normal branch merge. A repo fork comes in with `git subtree add`, so its commit
history survives the merge. Its `.sessions/` transcripts come along and are indexed in the
origin's `.sessions/INDEX.md`. Into a repo others can read, no notes are committed, and
history that holds any stays behind (step 3).

```bash
FORKCODE=~/.claude/skills/forkcode/scripts/forkcode
```

## Steps

1. **Find the fork.** `$FORKCODE list` shows every fork with its path. Read the fork's
   `FORK.md` and `STATE.md` (in `.sessions/` if the repo is public) so you can say what
   is coming back and whether it is finished.
2. **Both sides clean.** Merge refuses if either repo has uncommitted changes, or if a
   worktree fork has files that are in no commit. Notes are the exception where they stay
   out of git: there a changed note doesn't stop the merge, but one that is staged in the
   origin does, and one staged in the worktree in another version than the one on disk.
   Merge also refuses when a file git doesn't track in the origin is where the fork's
   version would be written: that file is the user's, so ask before moving it. If the fork is dirty, suggest `/closecode` in its window, or commit it here.
3. **Dry run, then confirm the destination.**

   ```bash
   $FORKCODE merge --from ~/dev/my-thing --dry-run
   $FORKCODE merge --from ~/dev/my-thing --dest packages/my-thing   # default dest is the fork's name
   ```

   Worktrees are detected automatically: `--no-ff` merge of the branch, then the
   worktree and branch are removed. The paths the fork took with it come back in the
   fork's version, and the fork's `FORK.md`/`STATE.md` are filed under
   `.sessions/forks/<name>/`; the origin keeps its own notes. Any other conflict aborts
   the merge and prints the command to do it by hand.

   If the worktree has files the origin has no equal copy of (ignored ones, such as a local
   database, but not `node_modules`, `.venv` or caches), its folder and branch stay where they are. The script names up to a dozen,
   counts the rest, and prints the command that removes the folder. Give the user the names
   and that command. Don't run it unless they say so: it deletes those files. The dry run
   says beforehand what happens to the folder and the branch.

   If others can read the origin, the fork's notes are filed in the same place but not
   committed. If the fork's commits hold notes, a worktree fork comes back as one commit
   and its branch stays on this computer (the script prints how to delete it), and a repo
   fork is copied in without its history. A repo fork's `README.md` stays behind if it
   repeats a line of the handoff, and so do links that lead out of the fork. The script
   names them. If the README stayed behind, offer to write one from the code.
4. **Repo forks**: `--archive-repo` archives the GitHub repository afterwards (read-only,
   still visible). Ask before using it. `--copy` merges without history if subtree is
   unavailable or unwanted. A copy takes only what git tracks in the fork, and the script
   lists what stayed behind.
5. **Tidy the origin.** Mention the merged component in the origin README or docs where
   it belongs, and note the merge in STATE.md if the origin keeps one.
6. **Report**: what was merged, into which path, whether history was kept. A repo fork's
   directory is untouched until the user deletes it. For a worktree fork, say whether the
   folder and the branch are gone or still there, as the script printed it, with the files
   that kept the folder and the command that removes it.
