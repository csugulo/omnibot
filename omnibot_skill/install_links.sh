#!/usr/bin/env bash
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGETS_CSV="gemini,claude,agents,dsh"
DO_BACKUP=0
DRY_RUN=0

usage() {
  cat <<'EOF'
Usage: install_links.sh [OPTIONS]

Install symlinks for the OmniBot-Pi agent skill into supported coding-agent directories.

Options:
  --all                 Install into all default clients: gemini,claude,agents,dsh (default)
  --targets <csv>       Comma-separated subset of: gemini, claude, agents, dsh
  --backup              If a target exists as a real directory/file, move it to *.bak.<timestamp> first
  --dry-run             Print planned actions without modifying the filesystem
  -h, --help            Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --all)
      TARGETS_CSV="gemini,claude,agents,dsh"
      shift
      ;;
    --targets)
      if [[ $# -lt 2 ]]; then
        echo "Error: --targets requires a comma-separated argument" >&2
        exit 2
      fi
      TARGETS_CSV="$2"
      shift 2
      ;;
    --backup)
      DO_BACKUP=1
      shift
      ;;
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Error: unknown option '$1'" >&2
      usage >&2
      exit 2
      ;;
  esac
done

target_path_for() {
  case "$1" in
    gemini) echo "$HOME/.gemini/config/skills/omnibot" ;;
    claude) echo "$HOME/.claude/skills/omnibot" ;;
    agents) echo "$HOME/.agents/skills/omnibot" ;;
    dsh)    echo "$HOME/.dsh/skills/omnibot" ;;
    *)
      echo "Error: unsupported target '$1' (expected: gemini, claude, agents, dsh)" >&2
      exit 2
      ;;
  esac
}

IFS=',' read -r -a TARGET_NAMES <<< "$TARGETS_CSV"
STATUS=0

for raw_name in "${TARGET_NAMES[@]}"; do
  name="$(echo "$raw_name" | tr -d '[:space:]')"
  [[ -z "$name" ]] && continue
  dst="$(target_path_for "$name")"
  parent="$(dirname "$dst")"

  if [[ -L "$dst" ]]; then
    if [[ "$DRY_RUN" -eq 1 ]]; then
      echo "[dry-run] Relink $dst -> $SRC"
    else
      mkdir -p "$parent"
      rm -f "$dst"
      ln -s "$SRC" "$dst"
      echo "Linked $dst -> $SRC"
    fi
  elif [[ -e "$dst" ]]; then
    if [[ "$DO_BACKUP" -eq 1 ]]; then
      bak="${dst}.bak.$(date +%Y%m%d%H%M%S)"
      if [[ "$DRY_RUN" -eq 1 ]]; then
        echo "[dry-run] Backup $dst -> $bak and link $dst -> $SRC"
      else
        mv "$dst" "$bak"
        ln -s "$SRC" "$dst"
        echo "Backed up $dst -> $bak"
        echo "Linked $dst -> $SRC"
      fi
    else
      echo "SKIP: $dst exists and is not a symlink (re-run with --backup to replace safely; refused to nest)." >&2
      STATUS=1
    fi
  else
    if [[ "$DRY_RUN" -eq 1 ]]; then
      echo "[dry-run] Link $dst -> $SRC"
    else
      mkdir -p "$parent"
      ln -s "$SRC" "$dst"
      echo "Linked $dst -> $SRC"
    fi
  fi
done

exit "$STATUS"
