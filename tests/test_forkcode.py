"""End-to-end tests for the forkcode script. Everything runs in temp dirs with a scratch
home and config, stand-ins for gh, glab, ssh, bt and claude-sessions, and none of your git
settings or hooks. Git may only use local files and the stand-in for ssh. So nothing touches
~/.config, ~/.claude, GitHub or a real project board.
Window opening is never exercised (--no-launch / --keep-open)."""
import json
import os
import shutil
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
    # `gh repo view` says public or private for a repo with that name, else $VISIBILITY, and fails when that is empty.
    # `gh repo create` makes the remote, and pushes only with --push
    "gh": """
        case "$1 $2" in
          "repo view")
            echo "lookup: gh $*" >> "$CALLS"
            case "$3" in */public) v=PUBLIC ;; */private) v=PRIVATE ;; *) v=$VISIBILITY ;; esac
            [ -n "$v" ] && echo "{\\"visibility\\": \\"$v\\"}" ;;
          "repo create")
            name=$3
            while [ $# -gt 0 ]; do [ "$1" = --source ] && src=$2; [ "$1" = --push ] && push=1; shift; done
            git -C "$src" remote add origin "git@github.com:$name.git" && { [ -z "$push" ] || git -C "$src" push -q -u origin HEAD; } ;;
          *) exit 1 ;;
        esac""",
    "glab": """[ -n "$VISIBILITY" ] && echo "{\\"visibility\\": \\"$VISIBILITY\\"}" """,
    # an ssh config with two aliases, one of them another server for the user `team` and on port 2200, and a server that keeps x/public.git in public.git and everything else in $REMOTE
    "ssh": """
        if [ "$1" = -G ]; then
          echo "lookup: ssh $*" >> "$CALLS"
          for last; do :; done
          case "$* " in *" team@homeserver "*|*" 2200 "*homeserver" ") echo "hostname team.example.org"; exit ;; esac
          case "${last##*@}" in github-work) echo "hostname github.com" ;; homeserver) echo "hostname homeserver.lan" ;;
                       *) echo "hostname ${last##*@}" ;; esac
          exit
        fi
        for last; do :; done
        repo=${last#*\\'}; repo=$(dirname "$REMOTE")/$(basename "${repo%\\'}")
        [ -d "$repo" ] || repo=$REMOTE
        ${last%% *} "$repo" """,
    "bt": """echo "$*" >> "$CALLS"; echo '{"project": "p", "filed": [], "already_on_board": [], "flagged_dropped": []}'""",
    "claude-sessions": """echo "claude-sessions $*" >> "$CALLS" """,
    "osascript": "exit 1",      # no terminal to open a window in
}


@pytest.fixture(autouse=True)
def nothing_of_yours(tmp_path, monkeypatch):
    """The stand-ins, and none of the git settings, hooks or sign-ins of whoever runs this."""
    for folder in ("bin", "home", "no-hooks"):
        (tmp_path / folder).mkdir()
    for name, body in STAND_INS.items():
        (tmp_path / "bin" / name).write_text(f"#!/bin/sh\n{body}\n")
        (tmp_path / "bin" / name).chmod(0o755)
    for name in [n for n in os.environ if n.startswith("GIT_")] + ["ITERM_SESSION_ID", "XDG_CONFIG_HOME"]:
        monkeypatch.delenv(name, raising=False)
    for name, value in {
        "HOME": tmp_path / "home", "PATH": f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}",
        "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": 1, "GIT_TEMPLATE_DIR": tmp_path / "no-hooks",
        "GIT_ALLOW_PROTOCOL": "file:ssh", "GIT_SSH": tmp_path / "bin" / "ssh", "GIT_TERMINAL_PROMPT": 0,
        "GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@x", "GIT_COMMITTER_NAME": "T", "GIT_COMMITTER_EMAIL": "t@x",
        "REMOTE": tmp_path / "remote.git", "VISIBILITY": "", "CALLS": tmp_path / "calls.log",
    }.items():
        monkeypatch.setenv(name, str(value))
    # On a disk that can't run them, the real tools would be found instead.
    assert {name: shutil.which(name) for name in STAND_INS} == {name: str(tmp_path / "bin" / name) for name in STAND_INS}


@pytest.fixture
def env(tmp_path, nothing_of_yours):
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
    return dict(os.environ, FORKCODE_CONFIG_DIR=str(cfg_dir), CLAUDE_SETTINGS=str(tmp_path / "settings.json"))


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


def write_codex_transcript(tmp_path, cwd, sid, title):
    (tmp_path / "codex-sessions" / f"rollout-{sid}.jsonl").write_text("\n".join(json.dumps(l) for l in [
        {"type": "session_meta", "payload": {"id": sid, "cwd": str(cwd.resolve()), "timestamp": "2026-09-10T10:00:00Z"}},
        {"type": "response_item", "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": title}]}},
    ]) + "\n")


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


@pytest.mark.parametrize("layout, files", [
    ("project", ["tangent/thing.py", "tangent"]), ("project", ["tangent", "tangent/thing.py"]), ("project", ["notes.md", "notes.md"]),
    ("skill", ["tangent/thing.py", "other/thing.py"]), ("project", ["FORK.md"])])
def test_create_refuses_to_move_one_file_onto_another(origin, spec, env, tmp_path, layout, files):
    (origin / "other").mkdir()
    (origin / "other" / "thing.py").write_text("print('other')\n")
    (origin / "FORK.md").write_text("# not the handoff\n")

    p = fk(["create", "--name", "x", "--spec", str(spec), "--layout", layout, *(a for f in files for a in ("--file", f)),
            "--no-launch"], cwd=origin, env=env, check=False)

    assert p.returncode == 1 and p.stderr.startswith("forkcode: --file ") and "ename" in p.stderr
    assert all((origin / f).exists() for f in files) and not (tmp_path / "dev" / "x").exists()


@pytest.fixture
def mac(tmp_path):
    """Skips where STATE.md and state.md are two files."""
    if not (tmp_path / "HOME").exists():
        pytest.skip("names differ by case here")


@pytest.mark.parametrize("visibility", ["none", "public"])
def test_a_document_called_fork_md_is_not_written_over(origin, spec, env, tmp_path, visibility):
    (origin / "fork.md").write_text("# not the handoff\n")
    if visibility == "public":                                      # there the handoff goes into .sessions/, so nothing is in its way
        sh(["git", "init", "-q", "--bare", "-b", "main", env["REMOTE"]])

    p = fk(["create", "--name", "x", "--spec", str(spec), "--file", "fork.md", "--visibility", visibility, "--no-launch"],
           cwd=origin, env=env, check=False)

    kept = origin if visibility == "none" else tmp_path / "dev" / "x"
    assert (kept / "fork.md").read_text() == "# not the handoff\n"
    assert ("handoff" in p.stderr and p.returncode == 1) is (visibility == "none")


def test_a_handoff_in_a_folder_that_is_given_is_not_written_over(origin, spec, env, shared):
    env["VISIBILITY"] = "PUBLIC"
    shared()
    (origin / ".sessions").mkdir()
    (origin / ".sessions" / "FORK.md").write_text("# an earlier one\n")

    p = fk(["create", "--name", "x", "--spec", str(spec), "--file", ".sessions", "--worktree", "--no-launch"],
           cwd=origin, env=env, check=False)

    assert p.returncode == 1 and (origin / ".sessions" / "FORK.md").read_text() == "# an earlier one\n"


@pytest.mark.parametrize("how, refused", [
    (["--visibility", "public"], True), (["--visibility", "public", "--copy"], True), (["--layout", "skill"], True), (["--worktree"], True),
    (["--visibility", "none"], False), (["--visibility", "public", "--commit-notes"], False)])
def test_the_handoff_does_not_come_along_under_its_own_name(origin, env, tmp_path, shared, how, refused):
    env["VISIBILITY"] = "PUBLIC"
    if "--worktree" in how:
        shared()
    (origin / "tangent" / "handoff.md").write_text("# widget, for Secret Client\n")
    before = git(origin, "status", "--porcelain")

    p = fk(["create", "--name", "widget", "--spec", "tangent/handoff.md", "--file", "tangent", *how, "--no-launch"],
           cwd=origin, env=env, check=False)

    if refused:
        assert p.returncode == 1 and "tangent/handoff.md" in p.stderr and git(origin, "status", "--porcelain") == before
        assert not (tmp_path / "dev" / "widget").exists() and not (tmp_path / "origin--widget").exists()
    else:
        assert p.returncode == 0 and (tmp_path / "dev" / "widget" / "tangent" / "handoff.md").exists()


@pytest.mark.parametrize("plan", ["committed", "edited since", "staged since", "only staged", "edited since, --skip-worktree", "edited since, --assume-unchanged"])
@pytest.mark.parametrize("how", [[], ["--copy"]])
def test_a_handoff_the_repo_already_has_can_start_a_worktree(origin, env, tmp_path, shared, how, plan):
    env["VISIBILITY"] = "PUBLIC"
    (origin / "tangent" / "plan.md").write_text("# the plan\n")
    git(origin, "add", "tangent/plan.md")
    if plan != "only staged":
        git(origin, "commit", "-q", "-m", "docs: plan")
    if "--" in plan:
        git(origin, "update-index", plan.split(", ")[1], "tangent/plan.md")   # git status no longer names the edit
    if "since" in plan:
        (origin / "tangent" / "plan.md").write_text("# the plan\n\nBecause of Secret Client.\n")
    if plan == "staged since":
        git(origin, "add", "tangent/plan.md")
    shared()

    p = fk(["create", "--name", "widget", "--spec", "tangent/plan.md", "--file", "tangent", "--worktree", *how, "--no-launch"],
           cwd=origin, env=env, check=False)

    assert p.returncode == (0 if plan == "committed" else 1)
    assert (tmp_path / "origin--widget").exists() is (plan == "committed") and (origin / "tangent" / "plan.md").exists() is (
        plan != "committed" or how == ["--copy"])


def test_the_handoff_is_found_in_any_spelling_of_its_folder(origin, env, tmp_path, mac):
    (origin / "tangent" / "handoff.md").write_text("# widget, for Secret Client\n")

    p = fk(["create", "--name", "widget", "--spec", "Tangent/Handoff.md", "--file", "tangent", "--visibility", "public", "--no-launch"],
           cwd=origin, env=env, check=False)

    assert p.returncode == 1 and (origin / "tangent" / "handoff.md").exists() and not (tmp_path / "dev" / "widget").exists()


@pytest.mark.parametrize("on_disk", [None, "# another version\n"])
def test_close_does_not_lose_a_note_that_is_only_staged(origin, env, tmp_path, shared, on_disk):
    env["VISIBILITY"] = "PUBLIC"
    shared()
    (origin / "FORK.md").write_text("# staged\n")
    git(origin, "add", "-f", "FORK.md")
    (origin / "FORK.md").write_text(on_disk) if on_disk else (origin / "FORK.md").unlink()

    p = fk(["close", "--keep-open"], cwd=origin, env=env, check=False)

    assert p.returncode == 1 and "FORK.md" in p.stderr and git(origin, "show", ":FORK.md") == "# staged"


@pytest.mark.parametrize("layout, files", [("project", ["Tangent", "tangent/thing.py"]), ("skill", ["tangent/a\u0301.md", "other/\u00c1.md"])])
def test_names_are_compared_the_way_a_mac_does(origin, spec, env, tmp_path, mac, layout, files):
    (origin / "other").mkdir()
    for name in ("tangent/a\u0301.md", "other/\u00c1.md"):
        (origin / name).write_text(f"{name}\n")

    p = fk(["create", "--name", "x", "--spec", str(spec), "--layout", layout, *(a for f in files for a in ("--file", f)),
            "--no-launch"], cwd=origin, env=env, check=False)

    assert p.returncode == 1 and p.stderr.startswith("forkcode: --file ")
    assert all((origin / f).exists() for f in files) and not (tmp_path / "dev" / "x").exists()


def test_a_note_given_in_another_spelling_is_not_published(origin, spec, env, tmp_path, mac):
    (origin / "STATE.md").write_text("# private\n")

    p = fk(["create", "--name", "x", "--spec", str(spec), "--file", "state.md", "--visibility", "public", "--no-launch"],
           cwd=origin, env=env, check=False)

    assert p.returncode == 1 and "STATE.md" in os.listdir(origin) and not (tmp_path / "dev" / "x").exists()


@pytest.mark.parametrize("given", [".", ".git"])
def test_create_does_not_take_the_whole_repo(origin, spec, env, tmp_path, given):
    p = fk(["create", "--name", "x", "--spec", str(spec), "--file", given, "--copy", "--no-launch"], cwd=origin, env=env, check=False)

    assert p.returncode == 1 and "whole repo" in p.stderr and not (tmp_path / "dev" / "x").exists()


@pytest.mark.parametrize("on_disk", [None, "another version\n"])
def test_create_does_not_lose_what_is_only_staged(origin, spec, env, tmp_path, on_disk):
    new = origin / "tangent" / "new.py"
    new.write_text("only staged\n")
    git(origin, "add", "tangent")
    new.write_text(on_disk) if on_disk else new.unlink()

    p = fk(["create", "--name", "x", "--spec", str(spec), "--file", "tangent", "--no-launch"], cwd=origin, env=env, check=False)

    assert p.returncode == 1 and "tangent/new.py" in p.stderr
    assert git(origin, "show", ":tangent/new.py") == "only staged" and (origin / "tangent" / "thing.py").exists()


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


@pytest.mark.parametrize("agent", ["claude", "codex"])
def test_a_title_is_scrubbed_like_the_rest(origin, env, tmp_path, agent):
    (tmp_path / "cfg" / "private.txt").write_text("SecretProject\n")
    sid, asked = "77777777-aaaa-bbbb-cccc-000000000000", "ask me@example.com about SecretProject"
    if agent == "claude":
        write_transcript(tmp_path / "claude-projects", origin, sid, asked)
    else:
        write_codex_transcript(tmp_path, origin, sid, asked)

    fk(["close", "--sessions", "all", "--keep-open"], cwd=origin, env=env)

    committed = git(origin, "log", "-p", "--format=%B")
    assert "about [PRIVATE]" in committed and "SecretProject" not in committed and "me@example.com" not in committed


def test_sessions_that_begin_in_the_same_minute_are_all_exported(origin, env, tmp_path):
    for n in (1, 2):                                                # a Codex id begins with the time
        write_codex_transcript(tmp_path, origin, f"01a29e3e-e0d{n}-7ad2-a85a-7456714043a{n}", f"chat number {n}")
    fk(["sessions", "export"], cwd=origin, env=env)
    write_codex_transcript(tmp_path, origin, "01a29e3e-e0d3-7ad2-a85a-7456714043a3", "chat number 3")

    fk(["sessions", "export"], cwd=origin, env=env)

    kept = sorted(p.read_text().splitlines()[0] for p in (origin / ".sessions" / "codex").glob("*.md"))
    assert kept == ["# chat number 1", "# chat number 2", "# chat number 3"]
    assert "nothing new" in fk(["sessions", "export"], cwd=origin, env=env).stdout


def test_here_reads_state_and_fork(origin, env):
    (origin / "STATE.md").write_text("# s\n\n## Next steps\n1. finish the thing\n")
    (origin / "FORK.md").write_text("# forky — does x\n\n## Next steps\n1. start here\n")
    out = fk(["here"], cwd=origin, env=env).stdout
    assert "finish the thing" in out and "forky — does x" in out and "start here" in out


# ------------------------------------------------------------------ close ---

def test_close_writes_state_exports_commits_pushes(origin, env, tmp_path):
    bare = tmp_path / "remote.git"
    sh(["git", "init", "-q", "--bare", "-b", "main", str(bare)])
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


PUBLIC = "git@github.com:testorg/public.git"


@pytest.fixture
def public(tmp_path):
    """An empty public repo on GitHub, at PUBLIC. Returns the folder that stands in for it."""
    folder = tmp_path / "public.git"
    sh(["git", "init", "-q", "--bare", "-b", "main", str(folder)])
    return folder


def refs(folder):
    return git(folder, "for-each-ref", "--format=%(refname:short)").splitlines()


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
    ("ssh://git@ssh.github.com:443/testorg/thing.git", "PRIVATE", True),
    ("ssh://git@github.com:2222/testorg/thing.git", "PRIVATE", False),
    ("git@git.example.org:me/thing.git", "PRIVATE", False),         # somewhere it has no way to ask
    ("git@github.example.org:me/thing.git", "PRIVATE", False),      # not GitHub, whatever its name
    ("git@homeserver:repos/thing.git", "", False),                  # your own machine, or a server a team shares?
    ("git@192.168.1.20:repos/thing.git", "", False),
    ("git@git.corp.internal:team/thing.git", "", False),
    ("git@[2606:4700:4700::1111]:me/thing.git", "", False),
])
def test_close_asks_whoever_hosts_the_repo(origin, env, tmp_path, shared, address, visibility, committed):
    env["VISIBILITY"] = visibility
    remote = shared(address)

    close(origin, env, tmp_path)

    assert ("STATE.md" in remote()) is committed


@pytest.mark.parametrize("address, listed, committed", [
    ("git@git.example.org:me/thing.git", "Git.Example.org", True),
    ("git@homeserver:repos/thing.git", "nas homeserver.lan", True),  # by the name ~/.ssh/config gives it
    ("git@homeserver:repos/thing.git", "homeserver", False),         # and not by the alias, which can lead elsewhere
    ("team@homeserver:repos/thing.git", "homeserver homeserver.lan", False),
    ("git@github.com:testorg/public.git", "github.com", False),      # GitHub is always asked
])
def test_a_host_you_list_is_private(origin, env, tmp_path, shared, address, listed, committed):
    git(origin, "config", "forkcode.privateHosts", listed)
    remote = shared(address)

    close(origin, env, tmp_path)

    assert ("STATE.md" in remote()) is committed


@pytest.mark.parametrize("address", ["team@homeserver:repos/thing.git", "ssh://git@homeserver:2200/repos/thing.git"])
def test_ssh_is_asked_about_the_user_and_port_in_the_address(origin, env, tmp_path, shared, address):
    git(origin, "config", "forkcode.privateHosts", "homeserver.lan")    # the same name leads somewhere else for these
    remote = shared(address)

    close(origin, env, tmp_path)

    assert "STATE.md" not in remote()


def test_a_host_ssh_says_nothing_about_is_not_private(origin, env, tmp_path, shared):
    git(origin, "config", "forkcode.privateHosts", "homeserver homeserver.lan")
    remote = shared("git@homeserver:repos/thing.git")
    real = tmp_path / "bin" / "ssh"
    (tmp_path / "bin" / "ssh-real").write_bytes(real.read_bytes())
    (tmp_path / "bin" / "ssh-real").chmod(0o755)
    real.write_text(f'#!/bin/sh\n[ "$1" = -G ] && exit 255\nexec {tmp_path / "bin" / "ssh-real"} "$@"\n')

    close(origin, env, tmp_path)

    assert "STATE.md" not in remote()


@pytest.mark.parametrize("address, committed", [("git@homeserver:repos/thing.git", False), (
    "git@github-work:testorg/private.git", False), ("git@github.com:testorg/private.git", True)])
@pytest.mark.parametrize("setting", ["core.sshCommand", "GIT_SSH_COMMAND", "GIT_SSH"])
def test_an_ssh_command_of_your_own_may_go_anywhere(origin, env, tmp_path, shared, setting, address, committed):
    git(origin, "config", "forkcode.privateHosts", "homeserver.lan")
    remote = shared(address)
    mine = tmp_path / "mine" / "ssh"
    mine.parent.mkdir()
    shutil.copy(tmp_path / "bin" / "ssh", mine)
    if setting == "core.sshCommand":
        git(origin, "config", setting, str(mine))
    else:
        env[setting] = str(mine)

    close(origin, env, tmp_path)

    assert ("STATE.md" in remote()) is committed


def test_a_lookup_that_fails_once_is_tried_again(origin, env, tmp_path, shared):
    remote = shared()
    (tmp_path / "bin" / "gh").write_text(
        f'#!/bin/sh\n[ -e "{tmp_path}/asked" ] && echo \'{{"visibility": "PRIVATE"}}\' || {{ touch "{tmp_path}/asked"; exit 1; }}\n')

    close(origin, env, tmp_path)

    assert "STATE.md" in remote()


def test_a_push_address_that_leads_nowhere_is_not_private(origin, env, tmp_path, shared):
    shared("git@github.com:testorg/public.git")
    git(origin, "remote", "set-url", "--push", "origin", "DISABLED")    # how people switch pushing off

    close(origin, env, tmp_path)

    assert git(origin, "ls-files", "STATE.md") == ""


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
    assert "left out STATE.md, because notes stay on this computer" in out      # and it doesn't say to commit it by hand


def test_close_pushes_the_removal_of_a_published_note(origin, env, tmp_path, shared):
    (origin / "STATE.md").write_text("# published by mistake\n")
    git(origin, "add", "STATE.md")
    git(origin, "commit", "-q", "-m", "docs: state")
    env["VISIBILITY"] = "PUBLIC"
    remote = shared()
    (origin / "STATE.md").unlink()

    close(origin, env, tmp_path)

    assert remote() == ["main.py", "tangent/thing.py"]


def test_files_that_only_sound_like_notes_are_work(origin, env, tmp_path, shared):
    env["VISIBILITY"] = "PUBLIC"
    pages = [origin / "docs" / "state.md", origin / "CONVENTIONS.md"]
    pages[0].parent.mkdir()
    for page in pages:
        page.write_text("# How we do it here\n")
    git(origin, "add", "docs", "CONVENTIONS.md")
    git(origin, "commit", "-q", "-m", "docs: pages")
    shared()
    for page in pages:
        page.write_text("# How we do it now\n")

    close(origin, env, tmp_path)

    for page in ("docs/state.md", "CONVENTIONS.md"):
        assert git(tmp_path / "remote.git", "show", f"main:{page}") == "# How we do it now"


def test_notes_are_recognised_in_any_spelling(origin, env, tmp_path, shared):
    env["VISIBILITY"] = "PUBLIC"
    remote = shared()
    (origin / ".Sessions").mkdir()
    (origin / ".Sessions" / "INDEX.md").write_text("| my private question |\n")
    (origin / "state.md").write_text("# state\n\n---\n_Updated by `forkcode close` on 2026-09-10_\n")
    git(origin, "add", ".Sessions", "state.md")
    git(origin, "commit", "-q", "-m", "docs: notes")

    out = close(origin, env, tmp_path)

    assert remote() == ["main.py", "tangent/thing.py"]
    assert ".Sessions/INDEX.md" in out.split("not pushed")[1] and "state.md" in out.split("not pushed")[1]


def test_rules_carried_from_another_project_stay_out(origin, spec, env, tmp_path, public):
    (origin / "CLAUDE.md").write_text("# rules of a private project\n")
    fk(["create", "--name", "my-thing", "--spec", str(spec), "--no-sessions", "--visibility", "none", "--no-launch"],
       cwd=origin, env=env)                                         # on this computer only, so its notes are committed
    fork = tmp_path / "dev" / "my-thing"
    git(fork, "remote", "add", "origin", PUBLIC)
    carried = fork / "CONVENTIONS.md"
    carried.write_text(carried.read_text() + "and a new rule\n")

    out = close(fork, env, tmp_path)

    assert "and a new rule" not in git(fork, "show", "HEAD:CONVENTIONS.md")
    assert refs(public) == [] and "CONVENTIONS.md" in out.split("not pushed")[1]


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


@pytest.mark.parametrize("why", ["you said to commit them", "no remote"])
def test_close_asks_nobody_when_the_answer_changes_nothing(origin, env, tmp_path, shared, why):
    if why == "you said to commit them":
        shared("git@github-work:testorg/public.git")
        git(origin, "config", "forkcode.commitNotes", "true")

    close(origin, env, tmp_path, "--no-push")

    assert git(origin, "ls-files", "STATE.md") == "STATE.md"
    assert "lookup:" not in Path(env["CALLS"]).read_text()


def test_the_first_commit_knows_where_the_branch_is_pushed(env, tmp_path, public):
    new = tmp_path / "new"
    sh(["git", "init", "-q", "-b", "main", str(new)])
    sh(["git", "init", "-q", "--bare", "-b", "main", env["REMOTE"]])
    git(new, "remote", "add", "origin", env["REMOTE"])              # the only remote is a folder here
    git(new, "config", "branch.main.pushRemote", PUBLIC)
    (new / "main.py").write_text("x = 1\n")
    git(new, "add", "main.py")

    close(new, env, tmp_path)

    assert git(new, "ls-tree", "-r", "--name-only", "HEAD") == "main.py" and refs(public) == []


def test_close_does_not_push_to_an_address_git_changes_twice(origin, env, tmp_path, shared, public):
    (origin / "STATE.md").write_text("# private\n")
    git(origin, "add", "STATE.md")
    git(origin, "commit", "-q", "-m", "docs: state")
    mirror = str(tmp_path / "remote.git")
    shared(mirror)                                                  # it has the notes, and a push doesn't go there
    git(origin, "remote", "set-url", "origin", "git@github.com:testorg/first.git")
    git(origin, "config", f"url.{PUBLIC}.insteadOf", "git@github.com:testorg/first.git")
    git(origin, "config", f"url.{mirror}.insteadOf", PUBLIC)

    out = close(origin, env, tmp_path)

    assert refs(public) == [] and "a second time" in out.split("not pushed")[1]


@pytest.mark.parametrize("login", ["me:hunter2", "hunter2"])
def test_a_password_in_an_address_is_not_printed(origin, env, tmp_path, shared, login):
    shared(str(tmp_path / "remote.git"))
    address = f"https://{login}@git.example.org/thing.git"
    git(origin, "config", "branch.main.pushRemote", address)
    said = close(origin, env, tmp_path) + fk(["readers"], cwd=origin, env=env, check=False).stdout
    assert said.count("https://git.example.org/thing.git") == 2 and "hunter2" not in said

    git(origin, "config", "branch.main.pushRemote", "origin")
    git(origin, "config", "forkcode.commitNotes", "true")
    git(origin, "remote", "set-url", "origin", address)
    (tmp_path / "bin" / "git").write_text(                          # a git that names the address when a push fails
        f'#!/bin/sh\n[ "$1" = push ] && {{ echo "{"x" * 180} {address}" >&2; exit 1; }}\nexec {shutil.which("git")} "$@"\n')
    (tmp_path / "bin" / "git").chmod(0o755)
    said = close(origin, env, tmp_path)
    assert "push failed" in said and "hun" not in said.split("push failed")[1]      # nor the part of it that fits in the message


@pytest.mark.parametrize("setting", ["branch.main.pushRemote", "remote.pushDefault"])
def test_close_does_not_push_to_an_address_that_is_no_remote(origin, env, tmp_path, shared, public, setting):
    remote = shared(str(tmp_path / "remote.git"))                   # the only remote is a folder here...
    git(origin, "config", setting, PUBLIC)                          # ...but this is where git would push

    out = close(origin, env, tmp_path)

    assert refs(public) == [] and "not pushed" in out
    assert "STATE.md" not in remote() and git(origin, "ls-files", "STATE.md") == ""


@pytest.mark.parametrize("why", ["it pushes nowhere", "it pushes to itself", "no branch"])
def test_close_does_not_push_somewhere_else_instead(origin, env, tmp_path, shared, why):
    shared(str(tmp_path / "remote.git"))
    if why == "no branch":
        git(origin, "checkout", "-q", "--detach")
    elif why == "it pushes to itself":
        git(origin, "config", "branch.main.pushRemote", ".")
    else:
        git(origin, "config", "branch.main.pushRemote", "no-push")   # how people switch pushing off
    (origin / "main.py").write_text("print('better')\n")

    out = close(origin, env, tmp_path)

    assert "better" not in git(tmp_path / "remote.git", "show", "main:main.py")
    reason = {"it pushes nowhere": "no-push", "it pushes to itself": "this repo itself", "no branch": "no branch"}[why]
    assert reason in out.split("not pushed")[1]


def test_a_branch_that_follows_another_one_here_still_goes_to_origin(origin, env, tmp_path, shared):
    remote = shared(str(tmp_path / "remote.git"))
    git(origin, "checkout", "-q", "-b", "side", "--track", "main")  # its remote is "." too, and nobody chose where it is pushed

    close(origin, env, tmp_path)

    assert "STATE.md" in remote("side")


@pytest.mark.parametrize("key, value", [
    ("remote.origin.push", "refs/heads/*:refs/heads/*"), ("push.default", "matching"), ("push.followTags", "true")])
def test_close_pushes_the_branch_you_are_on_and_nothing_else(origin, env, tmp_path, shared, key, value):
    env["VISIBILITY"] = "PUBLIC"
    shared()
    git(origin, "push", "-q", "origin", "main:side")
    git(origin, "checkout", "-q", "-b", "side")
    (origin / "STATE.md").write_text("# private\n")
    git(origin, "add", "STATE.md")
    git(origin, "commit", "-q", "-m", "docs: state")
    git(origin, "checkout", "-q", "main")
    git(origin, "tag", "-a", "v1", "-m", "ring the client back")
    git(origin, "config", key, value)
    (origin / "main.py").write_text("print('better')\n")

    close(origin, env, tmp_path)

    server = tmp_path / "remote.git"
    assert "better" in git(server, "show", "main:main.py")
    assert refs(server) == ["main", "side"] and "STATE.md" not in git(server, "ls-tree", "--name-only", "side")


def test_close_pushes_to_the_name_the_remote_gives_the_branch(origin, env, tmp_path):
    folder = tmp_path / "remote.git"                                # one backup repo for many projects, and no origin
    sh(["git", "init", "-q", "--bare", "-b", "main", str(folder)])
    git(origin, "remote", "add", "backup", str(folder))
    git(origin, "config", "remote.backup.push", "refs/heads/*:refs/heads/thing/*")
    git(origin, "branch", "unfinished")

    close(origin, env, tmp_path)

    assert refs(folder) == ["thing/main"]


@pytest.mark.parametrize("now", ["also goes to a public repo", "is a public repo"])
def test_close_checks_what_the_remote_really_has(origin, env, tmp_path, shared, public, now):
    shared(str(tmp_path / "remote.git"))
    close(origin, env, tmp_path)                                    # nobody else can read it, so the notes are pushed
    if now == "is a public repo":                                   # git still remembers what the old one had
        git(origin, "remote", "set-url", "origin", PUBLIC)
    else:
        for address in (str(tmp_path / "remote.git"), PUBLIC):
            git(origin, "remote", "set-url", "--add", "--push", "origin", address)

    out = close(origin, env, tmp_path, note="# later\n")

    assert refs(public) == [] and "STATE.md" in out.split("not pushed")[1]


def test_close_sees_notes_in_the_first_commit(origin, env, tmp_path, public):
    (origin / "STATE.md").write_text("# private\n")
    git(origin, "add", "STATE.md")
    git(origin, "commit", "-q", "--amend", "-m", "init")
    git(origin, "config", "log.showRoot", "false")                  # `git log` then lists no files for it
    git(origin, "remote", "add", "origin", PUBLIC)

    out = close(origin, env, tmp_path)

    assert refs(public) == [] and "STATE.md" in out.split("not pushed")[1]


def test_close_does_not_push_when_git_cannot_say_what_would_go(origin, env, tmp_path, shared):
    env["VISIBILITY"] = "PUBLIC"
    shared()
    (origin / "main.py").write_text("print('better')\n")
    (tmp_path / "bin" / "git").write_text(
        '#!/bin/sh\ncase " $* " in *" log "*|*" rev-list "*) echo "fatal: bad object" >&2; exit 128 ;; esac\n'
        f'exec {shutil.which("git")} "$@"\n')
    (tmp_path / "bin" / "git").chmod(0o755)

    out = close(origin, env, tmp_path)

    assert "better" not in git(tmp_path / "remote.git", "show", "main:main.py")
    assert "bad object" in out.split("not pushed")[1]


@pytest.mark.parametrize("message, reveals", [
    ("chore: close session — my private question", True),           # what `close` and `create` write in a private repo
    ("chore: fork my-thing from secret-client", True),
    ("feat: all of it\n\n* chore: close session — my private question", True),   # what squashing the commits leaves behind
    ("chore: close session — checkpoint", False),
    ("feat: merge secret-client back from its own repo", True),    # what `merge` wrote
    ("chore: index sessions of merged fork secret-client", True),
    ("feat: merge feat/secret-client back", True),
    ("feat: merge the two parsers and give the flag back", False),
])
def test_close_does_not_push_a_message_that_names_a_conversation(origin, env, tmp_path, shared, message, reveals):
    env["VISIBILITY"] = "PUBLIC"
    shared()
    git(origin, "commit", "-q", "--allow-empty", "-m", message)

    out = close(origin, env, tmp_path)

    assert ("not pushed" in out) is reveals
    assert (message in git(tmp_path / "remote.git", "log", "--format=%B")) is not reveals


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
    (origin / "tangent" / "STATE.md").write_text("# notes that were in the folder\n")
    write_transcript(tmp_path / "claude-projects", origin, "77777777-aaaa-bbbb-cccc-000000000000", "birth")

    out = fk(["create", "--name", "my-thing", "--spec", str(spec), "--file", "tangent", "--visibility", "public",
              "--no-launch"], cwd=origin, env=env).stdout

    fork = tmp_path / "dev" / "my-thing"
    assert git(Path(env["REMOTE"]), "ls-tree", "-r", "--name-only", "main").splitlines() == [
        ".gitignore", "LICENSE", "README.md", "tangent/thing.py"]
    assert (fork / "README.md").read_text() == "# my-thing\n"       # the first line of the handoff is private too
    assert "left out tangent/STATE.md" in out
    notes = fork / ".sessions"
    assert "Provenance" in (notes / "FORK.md").read_text() and "rules of a private" in (notes / "CONVENTIONS.md").read_text()
    assert (notes / "STATE.md").exists() and (notes / "INDEX.md").exists()
    assert "Read .sessions/FORK.md" in out                          # what the new window is told
    assert git(fork, "status", "--porcelain") == "?? tangent/STATE.md"
    assert "Next steps" not in fk(["here"], cwd=origin, env=env).stdout
    assert "Do the thing" in fk(["here"], cwd=fork, env=env).stdout


def test_create_public_refuses_to_take_a_transcript(origin, spec, env, tmp_path):
    chat = origin / ".sessions" / "claude" / "chat.md"
    chat.parent.mkdir(parents=True)
    chat.write_text("# a chat\n")

    p = fk(["create", "--name", "my-skill", "--layout", "skill", "--spec", str(spec), "--file", ".sessions/claude/chat.md",
            "--visibility", "public", "--no-launch"], cwd=origin, env=env, check=False)   # it would become skill/chat.md

    assert p.returncode == 1 and "chat.md" in p.stderr
    assert chat.exists() and not (tmp_path / "dev" / "my-skill").exists()


def test_a_skill_does_not_take_a_transcript(origin, spec, env, tmp_path):
    chat = origin / ".sessions" / "claude" / "chat.md"
    chat.parent.mkdir(parents=True)
    chat.write_text("# a chat\n")
    create = ["create", "--name", "my-skill", "--layout", "skill", "--spec", str(spec), "--file", "tangent",
              "--file", ".sessions/claude/chat.md", "--visibility", "none", "--no-launch"]

    p = fk(create, cwd=origin, env=env, check=False)                # a merge would take skill/chat.md for work

    assert p.returncode == 1 and "chat.md" in p.stderr
    assert chat.exists() and (origin / "tangent").exists() and not (tmp_path / "dev" / "my-skill").exists()
    fk([*create, "--commit-notes"], cwd=origin, env=env)
    assert (tmp_path / "dev" / "my-skill" / "skill" / "chat.md").exists()


@pytest.fixture
def links(origin):
    """Links in the tangent: one inside it, and three to a transcript outside it."""
    chat = origin / ".sessions" / "chat.md"
    chat.parent.mkdir()
    chat.write_text("my private question\n")
    for name, to in {"same.py": "thing.py", "discussion.md": "../.sessions/chat.md", "whole.md": chat, "chats": "../.sessions"}.items():
        (origin / "tangent" / name).symlink_to(to)
    return ["chats", "discussion.md", "whole.md"]


@pytest.mark.parametrize("layout", ["project", "skill"])
def test_a_copied_folder_does_not_bring_what_its_links_point_at(origin, spec, env, tmp_path, links, layout):
    sh(["git", "init", "-q", "--bare", "-b", "main", env["REMOTE"]])
    (origin / "tangent" / "SKILL.md").write_text("# my skill\n")

    out = fk(["create", "--name", "my-thing", "--spec", str(spec), "--file", "tangent", "--copy", "--layout", layout,
              "--visibility", "public", "--no-launch"], cwd=origin, env=env).stdout

    folder = tmp_path / "dev" / "my-thing" / ("tangent" if layout == "project" else "skill")
    assert sorted(p.name for p in folder.iterdir()) == ["SKILL.md", "same.py", "thing.py"]
    assert os.readlink(folder / "same.py") == "thing.py"
    assert all(f"tangent/{name}" in out.split("left out")[1] for name in links)
    assert "private question" not in git(Path(env["REMOTE"]), "log", "-p", "--all")


@pytest.mark.parametrize("how", [["--visibility", "public"], ["--layout", "skill"], ["--worktree"]])
def test_a_moved_folder_does_not_publish_where_its_links_point(origin, spec, env, tmp_path, shared, links, how):
    env["VISIBILITY"] = "PUBLIC"
    shared()

    p = fk(["create", "--name", "my-thing", "--spec", str(spec), "--file", "tangent", *how, "--no-launch"],
           cwd=origin, env=env, check=False)

    assert p.returncode == 1 and all(f"tangent/{name}" in p.stderr for name in links) and "same.py" not in p.stderr
    assert (origin / "tangent" / "whole.md").is_symlink() and git(origin, "log", "--format=%s") == "init"
    assert not (tmp_path / "dev" / "my-thing").exists() and not (origin.parent / "origin--my-thing").exists()


def test_a_worktree_takes_the_links_the_repo_already_has(origin, spec, env, shared, links):
    env["VISIBILITY"] = "PUBLIC"
    git(origin, "add", "tangent")
    git(origin, "commit", "-q", "-m", "docs: links")
    shared()

    fk(["create", "--name", "feature", "--spec", str(spec), "--file", "tangent", "--worktree", "--no-launch"], cwd=origin, env=env)

    assert (origin.parent / "origin--feature" / "tangent" / "whole.md").is_symlink()


def test_a_worktree_keeps_the_links_its_branch_already_has(origin, spec, env, links):
    git(origin, "add", "tangent/discussion.md")
    git(origin, "commit", "-q", "-m", "docs: a link")

    fk(["create", "--name", "feature", "--spec", str(spec), "--file", "tangent", "--copy", "--worktree", "--no-launch"],
       cwd=origin, env=env)

    wt = origin.parent / "origin--feature"
    assert os.readlink(wt / "tangent" / "discussion.md") == "../.sessions/chat.md" and not (wt / "tangent" / "chats").is_symlink()
    assert git(wt, "diff", "--name-status", "main", "--", "tangent") == "A\ttangent/same.py"


def test_merging_a_folder_leaves_out_links_that_lead_out_of_it(origin, env, tmp_path, links):
    folder = tmp_path / "plain"
    shutil.copytree(origin / "tangent", folder, symlinks=True)
    (folder / "discussion.md").unlink()
    (folder / "discussion.md").symlink_to("../origin/.sessions/chat.md")
    (folder / ".git").mkdir()                                       # not a repo, and not to be taken for one later

    out = fk(["merge", "--from", str(folder)], cwd=origin, env=env).stdout

    assert git(origin, "ls-files", "plain").splitlines() == ["plain/same.py", "plain/thing.py"]
    assert "discussion.md" in out.split("left out")[1] and "private question" not in git(origin, "log", "-p")


@pytest.fixture
def private_repo_that_is_public(env, tmp_path, public):
    """Git settings that send a push for testorg/private to the public repo."""
    settings = tmp_path / "gitconfig"
    settings.write_text(f'[url "{PUBLIC}"]\n\tinsteadOf = git@github.com:testorg/private.git\n')
    env["GIT_CONFIG_GLOBAL"] = str(settings)
    return public


def test_create_private_pushes_the_notes(origin, spec, env, tmp_path):
    sh(["git", "init", "-q", "--bare", "-b", "main", env["REMOTE"]])

    out = fk(["create", "--name", "private", "--spec", str(spec), "--visibility", "private", "--no-launch"],
             cwd=origin, env=env).stdout

    assert "FORK.md" in git(Path(env["REMOTE"]), "ls-tree", "--name-only", "main") and "pushed main to origin" in out
    assert git(tmp_path / "dev" / "private", "rev-parse", "--abbrev-ref", "@{upstream}") == "origin/main"


def test_create_checks_where_the_first_push_goes(origin, spec, env, private_repo_that_is_public):
    out = fk(["create", "--name", "private", "--spec", str(spec), "--visibility", "private", "--no-launch"],
             cwd=origin, env=env).stdout

    assert refs(private_repo_that_is_public) == [] and "FORK.md" in out.split("not pushed")[1]


def test_forking_out_of_a_public_repo_does_not_name_the_new_project(origin, spec, env, tmp_path, shared):
    env["VISIBILITY"] = "PUBLIC"
    shared()

    fk(["create", "--name", "secret-client", "--spec", str(spec), "--file", "tangent", "--visibility", "none", "--no-launch"],
       cwd=origin, env=env)

    assert git(origin, "status", "--porcelain") == "?? notes.md"      # the removal is committed
    assert "secret-client" not in git(origin, "log", "--format=%B")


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
    assert git(origin, "log", "-1", "--format=%s") == "feat: bring a fork back"
    close(origin, env, tmp_path)
    assert remote() == ["feature.py", "main.py", "tangent/thing.py"]


def test_merging_a_worktree_made_before_the_repo_was_public(origin, spec, env, tmp_path, public):
    write_transcript(tmp_path / "claude-projects", origin, "cccccccc-aaaa-bbbb-cccc-000000000000", "birth")
    fk(["create", "--name", "feature", "--spec", str(spec), "--worktree", "--no-launch"], cwd=origin, env=env)
    wt = origin.parent / "origin--feature"
    (wt / "feature.py").write_text("x = 1\n")
    close(wt, env, tmp_path, "--no-push", note="# feature state\n")
    assert {"FORK.md", "STATE.md", ".sessions/INDEX.md"} <= set(git(wt, "ls-files").splitlines())   # no remote yet
    git(origin, "remote", "add", "origin", PUBLIC)
    git(origin, "tag", "feat/feature")                              # git takes this for the branch, unless told otherwise
    (origin / ".sessions").mkdir()
    (origin / ".sessions" / "INDEX.md").write_text("| the origin's own |\n")   # git ignores it, so a plain merge writes over it

    dry = fk(["merge", "--from", str(wt), "--dry-run"], cwd=origin, env=env).stdout
    out = fk(["merge", "--from", str(wt)], cwd=origin, env=env).stdout
    close(origin, env, tmp_path)

    assert git(public, "ls-tree", "-r", "--name-only", "main").splitlines() == ["feature.py", "main.py", "tangent/thing.py"]
    kept = origin / ".sessions" / "forks" / "feature"
    assert "feature state" in (kept / "STATE.md").read_text() and "Provenance" in (kept / "FORK.md").read_text()
    assert list(kept.glob("claude/*.md")) and not (origin / "FORK.md").exists() and not wt.exists()
    assert "the origin's own" in (origin / ".sessions" / "INDEX.md").read_text()
    assert "one commit" in dry and "one commit" in out
    assert "feat/feature" in git(origin, "branch") and "git branch -D feat/feature" in out   # its commits aren't thrown away


def test_removing_a_worktree_keeps_every_note_and_names_what_goes(origin, spec, env, tmp_path, shared):
    env["VISIBILITY"] = "PUBLIC"
    shared()
    earlier = origin / ".sessions" / "forks" / "feature" / "STATE.md"
    earlier.parent.mkdir(parents=True)
    earlier.write_text("# an earlier fork of that name\n")
    fk(["create", "--name", "feature", "--spec", str(spec), "--worktree", "--no-launch"], cwd=origin, env=env)
    wt = origin.parent / "origin--feature"
    (wt / "tangent" / ".sessions").mkdir()
    (wt / "tangent" / ".sessions" / "STATE.md").write_text("# a project inside it\n")
    with (origin / ".git" / "info" / "exclude").open("a") as fh:
        fh.write("*.db\n")
    (wt / "tangent" / "local.db").write_text("x")
    (wt / "main.db").write_text("x")
    (origin / "main.db").write_text("x")

    out = fk(["merge", "--from", str(wt)], cwd=origin, env=env).stdout

    kept = origin / ".sessions" / "forks" / "feature-2"
    assert "an earlier fork" in earlier.read_text() and "Provenance" in (kept / "FORK.md").read_text()
    assert "a project inside it" in (kept / "tangent" / ".sessions" / "STATE.md").read_text()
    assert (wt / "tangent" / "local.db").exists() and "tangent/local.db" in out and "main.db" not in out


def test_two_notes_for_one_place_in_the_archive_are_both_kept(origin, spec, env, shared):
    (origin / ".sessions").mkdir()
    (origin / ".sessions" / "STATE.md").write_text("# published by mistake\n")
    git(origin, "add", ".sessions")
    git(origin, "commit", "-q", "-m", "docs: state")
    env["VISIBILITY"] = "PUBLIC"
    shared()
    fk(["create", "--name", "feature", "--spec", str(spec), "--worktree", "--no-launch"], cwd=origin, env=env)
    wt = origin.parent / "origin--feature"
    (wt / ".sessions" / "STATE.md").write_text("# edited here\n")
    (wt / "STATE.md").write_text("# and written there\n")

    fk(["merge", "--from", str(wt)], cwd=origin, env=env)

    kept = origin / ".sessions" / "forks" / "feature"
    assert sorted(p.read_text() for p in kept.glob("STATE*.md")) == ["# and written there\n", "# edited here\n"]


def test_ignored_files_that_differ_or_lie_in_ignored_folders_are_named(origin, spec, env):
    (origin / ".git" / "info").mkdir(exist_ok=True)
    (origin / ".git" / "info" / "exclude").write_text("*.db\ndata/\nshortcut\nvendored/\n")
    fk(["create", "--name", "feature", "--spec", str(spec), "--worktree", "--no-launch"], cwd=origin, env=env)
    wt = origin.parent / "origin--feature"
    for root in (origin, wt):
        (root / "data").mkdir()
        (root / "data" / "both.txt").write_text("the same\n")
        (root / "same.db").write_text("the same")
        (root / "longer.db").write_text("x" * (1 if root == origin else 2))
        (root / "edited.db").write_text("old" if root == origin else "new")      # as long, and as old
        os.utime(root / "edited.db", (1, 1))
        (root / "shortcut").symlink_to("nowhere" if root == origin else "elsewhere")
    for n in range(20):
        (wt / "data" / f"only-{n:02}.txt").write_text("x")
    sh(["git", "init", "-q", str(wt / "vendored" / "repo")])

    out = fk(["merge", "--from", str(wt)], cwd=origin, env=env).stdout

    named = next(l for l in out.splitlines() if "no copy of" in l).split("no copy of: ")[1]
    assert named.startswith("edited.db, longer.db, shortcut, data/only-00.txt") and named.endswith(" and 12 more")
    assert "same.db" not in named and "both.txt" not in named and named.count(",") == 11


@pytest.mark.parametrize("on_disk", [None, "# another version\n", "# staged\n"])
def test_a_staged_note_does_not_go_with_the_worktree(origin, spec, env, shared, on_disk):
    env["VISIBILITY"] = "PUBLIC"
    shared()
    fk(["create", "--name", "feature", "--spec", str(spec), "--worktree", "--no-launch"], cwd=origin, env=env)
    wt = origin.parent / "origin--feature"
    note = wt / "FORK.md"
    note.write_text("# staged\n")
    git(wt, "add", "FORK.md")
    note.write_text(on_disk) if on_disk else note.unlink()

    p = fk(["merge", "--from", str(wt)], cwd=origin, env=env, check=False)

    if on_disk == "# staged\n":
        assert "# staged\n" in [f.read_text() for f in (origin / ".sessions" / "forks" / "feature").glob("FORK*.md")]
    else:
        assert p.returncode == 1 and "FORK.md" in p.stderr and git(wt, "show", ":FORK.md") == "# staged"


@pytest.mark.parametrize("where", ["in the worktree", "in both, and different", "assumed unchanged", "a link to the worktree"])
def test_a_worktree_with_the_only_copy_of_a_file_stays(origin, spec, env, where):
    fk(["create", "--name", "feature", "--spec", str(spec), "--worktree", "--no-launch"], cwd=origin, env=env)
    wt = origin.parent / "origin--feature"
    (origin / ".git" / "info").mkdir(exist_ok=True)
    (origin / ".git" / "info" / "exclude").write_text("data\n")
    (wt / "feature.py").write_text("x = 1\n")
    git(wt, "add", "feature.py")
    git(wt, "commit", "-q", "-m", "feat: feature")
    only = wt / "main.py" if where == "assumed unchanged" else wt / "data" / "local.db"
    if where == "assumed unchanged":
        git(wt, "update-index", "--assume-unchanged", "main.py")
    else:
        only.parent.mkdir()
    only.write_text("the only copy\n")
    if where == "in both, and different":
        (origin / "data").mkdir()
        (origin / "data" / "local.db").write_text("an older one\n")
    elif where == "a link to the worktree":
        (origin / "data").symlink_to(wt / "data")

    dry = fk(["merge", "--from", str(wt), "--dry-run"], cwd=origin, env=env).stdout
    out = fk(["merge", "--from", str(wt)], cwd=origin, env=env).stdout

    assert only.read_text() == "the only copy\n" and (origin / "feature.py").exists()
    assert str(only.relative_to(wt)) in out and "leave the worktree, keep the branch" in dry
    commands = [l.split(": ", 1)[1].strip() for l in out.splitlines() if ": git " in l]
    assert len(commands) == 2 and "feat/feature" in git(origin, "branch")
    for command in commands:                                        # what it prints does what it says
        sh(["sh", "-c", command[command.index("git "):]], cwd=origin)
    assert not wt.exists() and "feat/feature" not in git(origin, "branch")


def test_folders_that_tools_rebuild_do_not_keep_a_worktree(origin, spec, env):
    fk(["create", "--name", "feature", "--spec", str(spec), "--worktree", "--no-launch"], cwd=origin, env=env)
    wt = origin.parent / "origin--feature"
    (origin / ".git" / "info").mkdir(exist_ok=True)
    (origin / ".git" / "info" / "exclude").write_text("node_modules\n__pycache__\n.venv\n")
    for path in ("web/node_modules/left-pad/index.js", "__pycache__/main.pyc", ".venv/bin/python"):
        (wt / path).parent.mkdir(parents=True)
        (wt / path).write_text("x")

    out = fk(["merge", "--from", str(wt)], cwd=origin, env=env).stdout

    assert not wt.exists() and "no copy of" not in out and "feat/feature" not in git(origin, "branch")


def test_the_command_for_a_worktree_with_a_changed_note_works_too(origin, spec, env, shared):
    (origin / "STATE.md").write_text("# published by mistake\n")
    git(origin, "add", "STATE.md")
    git(origin, "commit", "-q", "-m", "docs: state")
    env["VISIBILITY"] = "PUBLIC"
    shared()
    fk(["create", "--name", "feature", "--spec", str(spec), "--worktree", "--no-launch"], cwd=origin, env=env)
    wt = origin.parent / "origin--feature"
    with (origin / ".git" / "info" / "exclude").open("a") as fh:
        fh.write("*.db\n")
    (wt / "local.db").write_text("x")
    (wt / "STATE.md").write_text("# the fork's news\n")

    out = fk(["merge", "--from", str(wt)], cwd=origin, env=env).stdout

    assert (wt / "STATE.md").read_text() == "# the fork's news\n"    # left as it was
    assert "the fork's news" in "".join(f.read_text() for f in (origin / ".sessions" / "forks" / "feature").rglob("STATE*.md"))
    sh(["sh", "-c", next(l for l in out.splitlines() if "git worktree remove" in l).split("above: ")[1]], cwd=origin)
    assert not wt.exists()


@pytest.mark.parametrize("why", ["merged", "notes in its commits", "commits its remote lacks"])
def test_the_dry_run_says_what_happens_to_the_branch(origin, spec, env, tmp_path, shared, public, why):
    if why == "commits its remote lacks":
        shared(str(tmp_path / "remote.git"))
    fk(["create", "--name", "feature", "--spec", str(spec), "--worktree", "--no-launch"], cwd=origin, env=env)
    wt = origin.parent / "origin--feature"
    if why == "commits its remote lacks":
        close(wt, env, tmp_path)
        (wt / "later.py").write_text("x = 1\n")
        close(wt, env, tmp_path, "--no-push")
    elif why == "notes in its commits":
        git(origin, "remote", "add", "origin", PUBLIC)

    dry = fk(["merge", "--from", str(wt), "--dry-run"], cwd=origin, env=env).stdout
    out = fk(["merge", "--from", str(wt)], cwd=origin, env=env).stdout

    stays = "feat/feature" in git(origin, "branch")
    assert stays is (why != "merged") and not wt.exists()
    assert ("keep the branch feat/feature" in dry) is stays and ("git branch -d" in dry) is not stays
    assert ("still here" in out) is stays


@pytest.mark.parametrize("how", ["taken and not touched", "in the fork's commits", "a file where a folder goes"])
def test_merge_does_not_write_over_a_file_only_the_origin_has(origin, spec, env, how):
    fk(["create", "--name", "feature", "--spec", str(spec), "--file", "tangent", "--worktree", "--no-launch"], cwd=origin, env=env)
    wt = origin.parent / "origin--feature"
    mine = origin / {"taken and not touched": "tangent/thing.py", "in the fork's commits": "local.db", "a file where a folder goes": "tangent"}[how]
    (origin / ".git" / "info").mkdir(exist_ok=True)
    (origin / ".git" / "info" / "exclude").write_text("*.db\ntangent\n")
    if how == "in the fork's commits":
        (wt / "local.db").write_text("the fork's\n")
        git(wt, "add", "-f", "local.db")
        git(wt, "commit", "-q", "-m", "feat: data")
    mine.parent.mkdir(exist_ok=True)
    mine.write_text("only the origin has this\n")
    before = git(origin, "log", "--format=%H")

    p = fk(["merge", "--from", str(wt)], cwd=origin, env=env, check=False)

    assert p.returncode == 1 and str(mine.relative_to(origin)) in p.stderr
    assert mine.read_text() == "only the origin has this\n" and git(origin, "log", "--format=%H") == before and wt.exists()


def test_an_edited_note_that_is_already_public_does_not_block_a_merge(origin, spec, env, shared):
    (origin / "STATE.md").write_text("# published by mistake\n")
    git(origin, "add", "STATE.md")
    git(origin, "commit", "-q", "-m", "docs: state")
    env["VISIBILITY"] = "PUBLIC"
    shared()
    fk(["create", "--name", "feature", "--spec", str(spec), "--worktree", "--no-launch"], cwd=origin, env=env)
    wt = origin.parent / "origin--feature"
    (origin / "STATE.md").write_text("# the origin's news\n")
    (wt / "STATE.md").write_text("# the fork's news\n")
    (wt / "FORK.md").write_text("# a new one, staged by hand\n")
    git(wt, "add", "FORK.md")

    fk(["merge", "--from", str(wt)], cwd=origin, env=env)

    assert "the origin's news" in (origin / "STATE.md").read_text() and not wt.exists()
    assert "the fork's news" in "".join(p.read_text() for p in (origin / ".sessions" / "forks" / "feature").rglob("STATE.md"))
    assert "news" not in git(origin, "log", "-p", "--format=%B")


def test_a_worktree_with_work_in_no_commit_is_left_alone(origin, spec, env):
    fk(["create", "--name", "feature", "--spec", str(spec), "--worktree", "--no-launch"], cwd=origin, env=env)
    wt = origin.parent / "origin--feature"
    (wt / "draft.py").write_text("x = 1\n")
    before = git(origin, "log", "--format=%H")

    p = fk(["merge", "--from", str(wt)], cwd=origin, env=env, check=False)

    assert p.returncode == 1 and "draft.py" in p.stderr
    assert (wt / "draft.py").exists() and git(origin, "log", "--format=%H") == before


def test_a_worktree_fork_made_in_public_comes_back_to_a_repo_that_is_private_now(origin, spec, env, tmp_path, shared):
    env["VISIBILITY"] = "PUBLIC"
    remote = shared()
    fk(["create", "--name", "feature", "--spec", str(spec), "--worktree", "--no-launch"], cwd=origin, env=env)
    env["VISIBILITY"] = "PRIVATE"

    fk(["merge", "--from", str(origin.parent / "origin--feature")], cwd=origin, env=env)
    close(origin, env, tmp_path)

    assert ".sessions/forks/feature/FORK.md" in remote()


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


@pytest.mark.parametrize("fork", ["repo", "worktree"])
def test_merge_does_not_commit_a_note_that_was_already_staged(origin, spec, env, tmp_path, shared, fork):
    env["VISIBILITY"] = "PUBLIC"
    shared()
    fk(["create", "--name", "my-thing", "--spec", str(spec), *(["--worktree"] if fork == "worktree" else []), "--no-launch"],
       cwd=origin, env=env)
    folder = tmp_path / "dev" / "my-thing" if fork == "repo" else origin.parent / "origin--my-thing"
    (origin / "STATE.md").write_text("# private\n")
    git(origin, "add", "STATE.md")

    p = fk(["merge", "--from", str(folder)], cwd=origin, env=env, check=False)

    assert p.returncode == 1 and "STATE.md" in p.stderr and "git restore --staged" in p.stderr
    assert git(origin, "log", "--format=%s") == "init" and folder.exists()


@pytest.mark.parametrize("notes_in_its_history", [True, False])
def test_merging_into_a_public_repo_does_not_name_the_project(origin, spec, env, tmp_path, shared, notes_in_its_history):
    env["VISIBILITY"] = "PUBLIC"
    remote = shared()
    fork = tmp_path / "dev" / "secret-client"
    if notes_in_its_history:
        fk(["create", "--name", "secret-client", "--spec", str(spec), "--visibility", "none", "--no-launch"], cwd=origin, env=env)
    else:
        sh(["git", "init", "-q", "-b", "main", str(fork)])
        (fork / "widget.py").write_text("x = 1\n")
        git(fork, "add", "-A")
        git(fork, "commit", "-q", "-m", "feat: widget")

    fk(["merge", "--from", str(fork), "--dest", "packages/widget"], cwd=origin, env=env)
    out = close(origin, env, tmp_path)

    assert [p for p in remote() if p.startswith("packages/widget/")] and "not pushed" not in out
    assert "secret-client" not in git(tmp_path / "remote.git", "log", "--format=%B")


@pytest.mark.parametrize("handoff", ["tracked", "in .sessions", "in its history"])
def test_a_readme_with_the_handoff_in_it_stays_in_the_fork(origin, env, tmp_path, shared, handoff):
    env["VISIBILITY"] = "PUBLIC"
    remote = shared()
    fork = tmp_path / "dev" / "widget"
    sh(["git", "init", "-q", "-b", "main", str(fork)])
    git(fork, "config", "log.showRoot", "false")
    (fork / "widget.py").write_text("x = 1\n")
    (fork / "README.md").write_text("# widget\n\nwidget — for Secret Client\n\n- `FORK.md` — why this exists\n")   # as `create` wrote it
    note = fork / (".sessions/FORK.md" if handoff == "in .sessions" else "FORK.md")
    note.parent.mkdir(exist_ok=True)
    note.write_text("# widget — for Secret Client\n\n## Why this exists\n")
    if handoff == "in .sessions":
        (fork / ".git" / "info").mkdir(exist_ok=True)
        (fork / ".git" / "info" / "exclude").write_text(".sessions/\n")
    git(fork, "add", "-A")
    git(fork, "commit", "-q", "-m", "feat: widget")
    if handoff == "in its history":
        git(fork, "rm", "-q", "FORK.md")
        git(fork, "commit", "-q", "-m", "docs: no handoff")

    dry = fk(["merge", "--from", str(fork), "--dry-run"], cwd=origin, env=env).stdout
    out = fk(["merge", "--from", str(fork)], cwd=origin, env=env).stdout
    close(origin, env, tmp_path)

    assert [p for p in remote() if p.startswith("widget/")] == ["widget/widget.py"]
    assert "left out README.md" in dry and "left out README.md" in out
    assert "Secret Client" not in git(tmp_path / "remote.git", "log", "-p")


@pytest.mark.parametrize("note", ["FORK.md", ".sessions/FORK.md"])
def test_a_readme_of_a_fork_inside_the_fork_stays_too(origin, env, tmp_path, shared, note):
    env["VISIBILITY"] = "PUBLIC"
    remote = shared()
    fork = tmp_path / "dev" / "widget"
    sh(["git", "init", "-q", "-b", "main", str(fork)])
    (fork / "lib" / "part").mkdir(parents=True)
    (fork / "README.md").write_text("# widget\n\nHow to use it.\n")
    (fork / "lib" / "part" / "part.py").write_text("x = 1\n")
    (fork / "lib" / "part" / "README.md").write_text("# part\n\npart — for Secret Client\n")
    (fork / "lib" / "part" / note).parent.mkdir(exist_ok=True)
    (fork / "lib" / "part" / note).write_text("# part — for Secret Client\n")
    (fork / ".git" / "info").mkdir(exist_ok=True)
    (fork / ".git" / "info" / "exclude").write_text(".sessions/\n")
    git(fork, "add", "-A")
    git(fork, "commit", "-q", "-m", "feat: widget")

    out = fk(["merge", "--from", str(fork)], cwd=origin, env=env).stdout
    close(origin, env, tmp_path)

    assert "left out lib/part/README.md" in out
    assert [p for p in remote() if p.startswith("widget/")] == ["widget/README.md", "widget/lib/part/part.py"]
    assert "Secret Client" not in git(tmp_path / "remote.git", "log", "-p")


def test_a_readme_of_its_own_comes_along_and_a_link_out_of_the_fork_does_not(origin, env, tmp_path, shared):
    env["VISIBILITY"] = "PUBLIC"
    remote = shared()
    fork = tmp_path / "dev" / "widget"
    sh(["git", "init", "-q", "-b", "main", str(fork)])
    (fork / "README.md").write_text("# widget\n\nHow to use it.\n")
    (fork / ".sessions").mkdir()
    (fork / ".sessions" / "FORK.md").write_text("# widget\n\n---\n\nBecause of Secret Client.\n")
    (fork / ".git" / "info").mkdir(exist_ok=True)
    (fork / ".git" / "info" / "exclude").write_text(".sessions/\n")
    (fork / "data").symlink_to(tmp_path / "secret-client" / "data")
    git(fork, "add", "-A")
    git(fork, "commit", "-q", "-m", "feat: widget")

    out = fk(["merge", "--from", str(fork)], cwd=origin, env=env).stdout
    close(origin, env, tmp_path)

    assert [p for p in remote() if p.startswith("widget/")] == ["widget/README.md"] and "left out data" in out
    assert "secret-client" not in git(tmp_path / "remote.git", "log", "-p")


def test_a_fork_copied_without_its_history_brings_only_what_git_tracks(origin, spec, env, tmp_path, shared):
    env["VISIBILITY"] = "PUBLIC"
    remote = shared()
    fk(["create", "--name", "my-thing", "--spec", str(spec), "--file", "notes.md", "--visibility", "none", "--no-launch"],
       cwd=origin, env=env)
    fork = tmp_path / "dev" / "my-thing"
    (fork / "client-draft.txt").write_text("private\n")
    (fork / ".git" / "info").mkdir(exist_ok=True)
    (fork / ".git" / "info" / "exclude").write_text("local.txt\n")
    (fork / "local.txt").write_text("private\n")
    sh(["git", "init", "-q", "-b", "main", str(fork / "vendor")])
    (fork / "vendor" / "inner.py").write_text("private\n")

    out = fk(["merge", "--from", str(fork)], cwd=origin, env=env).stdout
    close(origin, env, tmp_path)

    assert [p for p in remote() if p.startswith("my-thing/")] == [
        "my-thing/.gitignore", "my-thing/LICENSE", "my-thing/README.md", "my-thing/notes.md"]
    assert "client-draft.txt" in out and "vendor" in out             # it says what stayed in the fork


def test_a_folder_without_git_is_not_copied_into_a_public_repo(origin, env, tmp_path, shared):
    env["VISIBILITY"] = "PUBLIC"
    shared()
    (tmp_path / "plain").mkdir()
    (tmp_path / "plain" / "client-draft.txt").write_text("private\n")

    p = fk(["merge", "--from", str(tmp_path / "plain")], cwd=origin, env=env, check=False)

    assert p.returncode == 1 and not (origin / "plain").exists()


def test_exported_transcripts_are_ignored_in_a_public_repo(origin, env, tmp_path, shared):
    env["VISIBILITY"] = "PUBLIC"
    shared()
    write_transcript(tmp_path / "claude-projects", origin, "aaaaaaaa-aaaa-bbbb-cccc-000000000000", "a chat")

    fk(["sessions", "export"], cwd=origin, env=env)

    assert (origin / ".sessions" / "INDEX.md").exists()
    assert ".sessions" not in git(origin, "status", "--porcelain")


def test_transcripts_exported_before_the_repo_was_public_are_ignored_too(origin, env, tmp_path, shared):
    write_transcript(tmp_path / "claude-projects", origin, "dddddddd-aaaa-bbbb-cccc-000000000000", "a chat")
    fk(["sessions", "export"], cwd=origin, env=env)
    env["VISIBILITY"] = "PUBLIC"
    shared()

    out = fk(["sessions", "export"], cwd=origin, env=env).stdout

    assert "nothing new" in out and ".sessions" not in git(origin, "status", "--porcelain")


@pytest.mark.parametrize("yours", ["scratch/\n", ".sessions/\n"])
def test_notes_go_into_git_once_the_repo_is_private(origin, env, tmp_path, shared, yours):
    env["VISIBILITY"] = "PUBLIC"
    remote = shared()
    exclude = origin / ".git" / "info" / "exclude"
    exclude.parent.mkdir()
    exclude.write_text(yours)
    write_transcript(tmp_path / "claude-projects", origin, "eeeeeeee-aaaa-bbbb-cccc-000000000000", "a chat")
    close(origin, env, tmp_path)
    env["VISIBILITY"] = "PRIVATE"

    close(origin, env, tmp_path)

    assert exclude.read_text() == yours                             # only forkcode's own line is gone
    assert (".sessions/INDEX.md" in remote()) is (yours != ".sessions/\n")


def test_readers_says_who_can_read_a_repo(origin, env, shared):
    p = fk(["readers", str(origin)], cwd=origin.parent, env=env, check=False)
    assert p.returncode == 0 and "no remotes" in p.stdout
    shared(PUBLIC)

    p = fk(["readers", str(origin)], cwd=origin.parent, env=env, check=False)

    assert p.returncode == 1 and "origin" in p.stdout and "public" in p.stdout


# ----------------------------------------------------------------- backup ---

BACKUP = SCRIPT.parents[2] / "closecode" / "scripts" / "backup-sessions"


@pytest.fixture
def store(tmp_path, env):
    """Where backups go, after a first one with no remote. There is another transcript to back up."""
    projects = tmp_path / "home" / ".claude" / "projects"
    write_transcript(projects, tmp_path / "a", "11111111-aaaa-bbbb-cccc-000000000000", "first")
    sh([sys.executable, str(BACKUP)], env=env)
    write_transcript(projects, tmp_path / "a", "22222222-aaaa-bbbb-cccc-000000000000", "second")
    return tmp_path / "home" / ".claude" / "session-backup"


def commits(folder):
    return len(git(folder, "log", "--format=%h").splitlines())


def test_backup_refuses_a_store_others_can_read(store, env, public):
    git(store, "remote", "add", "origin", PUBLIC)

    p = sh([sys.executable, str(BACKUP)], env=env, check=False)

    assert p.returncode != 0 and "public" in p.stderr
    assert refs(public) == [] and commits(store) == 1


def test_backup_says_whether_the_push_worked(store, env, tmp_path):
    folder = tmp_path / "remote.git"
    sh(["git", "init", "-q", "--bare", "-b", "main", str(folder)])
    git(store, "remote", "add", "origin", str(folder))
    (folder / "hooks").mkdir()
    (folder / "hooks" / "pre-receive").write_text("#!/bin/sh\necho no room left >&2\nexit 1\n")
    (folder / "hooks" / "pre-receive").chmod(0o755)

    p = sh([sys.executable, str(BACKUP)], env=env, check=False)

    assert p.returncode != 0 and "no room left" in p.stderr and "pushed to" not in p.stdout
    assert commits(store) == 2                                      # still saved on this computer
    (folder / "hooks" / "pre-receive").unlink()
    assert "pushed to" in sh([sys.executable, str(BACKUP)], env=env).stdout and refs(folder) == ["main"]


def test_backup_checks_where_the_first_push_goes(store, env, private_repo_that_is_public):
    env["SESSION_BACKUP_REPO"] = "testorg/private"

    p = sh([sys.executable, str(BACKUP), "--create-remote"], env=env, check=False)

    assert p.returncode != 0 and "public" in p.stderr and refs(private_repo_that_is_public) == []


def test_backup_makes_a_private_repo_and_pushes_to_it(store, env):
    sh(["git", "init", "-q", "--bare", "-b", "main", env["REMOTE"]])
    env["SESSION_BACKUP_REPO"] = "testorg/private"

    out = sh([sys.executable, str(BACKUP), "--create-remote"], env=env).stdout

    assert "created PRIVATE repo" in out and refs(Path(env["REMOTE"])) == ["main"]


def test_backup_does_not_print_a_password(store, env):
    git(store, "remote", "add", "origin", "https://me:hunter2@git.example.org/thing.git")

    out = sh([sys.executable, str(BACKUP), "--status"], env=env).stdout

    assert "https://git.example.org/thing.git" in out and "hunter2" not in out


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


def test_file_names_with_spaces_and_accents_go_out_and_come_back(origin, spec, env):
    page = origin / "docs" / "client notés.md"
    page.parent.mkdir()
    page.write_text("# page\n")
    git(origin, "add", "docs")
    git(origin, "commit", "-q", "-m", "docs: page")

    fk(["create", "--name", "feature", "--spec", str(spec), "--file", "docs/client notés.md", "--worktree", "--no-launch"],
       cwd=origin, env=env)
    assert git(origin, "status", "--porcelain") == "?? notes.md" and not page.exists()
    fk(["merge", "--from", str(origin.parent / "origin--feature")], cwd=origin, env=env)

    assert page.read_text() == "# page\n" and git(origin, "status", "--porcelain") == "?? notes.md"


def test_merge_that_git_refuses_is_not_called_merged(origin, spec, env):
    fk(["create", "--name", "feature", "--spec", str(spec), "--worktree", "--no-launch"], cwd=origin, env=env)
    wt = origin.parent / "origin--feature"
    (wt / "feature.py").write_text("x = 1\n")
    git(wt, "add", "-A")
    git(wt, "commit", "-q", "-m", "feat: feature")
    (origin / "feature.py").write_text("# not in git yet, and in the way\n")

    p = fk(["merge", "--from", str(wt)], cwd=origin, env=env, check=False)

    assert p.returncode == 1 and "feature.py" in p.stderr and "merged feat/feature" not in p.stdout
    assert wt.exists() and "in the way" in (origin / "feature.py").read_text()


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
