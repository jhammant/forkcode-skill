#!/usr/bin/env bash
# Symlink the skills into ~/.claude/skills, put `forkcode` on PATH,
# and optionally install the SessionStart hook.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILLS="${CLAUDE_SKILLS_DIR:-$HOME/.claude/skills}"
BIN="${FORKCODE_BIN_DIR:-$HOME/.local/bin}"
mkdir -p "$SKILLS" "$BIN"
for s in forkcode forkcodex closecode mergecode; do
  if [ -e "$SKILLS/$s" ] && [ ! -L "$SKILLS/$s" ]; then
    echo "skip: $SKILLS/$s exists and is not a symlink"
  else
    ln -sfn "$HERE/skills/$s" "$SKILLS/$s"
    echo "linked $SKILLS/$s"
  fi
done
ln -sfn "$HERE/skills/forkcode/scripts/forkcode" "$BIN/forkcode"
echo "linked $BIN/forkcode"
case ":$PATH:" in *":$BIN:"*) ;; *) echo "note: $BIN is not on your PATH";; esac
if [ "${1:-}" = "--hook" ]; then
  python3 "$HERE/skills/forkcode/scripts/forkcode" install-hook
fi
