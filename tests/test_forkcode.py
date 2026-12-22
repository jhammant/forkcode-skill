"""End-to-end tests for the forkcode script. Everything runs in temp dirs with
FORKCODE_CONFIG_DIR pointed at a scratch config, and stand-ins for gh, glab, ssh, bt and
claude-sessions, so nothing touches ~/.config, ~/.claude, GitHub or a real project board.
Window opening is never exercised (--no-launch / --keep-open)."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "forkcode" / "scripts" / "forkcode"


def sh(cmd, cwd=None, env=None, check=True):
    p = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True)
    if check and p.returncode != 0:
        raise AssertionError(f"{cmd} failed:\n{p.stdout}\n{p.stderr}")
    return p


def git(cwd, *args):
    return sh(["git", *args], cwd=cwd).stdout.strip()


STAND_INS = {
    # `gh repo view` answers $VISIBILITY and fails when it is empty; `gh repo create` makes the remote and pushes
    "gh": """
        case "$1 $2" in
          "repo view") [ -n "$VISIBILITY" ] && echo "{\\"visibility\\": \\"$VISIBILITY\\"}" ;;
          "repo create")
            name=$3
            while [ $# -gt 0 ]; do [ "$1" = --source ] && src=$2; shift; done
            git -C "$src" remote add origin "git@github.com:$name.git" && git -C "$src" push -q -u origin HEAD ;;
          *) exit 1 ;;
        esac""",
    "glab": """[ -n "$VISIBILITY" ] && echo "{\\"visibility\\": \\"$VISIBILITY\\"}" """,
    # an ssh config with two aliases, and a server whose every repository is $REMOTE
    "ssh": """
        if [ "$1" = -G ]; then
          case "$2" in github-work) echo "hostname github.com" ;; homeserver) echo "hostname homeserver.lan" ;;
                       *) echo "hostname $2" ;; esac
          exit
        fi
        for last; do :; done
        eval "$(echo "$last" | sed "s#'.*'#'$REMOTE'#")" """,
    "bt": """echo "$*" >> "$CALLS"; echo '{"project": "p", "filed": [], "already_on_board": [], "flagged_dropped": []}'""",
    "claude-sessions": """echo "claude-sessions $*" >> "$CALLS" """,
}


@pytest.fixture
def env(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, body in STAND_INS.items():
        (bin_dir / name).write_text(f"#!/bin/sh\n{body}\n")
        (bin_dir / name).chmod(0o755)
    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir()
    projects = tmp_path / "claude-projects"
    projects.mkdir()
    codex = tmp_path / "codex-sessions"
    codex.mkdir()
    (cfg_dir / "config.json").write_text(json.dumps({
        "base_dir": str(tmp_path / "dev"),
        "skills_dir": str(tmp_path / "skills"),
        "claude_projects": str(projects),
        "codex_sessions": str(codex),
        "org": "testorg",
    }))
    e = dict(os.environ, FORKCODE_CONFIG_DIR=str(cfg_dir), CLAUDE_SETTINGS=str(tmp_path / "settings.json"),
             GIT_AUTHOR_NAME="T", GIT_AUTHOR_EMAIL="t@x", GIT_COMMITTER_NAME="T", GIT_COMMITTER_EMAIL="t@x",
             PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}", CALLS=str(tmp_path / "calls.log"),
             REMOTE=str(tmp_path / "remote.git"), VISIBILITY="")
    for name in ("ITERM_SESSION_ID", "GIT_SSH", "GIT_SSH_COMMAND"):
        e.pop(name, None)
    return e


def fk(args, cwd, env, check=True):
    return sh([sys.executable, str(SCRIPT), *args], cwd=cwd, env=env, check=check)


@pytest.fixture
def origin(tmp_path):
    """A git repo with a tracked tangent dir, a tracked unrelated file, and an untracked tangent file."""
    o = tmp_path / "origin"
    o.mkdir()
    git(o, "init", "-q", "-b", "main")
    git(o, "config", "user.email", "t@x")
    git(o, "config", "user.name", "T")
    (o / "main.py").write_text("print('origin')\n")
    (o / "tangent").mkdir()
    (o / "tangent" / "thing.py").write_text("print('tangent')\n")
    git(o, "add", "-A")
    git(o, "commit", "-q", "-m", "init")
    (o / "notes.md").write_text("# tangent notes\n")
    return o


@pytest.fixture
def spec(tmp_path):
    p = tmp_path / "FORK.md"
    p.write_text("# my-thing — a thing\n\n## Why this exists\nBecause.\n\n## Next steps\n1. Do the thing.\n")
    return p


def claude_slug(path):
    return str(path).replace("/", "-").replace(".", "-")


def write_transcript(projects, cwd, sid, title, extra_text=""):
    d = projects / claude_slug(cwd)
    d.mkdir(parents=True, exist_ok=True)
    lines = [
        {"type": "user", "sessionId": sid, "cwd": str(cwd), "timestamp": "2026-09-10T10:00:00Z",
         "message": {"role": "user", "content": title}},
        {"type": "assistant", "sessionId": sid, "cwd": str(cwd), "timestamp": "2026-09-10T10:00:05Z",
         "message": {"role": "assistant", "content": [
             {"type": "text", "text": "Sure. " + extra_text},
             {"type": "tool_use", "name": "Bash", "input": {"command": "ls"}}]}},
    ]
    (d / f"{sid}.jsonl").write_text("\n".join(json.dumps(l) for l in lines) + "\n")
    return d / f"{sid}.jsonl"


# ------------------------------------------------------------------ create ---

def test_create_moves_files_and_scaffolds(origin, spec, env, tmp_path):
    out = fk(["create", "--name", "my-thing", "--spec", str(spec), "--file", "tangent", "--file", "notes.md",
              "--visibility", "none", "--no-launch"], cwd=origin, env=env).stdout
    target = tmp_path / "dev" / "my-thing"
    assert (target / "tangent" / "thing.py").exists()
    assert (target / "notes.md").exists()
    assert not (origin / "tangent").exists() and not (origin / "notes.md").exists()
    fork_md = (target / "FORK.md").read_text()
    assert "## Provenance" in fork_md and "`tangent`" in fork_md and str(origin) in fork_md
    for f in ("README.md", "LICENSE", ".gitignore"):
        assert (target / f).exists()
    assert "MIT License" in (target / "LICENSE").read_text()
    assert git(target, "log", "--oneline").count("\n") == 0          # exactly one commit
    assert "fork my-thing" in git(target, "log", "-1", "--format=%s")
    assert "fork my-thing out" in git(origin, "log", "-1", "--format=%s")   # tracked removal committed
    assert git(origin, "status", "--porcelain") == ""                  # origin left clean
    assert "committed removal of 1 tracked path" in out
    events = [json.loads(l) for l in (tmp_path / "cfg" / "events.jsonl").read_text().splitlines()]
    assert events[-1]["kind"] == "fork" and events[-1]["name"] == "my-thing"


def test_create_copy_leaves_originals(origin, spec, env, tmp_path):
    fk(["create", "--name", "copied", "--spec", str(spec), "--file", "tangent", "--copy",
        "--visibility", "none", "--no-launch"], cwd=origin, env=env)
    assert (origin / "tangent" / "thing.py").exists()
    assert (tmp_path / "dev" / "copied" / "tangent" / "thing.py").exists()
    assert "init" == git(origin, "log", "-1", "--format=%s")


def test_create_skill_layout_symlinks(origin, spec, env, tmp_path):
    (origin / "tangent" / "SKILL.md").write_text("---\nname: my\n---\n")
    fk(["create", "--name", "my-skill", "--spec", str(spec), "--file", "tangent", "--layout", "skill",
        "--visibility", "none", "--no-launch"], cwd=origin, env=env)
    target = tmp_path / "dev" / "my-skill"
    assert (target / "skill" / "SKILL.md").exists() and (target / "skill" / "thing.py").exists()
    link = tmp_path / "skills" / "my"
    assert link.is_symlink() and link.resolve() == (target / "skill").resolve()


def test_create_worktree(origin, spec, env, tmp_path):
    (origin / "tangent" / "thing.py").write_text("print('tangent, uncommitted edit')\n")
    out = fk(["create", "--name", "feature", "--spec", str(spec), "--file", "notes.md", "--file", "tangent",
              "--worktree", "--no-launch"], cwd=origin, env=env).stdout
    wt = origin.parent / "origin--feature"
    assert wt.exists() and (wt / "FORK.md").exists() and (wt / "notes.md").exists()
    assert not (origin / "notes.md").exists() and not (origin / "tangent").exists()
    # tracked dir already checked out in the worktree: replaced, not nested, and the working copy wins
    assert not (wt / "tangent" / "tangent").exists()
    assert "uncommitted edit" in (wt / "tangent" / "thing.py").read_text()
    assert git(wt, "status", "--porcelain") == ""
    assert git(wt, "rev-parse", "--abbrev-ref", "HEAD") == "feat/feature"
    assert "feat/feature" in git(origin, "worktree", "list")
    assert git(origin, "log", "-1", "--format=%s") == "chore: fork feature out to branch feat/feature"
    assert not (wt / "LICENSE").exists()          # same repo: no scaffolding
    assert "branch feat/feature" in out


def test_create_dry_run_does_nothing(origin, spec, env, tmp_path):
    out = fk(["create", "--name", "dry", "--spec", str(spec), "--file", "tangent", "--dry-run", "--launch", "print"],
             cwd=origin, env=env).stdout
    assert "[dry-run]" in out
    assert not (tmp_path / "dev" / "dry").exists()
    assert (origin / "tangent").exists()


def test_create_refuses_existing_target_and_missing_file(origin, spec, env, tmp_path):
    (tmp_path / "dev" / "taken").mkdir(parents=True)
    p = fk(["create", "--name", "taken", "--spec", str(spec), "--no-launch"], cwd=origin, env=env, check=False)
    assert p.returncode == 1 and "already exists" in p.stderr
    p = fk(["create", "--name", "x", "--spec", str(spec), "--file", "nope", "--no-launch"], cwd=origin, env=env, check=False)
    assert p.returncode == 1 and "does not exist" in p.stderr


def test_create_exports_birth_session(origin, spec, env, tmp_path):
    write_transcript(tmp_path / "claude-projects", origin, "abcdef12-0000-0000-0000-000000000000",
                     "build the tangent", extra_text="token ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ123456")
    out = fk(["create", "--name", "born", "--spec", str(spec), "--visibility", "none", "--no-launch"],
             cwd=origin, env=env).stdout
    target = tmp_path / "dev" / "born"
    assert "abcdef12 — build the tangent" in out
    idx = (target / ".sessions" / "INDEX.md").read_text()
    assert "build the tangent" in idx and "origin session" in idx
    raw = (target / ".sessions" / "claude" / "2026-09-10-abcdef12.jsonl").read_text()
    md = (target / ".sessions" / "claude" / "2026-09-10-abcdef12.md").read_text()
    assert "ghp_" not in raw and "[REDACTED]" in raw
    assert "**User**" in md and "build the tangent" in md and "tool `Bash`" in md
    assert "Birth conversation" in (target / "FORK.md").read_text()
    assert "1 secret-looking string" in out


# ---------------------------------------------------------------- sessions ---

def test_sessions_list_export_and_here(origin, env, tmp_path):
    write_transcript(tmp_path / "claude-projects", origin, "11111111-aaaa-bbbb-cccc-000000000000", "first job")
    write_transcript(tmp_path / "claude-projects", origin, "22222222-aaaa-bbbb-cccc-000000000000", "second job")
    out = fk(["sessions", "list"], cwd=origin, env=env).stdout
    assert "first job" in out and "second job" in out and "2 session(s)" in out
    out = fk(["sessions", "export", "--id", "1111"], cwd=origin, env=env).stdout
    assert "exported claude 11111111" in out
    out = fk(["sessions", "export", "--id", "1111"], cwd=origin, env=env).stdout
    assert "nothing new" in out
    out = fk(["here"], cwd=origin, env=env).stdout
    assert "first job" in out and "claude --resume 22222222" in out
    hook = fk(["here", "--hook"], cwd=origin, env=env).stdout
    assert hook.startswith("<forkcode-here") and hook.rstrip().endswith("</forkcode-here>")
    empty = tmp_path / "empty"
    empty.mkdir()
    assert fk(["here", "--hook"], cwd=empty, env=env).stdout == ""


def test_here_reads_state_and_fork(origin, env):
    (origin / "STATE.md").write_text("# s\n\n## Next steps\n1. finish the thing\n")
    (origin / "FORK.md").write_text("# forky — does x\n\n## Next steps\n1. start here\n")
    out = fk(["here"], cwd=origin, env=env).stdout
    assert "finish the thing" in out and "forky — does x" in out and "start here" in out


# ------------------------------------------------------------------ close ---

def test_close_writes_state_exports_commits_pushes(origin, env, tmp_path):
    bare = tmp_path / "remote.git"
    sh(["git", "init", "-q", "--bare", str(bare)])
    git(origin, "remote", "add", "origin", str(bare))
    git(origin, "push", "-q", "-u", "origin", "main")
    write_transcript(tmp_path / "claude-projects", origin, "33333333-aaaa-bbbb-cccc-000000000000", "closing job")
    state = tmp_path / "STATE.md"
    state.write_text("# origin — state\n\n## Next steps\n1. ship\n")
    out = fk(["close", "--state", str(state), "--keep-open"], cwd=origin, env=env).stdout
    assert "STATE.md written" in out and "exported 1 transcript" in out and "pushed" in out
    assert "claude --resume 33333333" in out
    assert "forkcode close" in (origin / "STATE.md").read_text()
    assert git(origin, "status", "--porcelain") == ""
    assert "close session — closing job" in git(origin, "log", "-1", "--format=%s")
    assert git(bare, "log", "-1", "--format=%s") == git(origin, "log", "-1", "--format=%s")
    assert (origin / ".sessions" / "INDEX.md").exists()


def test_close_outside_git_only_reports(env, tmp_path):
    d = tmp_path / "plain"
    d.mkdir()
    out = fk(["close", "--keep-open"], cwd=d, env=env).stdout
    assert "not a repository" in out


# ------------------------------------------------- notes and other people ---

GITHUB = "git@github.com:testorg/thing.git"


@pytest.fixture
def shared(origin, env, tmp_path):
    """`origin`, pushed to a remote at the address given (GitHub by default). Returns what that remote now holds."""
    bare = tmp_path / "remote.git"
    sh(["git", "init", "-q", "--bare", "-b", "main", str(bare)])

    def connect(address=GITHUB):
        git(origin, "remote", "add", "origin", address)
        sh(["git", "push", "-q", "-u", "origin", "main"], cwd=origin, env=env)
        return lambda branch="main": git(bare, "ls-tree", "-r", "--name-only", branch).splitlines()
    return connect


def close(origin, env, tmp_path, *flags, note="# state\n\n## Next steps\n1. ring the client back\n"):
    state = tmp_path / "written-by-the-agent.md"
    state.write_text(note)
    return fk(["close", "--state", str(state), "--keep-open", *flags], cwd=origin, env=env).stdout


@pytest.mark.parametrize("visibility", ["PUBLIC", "INTERNAL", ""])
def test_close_keeps_notes_and_new_files_out_of_a_repo_others_may_read(origin, env, tmp_path, shared, visibility):
    env["VISIBILITY"] = visibility                                  # "" = gh can't say: not signed in, or offline
    remote = shared()
    write_transcript(tmp_path / "claude-projects", origin, "55555555-aaaa-bbbb-cccc-000000000000", "my private question")
    (origin / "main.py").write_text("print('better')\n")
    (origin / "scratch.txt").write_text("a working file\n")

    out = close(origin, env, tmp_path)

    assert remote() == ["main.py", "tangent/thing.py"]
    assert "better" in git(tmp_path / "remote.git", "show", "main:main.py")
    assert git(tmp_path / "remote.git", "log", "-1", "--format=%B") == "chore: close session"   # the title is what you asked
    assert "ring the client back" in (origin / ".sessions" / "STATE.md").read_text()
    assert (origin / ".sessions" / "INDEX.md").exists() and not (origin / "STATE.md").exists()
    assert "notes.md" in out and "scratch.txt" in out               # it says what it left out
    git(origin, "add", "-A")
    assert git(origin, "diff", "--cached", "--name-only").splitlines() == ["notes.md", "scratch.txt"]   # nor by accident later
    assert f"--state {origin / '.sessions' / 'STATE.md'}" in Path(env["CALLS"]).read_text()             # the board still hears


def test_close_commits_notes_and_new_files_in_a_private_repo(origin, env, tmp_path, shared):
    env["VISIBILITY"] = "PRIVATE"
    remote = shared()
    write_transcript(tmp_path / "claude-projects", origin, "66666666-aaaa-bbbb-cccc-000000000000", "closing job")

    close(origin, env, tmp_path)

    assert {"STATE.md", ".sessions/INDEX.md", "notes.md"} <= set(remote())
    assert git(tmp_path / "remote.git", "log", "-1", "--format=%s") == "chore: close session — closing job"


@pytest.mark.parametrize("address, visibility, committed", [
    ("git@github.com:testorg/thing.git", "PRIVATE", True),
    ("git@github-work:testorg/thing.git", "PUBLIC", False),         # an alias in ~/.ssh/config
    ("ssh://git@github.com/testorg/thing.git", "PUBLIC", False),
    ("git@gitlab.com:group/sub/thing.git", "private", True),
    ("git@gitlab.com:group/sub/thing.git", "public", False),
    ("git@homeserver:repos/thing.git", "", True),                   # a machine on your own network
    ("git@192.168.1.20:repos/thing.git", "", True),
    ("git@git.example.org:me/thing.git", "", False),                # somewhere it has no way to ask
])
def test_close_asks_whoever_hosts_the_repo(origin, env, tmp_path, shared, address, visibility, committed):
    env["VISIBILITY"] = visibility
    remote = shared(address)

    close(origin, env, tmp_path)

    assert ("STATE.md" in remote()) is committed


def test_one_remote_others_can_read_is_enough(origin, env, tmp_path, shared):
    remote = shared(str(tmp_path / "remote.git"))                    # the branch's own remote is a folder here...
    git(origin, "remote", "add", "github", GITHUB)                  # ...but its commits can also go to GitHub
    env["VISIBILITY"] = "PUBLIC"

    close(origin, env, tmp_path)

    assert remote() == ["main.py", "tangent/thing.py"]


def test_close_leaves_a_state_file_that_is_already_public_alone(origin, env, tmp_path, shared):
    (origin / "STATE.md").write_text("# published on purpose\n")
    git(origin, "add", "STATE.md")
    git(origin, "commit", "-q", "-m", "docs: state")
    env["VISIBILITY"] = "PUBLIC"
    shared()
    (origin / "STATE.md").write_text("# edited by hand, with something private\n")

    out = close(origin, env, tmp_path)

    assert git(tmp_path / "remote.git", "show", "main:STATE.md") == "# published on purpose"
    assert "something private" in (origin / "STATE.md").read_text()
    assert "STATE.md" in out.split("left out")[1]


def test_close_does_not_commit_notes_that_were_already_staged(origin, env, tmp_path, shared):
    env["VISIBILITY"] = "PUBLIC"
    remote = shared()
    (origin / "STATE.md").write_text("# staged by an agent\n")
    (origin / "new.py").write_text("staged on purpose\n")
    git(origin, "add", "STATE.md", "new.py")

    close(origin, env, tmp_path)

    assert remote() == ["main.py", "new.py", "tangent/thing.py"]


@pytest.mark.parametrize("how", ["added then deleted", "in a merge commit"])
def test_close_does_not_push_a_commit_that_carries_notes(origin, env, tmp_path, shared, how):
    env["VISIBILITY"] = "PUBLIC"
    remote = shared()
    before = git(tmp_path / "remote.git", "rev-parse", "main")
    if how == "added then deleted":
        (origin / "STATE.md").write_text("# private\n")
        git(origin, "add", "STATE.md")
        git(origin, "commit", "-q", "-m", "docs: state")
        git(origin, "rm", "-q", "STATE.md")
        git(origin, "commit", "-q", "-m", "docs: no state")
    else:
        git(origin, "checkout", "-q", "-b", "side")
        git(origin, "commit", "-q", "--allow-empty", "-m", "feat: side")
        git(origin, "checkout", "-q", "main")
        git(origin, "merge", "-q", "--no-ff", "--no-commit", "side")
        (origin / "FORK.md").write_text("# private\n")
        git(origin, "add", "FORK.md")
        git(origin, "commit", "-q", "-m", "feat: merge side")

    out = close(origin, env, tmp_path)

    assert git(tmp_path / "remote.git", "rev-parse", "main") == before and "main.py" in remote()
    assert "not pushed" in out and ("STATE.md" if how == "added then deleted" else "FORK.md") in out


def test_close_still_pushes_a_merge_of_notes_the_remote_already_has(origin, env, tmp_path, shared):
    env["VISIBILITY"] = "PUBLIC"
    shared()
    git(origin, "checkout", "-q", "-b", "side")
    (origin / "side.py").write_text("x = 1\n")
    git(origin, "add", "side.py")
    git(origin, "commit", "-q", "-m", "feat: side")
    git(origin, "checkout", "-q", "main")
    (origin / "STATE.md").write_text("# published on purpose\n")
    git(origin, "add", "STATE.md")
    git(origin, "commit", "-q", "-m", "docs: state")
    sh(["git", "push", "-q"], cwd=origin, env=env)
    git(origin, "checkout", "-q", "side")
    git(origin, "merge", "-q", "--no-edit", "main")

    out = close(origin, env, tmp_path)

    assert "not pushed" not in out
    assert "side.py" in git(tmp_path / "remote.git", "ls-tree", "-r", "--name-only", "side")


def test_commit_notes_overrides_and_is_remembered(origin, env, tmp_path, shared):
    env["VISIBILITY"] = "PUBLIC"
    remote = shared()

    close(origin, env, tmp_path, "--commit-notes")
    close(origin, env, tmp_path, note="# second time\n")

    assert "STATE.md" in remote()
    assert "second time" in git(tmp_path / "remote.git", "show", "main:STATE.md")


def test_create_public_publishes_the_work_and_not_the_notes(origin, spec, env, tmp_path):
    sh(["git", "init", "-q", "--bare", "-b", "main", env["REMOTE"]])
    (origin / "CLAUDE.md").write_text("# rules of a private project\n")
    write_transcript(tmp_path / "claude-projects", origin, "77777777-aaaa-bbbb-cccc-000000000000", "birth")

    out = fk(["create", "--name", "my-thing", "--spec", str(spec), "--file", "tangent", "--visibility", "public",
              "--no-launch"], cwd=origin, env=env).stdout

    fork = tmp_path / "dev" / "my-thing"
    assert git(Path(env["REMOTE"]), "ls-tree", "-r", "--name-only", "main").splitlines() == [
        ".gitignore", "LICENSE", "README.md", "tangent/thing.py"]
    assert ".sessions" not in (fork / "README.md").read_text() and "FORK.md" not in (fork / "README.md").read_text()
    notes = fork / ".sessions"
    assert "Provenance" in (notes / "FORK.md").read_text() and "rules of a private" in (notes / "CONVENTIONS.md").read_text()
    assert (notes / "STATE.md").exists() and (notes / "INDEX.md").exists()
    assert "Read .sessions/FORK.md" in out                          # what the new window is told
    assert git(fork, "status", "--porcelain") == ""
    assert "Next steps" not in fk(["here"], cwd=origin, env=env).stdout
    assert "Do the thing" in fk(["here"], cwd=fork, env=env).stdout


def test_a_worktree_fork_of_a_public_repo_keeps_its_notes_and_brings_them_back(origin, spec, env, tmp_path, shared):
    env["VISIBILITY"] = "PUBLIC"
    remote = shared()
    write_transcript(tmp_path / "claude-projects", origin, "88888888-aaaa-bbbb-cccc-000000000000", "birth")
    fk(["create", "--name", "feature", "--spec", str(spec), "--worktree", "--no-launch"], cwd=origin, env=env)
    wt = origin.parent / "origin--feature"
    (wt / "feature.py").write_text("x = 1\n")
    git(wt, "add", "-A")
    git(wt, "commit", "-q", "-m", "feat: feature")
    close(wt, env, tmp_path, note="# feature state\n")
    assert remote("feat/feature") == ["feature.py", "main.py", "tangent/thing.py"]

    out = fk(["merge", "--from", str(wt)], cwd=origin, env=env).stdout

    kept = origin / ".sessions" / "forks" / "feature"
    assert "feature state" in (kept / "STATE.md").read_text() and "Provenance" in (kept / "FORK.md").read_text()
    assert list(kept.glob("claude/*.md")) and ".sessions/forks/feature" in out
    assert not wt.exists() and (origin / "feature.py").exists()
    close(origin, env, tmp_path)
    assert remote() == ["feature.py", "main.py", "tangent/thing.py"]


def test_merging_a_repo_fork_into_a_public_repo_leaves_its_notes_behind(origin, spec, env, tmp_path, shared):
    env["VISIBILITY"] = "PUBLIC"
    remote = shared()
    write_transcript(tmp_path / "claude-projects", origin, "99999999-aaaa-bbbb-cccc-000000000000", "birth")
    fk(["create", "--name", "my-thing", "--spec", str(spec), "--file", "notes.md", "--visibility", "none", "--no-launch"],
       cwd=origin, env=env)
    fork = tmp_path / "dev" / "my-thing"
    assert git(fork, "ls-files", "FORK.md") == "FORK.md"            # private until now, so its notes are in its history

    out = fk(["merge", "--from", str(fork)], cwd=origin, env=env).stdout
    close(origin, env, tmp_path)

    assert not [p for p in remote() if "FORK.md" in p or "STATE.md" in p or ".sessions" in p]
    assert "my-thing/notes.md" in remote()
    assert "Provenance" in (origin / ".sessions" / "forks" / "my-thing" / "FORK.md").read_text()
    assert "without its history" in out


def test_exported_transcripts_are_ignored_in_a_public_repo(origin, env, tmp_path, shared):
    env["VISIBILITY"] = "PUBLIC"
    shared()
    write_transcript(tmp_path / "claude-projects", origin, "aaaaaaaa-aaaa-bbbb-cccc-000000000000", "a chat")

    fk(["sessions", "export"], cwd=origin, env=env)

    assert (origin / ".sessions" / "INDEX.md").exists()
    assert ".sessions" not in git(origin, "status", "--porcelain")


# ------------------------------------------------------------------ merge ---

def test_merge_worktree(origin, spec, env, tmp_path):
    (origin / "STATE.md").write_text("# origin state\n")
    git(origin, "add", "-A")
    git(origin, "commit", "-q", "-m", "docs: state")
    fk(["create", "--name", "feature", "--spec", str(spec), "--file", "notes.md", "--file", "tangent",
        "--worktree", "--no-launch"], cwd=origin, env=env)
    wt = origin.parent / "origin--feature"
    (wt / "feature.py").write_text("x = 1\n")
    (wt / "tangent" / "thing.py").write_text("print('edited in the fork')\n")   # deleted on main, edited here
    git(wt, "add", "-A")
    git(wt, "commit", "-q", "-m", "feat: feature")
    state = tmp_path / "fork-state.md"
    state.write_text("# feature state\n")
    fk(["close", "--state", str(state), "--keep-open", "--no-push"], cwd=wt, env=env)
    (origin / "main.py").write_text("print('origin moved on')\n")
    git(origin, "commit", "-q", "-am", "feat: origin work")
    out = fk(["merge", "--from", str(wt)], cwd=origin, env=env).stdout
    assert "merged feat/feature" in out and "filed under .sessions/forks/feature/" in out
    assert (origin / "feature.py").exists() and (origin / "notes.md").exists()
    assert "edited in the fork" in (origin / "tangent" / "thing.py").read_text()
    assert (origin / "notes.md").read_text() == "# tangent notes\n"                  # taken, untouched, still back
    assert (origin / "STATE.md").read_text() == "# origin state\n"                 # origin keeps its notes
    assert not (origin / "FORK.md").exists()                                       # fork's notes moved, not dropped in root
    assert "feature state" in (origin / ".sessions" / "forks" / "feature" / "STATE.md").read_text()
    assert "Provenance" in (origin / ".sessions" / "forks" / "feature" / "FORK.md").read_text()
    assert "merged worktree fork feature" in (origin / ".sessions" / "INDEX.md").read_text()
    assert git(origin, "status", "--porcelain") == ""
    assert git(origin, "log", "-1", "--format=%s") == "feat: merge feat/feature back"
    assert not wt.exists()
    assert "feat/feature" not in git(origin, "branch")


def test_merge_worktree_real_conflict_aborts_cleanly(origin, spec, env, tmp_path):
    fk(["create", "--name", "clash", "--spec", str(spec), "--worktree", "--no-launch"], cwd=origin, env=env)
    wt = origin.parent / "origin--clash"
    (wt / "main.py").write_text("print('fork version')\n")
    git(wt, "commit", "-q", "-am", "feat: fork edits main.py")
    (origin / "main.py").write_text("print('origin version')\n")
    git(origin, "commit", "-q", "-am", "feat: origin edits main.py")
    p = fk(["merge", "--from", str(wt)], cwd=origin, env=env, check=False)
    assert p.returncode == 1 and "merge conflict in main.py" in p.stderr
    assert git(origin, "status", "--porcelain", "--untracked-files=no") == ""       # merge aborted, tree clean
    assert "origin version" in (origin / "main.py").read_text()
    assert wt.exists()                                                             # nothing removed


def test_merge_repo_fork_with_history_and_sessions(origin, spec, env, tmp_path):
    write_transcript(tmp_path / "claude-projects", origin, "44444444-aaaa-bbbb-cccc-000000000000", "birth")
    fk(["create", "--name", "my-thing", "--spec", str(spec), "--file", "tangent", "--visibility", "none", "--no-launch"],
       cwd=origin, env=env)
    fork = tmp_path / "dev" / "my-thing"
    (fork / "more.py").write_text("y = 2\n")
    git(fork, "add", "-A")
    git(fork, "commit", "-q", "-m", "feat: more")
    p = fk(["merge", "--from", str(fork), "--dest", "vendor/my-thing", "--dry-run"], cwd=origin, env=env)
    assert "[dry-run]" in p.stdout and not (origin / "vendor").exists()
    out = fk(["merge", "--from", str(fork), "--dest", "vendor/my-thing"], cwd=origin, env=env).stdout
    assert (origin / "vendor" / "my-thing" / "more.py").exists()
    assert (origin / "vendor" / "my-thing" / "tangent" / "thing.py").exists()
    assert "merged" in out and git(origin, "status", "--porcelain", "--untracked-files=no") == ""
    assert "sessions of merged fork my-thing" in (origin / ".sessions" / "INDEX.md").read_text()
    assert fork.exists()                                             # fork dir is left alone
    log = git(origin, "log", "--format=%s")
    assert "merge my-thing back" in log
    if "with history" in out:
        assert "feat: more" in log                                   # subtree kept the fork's commits


def test_merge_refuses_dirty(origin, spec, env, tmp_path):
    fk(["create", "--name", "dirty", "--spec", str(spec), "--visibility", "none", "--no-launch"], cwd=origin, env=env)
    (origin / "main.py").write_text("changed\n")
    p = fk(["merge", "--from", str(tmp_path / "dev" / "dirty")], cwd=origin, env=env, check=False)
    assert p.returncode == 1 and "uncommitted" in p.stderr


# ------------------------------------------------------------- hook/config ---

def test_install_and_uninstall_hook(env, tmp_path):
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({"hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": "echo hi"}]}]}}))
    out = fk(["install-hook"], cwd=tmp_path, env=env).stdout
    assert "installed" in out
    d = json.loads(settings.read_text())
    cmds = [h["command"] for g in d["hooks"]["SessionStart"] for h in g["hooks"]]
    assert any("here --hook" in c for c in cmds) and "echo hi" in cmds
    assert "already installed" in fk(["install-hook"], cwd=tmp_path, env=env).stdout
    fk(["install-hook", "--uninstall"], cwd=tmp_path, env=env)
    d = json.loads(settings.read_text())
    cmds = [h["command"] for g in d["hooks"]["SessionStart"] for h in g["hooks"]]
    assert cmds == ["echo hi"]


def test_config_set_and_list(env, tmp_path):
    fk(["config", "set", "agent", "codex"], cwd=tmp_path, env=env)
    assert "agent            codex" in fk(["config"], cwd=tmp_path, env=env).stdout
    p = fk(["config", "set", "bogus", "1"], cwd=tmp_path, env=env, check=False)
    assert p.returncode == 1
    assert "no forkcode events yet" in fk(["list"], cwd=tmp_path, env=env).stdout


def test_scrub_removes_injected_context_emails_and_private_terms(env, tmp_path):
    (tmp_path / "cfg" / "private.txt").write_text("SecretProject\n/acme[ -]?corp/\n")
    src = tmp_path / "t.jsonl"
    src.write_text(json.dumps({"type": "user", "sessionId": "55555555-a", "cwd": str(tmp_path), "timestamp": "2026-09-10T10:00:00Z",
        "message": {"role": "user", "content": "mail me at jon@example.com <system-reminder>my CLAUDE.md says x</system-reminder> about SecretProject and Acme Corp\n\nSessionStart:startup hook success: quota is 40%"}}) + "\n"
        + json.dumps({"type": "attachment", "attachment": {"type": "instructions", "content": "# My private CLAUDE.md"}}) + "\n")
    out = fk(["sessions", "render", str(src)], cwd=tmp_path, env=env).stdout      # render is unscrubbed on purpose
    assert "SecretProject" in out
    d = tmp_path / "claude-projects" / (str(tmp_path).replace("/", "-").replace(".", "-"))
    d.mkdir(parents=True)
    src.rename(d / "55555555-aaaa-bbbb-cccc-000000000000.jsonl")
    fk(["sessions", "export", "--id", "5555"], cwd=tmp_path, env=env)
    raw = next((tmp_path / ".sessions" / "claude").glob("*.jsonl")).read_text()
    for leaked in ("CLAUDE.md", "jon@example.com", "SecretProject", "Acme Corp", "quota is 40%", "attachment"):
        assert leaked not in raw
    assert "[injected context removed]" in raw and "[EMAIL]" in raw and raw.count("[PRIVATE]") == 2
    assert "[hook output removed]" in raw and "mail me at" in raw


def test_scrub_keeps_jsonl_valid(env, tmp_path):
    """Escaped newlines before an address, decorators, and a reminder tag inside a code
    snippet must not corrupt records."""
    d = tmp_path / "claude-projects" / (str(tmp_path).replace("/", "-").replace(".", "-"))
    d.mkdir(parents=True)
    recs = [
        {"type": "user", "sessionId": "66666666-a", "cwd": str(tmp_path), "timestamp": "2026-09-10T10:00:00Z",
         "message": {"role": "user", "content": "config:\njon@example.com\n@pytest.fixture\ndef env(): pass"}},
        {"type": "assistant", "sessionId": "66666666-a", "cwd": str(tmp_path), "timestamp": "2026-09-10T10:00:01Z",
         "message": {"role": "assistant", "content": [
             {"type": "text", "text": 'code: text.startswith("<system-reminder>")'},
             {"type": "text", "text": "and later a real <system-reminder>secret</system-reminder> block"}]}},
    ]
    (d / "66666666-aaaa-bbbb-cccc-000000000000.jsonl").write_text("\n".join(json.dumps(r) for r in recs) + "\n")
    fk(["sessions", "export", "--id", "6666"], cwd=tmp_path, env=env)
    raw = next((tmp_path / ".sessions" / "claude").glob("*.jsonl")).read_text()
    parsed = [json.loads(l) for l in raw.splitlines() if l.strip()]
    assert len(parsed) == 2 and all(r["type"] in ("user", "assistant") for r in parsed)
    user_text = parsed[0]["message"]["content"]
    assert "jon@example.com" not in user_text and "[EMAIL]" in user_text and "@pytest.fixture" in user_text
    blocks = parsed[1]["message"]["content"]
    assert blocks[0]["text"] == 'code: text.startswith("<system-reminder>")'      # a lone tag in code is left alone
    assert "secret" not in blocks[1]["text"] and "[injected context removed]" in blocks[1]["text"]
