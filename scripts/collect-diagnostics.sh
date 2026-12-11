#!/usr/bin/env bash
# 收集 AVStar 诊断信息，输出可直接粘贴到 GitHub issue 的报告。
# token / 服务器地址自动打码。用法: ./scripts/collect-diagnostics.sh
set -uo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENVF="$HOME/.config/avstar/env"
CD2CFG="$HOME/.config/cd2/config.json"
mask() {
  sed -E -e 's/[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}/<TOKEN>/g' \
         -e 's/([0-9]{1,3}\.){3}[0-9]{1,3}/<IP>/g' \
         -e 's/"(token)"[[:space:]]*:[[:space:]]*"[^"]*"/"\1":"<TOKEN>"/g' \
         -e 's/(github_pat_|ghp_)[A-Za-z0-9_]+/<TOKEN>/g' \
         -e 's#//[^/@[:space:]]+:[^/@[:space:]]+@#//<CRED>@#g'
}
sec() { printf '\n### %s\n```\n' "$1"; }

echo "# AVStar diagnostics"
echo
echo "- date: $(date -u '+%Y-%m-%dT%H:%M:%SZ')"
echo "- os: $(uname -srm)"
echo "- repo: $REPO ($(git -C "$REPO" rev-parse --short HEAD 2>/dev/null || echo 'not-a-git-checkout'))"

sec "python / venv"
if [[ -x "$REPO/.venv/bin/python" ]]; then
  "$REPO/.venv/bin/python" -V 2>&1
  "$REPO/.venv/bin/python" -c "import grpc,google.protobuf,yaml,requests,bs4;print('deps: ok')" 2>&1
else
  echo "no .venv in $REPO"
  command -v python3 >/dev/null && python3 -V
fi
echo '```'

sec "config files"
for f in "$ENVF" "$CD2CFG"; do
  if [[ -f "$f" ]]; then
    echo "# $f (mode $(stat -f '%Lp' "$f" 2>/dev/null || stat -c '%a' "$f"))"
    mask < "$f"; [[ -s "$f" ]] && [[ $(tail -c1 "$f" | wc -l) -eq 0 ]] && echo
  else
    echo "# $f MISSING"
  fi
done
echo '```'

sec "cd2 selftest"
if [[ -f "$ENVF" ]]; then
  # shellcheck disable=SC1090
  . "$ENVF"
  if [[ -x "${CD2_PY:-}" && -f "${CD2_SKILL_DIR:-}/scripts/cd2.py" ]]; then
    out="$("$CD2_PY" "$CD2_SKILL_DIR/scripts/cd2.py" selftest 2>&1)"; rc=$?
    printf '%s\n' "$out" | mask
    echo "exit: $rc"
  else
    echo "CD2_PY / CD2_SKILL_DIR not usable: CD2_PY=${CD2_PY:-unset} CD2_SKILL_DIR=${CD2_SKILL_DIR:-unset}"
  fi
else
  echo "no env file — run ./install.sh first"
fi
echo '```'

sec "path guard"
GUARD="$REPO/skills/cd2/scripts/test_path_guard.py"
[[ -f "$GUARD" ]] || GUARD="${CD2_SKILL_DIR:-}/scripts/test_path_guard.py"
if [[ -f "$GUARD" ]]; then
  PY="$( [[ -x "${CD2_PY:-}" ]] && echo "$CD2_PY" || command -v python3 )"
  "$PY" "$GUARD" 2>&1 | tail -3
else
  echo "test_path_guard.py not found"
fi
echo '```'

echo
echo "贴到 issue 前再扫一眼，确认没有不想公开的路径/名字。"