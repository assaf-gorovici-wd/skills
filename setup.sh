#!/usr/bin/env bash
# Link skills from this repo into Claude Code and Cursor skill folders.
set -euo pipefail

REPO="$(cd "$(dirname "$0")" && pwd)"
PROFILES_DIR="${REPO}/profiles"
CLAUDE_DIR="${HOME}/.claude/skills"
CURSOR_DIR="${HOME}/.cursor/skills/private"
PROFILE=""
WITH_HS=0
DRY_RUN=0
LIST_ONLY=0

usage() {
  cat <<'EOF'
Usage: ./setup.sh --profile <name> [--with-hs] [--dry-run]
       ./setup.sh --list-profiles

  Links selected skills into:
    ~/.claude/skills/<name>              (Claude Code)
    ~/.cursor/skills/private/<name>      (Cursor)

Profiles live in profiles/<name>.txt (one skill per line).
  Lines may be:
    skill-name                  → top-level ./skill-name/
    hs/<scope>/<skill-name>     → ./hs/<scope>/<skill-name>/

  --profile <name>   Required unless --list-profiles (e.g. gen-ai, olivia, all)
  --with-hs          Also link every skill under hs/<scope>/<name>/
  --dry-run          Print actions without changing anything
  --list-profiles    Show profiles and their skills, then exit

  Profile "all" auto-discovers every top-level skill. Add --with-hs for the
  full HiredScore snapshot under hs/.

Existing real directories are left alone (not overwritten).
Existing symlinks are replaced.
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --profile)
      [[ $# -ge 2 ]] || { echo "--profile needs a name" >&2; exit 1; }
      PROFILE="$2"
      shift 2
      ;;
    --with-hs) WITH_HS=1; shift ;;
    --dry-run) DRY_RUN=1; shift ;;
    --list-profiles) LIST_ONLY=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown option: $1" >&2; usage >&2; exit 1 ;;
  esac
done

count_top_level_skills() {
  find "$REPO" -mindepth 2 -maxdepth 2 -name SKILL.md ! -path '*/hs/*' | wc -l | tr -d ' '
}

count_hs_skills() {
  find "$REPO/hs" -mindepth 3 -maxdepth 3 -name SKILL.md 2>/dev/null | wc -l | tr -d ' '
}

list_profiles() {
  echo "Available profiles:"
  echo
  local f name
  for f in "${PROFILES_DIR}"/*.txt; do
    [[ -f "$f" ]] || continue
    name="$(basename "$f" .txt)"
    echo "== ${name} =="
    if [[ "$name" == "all" ]]; then
      echo "  (auto) every top-level skill — currently $(count_top_level_skills)"
      echo "  add --with-hs for hs/ snapshot — currently $(count_hs_skills) more"
    else
      grep -v -E '^\s*(#|$)' "$f" | sed 's/^/  /'
    fi
    echo
  done
}

if [[ "$LIST_ONLY" -eq 1 ]]; then
  list_profiles
  exit 0
fi

if [[ -z "$PROFILE" ]]; then
  echo "Error: --profile is required. Try: ./setup.sh --list-profiles" >&2
  usage >&2
  exit 1
fi

PROFILE_FILE="${PROFILES_DIR}/${PROFILE}.txt"
if [[ ! -f "$PROFILE_FILE" ]]; then
  echo "Error: unknown profile '${PROFILE}' (expected ${PROFILE_FILE})" >&2
  echo "Known profiles:" >&2
  for f in "${PROFILES_DIR}"/*.txt; do
    [[ -f "$f" ]] && echo "  - $(basename "$f" .txt)" >&2
  done
  exit 1
fi

resolve_skill() {
  local entry="$1"
  local path="${REPO}/${entry}"
  if [[ -f "${path}/SKILL.md" ]]; then
    printf '%s\n' "$path"
  else
    return 1
  fi
}

link_skill() {
  local src="$1"
  local target="$2"

  if [[ -L "$target" ]]; then
    if [[ "$DRY_RUN" -eq 1 ]]; then
      echo "REPLACE_LINK $target -> $src"
    else
      rm "$target"
      ln -sfn "$src" "$target"
      echo "LINKED  $target"
    fi
    return
  fi

  if [[ -e "$target" ]]; then
    echo "SKIP    $target (exists and is not a symlink)"
    return
  fi

  if [[ "$DRY_RUN" -eq 1 ]]; then
    echo "LINK    $target -> $src"
  else
    ln -sfn "$src" "$target"
    echo "LINKED  $target"
  fi
}

link_skill_dir() {
  local src="$1"
  local name
  name="$(basename "$src")"
  link_skill "$src" "$CLAUDE_DIR/$name"
  link_skill "$src" "$CURSOR_DIR/$name"
}

link_all_hs() {
  echo
  echo "Linking all hs/ skills (--with-hs)…"
  local n=0
  while IFS= read -r -d '' skill_md; do
    link_skill_dir "$(dirname "$skill_md")"
    n=$((n + 1))
  done < <(find "$REPO/hs" -mindepth 3 -maxdepth 3 -name SKILL.md -print0 | sort -z)
  linked=$((linked + n))
}

if [[ "$DRY_RUN" -eq 0 ]]; then
  mkdir -p "$CLAUDE_DIR" "$CURSOR_DIR"
fi

echo "Repo:    $REPO"
echo "Profile: $PROFILE ($PROFILE_FILE)"
echo "with-hs: $WITH_HS"
echo "Claude:  $CLAUDE_DIR"
echo "Cursor:  $CURSOR_DIR"
echo

linked=0
missing=0

if [[ "$PROFILE" == "all" ]]; then
  echo "Linking every top-level skill…"
  while IFS= read -r -d '' skill_md; do
    link_skill_dir "$(dirname "$skill_md")"
    linked=$((linked + 1))
  done < <(find "$REPO" -mindepth 2 -maxdepth 2 -name SKILL.md ! -path '*/hs/*' -print0 | sort -z)
else
  while IFS= read -r line || [[ -n "$line" ]]; do
    line="${line#"${line%%[![:space:]]*}"}"
    line="${line%"${line##*[![:space:]]}"}"
    [[ -z "$line" || "$line" == \#* ]] && continue

    if ! src="$(resolve_skill "$line")"; then
      echo "MISSING $line"
      missing=$((missing + 1))
      continue
    fi
    link_skill_dir "$src"
    linked=$((linked + 1))
  done < "$PROFILE_FILE"
fi

if [[ "$WITH_HS" -eq 1 ]]; then
  link_all_hs
fi

echo
echo "Done. Skills from profile: ${linked}; missing: ${missing}."
echo "Restart Claude Code / start a new Cursor agent chat if skills do not appear."
if [[ "$WITH_HS" -eq 0 ]]; then
  echo "Tip: add --with-hs to also link the HiredScore snapshot under hs/."
fi
