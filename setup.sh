#!/usr/bin/env bash
# Link skills from this repo into Claude Code and Cursor skill folders.
set -euo pipefail

REPO="$(cd "$(dirname "$0")" && pwd)"
PROFILES_DIR="${REPO}/profiles"
CLAUDE_DIR="${HOME}/.claude/skills"
CURSOR_DIR="${HOME}/.cursor/skills/private"
SECRETS_DIR="${HOME}/.config/paradox-skills"
SECRETS_FILE="${SECRETS_DIR}/secrets.env"
SECRETS_EXAMPLE="${REPO}/secrets.env.example"
PROFILE=""
WITH_HS=0
DRY_RUN=0
LIST_ONLY=0
CHECK_SECRETS=0
SKIP_SECRETS=0

usage() {
  cat <<'EOF'
Usage: ./setup.sh --profile <name> [--with-hs] [--dry-run] [--skip-secrets]
       ./setup.sh --check-secrets --profile <name>
       ./setup.sh --list-profiles

  Links selected skills into:
    ~/.claude/skills/<name>              (Claude Code)
    ~/.cursor/skills/private/<name>      (Cursor)

Profiles live in profiles/<name>.txt (one skill per line).
  Lines may be:
    skill-name                  → top-level ./skill-name/
    hs/<scope>/<skill-name>     → ./hs/<scope>/<skill-name>/

  --profile <name>   Required for install / --check-secrets (gen-ai, olivia, all)
  --with-hs          Also link every skill under hs/<scope>/<name>/
  --dry-run          Print link actions without changing anything
  --check-secrets    Only verify machine secrets for the profile (no linking)
  --skip-secrets     Skip secrets setup/check after linking
  --list-profiles    Show profiles and their skills, then exit

Secrets (machine-wide, for any cloned repo):
  ~/.config/paradox-skills/secrets.env   ← copy from secrets.env.example
  source that file from ~/.zshrc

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
    --check-secrets) CHECK_SECRETS=1; shift ;;
    --skip-secrets) SKIP_SECRETS=1; shift ;;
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

ensure_secrets_file() {
  mkdir -p "$SECRETS_DIR"
  if [[ ! -f "$SECRETS_FILE" ]]; then
    if [[ -f "$SECRETS_EXAMPLE" ]]; then
      cp "$SECRETS_EXAMPLE" "$SECRETS_FILE"
      chmod 600 "$SECRETS_FILE"
      echo "Created $SECRETS_FILE from secrets.env.example"
      echo "Edit that file and fill in tokens (do not commit it)."
    else
      echo "WARNING: missing $SECRETS_EXAMPLE" >&2
    fi
  else
    echo "Secrets file: $SECRETS_FILE"
  fi

  if ! grep -qF "paradox-skills/secrets.env" "${HOME}/.zshrc" 2>/dev/null; then
    echo
    echo "Add this line to ~/.zshrc so every terminal (and skills) see the vars:"
    echo "  source ${SECRETS_FILE}"
  else
    echo "~/.zshrc already references paradox-skills/secrets.env"
  fi
}

# Load secrets into this shell for checking (never print values).
load_secrets_for_check() {
  [[ -f "$SECRETS_FILE" ]] || return 0
  set -a
  # shellcheck disable=SC1090
  source "$SECRETS_FILE" 2>/dev/null || true
  set +a
}

secret_looks_placeholder() {
  local val="$1"
  [[ -z "$val" ]] && return 0
  case "$val" in
    you@*|YOUR_*|CHANGE_ME*|changeme*|*example.com|paste_*|TODO*) return 0 ;;
  esac
  [[ "$val" == \<* ]] && return 0
  return 1
}

check_secrets_for_profile() {
  local profile="$1"
  local req_file="${PROFILES_DIR}/${profile}.secrets"
  local missing_vars=0
  local var val

  echo
  echo "=== Secrets check (profile: ${profile}) ==="
  echo "Machine file: $SECRETS_FILE"

  if [[ ! -f "$req_file" ]]; then
    echo "No ${profile}.secrets list — skipping var check."
    return 0
  fi

  load_secrets_for_check

  while IFS= read -r var || [[ -n "$var" ]]; do
    var="${var#"${var%%[![:space:]]*}"}"
    var="${var%"${var##*[![:space:]]}"}"
    [[ -z "$var" || "$var" == \#* ]] && continue
    val="${!var-}"
    if secret_looks_placeholder "$val"; then
      echo "  MISSING $var"
      missing_vars=$((missing_vars + 1))
    else
      echo "  OK      $var"
    fi
  done < "$req_file"

  if [[ "$profile" == "gen-ai" || "$profile" == "all" ]]; then
    echo
    echo "Project-local (configure inside gen-ai when using those skills):"
    echo "  app/.env.scripts           — Langfuse (langfuse-download, prompt-optimization, …)"
    echo "  environment_tests/.env     — HMAC secrets for env-tests"
  fi

  if [[ "$missing_vars" -gt 0 ]]; then
    echo
    echo "Fill missing vars in: $SECRETS_FILE"
    echo "Then: source $SECRETS_FILE   # or open a new terminal"
    return 1
  fi
  echo "All machine secrets for this profile look set."
  return 0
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

if [[ "$CHECK_SECRETS" -eq 1 ]]; then
  ensure_secrets_file
  check_secrets_for_profile "$PROFILE"
  exit $?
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

if [[ "$SKIP_SECRETS" -eq 0 && "$DRY_RUN" -eq 0 ]]; then
  ensure_secrets_file
  check_secrets_for_profile "$PROFILE" || true
fi
